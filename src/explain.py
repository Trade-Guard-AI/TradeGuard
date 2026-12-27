"""Explain every flagged payment, and every payment to watch, in plain language (Role 5).

Reads payments.csv, companies.csv, matches.csv, flags.csv, company_links.csv and scores.csv; writes alerts.csv.
A payment to watch has no flag yet, but nothing has arrived for it and its risk is medium or high.
Each reason is built from fixed sentence templates filled with numbers from those files,
so it never adds a fact. An alert is a reason to check a payment, not proof of fraud.

Run from the repo root, after rank.py:  python src/explain.py --input samples
"""

import argparse
import re
from pathlib import Path

import pandas as pd

SNAPSHOT_DATE = "2026-12-01"  # all waiting times are counted to this date (CLAUDE.md section 2)
OUTPUT_COLUMNS = ["payment_id", "importer_tin", "amount_usd", "risk_score", "rank", "reason"]

# The lowest risk_score of each level. Team choices, for reading only: evaluate.py does not use them.
HIGH_RISK, MEDIUM_RISK = 0.8, 0.4

# When a payment has several flags, they are explained in this order.
FLAG_ORDER = ["no_arrival", "wrong_goods", "undervalued", "overpriced"]

# flags.py puts the numbers behind each flag in its detail text. These patterns read them back.
# If the wording in flags.py changes, the detail text itself is shown instead.
DETAIL_PATTERNS = {
    "undervalued": r"Declared USD (?P<declared>[\d,.]+) of USD (?P<paid>[\d,.]+) paid",
    "wrong_goods": (
        r"Paid for HS (?P<paid_code>\w+) \((?P<paid_goods>.*)\) "
        r"but declared HS (?P<declared_code>\w+) \((?P<declared_goods>.*)\); "
        r"(?P<wrong>\d+) of (?P<total>\d+) declaration"
    ),
    "overpriced": (
        r"Price USD (?P<price>[\d,.]+) per kg is (?P<times>[\d,.]+) times "
        r"the reference high of USD (?P<high>[\d,.]+); price used: (?P<used>.*)"
    ),
}

LINK_WORDS = {
    "shared_address": "address",
    "shared_director": "director",
    "shared_account": "bank account",
    "renamed": "former name",
}

COUNTRIES_WITH_THE = {"United Arab Emirates", "USA", "United Kingdom", "Netherlands", "Philippines"}


def risk_level(score):
    """0.96 becomes 'High'."""
    return "High" if score >= HIGH_RISK else "Medium" if score >= MEDIUM_RISK else "Low"


def days_waiting(payment_date):
    """Days from the payment to the snapshot date."""
    return (pd.Timestamp(SNAPSHOT_DATE) - pd.Timestamp(payment_date)).days


def usd(amount):
    """236283.35 becomes 'USD 236,283'."""
    return f"USD {amount:,.0f}"


def to_number(text):
    """'71,958.07' becomes 71958.07."""
    return float(text.replace(",", ""))


def long_date(text):
    """'2024-08-19' becomes '19 August 2024'."""
    date = pd.Timestamp(text)
    return f"{date.day} {date:%B %Y}"


def shorten(text, limit=70):
    """Cut a long goods description at a word, so the sentence stays readable."""
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",:;") + "..."


def join_words(words):
    """['a', 'b', 'c'] becomes 'a, b and c'."""
    return " and ".join([", ".join(words[:-1]), words[-1]]) if len(words) > 1 else "".join(words)


def read_detail(flag_type, detail):
    """Return the values inside a flag's detail text, or None if the text is not recognised."""
    pattern = DETAIL_PATTERNS.get(flag_type)
    found = re.search(pattern, detail) if pattern else None
    return found.groupdict() if found else None


def link_words(link_reasons):
    """'shared_address;renamed' becomes ['address', 'former name'], whatever the separator."""
    return [words for code, words in LINK_WORDS.items() if code in link_reasons]


def explain_flag(flag_type, days, detail):
    """Return the sentence for one flag."""
    if flag_type == "no_arrival":
        return f"No matching goods were found after {days:,} days."

    values = read_detail(flag_type, detail)
    if values is None:
        return detail.rstrip(".") + "."

    if flag_type == "undervalued":
        declared, paid = to_number(values["declared"]), to_number(values["paid"])
        return (
            f"The goods were declared at {usd(declared)}, which is {declared / paid:.0%} of the payment "
            f"and leaves a gap of {usd(paid - declared)}. Part of the shipment may be missing or on its way."
        )
    if flag_type == "wrong_goods":
        sentence = (
            f"The payment was for \"{shorten(values['paid_goods'])}\" (HS {values['paid_code']}), "
            f"but customs recorded \"{shorten(values['declared_goods'])}\" (HS {values['declared_code']})"
        )
        if int(values["total"]) > 1:
            sentence += f" on {values['wrong']} of {values['total']} declarations"
        if "AI note: " in detail:  # from flags.py --llm; the reader must see that an AI wrote it
            return f"{sentence}. AI note: {detail.split('AI note: ', 1)[1].rstrip('.')}."
        if "possible typo" in detail:
            sentence += ". The descriptions are alike, so the code may be a typing mistake"
        return sentence + "."
    # Overpriced. flags.py says when it judged the price on the declared value instead.
    price = "The declared price" if values["used"].startswith("declared value") else "The price paid"
    return (
        f"{price} was USD {values['price']} per kg, {values['times']} times the top of the usual range "
        f"(USD {values['high']} per kg)."
    )


def explain_company(payment_date, registration_date):
    """Say how old the importer was when it paid. Empty if the registration date is unknown."""
    if not registration_date:
        return ""
    days = (pd.Timestamp(payment_date) - pd.Timestamp(registration_date)).days
    if days < 0:
        return f"The importer was registered {-days} days after the payment."
    if days < 730:
        return f"The importer was registered {days:,} days before the payment."
    return f"The importer was registered {days // 365} years before the payment."


def explain_links(link):
    """Say which other companies the importer is linked to. Empty if there are none."""
    if link is None or link["cluster_size"] < 2:
        return ""
    others = link["cluster_size"] - 1
    sentence = f"It is linked to {others} other {'company' if others == 1 else 'companies'}"
    words = link_words(link["link_reasons"])
    if words:
        sentence += f" by {join_words(words)}"
    # network.py counts the OTHER companies in the group that have a no_arrival flag.
    waiting = link["linked_flagged_count"]
    if waiting > 0:
        sentence += f". No matching goods were found for payments by {waiting} of them"
    return sentence + "."


def explain_payment(payment, flags, registration_date, link):
    """Return the full reason for one payment. flags holds its rows of flags.csv, or nothing if it is only to watch."""
    country = payment["supplier_country"]
    place = f"the {country}" if country in COUNTRIES_WITH_THE else country
    sentences = [
        f"{usd(payment['amount_usd'])} was paid to a supplier in {place} "
        f"on {long_date(payment['payment_date'])}."
    ]
    ordered = sorted(flags, key=lambda flag: FLAG_ORDER.index(flag["flag_type"]))
    sentences += [explain_flag(f["flag_type"], f["days_since_payment"], f["detail"]) for f in ordered]
    if not flags:
        sentences.append(f"No matching goods were found after {days_waiting(payment['payment_date']):,} days, "
                         "which is still within our waiting time for these goods.")
    sentences += [explain_company(payment["payment_date"], registration_date), explain_links(link)]
    return " ".join(sentence for sentence in sentences if sentence)


def find_alerts(payments, companies, matches, flags, company_links, scores):
    """Return the alerts table: one row per payment that is flagged or to watch, highest risk first."""
    unknown = set(flags["flag_type"]) - set(FLAG_ORDER)
    if unknown:
        raise ValueError(f"flags.csv has flag types that explain.py does not know: {sorted(unknown)}")

    table = payments.merge(scores, on="payment_id", how="left")
    flagged = table["payment_id"].isin(flags["payment_id"])
    arrived = table["payment_id"].isin(matches["payment_id"])
    alerts = table[flagged | (~arrived & (table["risk_score"] >= MEDIUM_RISK))].copy()
    if alerts["risk_score"].isna().any():
        missing = alerts.loc[alerts["risk_score"].isna(), "payment_id"].tolist()
        raise ValueError(f"scores.csv has no score for {len(missing)} flagged payments, e.g. {missing[0]}")

    flags_of = {key: rows.to_dict("records") for key, rows in flags.groupby("payment_id")}
    registered = dict(zip(companies["tin"], companies["registration_date"]))
    links = {row["tin"]: row for row in company_links.to_dict("records")}
    alerts["reason"] = [
        explain_payment(
            payment, flags_of.get(payment["payment_id"], []),
            registered.get(payment["importer_tin"], ""), links.get(payment["importer_tin"]),
        )
        for payment in alerts.to_dict("records")
    ]
    return alerts.sort_values(["rank", "payment_id"])[OUTPUT_COLUMNS].reset_index(drop=True)


def read_table(path, number_columns=()):
    """Read a CSV as text, so TINs and HS codes keep leading zeros; convert only the numbers."""
    table = pd.read_csv(path, dtype=str, keep_default_na=False)
    for column in number_columns:
        table[column] = pd.to_numeric(table[column])
    return table


def main():
    parser = argparse.ArgumentParser(description="Explain flagged payments in plain language")
    parser.add_argument("--input", default="data", help="folder with the input CSVs")
    parser.add_argument("--outputs", default="outputs", help="folder with matches, flags, links and scores, and for alerts.csv")
    args = parser.parse_args()

    input_folder, output_folder = Path(args.input), Path(args.outputs)
    flags = read_table(output_folder / "flags.csv", ["days_since_payment"])
    alerts = find_alerts(
        read_table(input_folder / "payments.csv", ["amount_usd"]),
        read_table(input_folder / "companies.csv"),
        read_table(output_folder / "matches.csv"),
        flags,
        read_table(output_folder / "company_links.csv", ["cluster_size", "linked_flagged_count"]),
        read_table(output_folder / "scores.csv", ["risk_score", "rank"]),
    )
    alerts.to_csv(output_folder / "alerts.csv", index=False, encoding="utf-8")

    flagged = alerts["payment_id"].isin(flags["payment_id"]).sum()
    print(f"Payments explained: {flagged} flagged, {len(alerts) - flagged} to watch")
    if len(alerts):
        print(f"Highest risk: {alerts.loc[0, 'reason']}")


if __name__ == "__main__":
    main()

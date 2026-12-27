"""Flag payments whose goods never arrived or look wrong (Role 4).

Reads payments.csv, declarations.csv, reference_prices.csv and matches.csv; writes flags.csv.
Flag for payments with no matched declaration:
- no_arrival:  no goods after a set number of days; a warning to check, not proof of a broken rule
Flags for matched payments:
- undervalued: far less was declared than was paid
- wrong_goods: the declared goods are not the goods that were paid for
- overpriced:  the price per kg is far above the reference range
A payment can have several flags, one row each.

Run from the repo root, after match.py:  python src/flags.py --input samples
With --llm, a language model writes the note on wrong_goods flags (see llm_check.py).
"""

import argparse
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz, utils

# All waiting times are counted to this date (CLAUDE.md section 2), never to today.
SNAPSHOT_DATE = "2026-12-01"

# Cutoffs are provisional team choices, not legal limits.
UNDERVALUED_BELOW = 0.50  # total declared value / amount paid
SAME_FAMILY_DIGITS = 4  # HS codes sharing these first digits are the same product family
SIMILAR_DESCRIPTION = 80  # 0 to 100; at or above this, two descriptions agree
MIN_WRONG_VALUE_SHARE = 0.50  # share of declared value held by mismatched declarations
OVERPRICED_ABOVE = 1.5  # times the reference high price per kg
FULLY_DECLARED = 0.90  # from this share of the payment, the shipment looks complete

# Legal limits for goods to arrive after an advance payment (docs/OPEN_ISSUES.md).
LEGAL_DAYS = 180
LEGAL_MACHINERY_DAYS = 365

# no_arrival: an unmatched payment is flagged when it is older than this many days.
NO_ARRIVAL_ON_ARRIVAL_DAYS = 30  # paid on arrival, so the goods should already be here
NO_ARRIVAL_MACHINERY_DAYS = LEGAL_MACHINERY_DAYS  # advance payment for machinery; chosen to equal the limit
NO_ARRIVAL_OTHER_DAYS = 90  # advance payment for anything else
MACHINERY_CHAPTER = "84"  # first 2 digits of the HS code
# Chapter 84 goods that ship like ordinary goods, so they use the 90 days:
# air conditioners, fridges, washing machines, computers.
NOT_MACHINERY = ("8415", "8418", "8450", "8471")

LONGER_ALLOWED = "a letter of credit or bank guarantee can allow longer"

OUTPUT_COLUMNS = ["payment_id", "flag_type", "days_since_payment", "detail"]


def description_similarity(a, b):
    """0 to 100, ignoring case, punctuation and word order. None if either is blank."""
    a, b = utils.default_process(a), utils.default_process(b)
    if a == "" or b == "":
        return None
    return fuzz.token_sort_ratio(a, b)


def goods_differ(paid_code, declared_code, similarity):
    """True when a declaration's goods are not the goods that were paid for."""
    if paid_code == "" or declared_code == "" or paid_code == declared_code:
        return False
    if paid_code[:SAME_FAMILY_DIGITS] != declared_code[:SAME_FAMILY_DIGITS]:
        return True
    # Same family: only a clearly different description makes it wrong goods.
    return similarity is not None and similarity < SIMILAR_DESCRIPTION


def check_undervalued(paid, declared, count):
    """Return the detail text, or None when there is nothing to flag."""
    if not (paid > 0 and declared / paid < UNDERVALUED_BELOW):
        return None
    return (
        f"Declared USD {declared:,.2f} of USD {paid:,.2f} paid ({declared / paid:.1%}), "
        f"adding up {count} declaration(s); part of the shipment may be missing or on its way"
    )


def largest_mismatch(goods):
    """Return the largest declaration with different goods, or None when they are not worth a flag.

    goods holds one payment's matched declarations, of which at least one differs.
    """
    wrong = goods[goods["differs"]]
    total = goods["declared_value_usd"].sum()
    if wrong["declared_value_usd"].sum() < MIN_WRONG_VALUE_SHARE * total:
        return None
    return wrong.sort_values("declared_value_usd", ascending=False).iloc[0]


def check_wrong_goods(goods, ai_note=None):
    """Return the detail text, or None. An AI note, if there is one, replaces the rapidfuzz note."""
    row = largest_mismatch(goods)
    if row is None:
        return None
    detail = (
        f"Paid for HS {row['hs_code_pay']} ({row['goods_description_pay'] or 'no description'}) "
        f"but declared HS {row['hs_code_dec']} ({row['goods_description_dec'] or 'no description'}); "
        f"{goods['differs'].sum()} of {len(goods)} declaration(s) differ"
    )
    if ai_note:
        return f"{detail}; {ai_note}"
    if pd.notna(row["similarity"]) and row["similarity"] >= SIMILAR_DESCRIPTION:
        detail += "; description matches: possible typo or misclassification"
    return detail


def ask_for_ai_notes(goods_by_payment, get_ai_notes):
    """Return {payment_id: AI note}, asking only about payments that are flagged wrong_goods."""
    rows = {payment_id: largest_mismatch(goods) for payment_id, goods in goods_by_payment.items()}
    return get_ai_notes({
        payment_id: (row["hs_code_pay"], row["goods_description_pay"], row["hs_code_dec"], row["goods_description_dec"])
        for payment_id, row in rows.items() if row is not None
    })


def check_overpriced(paid, declared, weight, high):
    """Return the detail text, or None. high is None when the product has no reference price."""
    if high is None or not (paid > 0 and weight > 0):
        return None
    if declared / paid >= FULLY_DECLARED:
        price, used = paid / weight, "amount paid / total kg"
    else:
        # Part of the shipment seems to be missing, so the full payment over the weight
        # that did arrive would look too expensive. Judge what arrived on its own value.
        price = declared / weight
        used = f"declared value / total kg, because only {declared / paid:.1%} of the payment was declared"
    if not price > OVERPRICED_ABOVE * high:
        return None
    return (
        f"Price USD {price:,.2f} per kg is {price / high:.1f} times the reference high "
        f"of USD {high:,.2f}; price used: {used}"
    )


def is_machinery(hs_code):
    """True for HS chapter 84, except the everyday goods listed in NOT_MACHINERY."""
    return hs_code.startswith(MACHINERY_CHAPTER) and not hs_code.startswith(NOT_MACHINERY)


def legal_limit_note(hs_code, days):
    """Say whether an advance payment for goods other than machinery is within the legal limit."""
    if days <= LEGAL_DAYS:
        return f"still within the {LEGAL_DAYS}-day legal limit for advance payments"
    note = f"past the usual {LEGAL_DAYS}-day legal limit for advance payments"
    if hs_code.startswith(NOT_MACHINERY) and days <= LEGAL_MACHINERY_DAYS:
        # Our machinery list is a team choice; the regulation may read it differently.
        note += f" ({LEGAL_MACHINERY_DAYS} days if the goods legally count as machinery)"
    return f"{note}; {LONGER_ALLOWED}"


def check_no_arrival(payment_terms, hs_code, days):
    """Return the detail text for an unmatched payment, or None while it is within its cutoff."""
    on_arrival = payment_terms == "on_arrival"
    if on_arrival:
        cutoff = NO_ARRIVAL_ON_ARRIVAL_DAYS
    elif is_machinery(hs_code):
        cutoff = NO_ARRIVAL_MACHINERY_DAYS
    else:
        cutoff = NO_ARRIVAL_OTHER_DAYS
    if not days > cutoff:
        return None

    if not on_arrival and is_machinery(hs_code):
        return (f"No matching goods after {days} days (machinery cutoff {cutoff} days, "
                f"the same as the usual legal limit); {LONGER_ALLOWED}")
    detail = f"No matching goods after {days} days (early-warning cutoff {cutoff} days); "
    if on_arrival:
        return detail + ("paid on arrival, so check for an earlier declaration; "
                         "the legal limits cover advance payments only")
    return detail + legal_limit_note(hs_code, days)


def days_to_snapshot(payment_date):
    return (pd.Timestamp(SNAPSHOT_DATE) - pd.Timestamp(payment_date)).days


def find_flags(payments, declarations, matches, reference_prices, get_ai_notes=None):
    """Return the flags table: one row per payment and flag.

    get_ai_notes is only given with --llm: a function from {payment_id: pair} to {payment_id: note}.
    """
    highs = dict(zip(reference_prices["hs_code"], reference_prices["high_usd_per_kg"]))
    # Every row in matches is an accepted match, whatever its match_score.
    matched = matches[["payment_id", "cusdec_id"]].merge(payments, on="payment_id").merge(
        declarations, on="cusdec_id", suffixes=("_pay", "_dec")
    )

    # Compare the goods on every declaration.
    matched["similarity"] = [
        description_similarity(paid, declared)
        for paid, declared in zip(matched["goods_description_pay"], matched["goods_description_dec"])
    ]
    matched["differs"] = [
        goods_differ(paid, declared, similarity)
        for paid, declared, similarity in zip(
            matched["hs_code_pay"], matched["hs_code_dec"], matched["similarity"])
    ]
    mismatched = matched[matched["payment_id"].isin(matched.loc[matched["differs"], "payment_id"])]
    goods_by_payment = dict(list(mismatched.groupby("payment_id")))
    ai_notes = ask_for_ai_notes(goods_by_payment, get_ai_notes) if get_ai_notes else {}
    wrong_goods = {payment_id: check_wrong_goods(goods, ai_notes.get(payment_id))
                   for payment_id, goods in goods_by_payment.items()}

    # Add up all declarations of each payment. A blank value or weight makes the
    # total unknown (NaN), which raises no flag.
    totals = matched.groupby("payment_id").agg(
        paid=("amount_usd", "first"),
        payment_date=("payment_date", "first"),
        hs_code=("hs_code_pay", "first"),
        declared=("declared_value_usd", lambda values: values.sum(skipna=False)),
        weight=("quantity_kg", lambda values: values.sum(skipna=False)),
        count=("cusdec_id", "size"),
    )

    rows = []
    for payment in totals.itertuples():
        days = days_to_snapshot(payment.payment_date)
        wrong = wrong_goods.get(payment.Index)
        found = {
            "undervalued": check_undervalued(payment.paid, payment.declared, payment.count),
            "wrong_goods": wrong,
            # The reference price is for the goods paid for, not for other goods.
            "overpriced": None if wrong else check_overpriced(
                payment.paid, payment.declared, payment.weight, highs.get(payment.hs_code)
            ),
        }
        rows += [(payment.Index, flag, days, detail) for flag, detail in found.items() if detail]

    unmatched = payments[~payments["payment_id"].isin(matches["payment_id"])]
    for payment in unmatched.itertuples():
        days = days_to_snapshot(payment.payment_date)
        detail = check_no_arrival(payment.payment_terms, payment.hs_code, days)
        if detail:
            rows.append((payment.payment_id, "no_arrival", days, detail))

    # A stable sort keeps the flags of one payment in the order they were added.
    return pd.DataFrame(rows, columns=OUTPUT_COLUMNS).sort_values(
        "payment_id", kind="stable", ignore_index=True)


def read_table(path, number_columns=()):
    """Read a CSV as text, so IDs and HS codes keep leading zeros; convert only the numbers."""
    table = pd.read_csv(path, dtype=str, keep_default_na=False)
    for column in number_columns:
        table[column] = pd.to_numeric(table[column])
    return table


def main():
    parser = argparse.ArgumentParser(description="Flag payments whose goods never arrived or look wrong")
    parser.add_argument("--input", default="data", help="folder with the input CSVs")
    parser.add_argument("--outputs", default="outputs", help="folder with matches.csv, and for flags.csv")
    parser.add_argument("--llm", action="store_true",
                        help="let a language model write the note on wrong_goods flags; sends goods "
                             "descriptions and HS codes to Groq, so never use it on real records without permission")
    args = parser.parse_args()

    input_folder, output_folder = Path(args.input), Path(args.outputs)
    payments = read_table(input_folder / "payments.csv", ["amount_usd"])
    declarations = read_table(input_folder / "declarations.csv", ["quantity_kg", "declared_value_usd"])
    reference_prices = read_table(input_folder / "reference_prices.csv", ["high_usd_per_kg"])
    matches = read_table(output_folder / "matches.csv")

    get_ai_notes = None
    if args.llm:
        import llm_check  # only here, so a normal run never touches it

        def get_ai_notes(pairs):
            return llm_check.find_notes(pairs, output_folder / "llm_cache.json")
    flags = find_flags(payments, declarations, matches, reference_prices, get_ai_notes)
    flags.to_csv(output_folder / "flags.csv", index=False, encoding="utf-8")

    print(f"Payments flagged: {flags['payment_id'].nunique()} of {len(payments)}")
    for flag_type in ["no_arrival", "undervalued", "wrong_goods", "overpriced"]:
        print(f"  {flag_type}: {(flags['flag_type'] == flag_type).sum()}")


if __name__ == "__main__":
    main()

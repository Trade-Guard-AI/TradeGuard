"""Match import payments to customs declarations (Role 1).

Reads payments.csv, declarations.csv and companies.csv; writes matches.csv.
A payment with no row in matches.csv has no sign of its goods arriving.

Run from the repo root:  python src/match.py --input samples
"""

import argparse
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz, utils

# How much each clue counts towards the score. The weights add up to 1.
INVOICE_WEIGHT = 0.50
SUPPLIER_WEIGHT = 0.30
# HS code and amount are weak on purpose: wrong-goods and undervalued fraud
# must still match, or they would look like phantom imports.
HS_CODE_WEIGHT = 0.10
AMOUNT_WEIGHT = 0.10

# A declaration that quotes our payment_id is near proof, so it scores at least this.
PAYMENT_REF_SCORE = 0.90

THRESHOLD = 0.60
# Longest period import rules allow after an advance payment (Gazette 1739/3, regulation 8(3)).
MAX_DAYS_TO_ARRIVE = 730

OUTPUT_COLUMNS = ["payment_id", "cusdec_id", "match_score", "match_method"]


def clean_code(text):
    """Make invoice numbers and IDs comparable: 'inv-20 01' becomes 'INV2001'."""
    return text.replace(" ", "").replace("-", "").upper()


def same_code(a, b):
    """True when two codes are equal after cleaning. Blanks never count as equal."""
    return clean_code(a) != "" and clean_code(a) == clean_code(b)


def invoice_similarity(a, b):
    """0 to 1: how alike two invoice numbers are. A blank invoice gives no evidence."""
    a, b = clean_code(a), clean_code(b)
    if a == "" or b == "":
        return 0.0
    return fuzz.ratio(a, b) / 100


def supplier_similarity(a, b):
    """0 to 1: how alike two names are, ignoring case, punctuation and word order."""
    a, b = utils.default_process(a), utils.default_process(b)
    if a == "" or b == "":
        return 0.0
    return fuzz.token_sort_ratio(a, b) / 100


def amount_similarity(paid, declared):
    """0 to 1: the smaller amount divided by the larger one."""
    if not (paid > 0 and declared > 0):
        return 0.0
    return min(paid, declared) / max(paid, declared)


def score_pair(pair):
    """Score one payment-declaration pair from 0 to 1."""
    score = (
        INVOICE_WEIGHT * invoice_similarity(pair.invoice_no_pay, pair.invoice_no_dec)
        + SUPPLIER_WEIGHT * supplier_similarity(pair.supplier_name_pay, pair.supplier_name_dec)
        + HS_CODE_WEIGHT * same_code(pair.hs_code_pay, pair.hs_code_dec)
        + AMOUNT_WEIGHT * amount_similarity(pair.amount_usd, pair.declared_value_usd)
    )
    if same_code(pair.payment_ref, pair.payment_id):
        # Squeeze the score into the range 0.90 to 1.00.
        score = PAYMENT_REF_SCORE + (1 - PAYMENT_REF_SCORE) * score
    return round(score, 4)


def find_candidates(payments, declarations):
    """Pair each payment with declarations of the same TIN that arrived 0 to 730 days later."""
    pairs = payments.merge(declarations, on="importer_tin", suffixes=("_pay", "_dec"))
    paid = pd.to_datetime(pairs["payment_date"], format="%Y-%m-%d")
    arrived = pd.to_datetime(pairs["arrival_date"], format="%Y-%m-%d")
    pairs["days_to_arrive"] = (arrived - paid).dt.days
    return pairs[pairs["days_to_arrive"].between(0, MAX_DAYS_TO_ARRIVE)].copy()


def find_matches(payments, declarations):
    """Return the matches table: one row per matched declaration."""
    pairs = find_candidates(payments, declarations)
    rows = list(pairs.itertuples())

    pairs["match_score"] = [score_pair(row) for row in rows]
    pairs["ref_match"] = [same_code(row.payment_ref, row.payment_id) for row in rows]
    invoice_match = [same_code(row.invoice_no_pay, row.invoice_no_dec) for row in rows]
    pairs["match_method"] = [
        "tin_exact" if ref or invoice else "fuzzy"
        for ref, invoice in zip(pairs["ref_match"], invoice_match)
    ]

    pairs = pairs[pairs["match_score"] >= THRESHOLD]

    # Each declaration goes to its best payment only. Ties: prefer a quoted
    # payment_id, then the shortest wait. A payment may keep several declarations.
    pairs = pairs.sort_values(
        ["match_score", "ref_match", "days_to_arrive", "payment_id"],
        ascending=[False, False, True, True],
    )
    best = pairs.drop_duplicates("cusdec_id")
    return best.sort_values(["payment_id", "cusdec_id"])[OUTPUT_COLUMNS].reset_index(drop=True)


def read_table(path):
    """Read a CSV with every column as text, so IDs and TINs keep leading zeros."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def main():
    parser = argparse.ArgumentParser(description="Match payments to customs declarations")
    parser.add_argument("--input", default="data", help="folder with the input CSVs")
    parser.add_argument("--outputs", default="outputs", help="folder for matches.csv")
    args = parser.parse_args()

    input_folder = Path(args.input)
    payments = read_table(input_folder / "payments.csv")
    declarations = read_table(input_folder / "declarations.csv")
    companies = read_table(input_folder / "companies.csv")
    payments["amount_usd"] = pd.to_numeric(payments["amount_usd"])
    declarations["declared_value_usd"] = pd.to_numeric(declarations["declared_value_usd"])

    matches = find_matches(payments, declarations)

    output_folder = Path(args.outputs)
    output_folder.mkdir(parents=True, exist_ok=True)
    matches.to_csv(output_folder / "matches.csv", index=False)

    matched = matches["payment_id"].nunique()
    unknown_tins = (~payments["importer_tin"].isin(companies["tin"])).sum()
    print(f"Payments matched:   {matched}")
    print(f"Payments unmatched: {len(payments) - matched}")
    print(f"Declarations used:  {len(matches)} of {len(declarations)}")
    print(f"Fuzzy matches:      {(matches['match_method'] == 'fuzzy').sum()}")
    if unknown_tins:
        print(f"Warning: {unknown_tins} payments have a TIN missing from companies.csv")


if __name__ == "__main__":
    main()

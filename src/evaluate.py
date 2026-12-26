"""Measure how well the risk scores find fraud, against two simple baselines (Role 3).

Reads payments and labels from the input folder, and matches and scores from the
outputs folder. Writes:
  results.csv          precision, recall and false-positive rate per method
  results_by_type.csv  share of each kind of payment that each method flags

The validation companies (15%) choose the score cutoff. The results count the test
companies (15%) only. Payments still in the open window are left out.

Run from the repo root:  python src/evaluate.py --input samples
"""

import argparse
from pathlib import Path

import pandas as pd
from sklearn.metrics import roc_curve

from rank import SNAPSHOT_DATE, read_table, split_by_company, to_date

# We accept at most this share of honest payments being flagged by mistake.
MAX_FALSE_POSITIVE_RATE = 0.02
# Used only when a tiny sample has too few validation cases to choose a cutoff.
DEFAULT_CUTOFF = 0.5

METHODS = ["ours", "baseline_180_days", "baseline_no_match"]
CASES = ["phantom", "undervalued", "wrong_goods", "overpriced", "legitimate_delay", "normal"]


def is_true(column):
    """Turn text such as 'True' or '1' into real True/False values."""
    return column.str.strip().str.lower().isin(["true", "1", "yes"])


def build_table(payments, labels, matches, scores):
    """One row per payment that can be judged: its true case, score and both baselines."""
    table = payments[["payment_id", "importer_tin", "payment_date"]].copy()
    table["split"] = split_by_company(payments)
    table = table.merge(labels, on="payment_id", how="left", validate="one_to_one")
    table = table.merge(scores, on="payment_id", how="left", validate="one_to_one")
    if table[["fraud_type", "risk_score"]].isna().any().any():
        raise SystemExit("Some payments have no label or no risk score; run rank.py again")
    table["risk_score"] = pd.to_numeric(table["risk_score"])

    table["is_fraud"] = table["fraud_type"] != "none"
    table["case"] = table["fraud_type"].replace("none", "normal")
    delayed = is_true(table["is_legitimate_delay"]) & ~table["is_fraud"]
    table.loc[delayed, "case"] = "legitimate_delay"

    unmatched = ~table["payment_id"].isin(matches["payment_id"])
    days_since_payment = (SNAPSHOT_DATE - to_date(table["payment_date"])).dt.days
    table["baseline_no_match"] = unmatched
    table["baseline_180_days"] = unmatched & (days_since_payment > 180)

    return table[~is_true(table["is_open"])].copy()


def best_cutoff(is_fraud, risk_score):
    """The score cutoff that finds the most fraud within the allowed false-positive rate."""
    if is_fraud.nunique() < 2:
        print(f"Warning: too few cases to choose a cutoff, using {DEFAULT_CUTOFF}")
        return DEFAULT_CUTOFF
    false_positive_rate, recall, cutoffs = roc_curve(
        is_fraud, risk_score, drop_intermediate=False
    )
    allowed = false_positive_rate <= MAX_FALSE_POSITIVE_RATE
    best = recall[allowed].argmax()  # the first best one is also the strictest
    return cutoffs[allowed][best]


def measure(is_fraud, flagged):
    """Precision, recall and false-positive rate."""
    caught = (is_fraud & flagged).sum()
    false_alarms = (~is_fraud & flagged).sum()
    return {
        "precision": round(caught / max(flagged.sum(), 1), 4),
        "recall": round(caught / max(is_fraud.sum(), 1), 4),
        "false_positive_rate": round(false_alarms / max((~is_fraud).sum(), 1), 4),
    }


def evaluate(table):
    """Return (results, results by type, cutoff) for the test companies."""
    # The cutoff is chosen on validation companies, so test labels never influence it.
    validation = table[table["split"] == "validation"]
    test = table[table["split"] == "test"].copy()
    if test["is_fraud"].nunique() < 2:
        print("Warning: the test companies lack fraud or non-fraud cases; use more data")
    cutoff = best_cutoff(validation["is_fraud"], validation["risk_score"])
    test["ours"] = test["risk_score"] >= cutoff

    results = pd.DataFrame(
        [{"method": method, **measure(test["is_fraud"], test[method])} for method in METHODS]
    )

    rows = []
    for case in CASES:
        payments = test[test["case"] == case]
        row = {"case": case, "payments": len(payments)}
        for method in METHODS:
            row[method] = round(payments[method].mean(), 4) if len(payments) else None
        rows.append(row)
    return results, pd.DataFrame(rows), cutoff


def main():
    parser = argparse.ArgumentParser(description="Compare our risk scores with two baselines")
    parser.add_argument("--input", default="data", help="folder with the input CSVs")
    parser.add_argument("--outputs", default="outputs", help="folder with matches and scores")
    args = parser.parse_args()
    input_folder, output_folder = Path(args.input), Path(args.outputs)

    table = build_table(
        read_table(input_folder / "payments.csv"),
        read_table(input_folder / "labels.csv"),
        read_table(output_folder / "matches.csv"),
        read_table(output_folder / "scores.csv"),
    )
    results, by_type, cutoff = evaluate(table)
    results.to_csv(output_folder / "results.csv", index=False)
    by_type.to_csv(output_folder / "results_by_type.csv", index=False)

    test = table[table["split"] == "test"]
    test_cutoff = best_cutoff(test["is_fraud"], test["risk_score"])
    fixed = measure(test["is_fraud"], test["risk_score"] >= test_cutoff)
    print(f"Test payments: {len(test)} ({test['is_fraud'].sum()} fraud), cutoff {cutoff:.4f}")
    print(results.to_string(index=False))
    print("\nShare flagged per case (fraud: higher is better; delay and normal: lower is better)")
    print(by_type.to_string(index=False))
    print(
        f"\nOur recall with false positives fixed at {MAX_FALSE_POSITIVE_RATE:.0%}"
        f" on the test companies: {fixed['recall']:.4f}"
    )


if __name__ == "__main__":
    main()

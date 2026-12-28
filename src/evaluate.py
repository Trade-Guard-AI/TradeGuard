"""Measure how well the risk scores find fraud, against two simple baselines (Role 3).

Reads payments and labels from the input folder, and matches, flags and scores from
the outputs folder. Writes:
  results.csv           precision, recall and false-positive rate per method
  results_by_type.csv   share of each kind of payment that each method flags
  results_repeated.csv  only with --repeats: the same measures over many random splits

The validation companies (15%) choose the score cutoff. The results count the test
companies (15%) only. Payments still in the open window are left out.

Run from the repo root:  python src/evaluate.py --input samples
For the paper, on full data:  python src/evaluate.py --repeats 20
"""

import argparse
from pathlib import Path

import pandas as pd
from sklearn.metrics import roc_auc_score, roc_curve

from rank import (
    FEATURES,
    SNAPSHOT_DATE,
    build_features,
    make_model,
    read_model_tables,
    read_table,
    split_by_company,
    to_date,
)

# We accept at most this share of honest payments being flagged by mistake (a team choice).
# It is applied to the validation companies; the share on the test companies can differ.
MAX_FALSE_POSITIVE_RATE = 0.01
# Used only when a tiny sample has too few validation cases to choose a cutoff.
DEFAULT_CUTOFF = 0.5

METHODS = ["ours", "baseline_180_days", "baseline_no_match"]  # the rows of results.csv
# Alerting on every flag from flags.py, without our model. It shows what the model adds.
ALL_METHODS = METHODS + ["flags_only"]
# legitimate_delay: the goods came late. waiting: honest, but no goods matched yet.
CASES = ["phantom", "undervalued", "wrong_goods", "overpriced",
         "legitimate_delay", "waiting", "normal"]


def is_true(column):
    """Turn text such as 'True' or '1' into real True/False values."""
    return column.str.strip().str.lower().isin(["true", "1", "yes"])


def build_table(payments, labels, matches, flags, scores, split=None):
    """One row per payment that can be judged: its true case, score and simple methods."""
    table = payments[["payment_id", "importer_tin", "payment_date"]].copy()
    table["split"] = split_by_company(payments) if split is None else split
    table = table.merge(labels, on="payment_id", how="left", validate="one_to_one")
    table = table.merge(scores, on="payment_id", how="left", validate="one_to_one")
    if table[["fraud_type", "risk_score"]].isna().any().any():
        raise SystemExit("Some payments have no label or no risk score; run rank.py again")
    table["risk_score"] = pd.to_numeric(table["risk_score"])

    table["is_fraud"] = table["fraud_type"] != "none"
    unmatched = ~table["payment_id"].isin(matches["payment_id"])
    table["case"] = table["fraud_type"].replace("none", "normal")
    delayed = is_true(table["is_legitimate_delay"]) & ~table["is_fraud"]
    table.loc[delayed, "case"] = "legitimate_delay"
    table.loc[delayed & unmatched, "case"] = "waiting"

    days_since_payment = (SNAPSHOT_DATE - to_date(table["payment_date"])).dt.days
    table["baseline_no_match"] = unmatched
    table["baseline_180_days"] = unmatched & (days_since_payment > 180)
    table["flags_only"] = table["payment_id"].isin(flags["payment_id"])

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


def compare(test, methods):
    """One row of measures per method."""
    return pd.DataFrame(
        [{"method": method, **measure(test["is_fraud"], test[method])} for method in methods]
    )


def false_alarms_at_same_recall(test):
    """Our false-positive rate when we catch at least as much fraud as flags_only does.

    The cutoff is found on the test companies themselves, so this only compares two
    methods. It is not a result we could promise in advance.
    """
    target = measure(test["is_fraud"], test["flags_only"])["recall"]
    false_positive_rate, recall, _ = roc_curve(
        test["is_fraud"], test["risk_score"], drop_intermediate=False
    )
    return false_positive_rate[recall.round(4) >= target][0]


def ranked_below(test, honest_cases, fraud_cases):
    """How often an honest payment scores below a fraudulent one, over every such pair.

    1.0 means always, 0.5 is no better than chance, and a tie counts as half.
    """
    pairs = test[test["case"].isin(honest_cases + fraud_cases)]
    if pairs["is_fraud"].nunique() < 2:
        return None
    return round(roc_auc_score(pairs["is_fraud"], pairs["risk_score"]), 4)


def delay_ranking(test):
    """Do honest delays rank below suspicious payments? (paper sections 6 and 7)"""
    fraud = ["phantom", "undervalued", "wrong_goods", "overpriced"]
    return {
        "delays_below_fraud": ranked_below(test, ["legitimate_delay", "waiting"], fraud),
        # The hardest comparison: for both of these, no goods have been found.
        "waiting_below_phantom": ranked_below(test, ["waiting"], ["phantom"]),
    }


def evaluate(table):
    """Return (results, results by type, cutoff, test payments) for the test companies."""
    # The cutoff is chosen on validation companies, so test labels never influence it.
    validation = table[table["split"] == "validation"]
    test = table[table["split"] == "test"].copy()
    if test["is_fraud"].nunique() < 2:
        print("Warning: the test companies lack fraud or non-fraud cases; use more data")
    cutoff = best_cutoff(validation["is_fraud"], validation["risk_score"])
    test["ours"] = test["risk_score"] >= cutoff

    rows = []
    for case in CASES:
        payments = test[test["case"] == case]
        row = {"case": case, "payments": len(payments)}
        for method in ALL_METHODS:
            row[method] = round(payments[method].mean(), 4) if len(payments) else None
        rows.append(row)
    return compare(test, METHODS), pd.DataFrame(rows), cutoff, test


def repeat_splits(tables, labels, repeats):
    """Train and test again on many random splits, to see how much one split matters.

    Each split is made in two ways:
      by_company  as in results.csv
      by_cluster  linked companies also stay together, so the test shell-company
                  groups are ones the model has never seen
    Returns the average, lowest and highest value of every measure.
    """
    links = tables["company_links"].drop_duplicates("tin").set_index("tin")["cluster_id"]
    rows = []
    for split_type, cluster_of in [("by_company", None), ("by_cluster", links)]:
        for seed in range(1, repeats + 1):
            split = split_by_company(tables["payments"], seed, cluster_of)
            features = build_features(tables, split)
            # As in rank.py, the model sees the labels of training companies only.
            train = features[features["is_train"]]
            is_fraud = labels.set_index("payment_id")["fraud_type"].loc[train["payment_id"]] != "none"
            if is_fraud.nunique() < 2:
                raise SystemExit("--repeats needs fraud in every training group; use more data")
            model = make_model().fit(train[FEATURES], is_fraud)
            scores = features[["payment_id"]].assign(
                risk_score=model.predict_proba(features[FEATURES])[:, 1]
            )
            table = build_table(
                tables["payments"], labels, tables["matches"], tables["flags"], scores, split
            )
            test = evaluate(table)[3]
            if test["is_fraud"].nunique() < 2:
                raise SystemExit("--repeats needs fraud in every test group; use more data")
            result = compare(test, ALL_METHODS)
            for name, value in delay_ranking(test).items():
                result.loc[result["method"] == "ours", name] = value
            same_recall = {
                "method": "ours_at_flags_recall",
                "false_positive_rate": false_alarms_at_same_recall(test),
            }
            result = pd.concat([result, pd.DataFrame([same_recall])])
            rows.append(result.assign(split_type=split_type))

    summary = pd.concat(rows).groupby(["split_type", "method"], sort=False).agg(
        ["mean", "min", "max"]
    )
    summary.columns = [f"{measure_name}_{part}" for measure_name, part in summary.columns]
    return summary.round(4).reset_index()


def main():
    parser = argparse.ArgumentParser(description="Compare our risk scores with two baselines")
    parser.add_argument("--input", default="data", help="folder with the input CSVs")
    parser.add_argument("--outputs", default="outputs", help="folder with matches, flags and scores")
    parser.add_argument("--repeats", type=int, default=0,
                        help="also retrain and test on this many random splits (full data only)")
    args = parser.parse_args()
    input_folder, output_folder = Path(args.input), Path(args.outputs)

    labels = read_table(input_folder / "labels.csv")
    table = build_table(
        read_table(input_folder / "payments.csv"),
        labels,
        read_table(output_folder / "matches.csv"),
        read_table(output_folder / "flags.csv"),
        read_table(output_folder / "scores.csv"),
    )
    results, by_type, cutoff, test = evaluate(table)
    results.to_csv(output_folder / "results.csv", index=False)
    by_type.to_csv(output_folder / "results_by_type.csv", index=False)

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
    if test["is_fraud"].nunique() == 2:
        flags_only = measure(test["is_fraud"], test["flags_only"])
        print(
            f"Without the model (every flag is an alert): recall {flags_only['recall']:.4f},"
            f" false-positive rate {flags_only['false_positive_rate']:.4f}."
            f" Our false-positive rate at that recall: {false_alarms_at_same_recall(test):.4f}"
        )

    ranking = delay_ranking(test)
    if None not in ranking.values():
        print(
            f"Honest delays score below fraud in {ranking['delays_below_fraud']:.1%} of pairs;"
            f" honest waiting payments below phantoms in {ranking['waiting_below_phantom']:.1%}"
        )

    if args.repeats > 0:
        repeated = repeat_splits(
            read_model_tables(input_folder, output_folder), labels, args.repeats
        )
        repeated.to_csv(output_folder / "results_repeated.csv", index=False)
        averages = repeated[["split_type", "method"] + [c for c in repeated if c.endswith("_mean")]]
        print(f"\nAverage over {args.repeats} random splits (ranges are in results_repeated.csv)")
        print(averages.to_string(index=False))


if __name__ == "__main__":
    main()
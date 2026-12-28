"""Give every payment a fraud risk score from 0 to 1 (Role 3).

Reads payments, declarations, companies, reference_prices and labels from the
input folder, and matches, flags and company_links from the outputs folder.
Writes scores.csv.

Companies are split into training (70%), validation (15%) and test (15%).
Only TRAINING labels are used here. The other labels are dropped as soon as the
file is read, so evaluate.py stays fair.

Run from the repo root:  python src/rank.py --input samples
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict

SNAPSHOT_DATE = pd.Timestamp("2026-12-01")
TRAIN_SHARE = 0.70
VALIDATION_SHARE = 0.15  # the remaining 15% are test companies
SEED = 42
FOLDS = 5

FLAG_TYPES = ["no_arrival", "undervalued", "wrong_goods", "overpriced"]
FEATURES = [
    "is_matched",
    "days_late",
    "value_ratio",
    "price_ratio",
    "company_age_days",
    "cluster_size",
    "linked_flagged_count",
] + [f"flag_{flag}" for flag in FLAG_TYPES]

OUTPUT_COLUMNS = ["payment_id", "risk_score", "rank"]


def read_table(path):
    """Read a CSV with every column as text, so IDs and TINs keep leading zeros."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def to_date(column):
    return pd.to_datetime(column, format="%Y-%m-%d")


def split_by_company(payments, seed=SEED, cluster_of=None):
    """Return 'train', 'validation' or 'test' for each payment.

    Whole companies are split, never single payments, so a company is always in
    one group only. The same payments and seed always give the same split.
    cluster_of (TIN to cluster_id) is optional: with it, linked companies also stay
    together. Only evaluate.py --repeats uses a different seed or cluster_of.
    """
    unit = payments["importer_tin"]
    if cluster_of is not None:
        # network.py leaves cluster_id blank for a company with no links: it stays on its own.
        cluster = unit.map(cluster_of).fillna("")
        unit = unit.where(cluster == "", cluster)
    units = sorted(unit.unique())
    shuffled = np.random.default_rng(seed).permutation(units)
    train_end = round(len(units) * TRAIN_SHARE)
    validation_end = round(len(units) * (TRAIN_SHARE + VALIDATION_SHARE))
    group_of = {}
    for position, name in enumerate(shuffled):
        if position < train_end:
            group_of[name] = "train"
        elif position < validation_end:
            group_of[name] = "validation"
        else:
            group_of[name] = "test"
    return unit.map(group_of)


def summarise_shipments(declarations, matches):
    """One row per matched payment: first arrival, total value and total kg."""
    shipments = matches[["payment_id", "cusdec_id"]].merge(
        declarations[["cusdec_id", "quantity_kg", "declared_value_usd", "arrival_date"]],
        on="cusdec_id",
    )
    shipments["arrival_date"] = to_date(shipments["arrival_date"])
    for column in ["quantity_kg", "declared_value_usd"]:
        shipments[column] = pd.to_numeric(shipments[column])
    return shipments.groupby("payment_id").agg(
        first_arrival=("arrival_date", "min"),
        total_value=("declared_value_usd", "sum"),
        total_kg=("quantity_kg", "sum"),
    )


def expected_transit_days(table):
    """Usual days from payment to arrival: the median for the same country and payment terms.

    It is learned from training companies only. A country with no training
    arrivals gets the overall median.
    """
    arrived = table[table["is_train"] & table["first_arrival"].notna()]
    usual = arrived.groupby(["supplier_country", "payment_terms"])["days_waited"].median()
    keys = pd.MultiIndex.from_frame(table[["supplier_country", "payment_terms"]])
    overall = arrived["days_waited"].median() if len(arrived) else 0
    return pd.Series(usual.reindex(keys).to_numpy(), index=table.index).fillna(overall)


def build_features(tables, split=None):
    """One row per payment, with everything the model looks at. Unknown values stay empty."""
    table = tables["payments"].copy()
    table["split"] = split_by_company(table) if split is None else split
    table["is_train"] = table["split"] == "train"
    table["amount_usd"] = pd.to_numeric(table["amount_usd"])
    paid_on = to_date(table["payment_date"])

    # Did the goods arrive, how late, and how much was declared?
    shipments = summarise_shipments(tables["declarations"], tables["matches"])
    table = table.join(shipments, on="payment_id")
    table["is_matched"] = table["first_arrival"].notna().astype(int)
    # Goods that have not arrived are still being waited for on the snapshot date.
    # The wait is negative when an on_arrival payment was made after its goods came.
    table["days_waited"] = (table["first_arrival"].fillna(SNAPSHOT_DATE) - paid_on).dt.days
    table["days_late"] = table["days_waited"] - expected_transit_days(table)
    table["value_ratio"] = table["total_value"] / table["amount_usd"]

    # Price paid per kg compared with the top of the normal range (above 1 = expensive).
    prices = tables["reference_prices"].drop_duplicates("hs_code").set_index("hs_code")
    normal_high = pd.to_numeric(table["hs_code"].map(prices["high_usd_per_kg"]))
    kg = table["total_kg"].where(table["total_kg"] > 0)
    table["price_ratio"] = table["amount_usd"] / kg / normal_high

    # Who is paying? New companies and companies linked to flagged ones are riskier.
    companies = tables["companies"].drop_duplicates("tin").set_index("tin")
    registered_on = to_date(table["importer_tin"].map(companies["registration_date"]))
    table["company_age_days"] = (paid_on - registered_on).dt.days
    links = tables["company_links"].drop_duplicates("tin").set_index("tin")
    for column, if_not_linked in [("cluster_size", 1), ("linked_flagged_count", 0)]:
        linked = pd.to_numeric(table["importer_tin"].map(links[column]))
        table[column] = linked.fillna(if_not_linked)

    # Which flags did flags.py raise? Wrong goods are judged there only, so the rule
    # lives in one place.
    flags = tables["flags"]
    for flag in FLAG_TYPES:
        flagged = flags.loc[flags["flag_type"] == flag, "payment_id"]
        table[f"flag_{flag}"] = table["payment_id"].isin(flagged).astype(int)

    table[FEATURES] = table[FEATURES].astype(float)
    return table


def read_training_labels(path, table):
    """Return 1 (fraud) or 0 (not fraud) for each training payment, in table order.

    Validation and test labels are thrown away here and never reach the model.
    """
    labels = read_table(path).set_index("payment_id")["fraud_type"]
    training_labels = labels.reindex(table.loc[table["is_train"], "payment_id"])
    if training_labels.isna().any():
        raise SystemExit("labels.csv has no label for some training payments")
    is_fraud = (training_labels != "none").astype(int).to_numpy()
    if len(set(is_fraud)) < 2:
        raise SystemExit("Training needs both fraud and non-fraud payments; use more data")
    return is_fraud


def make_model():
    """Gradient boosting: many small decision trees, each fixing the last one's mistakes."""
    return HistGradientBoostingClassifier(
        max_iter=150,
        learning_rate=0.05,
        max_leaf_nodes=8,
        min_samples_leaf=5,
        l2_regularization=1.0,
        early_stopping=False,
        random_state=SEED,
    )


def score_payments(table, is_fraud):
    """Return the scores table: risk_score and rank for every payment."""
    train = table[table["is_train"]]
    model = make_model().fit(train[FEATURES], is_fraud)
    risk = pd.Series(model.predict_proba(table[FEATURES])[:, 1], index=table.index)

    # A model is overconfident about payments it was trained on. So each training
    # company is scored by a model trained on the other training companies only.
    fraud_companies = train.loc[is_fraud == 1, "importer_tin"].nunique()
    honest_companies = train.loc[is_fraud == 0, "importer_tin"].nunique()
    folds = min(FOLDS, fraud_companies, honest_companies)
    if folds >= 2:
        splitter = StratifiedGroupKFold(n_splits=folds, shuffle=True, random_state=SEED)
        risk[train.index] = cross_val_predict(
            make_model(),
            train[FEATURES],
            is_fraud,
            groups=train["importer_tin"],
            cv=splitter,
            method="predict_proba",
        )[:, 1]

    scores = pd.DataFrame({"payment_id": table["payment_id"], "risk_score": risk.round(4)})
    scores = scores.sort_values(["risk_score", "payment_id"], ascending=[False, True])
    scores["rank"] = range(1, len(scores) + 1)
    return scores[OUTPUT_COLUMNS].reset_index(drop=True)


def read_model_tables(input_folder, output_folder):
    """Read every table the features need. Labels are not one of them."""
    tables = {}
    for name in ["payments", "declarations", "companies", "reference_prices"]:
        tables[name] = read_table(input_folder / f"{name}.csv")
    for name in ["matches", "flags", "company_links"]:
        tables[name] = read_table(output_folder / f"{name}.csv")
    return tables


def main():
    parser = argparse.ArgumentParser(description="Score every payment by fraud risk")
    parser.add_argument("--input", default="data", help="folder with the input CSVs")
    parser.add_argument("--outputs", default="outputs", help="folder with matches, flags and links")
    args = parser.parse_args()
    input_folder, output_folder = Path(args.input), Path(args.outputs)

    table = build_features(read_model_tables(input_folder, output_folder))
    is_fraud = read_training_labels(input_folder / "labels.csv", table)
    scores = score_payments(table, is_fraud)
    scores.to_csv(output_folder / "scores.csv", index=False)

    print(f"Payments scored:     {len(scores)}")
    print(f"Training payments:   {len(is_fraud)} ({is_fraud.sum()} fraud)")
    print(f"Validation payments: {(table['split'] == 'validation').sum()} (labels not used)")
    print(f"Test payments:       {(table['split'] == 'test').sum()} (labels not used)")


if __name__ == "__main__":
    main()
"""Tests for src/rank.py. Run from the repo root:  python -m pytest"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import rank
from fake_data import make_tables, save_tables


def run_main(folder, monkeypatch):
    """Run rank.py on saved tables and return the scores it wrote."""
    arguments = ["rank.py", "--input", str(folder / "in"), "--outputs", str(folder / "out")]
    monkeypatch.setattr(sys, "argv", arguments)
    rank.main()
    return pd.read_csv(folder / "out" / "scores.csv", dtype={"payment_id": str})


def small_case():
    """Two payments by one company: P1 arrived in two shipments, P2 never arrived."""
    tables = make_tables(20)
    payment = tables["payments"].iloc[0].to_dict()
    payment.update(
        importer_tin="000000001",
        payment_date="2026-01-01",
        amount_usd="1000",
        hs_code="520812",
        supplier_country="India",
    )
    tables["payments"] = pd.DataFrame(
        [{**payment, "payment_id": "P1"}, {**payment, "payment_id": "P2"}]
    )
    shipment = {"hs_code": "520812", "quantity_kg": "25", "declared_value_usd": "300"}
    tables["declarations"] = pd.DataFrame(
        [
            {**shipment, "cusdec_id": "C1", "arrival_date": "2026-01-11"},
            {**shipment, "cusdec_id": "C2", "arrival_date": "2026-02-11", "hs_code": "252329"},
        ]
    )
    tables["matches"] = pd.DataFrame(
        {"payment_id": ["P1", "P1"], "cusdec_id": ["C1", "C2"]}
    )
    tables["flags"] = pd.DataFrame({"payment_id": ["P2"], "flag_type": ["no_arrival"]})
    return tables


def test_split_is_70_15_15_by_company_and_repeatable():
    payments = make_tables(3000)["payments"]
    split = rank.split_by_company(payments)
    # Every company is in exactly one group.
    assert (split.groupby(payments["importer_tin"]).nunique() == 1).all()
    shares = split.groupby(payments["importer_tin"]).first().value_counts(normalize=True)
    assert shares["train"] == pytest.approx(0.70, abs=0.01)
    assert shares["validation"] == pytest.approx(0.15, abs=0.01)
    assert shares["test"] == pytest.approx(0.15, abs=0.01)
    # The order of the rows must not matter.
    shuffled = rank.split_by_company(payments.sample(frac=1, random_state=3))
    pd.testing.assert_series_equal(shuffled.sort_index(), split)


def test_linked_companies_can_be_kept_together():
    payments = make_tables(1500)["payments"]
    tins = sorted(payments["importer_tin"].unique())
    # Like network.py: a blank cluster_id for companies with no links. The last has no row.
    cluster_of = pd.Series(["G1"] * 12 + [""] * (len(tins) - 13), index=tins[:-1])
    split = rank.split_by_company(payments, seed=5, cluster_of=cluster_of)
    assert split[payments["importer_tin"].isin(tins[:12])].nunique() == 1
    assert (split.groupby(payments["importer_tin"]).nunique() == 1).all()
    # The unlinked companies are spread out as usual, not treated as one big group.
    unlinked = payments["importer_tin"].isin(tins[12:])
    shares = split[unlinked].groupby(payments["importer_tin"]).first().value_counts(normalize=True)
    assert shares["train"] == pytest.approx(0.70, abs=0.05)
    assert set(split) == {"train", "validation", "test"}


def test_payment_made_after_the_goods_came():
    tables = small_case()
    tables["payments"]["payment_terms"] = "on_arrival"
    tables["payments"]["payment_date"] = "2026-01-21"  # the goods came on 11 January
    arrived = rank.build_features(tables).set_index("payment_id").loc["P1"]
    assert arrived["is_matched"] == 1
    assert arrived["days_waited"] == -10


def test_features_of_split_shipment_and_missing_goods():
    table = rank.build_features(small_case()).set_index("payment_id")
    arrived, missing = table.loc["P1"], table.loc["P2"]
    assert arrived["is_matched"] == 1
    assert arrived["days_waited"] == 10  # first of the two arrivals
    assert arrived["value_ratio"] == pytest.approx(0.6)  # 300 + 300 out of 1000
    assert arrived["price_ratio"] == pytest.approx(2.0)  # 1000 / 50 kg = 20, normal high is 10
    assert missing["is_matched"] == 0
    assert missing["days_waited"] == 334  # 2026-01-01 to the snapshot
    assert missing["flag_no_arrival"] == 1
    assert pd.isna(missing["value_ratio"])


def test_company_without_links_counts_as_alone():
    tables = small_case()
    tables["company_links"] = tables["company_links"].iloc[0:0]
    table = rank.build_features(tables)
    assert (table["cluster_size"] == 1).all()
    assert (table["linked_flagged_count"] == 0).all()


def test_scores_file(tmp_path, monkeypatch):
    tables = make_tables(600)
    save_tables(tables, tmp_path)
    scores = run_main(tmp_path, monkeypatch)
    assert list(scores.columns) == ["payment_id", "risk_score", "rank"]
    assert set(scores["payment_id"]) == set(tables["payments"]["payment_id"])
    assert scores["risk_score"].between(0, 1).all()
    assert list(scores["rank"]) == list(range(1, 601))
    assert scores["risk_score"].is_monotonic_decreasing


def test_delays_score_clearly_lower_than_phantoms(tmp_path, monkeypatch):
    tables = make_tables(1500)
    save_tables(tables, tmp_path)
    scores = run_main(tmp_path, monkeypatch).merge(tables["labels"], on="payment_id")
    payments = tables["payments"]
    test_ids = payments.loc[rank.split_by_company(payments) == "test", "payment_id"]
    test = scores[scores["payment_id"].isin(test_ids)]
    delays = test.loc[test["is_legitimate_delay"] == "True", "risk_score"]
    phantoms = test.loc[test["fraud_type"] == "phantom", "risk_score"]
    assert phantoms.median() > delays.median() + 0.3


def test_validation_and_test_labels_never_change_the_scores(tmp_path, monkeypatch):
    tables = make_tables(600)
    save_tables(tables, tmp_path / "a")
    hidden = rank.split_by_company(tables["payments"]) != "train"
    hidden_ids = tables["payments"].loc[hidden, "payment_id"]
    labels = tables["labels"]
    labels.loc[labels["payment_id"].isin(hidden_ids), "fraud_type"] = "phantom"
    save_tables(tables, tmp_path / "b")
    scores_a = run_main(tmp_path / "a", monkeypatch)
    scores_b = run_main(tmp_path / "b", monkeypatch)
    pd.testing.assert_frame_equal(scores_a, scores_b)


def test_runs_on_a_50_row_sample_with_no_flags_or_links(tmp_path, monkeypatch):
    tables = make_tables(50)
    tables["flags"] = tables["flags"].iloc[0:0]
    tables["company_links"] = tables["company_links"].iloc[0:0]
    save_tables(tables, tmp_path)
    assert len(run_main(tmp_path, monkeypatch)) == 50


def test_training_without_fraud_stops_with_a_clear_message(tmp_path, monkeypatch):
    tables = make_tables(50)
    tables["labels"]["fraud_type"] = "none"
    save_tables(tables, tmp_path)
    with pytest.raises(SystemExit, match="fraud and non-fraud"):
        run_main(tmp_path, monkeypatch)
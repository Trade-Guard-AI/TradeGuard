"""Tests for src/evaluate.py. Run from the repo root:  python -m pytest"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import evaluate
import rank
from fake_data import make_tables, save_tables


def test_measure():
    is_fraud = pd.Series([True, True, True, False, False, False, False])
    flagged = pd.Series([True, True, False, True, False, False, False])
    assert evaluate.measure(is_fraud, flagged) == {
        "precision": 0.6667,
        "recall": 0.6667,
        "false_positive_rate": 0.25,
    }


def test_measure_when_nothing_is_flagged():
    result = evaluate.measure(pd.Series([True, False]), pd.Series([False, False]))
    assert result == {"precision": 0, "recall": 0, "false_positive_rate": 0}


def test_cutoff_keeps_false_positives_within_the_limit():
    # 200 honest payments, so the 1% limit allows two false alarms.
    is_fraud = pd.Series([True] * 4 + [False] * 200)
    scores = pd.Series([0.9, 0.8, 0.5, 0.4] + [0.7, 0.6, 0.45] + [0.1] * 197)
    cutoff = evaluate.best_cutoff(is_fraud, scores)
    assert cutoff == 0.5  # catching the fourth fraud would need a third false alarm


def test_cutoff_comes_from_validation_companies_only():
    def cutoff_for(training_score, test_score):
        table = pd.DataFrame(
            {
                "split": ["train"] * 2 + ["validation"] * 2 + ["test"] * 2,
                "is_fraud": [True, False] * 3,
                "risk_score": [training_score, 0.1, 0.7, 0.2, test_score, 0.1],
                "case": ["phantom", "normal"] * 3,
                "baseline_180_days": [False] * 6,
                "baseline_no_match": [False] * 6,
                "flags_only": [False] * 6,
            }
        )
        return evaluate.evaluate(table)[2]

    assert cutoff_for(0.9, 0.9) == 0.7
    assert cutoff_for(0.3, 0.3) == 0.7


def test_tiny_validation_group_uses_the_default_cutoff(capsys):
    cutoff = evaluate.best_cutoff(pd.Series([False, False]), pd.Series([0.1, 0.2]))
    assert cutoff == evaluate.DEFAULT_CUTOFF
    assert "Warning" in capsys.readouterr().out


def test_false_alarms_at_the_recall_of_the_flags():
    test = pd.DataFrame(
        {
            "is_fraud": [True] * 4 + [False] * 10,
            "risk_score": [0.9, 0.8, 0.7, 0.1] + [0.75] + [0.2] * 9,
            # The flags catch 3 of 4 frauds with 2 false alarms; our score needs only 1.
            "flags_only": [True] * 3 + [False] + [True] * 2 + [False] * 8,
        }
    )
    assert evaluate.false_alarms_at_same_recall(test) == pytest.approx(0.1)


def test_delay_ranking_counts_pairs():
    test = pd.DataFrame(
        {
            "case": ["phantom", "phantom", "overpriced", "waiting", "legitimate_delay", "normal"],
            "is_fraud": [True] * 3 + [False] * 3,
            "risk_score": [0.9, 0.4, 0.8, 0.5, 0.1, 0.99],  # the normal payment is not counted
        }
    )
    ranking = evaluate.delay_ranking(test)
    assert ranking["waiting_below_phantom"] == 0.5  # below 0.9 but not below 0.4
    assert ranking["delays_below_fraud"] == pytest.approx(5 / 6, abs=0.0001)
    assert evaluate.delay_ranking(test[test["is_fraud"]])["waiting_below_phantom"] is None


def test_baselines_and_open_payments():
    payments = pd.DataFrame(
        {
            "payment_id": ["old", "day180", "matched", "late", "open"],
            "importer_tin": ["1", "2", "3", "4", "5"],
            "payment_date": ["2026-01-01", "2026-06-04", "2026-01-01", "2026-01-01", "2026-11-25"],
        }
    )
    labels = pd.DataFrame(
        {
            "payment_id": payments["payment_id"],
            "fraud_type": ["phantom", "none", "undervalued", "none", "none"],
            "is_legitimate_delay": ["False", "True", "False", "True", "False"],
            "is_open": ["False", "False", "False", "False", "True"],
        }
    )
    matches = pd.DataFrame({"payment_id": ["matched", "late"]})
    flags = pd.DataFrame({"payment_id": ["old", "matched", "matched"]})  # two flags on one
    scores = pd.DataFrame({"payment_id": payments["payment_id"], "risk_score": ["0.5"] * 5})
    table = evaluate.build_table(payments, labels, matches, flags, scores).set_index("payment_id")
    assert list(table.index) == ["old", "day180", "matched", "late"]
    assert list(table["baseline_no_match"]) == [True, True, False, False]
    # Exactly 180 days is not "after 180 days".
    assert list(table["baseline_180_days"]) == [True, False, False, False]
    assert list(table["flags_only"]) == [True, False, True, False]
    assert list(table["case"]) == ["phantom", "waiting", "undervalued", "legitimate_delay"]


def test_missing_score_stops_with_a_clear_message():
    tables = make_tables(50)
    scores = pd.DataFrame({"payment_id": ["P00000"], "risk_score": ["0.5"]})
    with pytest.raises(SystemExit, match="no risk score"):
        evaluate.build_table(
            tables["payments"], tables["labels"], tables["matches"], tables["flags"], scores
        )


def test_rank_then_evaluate(tmp_path, monkeypatch):
    save_tables(make_tables(1500), tmp_path)
    folders = ["--input", str(tmp_path / "in"), "--outputs", str(tmp_path / "out")]
    monkeypatch.setattr(sys, "argv", ["script"] + folders)
    rank.main()
    evaluate.main()

    results = pd.read_csv(tmp_path / "out" / "results.csv")
    assert list(results.columns) == ["method", "precision", "recall", "false_positive_rate"]
    assert list(results["method"]) == ["ours", "baseline_180_days", "baseline_no_match"]
    recall = results.set_index("method")["recall"]
    assert recall["ours"] > recall["baseline_no_match"]

    by_type = pd.read_csv(tmp_path / "out" / "results_by_type.csv")
    assert list(by_type["case"]) == evaluate.CASES
    assert not (tmp_path / "out" / "results_repeated.csv").exists()  # only with --repeats


def test_repeats_cover_both_kinds_of_split():
    tables = make_tables(1500)
    labels = tables.pop("labels")
    summary = evaluate.repeat_splits(tables, labels, repeats=2)
    assert list(summary["split_type"].unique()) == ["by_company", "by_cluster"]
    assert set(summary["method"]) == set(evaluate.ALL_METHODS) | {"ours_at_flags_recall"}
    ours = summary[summary["method"] == "ours"]
    assert (ours["recall_min"] <= ours["recall_mean"]).all()
    assert (ours["recall_mean"] <= ours["recall_max"]).all()
    assert ours["delays_below_fraud_mean"].between(0.5, 1).all()

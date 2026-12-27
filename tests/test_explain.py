"""Tests for src/explain.py. Run from the repo root:  python -m pytest

Every table is built here in memory; no data files are needed.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import explain
import flags
import network


def payment(**changes):
    row = {"payment_id": "P001", "importer_tin": "012345678", "supplier_country": "Singapore",
           "amount_usd": 100000.0, "payment_date": "2026-06-19"}
    return {**row, **changes}


def flag(flag_type="no_arrival", detail="", **changes):
    row = {"payment_id": "P001", "flag_type": flag_type, "days_since_payment": 165, "detail": detail}
    return {**row, **changes}


def link(**changes):
    row = {"tin": "012345678", "cluster_id": "1", "cluster_size": 5, "linked_flagged_count": 4,
           "link_reasons": "shared_address;shared_director"}
    return {**row, **changes}


def run(payments=None, flag_rows=None, links=None, scores=None, registered="2026-05-29", matched=()):
    return explain.find_alerts(
        pd.DataFrame(payments or [payment()]),
        pd.DataFrame([{"tin": "012345678", "registration_date": registered}]),
        pd.DataFrame({"payment_id": list(matched)}),
        pd.DataFrame([flag()] if flag_rows is None else flag_rows, columns=list(flag())),
        pd.DataFrame(links or [link()]),
        pd.DataFrame(scores or [{"payment_id": "P001", "risk_score": 0.9, "rank": 1}]),
    )


def reason(**tables):
    return run(**tables).loc[0, "reason"]


def test_no_arrival_reason_in_full():
    assert reason() == (
        "USD 100,000 was paid to a supplier in Singapore on 19 June 2026. "
        "No matching goods were found after 165 days. "
        "The importer was registered 21 days before the payment. "
        "It is linked to 4 other companies by address and director. "
        "No matching goods were found for payments by 4 of them."
    )


def test_columns_and_order():
    alerts = run(
        payments=[payment(), payment(payment_id="P002"), payment(payment_id="P003")],
        flag_rows=[flag(), flag(payment_id="P002")],
        scores=[{"payment_id": f"P00{n}", "risk_score": s, "rank": r}
                for n, s, r in [(1, 0.5, 2), (2, 0.9, 1), (3, 0.1, 3)]],
    )
    assert list(alerts.columns) == explain.OUTPUT_COLUMNS
    assert list(alerts["payment_id"]) == ["P002", "P001"]  # best rank first, unflagged P003 left out


def test_payment_to_watch_in_full():
    assert reason(flag_rows=[]) == (
        "USD 100,000 was paid to a supplier in Singapore on 19 June 2026. "
        "No matching goods were found after 165 days, which is still within our waiting time for these goods. "
        "The importer was registered 21 days before the payment. "
        "It is linked to 4 other companies by address and director. "
        "No matching goods were found for payments by 4 of them."
    )


def test_watch_list_is_unflagged_risky_and_still_waiting():
    # P001 is flagged with a low score, P002 is just risky enough, P003 is not, and P004's goods arrived.
    alerts = run(
        payments=[payment(payment_id=f"P00{n}") for n in (1, 2, 3, 4)],
        scores=[{"payment_id": f"P00{n}", "risk_score": s, "rank": r}
                for n, s, r in [(1, 0.1, 4), (2, 0.4, 2), (3, 0.3999, 3), (4, 0.9, 1)]],
        matched=["P004"],
    )
    assert list(alerts["payment_id"]) == ["P002", "P001"]


def test_risk_levels():
    assert [explain.risk_level(score) for score in (0.0, 0.3999, 0.4, 0.7999, 0.8, 1.0)] == [
        "Low", "Low", "Medium", "Medium", "High", "High"]


# The next three use the text that flags.py really writes, so they fail if its wording changes.

def test_undervalued_reads_flags_py_text():
    text = reason(flag_rows=[flag("undervalued", flags.check_undervalued(100000.0, 38000.0, 1))])
    assert "declared at USD 38,000, which is 38% of the payment and leaves a gap of USD 62,000" in text


def test_overpriced_reads_flags_py_text():
    text = reason(flag_rows=[flag("overpriced", flags.check_overpriced(1000.0, 1000.0, 100.0, 2.5))])
    assert "The price paid was USD 10.00 per kg, 4.0 times the top of the usual range (USD 2.50 per kg)" in text


def test_wrong_goods_reads_flags_py_text():
    goods = pd.DataFrame([{
        "differs": True, "declared_value_usd": 10.0, "similarity": 5.0, "hs_code_pay": "030554",
        "goods_description_pay": "Dried fish (salted)", "hs_code_dec": "252310",
        "goods_description_dec": "Cement (clinker)"}])
    text = reason(flag_rows=[flag("wrong_goods", flags.check_wrong_goods(goods))])
    assert ('The payment was for "Dried fish (salted)" (HS 030554), '
            'but customs recorded "Cement (clinker)" (HS 252310).') in text


def test_ai_note_is_kept_and_labelled():
    goods = pd.DataFrame([{
        "differs": True, "declared_value_usd": 10.0, "similarity": 95.0, "hs_code_pay": "851713",
        "goods_description_pay": "Smartphones", "hs_code_dec": "581713", "goods_description_dec": "Smartphones"}])
    detail = flags.check_wrong_goods(goods, "AI note: possible typo or misclassification (same goods)")
    text = reason(flag_rows=[flag("wrong_goods", detail)])
    assert "(HS 581713). AI note: possible typo or misclassification (same goods)." in text
    assert "typing mistake" not in text


def test_linked_count_means_other_companies_with_no_arrival():
    # Uses the real network.py: A never got its goods, B did, C is overpriced only.
    companies = pd.DataFrame([{"tin": tin, "company_name": tin, "address": "", "directors": "",
                               "bank_account": "LK-123456", "previous_names": ""} for tin in "ABC"])
    payments = pd.DataFrame([{"payment_id": f"P{tin}", "importer_tin": tin} for tin in "ABC"])
    flag_rows = pd.DataFrame([{"payment_id": "PA", "flag_type": "no_arrival"},
                              {"payment_id": "PC", "flag_type": "overpriced"}])
    rows = {row["tin"]: row for row in network.find_links(companies, payments, flag_rows).to_dict("records")}
    assert explain.explain_links(rows["B"]).endswith("No matching goods were found for payments by 1 of them.")
    assert explain.explain_links(rows["A"]).endswith("by bank account.")  # it does not count itself


def test_unknown_detail_text_is_shown_as_it_is():
    assert "Some new wording 42%." in reason(flag_rows=[flag("undervalued", "Some new wording 42%")])


def test_several_flags_give_one_alert():
    rows = [flag("overpriced", "Second reason"), flag("wrong_goods", "First reason")]
    alerts = run(flag_rows=rows)
    assert len(alerts) == 1
    assert "First reason. Second reason." in alerts.loc[0, "reason"]


def test_company_age_and_links_are_left_out_when_unknown():
    text = reason(registered="", links=[link(tin="999999999")])
    assert text.endswith("after 165 days.")


def test_company_with_no_links_says_nothing_about_links():
    assert "linked" not in reason(links=[link(cluster_size=1, linked_flagged_count=0, link_reasons="")])


def test_never_calls_it_fraud():
    assert "fraud" not in reason().lower()


def test_missing_score_stops_with_a_clear_message():
    with pytest.raises(ValueError, match="no score for 1 flagged"):
        run(scores=[{"payment_id": "P999", "risk_score": 0.9, "rank": 1}])


def test_unknown_flag_type_stops_with_a_clear_message():
    with pytest.raises(ValueError, match="new_flag"):
        run(flag_rows=[flag("new_flag")])


def test_main_keeps_leading_zeros(tmp_path, monkeypatch):
    tables = {
        "payments": [payment()], "companies": [{"tin": "012345678", "registration_date": "2026-05-29"}],
        "matches": [{"payment_id": "P999"}], "flags": [flag()], "company_links": [link()],
        "scores": [{"payment_id": "P001", "risk_score": 0.9, "rank": 1}],
    }
    for name, rows in tables.items():
        pd.DataFrame(rows).to_csv(tmp_path / f"{name}.csv", index=False)
    monkeypatch.setattr(sys, "argv", ["explain.py", "--input", str(tmp_path), "--outputs", str(tmp_path)])
    explain.main()
    written = pd.read_csv(tmp_path / "alerts.csv", dtype=str)
    assert list(written.columns) == explain.OUTPUT_COLUMNS
    assert written.loc[0, "importer_tin"] == "012345678"

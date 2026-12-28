"""Tests for src/app.py. Run from the repo root:  python -m pytest

Streamlit's own test tool runs the page without a browser, on small tables made here.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

SRC = Path(__file__).parent.parent / "src"
sys.path.insert(0, str(SRC))
import app


def payment(number, amount, **changes):
    row = {"payment_id": f"P00{number}", "importer_tin": f"00000000{number}", "supplier_name": "Bright & Co",
           "supplier_country": "Japan", "amount_usd": amount, "payment_date": "2026-01-10",
           "payment_terms": "advance", "invoice_no": "INV-1", "goods_description": "Cotton yarn", "hs_code": "052051"}
    return {**row, **changes}


@pytest.fixture
def folder(tmp_path):
    """P001 never arrived and P002 was declared at 40%, both flagged and by linked companies. P004 is only to watch."""
    tables = {
        "payments": [payment(1, 60000.0), payment(2, 300000.0), payment(3, 1000.0),
                     payment(4, 7000.0, importer_tin="000000001", payment_date="2026-10-01")],
        "declarations": [{
            "cusdec_id": "C001", "supplier_name": "Bright & Co", "hs_code": "052051", "goods_description": "Cotton yarn",
            "quantity_kg": 100.0, "declared_value_usd": 120000.0, "invoice_no": "INV-1", "arrival_date": "2026-02-10"}],
        "companies": [{"tin": f"00000000{n}", "company_name": f"Importer {n} <Ltd>", "registration_date": "2025-12-01",
                       "address": "1 Main St" if n < 3 else "9 Other St", "directors": f"Director {n}",
                       "bank_account": f"LK-{n}", "previous_names": ""} for n in (1, 2, 3)],
        "alerts": [
            {"payment_id": "P002", "importer_tin": "000000002", "amount_usd": 300000.0, "risk_score": 0.6, "rank": 2, "reason": "Reason two."},
            {"payment_id": "P001", "importer_tin": "000000001", "amount_usd": 60000.0, "risk_score": 0.9, "rank": 1, "reason": "Reason one."},
            {"payment_id": "P004", "importer_tin": "000000001", "amount_usd": 7000.0, "risk_score": 0.4, "rank": 3, "reason": "Reason four."}],
        "flags": [
            {"payment_id": "P001", "flag_type": "no_arrival", "days_since_payment": 325, "detail": "x"},
            {"payment_id": "P002", "flag_type": "undervalued", "days_since_payment": 325,
             "detail": "Declared USD 120,000.00 of USD 300,000.00 paid (40.0%)"}],
        "matches": [{"payment_id": "P002", "cusdec_id": "C001", "match_score": 0.55, "match_method": "fuzzy"}],
        "company_links": [
            {"tin": f"00000000{n}", "cluster_id": 1 if n < 3 else 2, "cluster_size": 2 if n < 3 else 1,
             "linked_flagged_count": 2 if n < 3 else 0, "link_reasons": "shared_address" if n < 3 else ""} for n in (1, 2, 3)],
    }
    for name, rows in tables.items():
        pd.DataFrame(rows).to_csv(tmp_path / f"{name}.csv", index=False)
    return tmp_path


def open_page(folder, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["app.py", "--input", str(folder), "--outputs", str(folder)])
    page = AppTest.from_file(str(SRC / "app.py"), default_timeout=20).run()
    assert not page.exception
    return page


def text(page):
    return " ".join(block.proto.body for block in page.get("html"))


def click(page, key):
    page.button(key=key).click().run()
    assert not page.exception
    return page


def test_starts_with_a_short_list_and_no_alert_open(folder, monkeypatch):
    page = open_page(folder, monkeypatch)
    shown = text(page)
    assert "Showing 2 of 2 alerts" in shown and "Reason one." not in shown
    assert shown.index("Nothing arrived in 325 days") < shown.index("Only 40% of the payment was declared")


def test_alert_opens_on_its_own_page_and_back_returns(folder, monkeypatch):
    page = click(open_page(folder, monkeypatch), "row_P002_button")
    assert "Reason two." in text(page) and "Alert 2 of 2" in text(page)
    assert "Showing" not in text(page)
    assert "Showing 2 of 2 alerts" in text(click(page, "back"))


def test_next_and_previous(folder, monkeypatch):
    page = click(open_page(folder, monkeypatch), "row_P001_button")
    assert page.button(key="previous").disabled
    page = click(page, "next")
    assert "Reason two." in text(page) and page.button(key="next").disabled


def test_flag_filter_is_kept_when_coming_back(folder, monkeypatch):
    page = click(open_page(folder, monkeypatch), "filter_undervalued")
    assert "Showing 1 of 1 alert<" in text(page)
    page = click(click(page, "row_P002_button"), "back")
    assert "Showing 1 of 1 alert<" in text(page)


def test_amount_filter_is_kept_when_coming_back(folder, monkeypatch):
    page = open_page(folder, monkeypatch)
    page.selectbox(key="amount_box").select("Over USD 100,000").run()
    assert "Showing 1 of 1 alert<" in text(page)
    page = click(click(page, "row_P002_button"), "back")
    assert "Showing 1 of 1 alert<" in text(page)
    assert page.selectbox(key="amount_box").value == "Over USD 100,000"


def test_no_results_can_be_cleared(folder, monkeypatch):
    page = open_page(folder, monkeypatch)
    page.selectbox(key="amount_box").select("Over USD 100,000").run()
    page = click(page, "filter_no_arrival")
    assert "No alerts match these filters" in text(page)
    page = click(page, "clear")
    assert "Showing 2 of 2 alerts" in text(page)
    assert page.selectbox(key="amount_box").value == "Any amount"


def test_low_score_match_is_still_shown(folder, monkeypatch):
    # Every row in matches.csv is accepted, even below 0.60 (docs/OPEN_ISSUES.md, issue 9).
    page = click(open_page(folder, monkeypatch), "row_P002_button")
    assert "C001" in text(page) and "0.55" in text(page)


def test_groups_are_listed_first_and_open_on_their_own_page(folder, monkeypatch):
    page = click(open_page(folder, monkeypatch), "tab_off_companies")
    assert "2 companies are linked in 1 group<" in text(page) and "1 Main St" in text(page)
    page = click(page, "row_group_1_button")
    assert "2 of the 3 payments made by these companies are flagged, worth USD&nbsp;360,000" in text(page)
    assert page.button(key="back").label == "Back to all groups"
    assert "Largest amount to check first" in text(click(page, "back"))


def test_group_opened_from_an_alert_goes_back_to_it(folder, monkeypatch):
    page = click(click(open_page(folder, monkeypatch), "row_P001_button"), "to_group")
    assert "Group 1 of 1" in text(page) and page.button(key="back").label == "Back to the payment"
    assert "Reason one." in text(click(page, "back"))


def test_payment_to_watch_is_only_on_the_watch_list(folder, monkeypatch):
    page = open_page(folder, monkeypatch)
    assert "USD 360,000 in payments" in text(page) and "USD 7,000" not in text(page)
    page = click(page, "tab_off_watch")
    shown = text(page)
    assert "1 payment to keep an eye on" in shown and "Showing 1 of 1 payment<" in shown
    assert "61 days so far" in shown and "USD 7,000" in shown and "USD 60,000" not in shown


def test_payment_to_watch_opens_and_returns_to_the_watch_list(folder, monkeypatch):
    page = click(click(open_page(folder, monkeypatch), "tab_off_watch"), "row_P004_button")
    shown = text(page)
    assert "<h1>USD 7,000 paid, nothing arrived in 61 days so far</h1>" in shown and "Payment 1 of 1" in shown
    assert "Why to watch it" in shown and "Reason four." in shown and "Why it was flagged" not in shown
    assert "out of 1" not in shown
    assert page.button(key="tab_on_watch")
    page = click(click(page, "to_group"), "back")
    assert "Reason four." in text(page)
    assert "Showing 1 of 1 payment<" in text(click(page, "back"))


def test_empty_watch_list_says_so(folder, monkeypatch):
    alerts = pd.read_csv(folder / "alerts.csv", dtype=str)
    alerts[alerts["payment_id"] != "P004"].to_csv(folder / "alerts.csv", index=False)
    shown = text(click(open_page(folder, monkeypatch), "tab_off_watch"))
    assert "No payments to keep an eye on" in shown and "Nothing to watch" in shown


def test_risk_is_a_word_in_the_list_and_has_its_score_on_the_page(folder, monkeypatch):
    page = open_page(folder, monkeypatch)
    assert "<span>High</span>" in text(page) and "<span>Medium</span>" in text(page) and "<span>0.9" not in text(page)
    assert "High risk (0.90 out of 1)" in text(click(page, "row_P001_button"))


def test_risk_text_never_rounds_up_to_a_higher_level_or_to_1():
    assert app.risk_text(0.9968) == "High risk (0.99 out of 1)"
    assert app.risk_text(0.7999) == "Medium risk (0.79 out of 1)"
    assert app.risk_text(0.29) == "Low risk (0.29 out of 1)"


def test_text_from_the_data_is_escaped(folder, monkeypatch):
    page = open_page(folder, monkeypatch)
    assert "Importer 1 &lt;Ltd&gt;" in text(page) and "<Ltd>" not in text(page)
    page = click(page, "row_P001_button")
    assert "Importer 1 &lt;Ltd&gt;" in text(page) and "<Ltd>" not in text(page)


def test_missing_files_say_what_to_run(tmp_path, monkeypatch):
    page = open_page(tmp_path, monkeypatch)
    assert "nothing to show yet" in text(page)
    assert "run_pipeline.py" in page.code[0].value


def test_nothing_arrived_puts_the_amount_in_the_title(folder, monkeypatch):
    shown = text(click(open_page(folder, monkeypatch), "row_P001_button"))
    assert "<h1>USD 60,000 paid, nothing arrived in 325 days</h1>" in shown
    assert "What was paid for" in shown and "Arrived</th>" not in shown


def test_unreadable_detail_draws_nothing():
    assert app.bar_parts({"flag_type": "undervalued", "detail": "New wording"}) is None


def test_renamed_company_is_joined_to_its_former_name():
    def member(name, former):
        return {"company_name": name, "previous_names": former, "address": name, "directors": "", "bank_account": "",
                "registration_date": "", "paid": 1.0, "to_check": 0.0}
    drawn = []
    original = app.svg_image
    app.svg_image = lambda svg, *rest: drawn.append(svg) or ""
    try:
        app.network_html([member("New Ltd", "Old Ltd"), member("Old Ltd", ""), member("Other Ltd", "")])
    finally:
        app.svg_image = original
    assert drawn[0].count("<circle") == 2  # New Ltd and Old Ltd only


def test_details_typed_differently_are_still_joined():
    def member(name, address, directors, account):
        return {"company_name": name, "previous_names": "", "address": address, "directors": directors,
                "bank_account": account, "registration_date": "", "paid": 1.0, "to_check": 0.0}
    drawn = []
    original = app.svg_image
    app.svg_image = lambda svg, *rest: drawn.append(svg) or ""
    try:
        app.network_html([
            member("A Ltd", "105, Harbour Road, Colombo", "Director 0006", "LK-000000000006"),
            member("B Ltd", "No. 105, Harbour Rd., Colmbo", "0006, DIRECTOR; Director 0507", "lk 0000 0000 0006"),
            member("C Ltd", "106, Harbour Road, Colombo", "Director 0008", "LK-000000000008")])
    finally:
        app.svg_image = original
    assert drawn[0].count("<circle") == 6  # A and B, joined by address, director and account; C by nothing

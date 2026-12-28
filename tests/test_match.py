"""Tests for src/match.py. Run from the repo root:  python -m pytest

Every table is built here in memory; no data files are needed.
"""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import match


def payment(**changes):
    """One standard payment row; pass a column name to change its value."""
    row = {
        "payment_id": "P001",
        "importer_tin": "012345678",
        "supplier_name": "Shenzhen Bright Electronics Co Ltd",
        "supplier_country": "China",
        "supplier_account": "CN001",
        "amount_usd": 50000.0,
        "payment_date": "2025-01-10",
        "payment_terms": "advance",
        "invoice_no": "INV-2025-0417",
        "goods_description": "Mobile phones",
        "hs_code": "851713",
    }
    return {**row, **changes}


def declaration(**changes):
    """One declaration row that fits the standard payment, with no payment_ref."""
    row = {
        "cusdec_id": "C001",
        "importer_tin": "012345678",
        "supplier_name": "Shenzhen Bright Electronics Co Ltd",
        "origin_country": "China",
        "hs_code": "851713",
        "goods_description": "Mobile phones",
        "quantity_kg": 400.0,
        "declared_value_usd": 50000.0,
        "invoice_no": "INV-2025-0417",
        "arrival_date": "2025-02-14",
        "payment_ref": "",
    }
    return {**row, **changes}


def run(payments, declarations):
    return match.find_matches(pd.DataFrame(payments), pd.DataFrame(declarations))


def pairs(matches):
    return set(zip(matches["payment_id"], matches["cusdec_id"]))


def test_exact_match():
    result = run([payment()], [declaration(payment_ref="P001")])
    assert list(result.columns) == ["payment_id", "cusdec_id", "match_score", "match_method"]
    assert pairs(result) == {("P001", "C001")}
    assert result.loc[0, "match_score"] == 1.0
    assert result.loc[0, "match_method"] == "tin_exact"


def test_invoice_format_differences_are_still_exact():
    result = run([payment()], [declaration(invoice_no="inv 2025 0417")])
    assert result.loc[0, "match_method"] == "tin_exact"


def test_payment_ref_alone_is_enough():
    result = run(
        [payment()],
        [declaration(payment_ref="P001", invoice_no="", supplier_name="Unknown Trader")],
    )
    assert result.loc[0, "match_score"] >= 0.9
    assert result.loc[0, "match_method"] == "tin_exact"


def test_supplier_name_typo():
    result = run([payment()], [declaration(supplier_name="Shenzen Brihgt Electronic Co. Ltd")])
    assert pairs(result) == {("P001", "C001")}


def test_changed_invoice_number():
    result = run([payment()], [declaration(invoice_no="INV-2025-0471/B")])
    assert pairs(result) == {("P001", "C001")}
    assert result.loc[0, "match_method"] == "fuzzy"


def test_payment_split_across_two_declarations():
    result = run(
        [payment()],
        [
            declaration(cusdec_id="C001", declared_value_usd=30000.0),
            declaration(cusdec_id="C002", declared_value_usd=20000.0, arrival_date="2025-03-20"),
        ],
    )
    assert pairs(result) == {("P001", "C001"), ("P001", "C002")}


def test_phantom_payment_has_no_match():
    # The same importer has one real shipment. The phantom payment, to the same
    # supplier for the same goods, must not borrow that shipment's declaration.
    result = run(
        [payment(), payment(payment_id="P002", invoice_no="INV-2025-0932")],
        [declaration()],
    )
    assert pairs(result) == {("P001", "C001")}


def test_phantom_payment_ignores_unrelated_shipment():
    result = run(
        [payment()],
        [
            declaration(
                supplier_name="Mumbai Textile Exports",
                invoice_no="MTX/88213",
                hs_code="520812",
                declared_value_usd=12000.0,
            )
        ],
    )
    assert result.empty


def test_no_declarations_for_this_importer_gives_empty_table():
    result = run([payment()], [declaration(importer_tin="999999999")])
    assert result.empty
    assert list(result.columns) == ["payment_id", "cusdec_id", "match_score", "match_method"]


def test_different_tin_never_matches():
    # Everything else is identical, even the payment_ref.
    result = run(
        [payment()],
        [
            declaration(cusdec_id="C001"),
            declaration(cusdec_id="C002", importer_tin="999999999", payment_ref="P001"),
        ],
    )
    assert pairs(result) == {("P001", "C001")}


def test_undervalued_goods_still_match():
    result = run([payment()], [declaration(declared_value_usd=5000.0)])
    assert pairs(result) == {("P001", "C001")}


def test_wrong_goods_still_match():
    result = run([payment()], [declaration(hs_code="252329", goods_description="Cement")])
    assert pairs(result) == {("P001", "C001")}


def test_messy_fraud_still_matches():
    # Undervalued, wrong goods, supplier typo and changed invoice, all at once.
    result = run(
        [payment()],
        [
            declaration(
                declared_value_usd=5000.0,
                hs_code="252329",
                supplier_name="Shenzen Brihgt Electronic Co. Ltd",
                invoice_no="INV-2025-0471",
            )
        ],
    )
    assert pairs(result) == {("P001", "C001")}


def test_missing_invoice_matches_on_supplier_and_goods():
    result = run([payment()], [declaration(invoice_no="", supplier_name="Shenzen Bright Electronics")])
    assert pairs(result) == {("P001", "C001")}
    assert result.loc[0, "match_method"] == "fuzzy"
    assert 0 < result.loc[0, "match_score"] <= 0.8


def test_replaced_invoice_on_split_shipment():
    result = run(
        [payment()],
        [
            declaration(cusdec_id="C001", invoice_no="DN-88-1", declared_value_usd=35000.0),
            declaration(cusdec_id="C002", invoice_no="DN-91-2", declared_value_usd=15000.0),
        ],
    )
    assert pairs(result) == {("P001", "C001"), ("P001", "C002")}


def test_missing_invoice_fraud_still_matches():
    undervalued = declaration(invoice_no="", declared_value_usd=5000.0)
    wrong_goods = declaration(invoice_no="", hs_code="252329")
    assert pairs(run([payment()], [undervalued])) == {("P001", "C001")}
    assert pairs(run([payment()], [wrong_goods])) == {("P001", "C001")}


def test_missing_invoice_needs_more_than_the_supplier():
    # Same supplier, but different goods and a very different amount.
    result = run(
        [payment()],
        [declaration(invoice_no="", hs_code="252329", declared_value_usd=5000.0)],
    )
    assert result.empty


def test_missing_invoice_needs_the_same_supplier():
    result = run([payment()], [declaration(invoice_no="", supplier_name="Mumbai Textile Exports")])
    assert result.empty


def test_missing_invoice_goes_to_the_closest_amount():
    # Two payments to one supplier for the same goods; the amount decides.
    result = run(
        [payment(), payment(payment_id="P002", invoice_no="INV-2025-0932", amount_usd=9000.0)],
        [declaration(invoice_no="", declared_value_usd=9000.0)],
    )
    assert pairs(result) == {("P002", "C001")}


def test_arrival_window():
    def matched(arrival_date):
        return not run([payment()], [declaration(arrival_date=arrival_date)]).empty

    assert not matched("2025-01-09")  # one day before payment
    assert matched("2025-01-10")  # same day
    assert matched("2027-01-10")  # day 730
    assert not matched("2027-01-11")  # day 731


def rice_payment(**changes):
    """Rice that arrived on 1 June and was paid for on 10 June."""
    row = payment(
        supplier_name="Punjab Rice Mills",
        payment_date="2025-06-10",
        payment_terms="on_arrival",
        invoice_no="PRM-118",
        goods_description="Rice",
        hs_code="100630",
    )
    return {**row, **changes}


def rice_declaration(**changes):
    row = declaration(
        supplier_name="Punjab Rice Mills",
        invoice_no="PRM-118",
        goods_description="Rice",
        hs_code="100630",
        arrival_date="2025-06-01",
    )
    return {**row, **changes}


def test_on_arrival_payment_matches_goods_that_came_first():
    result = run([rice_payment()], [rice_declaration()])
    assert pairs(result) == {("P001", "C001")}


def test_advance_payment_never_matches_goods_that_came_first():
    result = run([rice_payment(payment_terms="advance")], [rice_declaration()])
    assert result.empty


def test_on_arrival_early_window():
    def matched(arrival_date):
        return not run([rice_payment()], [rice_declaration(arrival_date=arrival_date)]).empty

    assert matched("2025-04-11")  # 60 days before payment
    assert not matched("2025-04-10")  # 61 days before payment
    assert matched("2025-07-01")  # goods after payment still match


def test_early_goods_need_the_same_supplier_or_invoice():
    # Same goods and amount, but only a loosely similar supplier and invoice.
    # This pair scores above THRESHOLD, so only the extra check stops it.
    old_shipment = rice_declaration(supplier_name="Punjab Grain Traders", invoice_no="PRM-951")
    assert match.supplier_similarity("Punjab Rice Mills", "Punjab Grain Traders") < 0.75
    assert run([rice_payment()], [old_shipment]).empty
    assert not run([rice_payment()], [{**old_shipment, "arrival_date": "2025-06-20"}]).empty

    assert not run([rice_payment()], [{**old_shipment, "supplier_name": "Punjab Rice Mill"}]).empty
    assert not run([rice_payment()], [{**old_shipment, "invoice_no": "PRM-118"}]).empty


def test_a_misplaced_space_in_the_supplier_name_still_matches():
    # Without an invoice, only the supplier name can link goods that came before the payment.
    result = run(
        [payment(supplier_name="India Summit Goods Ltd", payment_terms="on_arrival", payment_date="2025-03-20")],
        [declaration(supplier_name="Indi aSummit Goods Ltd", invoice_no="")],
    )
    assert pairs(result) == {("P001", "C001")}


def test_early_goods_go_to_the_payment_with_their_invoice():
    # A second payment must not borrow a shipment that belongs to another payment.
    result = run(
        [rice_payment(), rice_payment(payment_id="P002", invoice_no="PRM-204")],
        [rice_declaration()],
    )
    assert pairs(result) == {("P001", "C001")}


def test_equal_scores_go_to_the_payment_closest_in_time():
    result = run(
        [rice_payment(payment_date="2025-07-20"), rice_payment(payment_id="P002", payment_date="2025-05-30")],
        [rice_declaration()],
    )
    assert pairs(result) == {("P002", "C001")}


def test_declaration_goes_to_highest_scoring_payment():
    result = run(
        [payment(), payment(payment_id="P002", invoice_no="INV-2025-0418")],
        [declaration(invoice_no="INV-2025-0418")],
    )
    assert pairs(result) == {("P002", "C001")}


def test_main_reads_and_writes_csv(tmp_path, monkeypatch, capsys):
    # tmp_path is a temporary folder made by pytest, outside the repo.
    pd.DataFrame([payment()]).to_csv(tmp_path / "payments.csv", index=False)
    pd.DataFrame([declaration()]).to_csv(tmp_path / "declarations.csv", index=False)
    pd.DataFrame([{"tin": "012345678"}]).to_csv(tmp_path / "companies.csv", index=False)
    monkeypatch.setattr(
        sys, "argv", ["match.py", "--input", str(tmp_path), "--outputs", str(tmp_path / "out")]
    )
    match.main()

    written = pd.read_csv(tmp_path / "out" / "matches.csv", dtype=str)
    assert list(written.columns) == ["payment_id", "cusdec_id", "match_score", "match_method"]
    assert len(written) == 1
    printed = capsys.readouterr().out
    assert "Payments matched:   1" in printed
    assert "Payments unmatched: 0" in printed
    assert "Warning" not in printed  # the leading zero in the TIN survived

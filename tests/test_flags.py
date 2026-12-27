"""Tests for src/flags.py. Run from the repo root:  python -m pytest

Every table is built here in memory; no data files are needed.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import flags

SHIRTS = "Cotton shirts for men, knitted"
SHIRTS_REWORDED = "Knitted cotton shirts, for men"
CEMENT = "Portland cement in bags"


def payment(**changes):
    """USD 1,000 paid for shirts; pass a column name to change its value."""
    row = {"payment_id": "P001", "importer_tin": "012345678", "amount_usd": 1000.0,
           "payment_date": "2026-11-01", "payment_terms": "advance",
           "goods_description": SHIRTS, "hs_code": "061051"}
    return {**row, **changes}


def declaration(**changes):
    """100 kg that fits the standard payment exactly: USD 10 per kg, reference high USD 10."""
    row = {"cusdec_id": "C001", "importer_tin": "012345678", "hs_code": "061051",
           "goods_description": SHIRTS, "quantity_kg": 100.0, "declared_value_usd": 1000.0}
    return {**row, **changes}


def run(payments, declarations, matches=None):
    """Flag the payments. By default every declaration is matched to P001."""
    if matches is None:
        matches = [("P001", row["cusdec_id"]) for row in declarations]
    return flags.find_flags(
        pd.DataFrame(payments),
        pd.DataFrame(declarations),
        pd.DataFrame(matches, columns=["payment_id", "cusdec_id"]).assign(match_score="0.55"),
        pd.DataFrame({"hs_code": ["061051"], "high_usd_per_kg": [10.0]}),
    )


def types(result):
    return list(result["flag_type"])


def test_normal_payment_has_no_flags():
    result = run([payment()], [declaration()])
    assert result.empty
    assert list(result.columns) == ["payment_id", "flag_type", "days_since_payment", "detail"]


def test_days_are_counted_to_the_snapshot_date():
    result = run([payment()], [declaration(declared_value_usd=100.0)])
    assert result.loc[0, "days_since_payment"] == 30


def test_several_declarations_are_added_up():
    # Each part alone is under half the payment and, against the full payment, too expensive.
    parts = [declaration(cusdec_id=f"C{i}", declared_value_usd=250.0, quantity_kg=25.0) for i in range(4)]
    assert run([payment()], parts).empty


# --- no_arrival ---

def unmatched(age, **changes):
    """Flag one payment with no declaration, made this many days before the snapshot date."""
    paid_on = pd.Timestamp("2026-12-01") - pd.Timedelta(days=age)
    return run([payment(payment_date=paid_on.strftime("%Y-%m-%d"), **changes)], [declaration()], matches=[])


@pytest.mark.parametrize("terms, hs_code, cutoff", [
    ("on_arrival", "061051", 30),
    ("on_arrival", "842649", 30),  # machinery gets no extra time when paid on arrival
    ("advance", "842649", 365),
    ("advance", "061051", 90),
    ("advance", "841510", 90),  # air conditioners
    ("advance", "841810", 90),  # fridges
    ("advance", "845011", 90),  # washing machines
    ("advance", "847130", 90),  # computers
    ("advance", "008426", 90),  # "84" must be at the start of the code
    ("advance", "", 90),  # no HS code
])
def test_no_arrival_cutoffs(terms, hs_code, cutoff):
    assert unmatched(cutoff, payment_terms=terms, hs_code=hs_code).empty
    result = unmatched(cutoff + 1, payment_terms=terms, hs_code=hs_code)
    assert types(result) == ["no_arrival"]
    assert result.loc[0, "days_since_payment"] == cutoff + 1
    kind = "machinery" if cutoff == 365 else "early-warning"
    assert f"No matching goods after {cutoff + 1} days ({kind} cutoff {cutoff} days" in result.loc[0, "detail"]


@pytest.mark.parametrize("age, hs_code, text, not_text", [
    (100, "061051", "still within the 180-day legal limit", "past"),
    (180, "061051", "still within the 180-day legal limit", "past"),
    (181, "061051", "past the usual 180-day legal limit", "machinery"),
    (181, "847130", "(365 days if the goods legally count as machinery)", "within"),
    (366, "847130", "past the usual 180-day legal limit", "machinery"),
])
def test_no_arrival_says_where_the_legal_limit_stands(age, hs_code, text, not_text):
    detail = unmatched(age, hs_code=hs_code).loc[0, "detail"]
    assert text in detail
    assert not_text not in detail


def test_no_arrival_machinery_is_not_called_an_early_warning():
    assert unmatched(400, hs_code="842649").loc[0, "detail"] == (
        "No matching goods after 400 days (machinery cutoff 365 days, the same as the usual legal limit); "
        "a letter of credit or bank guarantee can allow longer")


def test_no_arrival_on_arrival_suggests_an_earlier_declaration():
    detail = unmatched(200, payment_terms="on_arrival").loc[0, "detail"]
    assert "check for an earlier declaration" in detail
    assert "the legal limits cover advance payments only" in detail
    assert "180" not in detail


def test_matched_payment_never_gets_no_arrival():
    # run() gives the match a low score (0.55): every row in matches.csv counts.
    assert run([payment(payment_date="2024-01-01")], [declaration()]).empty


def test_recent_unmatched_payment_has_no_flags():
    assert unmatched(5).empty


def test_flags_are_in_payment_order():
    result = run([payment(payment_date="2026-01-01"), payment(payment_id="P002")],
                 [declaration(declared_value_usd=100.0)], matches=[("P002", "C001")])
    assert list(zip(result["payment_id"], result["flag_type"])) == [("P001", "no_arrival"), ("P002", "undervalued")]


# --- undervalued ---

def test_undervalued():
    result = run([payment()], [declaration(cusdec_id="C1", declared_value_usd=200.0, quantity_kg=50.0),
                               declaration(cusdec_id="C2", declared_value_usd=230.0, quantity_kg=50.0)])
    assert types(result) == ["undervalued"]
    assert "43.0%" in result.loc[0, "detail"]
    assert "part of the shipment may be missing or on its way" in result.loc[0, "detail"]


def test_half_declared_is_not_undervalued():
    assert run([payment()], [declaration(declared_value_usd=500.0)]).empty


# --- wrong_goods ---

@pytest.mark.parametrize("code, description, flagged, typo_note", [
    ("252329", CEMENT, True, False),  # different family, different description
    ("252329", SHIRTS_REWORDED, True, True),  # different family, similar description
    ("061059", CEMENT, True, False),  # same family, different description
    ("061059", SHIRTS_REWORDED, False, False),  # same family, similar description
    ("061051", CEMENT, False, False),  # same code, different description
    ("252329", "", True, False),  # blank description, different family
    ("061059", "", False, False),  # blank description, same family
])
def test_wrong_goods(code, description, flagged, typo_note):
    result = run([payment()], [declaration(hs_code=code, goods_description=description)])
    assert types(result) == (["wrong_goods"] if flagged else [])
    if flagged:
        detail = result.loc[0, "detail"]
        for text in ["061051", SHIRTS, code, description]:
            assert text in detail
        assert ("description matches: possible typo or misclassification" in detail) == typo_note


@pytest.mark.parametrize("wrong_value, flagged", [(499.0, False), (500.0, True)])
def test_wrong_goods_needs_half_the_declared_value(wrong_value, flagged):
    result = run([payment()], [
        declaration(cusdec_id="C1", declared_value_usd=1000.0 - wrong_value, quantity_kg=50.0),
        declaration(cusdec_id="C2", declared_value_usd=wrong_value, quantity_kg=50.0,
                    hs_code="252329", goods_description=CEMENT),
    ])
    assert types(result) == (["wrong_goods"] if flagged else [])


# --- overpriced ---

def test_overpriced_uses_amount_paid_when_fully_declared():
    result = run([payment()], [declaration(quantity_kg=50.0)])  # USD 20 per kg
    assert types(result) == ["overpriced"]
    assert "USD 20.00 per kg is 2.0 times" in result.loc[0, "detail"]
    assert "price used: amount paid / total kg" in result.loc[0, "detail"]


def test_price_at_the_cutoff_is_not_overpriced():
    assert run([payment(amount_usd=1500.0)], [declaration(declared_value_usd=1500.0)]).empty


def test_part_shipment_with_normal_price_is_not_overpriced():
    # 70% declared at USD 10 per kg. Paid / kg would be USD 20 and wrongly flagged.
    assert run([payment(amount_usd=1000.0)],
               [declaration(declared_value_usd=700.0, quantity_kg=50.0)]).empty


def test_part_shipment_with_inflated_price_is_overpriced():
    result = run([payment()], [declaration(declared_value_usd=700.0, quantity_kg=35.0)])
    assert types(result) == ["overpriced"]
    assert "USD 20.00 per kg" in result.loc[0, "detail"]
    assert "price used: declared value / total kg, because only 70.0%" in result.loc[0, "detail"]


def test_overpriced_is_skipped_for_wrong_goods():
    result = run([payment()], [declaration(quantity_kg=10.0, hs_code="252329", goods_description=CEMENT)])
    assert types(result) == ["wrong_goods"]


def test_no_price_check_without_reference_price_or_weight():
    assert run([payment(hs_code="999999")], [declaration(hs_code="999999", quantity_kg=1.0)]).empty
    assert run([payment()], [declaration(quantity_kg=0.0)]).empty
    assert run([payment()], [declaration(cusdec_id="C1", quantity_kg=float("nan"), declared_value_usd=500.0),
                             declaration(cusdec_id="C2", quantity_kg=10.0, declared_value_usd=500.0)]).empty


# --- several flags, and files ---

def test_one_row_per_flag():
    result = run([payment()], [declaration(declared_value_usd=400.0, quantity_kg=10.0)])
    assert types(result) == ["undervalued", "overpriced"]
    assert set(result["payment_id"]) == {"P001"}


@pytest.mark.parametrize("declared, matched, expected_rows", [(400.0, True, 1), (1000.0, True, 0), (400.0, False, 0)])
def test_main_writes_csv_without_labels(tmp_path, monkeypatch, declared, matched, expected_rows):
    # There is no labels.csv here, so reading it would fail.
    pd.DataFrame([payment()]).to_csv(tmp_path / "payments.csv", index=False)
    pd.DataFrame([declaration(declared_value_usd=declared)]).to_csv(tmp_path / "declarations.csv", index=False)
    pd.DataFrame({"hs_code": ["061051"], "high_usd_per_kg": [10.0]}).to_csv(
        tmp_path / "reference_prices.csv", index=False)
    pd.DataFrame([("P001", "C001", 0.55, "fuzzy")] if matched else [],
                 columns=["payment_id", "cusdec_id", "match_score", "match_method"]).to_csv(
        tmp_path / "matches.csv", index=False)
    monkeypatch.setattr(sys, "argv", ["flags.py", "--input", str(tmp_path), "--outputs", str(tmp_path)])
    flags.main()
    header = (tmp_path / "flags.csv").read_text(encoding="utf-8").splitlines()[0]
    assert header == "payment_id,flag_type,days_since_payment,detail"
    assert len(pd.read_csv(tmp_path / "flags.csv")) == expected_rows

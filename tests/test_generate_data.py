"""Data integrity checks for the synthetic generator, using in-memory labels."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import generate_data as generator
import match
import network


def generate(count=50, truth=None):
    references, descriptions = generator.demo_reference_prices()
    return generator.generate_tables(count, 42, references, descriptions, truth=truth)


@pytest.mark.parametrize("count", [1, 7, 50, 5000])
def test_counts_schemas_and_reproducibility(count):
    tables, cases = generate(count)
    repeated, _ = generate(count)
    assert len(tables["payments"]) == count
    assert sum(cases.values()) == count
    if count >= 7:
        assert set(generator.CASE_SHARES) <= set(cases)
    for name, table in tables.items():
        assert table.columns.tolist() == generator.SCHEMAS[name]
        pd.testing.assert_frame_equal(table, repeated[name])
    if count == 5000:
        assert len(tables["companies"]) == 500


def test_payment_links_dates_and_fraud_signals():
    truth = []
    tables, _ = generate(5000, truth=truth)
    payments, declarations = tables["payments"], tables["declarations"]
    labels = tables["labels"].set_index("payment_id")
    assert payments.payment_id.is_unique
    assert declarations.cusdec_id.is_unique
    assert set(payments.importer_tin) <= set(tables["companies"].tin)
    assert payments.payment_date.between("2024-01-01", "2026-12-01").all()
    assert declarations.arrival_date.le("2026-12-01").all()
    companies = tables["companies"].set_index("tin")
    assert (payments.payment_date >= payments.importer_tin.map(companies.registration_date)).all()
    # Ground truth was recorded before fields were corrupted; no invoice-based
    # reconstruction and no reads of the evaluation labels file.
    linked = declarations.merge(pd.DataFrame(truth), on="cusdec_id", validate="one_to_one").merge(
        payments, on="payment_id", suffixes=("_dec", "_pay"), validate="many_to_one")
    assert len(linked) == len(declarations)
    delay = (pd.to_datetime(linked.arrival_date) - pd.to_datetime(linked.payment_date)).dt.days
    on_arrival = linked.payment_terms.eq("on_arrival")
    assert delay[on_arrival].between(-60, 0).all()
    assert delay[on_arrival].lt(0).any()
    assert delay[~on_arrival].between(0, 730).all()
    assert delay.gt(365).any()
    assert linked.importer_tin_dec.eq(linked.importer_tin_pay).all()
    arrived_ids = set(linked.payment_id)
    days = (pd.Timestamp(generator.SNAPSHOT) - pd.to_datetime(payments.set_index("payment_id").payment_date)).dt.days
    waiting = labels.loc[labels.is_legitimate_delay & ~labels.index.isin(arrived_ids)]
    assert len(waiting) == 100 and waiting.fraud_type.eq("none").all() and not waiting.is_open.any()
    older = waiting.index[days.loc[waiting.index] > 180]
    assert 0 < len(older) < len(waiting)
    assert payments.set_index("payment_id").loc[older, "hs_code"].str.startswith("842").mean() >= .8
    assert days[labels.fraud_type == "phantom"].between(60, 180).sum() == 80
    absent_ids = set(labels.index[(labels.fraud_type == "phantom") | labels.is_open]) | set(waiting.index)
    assert arrived_ids.isdisjoint(absent_ids)
    assert arrived_ids | absent_ids == set(payments.payment_id)
    totals = linked.groupby("payment_id").agg(value=("declared_value_usd", "sum"),
                                              quantity=("quantity_kg", "sum"))
    payments = payments.set_index("payment_id")
    for payment_id, totals_row in totals.iterrows():
        fraud = labels.loc[payment_id, "fraud_type"]
        paid = payments.loc[payment_id, "amount_usd"]
        if fraud == "undervalued":
            assert totals_row.value < paid * .46
        else:
            assert totals_row.value == pytest.approx(paid, abs=.01)
        if fraud == "overpriced":
            code = payments.loc[payment_id, "hs_code"]
            high = tables["reference_prices"].set_index("hs_code").loc[code, "high_usd_per_kg"]
            assert paid / totals_row.quantity > high * 2.9
    wrong = linked.loc[linked.payment_id.map(labels.fraud_type) == "wrong_goods"]
    assert wrong.hs_code_dec.ne(wrong.hs_code_pay).all()


def test_baci_units_filter_and_origin_mapping(tmp_path):
    # Artificial BACI-shaped fixture, not an actual BACI download.
    rows = []
    for code in range(100000, 100032):
        for exporter, value in [(156, 20), (356, 40), (392, 60)]:
            rows.append([2023, exporter, 144, str(code), value, 10])
    rows.append([2023, 156, 356, "999999", 100, 1])  # Not a Sri Lankan import.
    rows.append([2023, 156, 144, "999998", 100, 0])  # No usable quantity.
    baci_path, country_path = tmp_path / "baci.csv", tmp_path / "countries.csv"
    pd.DataFrame(rows, columns=["t", "i", "j", "k", "v", "q"]).to_csv(baci_path, index=False)
    pd.DataFrame({"country_code": [156, 356, 392],
                  "country_name": ["China", "India", "Japan"]}).to_csv(country_path, index=False)
    product_path = tmp_path / "products.csv"
    pd.DataFrame({"code": [str(code) for code in range(100000, 100032)],
                  "description": [f"Product description {code}" for code in range(100000, 100032)]}).to_csv(product_path, index=False)
    prices, descriptions = generator.baci_reference_prices(baci_path, country_path, product_path)
    assert len(prices) == 32
    assert prices.median_usd_per_kg.eq(4).all()  # 40,000 USD / 10,000 kg.
    assert prices.usual_origin_countries.eq("Japan;India;China").all()
    assert descriptions["100000"] == "Product description 100000"


def test_baci_rejects_mixed_years(tmp_path):
    baci_path, country_path = tmp_path / "baci.csv", tmp_path / "countries.csv"
    pd.DataFrame([[2022, 156, 144, "100630", 1, 1], [2023, 156, 144, "100630", 1, 1]],
                 columns=["t", "i", "j", "k", "v", "q"]).to_csv(baci_path, index=False)
    pd.DataFrame({"country_code": [156], "country_name": ["China"]}).to_csv(country_path, index=False)
    with pytest.raises(ValueError, match="one annual"):
        generator.baci_reference_prices(baci_path, country_path)


def test_sample_matcher_recovers_clean_shipments():
    truth = []
    tables, _ = generate(truth=truth)
    payments, declarations = tables["payments"], tables["declarations"]
    clean = pd.DataFrame(truth).query("messy_mode == 'clean'")
    matches = match.find_matches(payments, declarations.loc[declarations.cusdec_id.isin(clean.cusdec_id)])
    expected = set(zip(clean.payment_id, clean.cusdec_id))
    assert set(zip(matches.payment_id, matches.cusdec_id)) == expected


def test_messy_sample_needs_more_than_exact_tin_and_invoice():
    truth = []
    tables, _ = generate(truth=truth)
    truth = pd.DataFrame(truth)
    assert set(truth.messy_mode) == {"clean", *generator.MESSY_MODES}
    payments, declarations = tables["payments"], tables["declarations"]
    candidates = payments.merge(declarations, on="importer_tin", suffixes=("_pay", "_dec"))
    exact = candidates.loc[(candidates.invoice_no_pay.map(match.clean_code) ==
                            candidates.invoice_no_dec.map(match.clean_code)) &
                           candidates.invoice_no_dec.ne("")]
    exact_pairs = set(zip(exact.payment_id, exact.cusdec_id))
    expected = set(zip(truth.payment_id, truth.cusdec_id))
    # This regression ensures that corruption has a material effect. It is not
    # a success target for the matcher or a measure of real-world accuracy.
    assert len(exact_pairs & expected) / len(expected) < .85
    assert declarations.invoice_no.eq("").any()
    assert not payments.invoice_no.str.fullmatch(r"INV-[A-F0-9]{16}").any()
    assert payments.supplier_account.str.len().gt(0).all()


def test_price_aware_quantities_bound_diamond_payments():
    references, descriptions = generator.demo_reference_prices()
    diamond = dict(zip(generator.SCHEMAS["reference_prices"],
                       ["710239", 3_400_000, 2_500_000, 5_000_000, "India"]))
    references = pd.concat([references, pd.DataFrame([diamond])], ignore_index=True)
    descriptions["710239"] = "Diamonds"
    truth = []
    tables, _ = generator.generate_tables(5000, 42, references, descriptions, truth=truth)
    payments = tables["payments"]
    assert payments.amount_usd.between(.01, generator.MAX_PAYMENT_USD).all()
    diamonds = payments.loc[payments.hs_code == "710239"]
    assert not diamonds.empty
    links = pd.DataFrame(truth)
    shipments = tables["declarations"].merge(links, on="cusdec_id")
    weights = shipments.groupby("payment_id").quantity_kg.sum()
    assert weights.le(generator.MAX_SHIPMENT_KG + 1e-6).all()
    assert weights.loc[weights.index.intersection(diamonds.payment_id)].lt(.2).all()
    assert shipments.quantity_kg.gt(0).all()


def test_product_descriptions_keep_leading_zeros_and_official_text(tmp_path):
    product_path = tmp_path / "products.csv"
    pd.DataFrame({"code": ["040221", "100630"],
                  "description": ["Milk: in powder, without added sugar", "Rice: semi-milled or wholly milled"]}).to_csv(product_path, index=False)
    descriptions = generator.load_product_descriptions(product_path, ["040221"])
    assert descriptions == {"040221": "Milk: in powder, without added sugar"}


@pytest.mark.parametrize("codes,names,message", [
    (["040221"], [""], "Missing product descriptions"),
    (["100630"], ["Rice"], "Missing product descriptions"),
    (["040221", "040221"], ["Milk", "Other milk"], "duplicate HS codes"),
])
def test_product_descriptions_reject_incomplete_or_ambiguous_input(tmp_path, codes, names, message):
    product_path = tmp_path / "products.csv"
    pd.DataFrame({"code": codes, "description": names}).to_csv(product_path, index=False)
    with pytest.raises(ValueError, match=message):
        generator.load_product_descriptions(product_path, ["040221"])


def generate_companies(count=5000, seed=42):
    """Return the companies and the true shell groups, {group number: list of TINs}."""
    references, descriptions = generator.demo_reference_prices()
    truth = []
    tables, _ = generator.generate_tables(count, seed, references, descriptions, company_truth=truth)
    groups = {}
    for row in truth:
        groups.setdefault(row["group"], []).append(row["tin"])
    return tables["companies"], groups


def test_shell_groups_are_connected_in_different_ways():
    # Without typing errors, cleaning must recover exactly the planted links and no others.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(generator, "DETAIL_TYPO_SHARE", 0)
        companies, groups = generate_companies()
    honest = set(groups.pop(0))
    assert len(honest) == 460 and [len(tins) for tins in groups.values()] == [5] * 8
    group_of = {tin: number for number, tins in groups.items() for tin in tins}
    reasons = {number: set() for number in groups}
    for (a, b), shared in network.find_shared_items(companies).items():
        assert group_of.get(a) == group_of.get(b)  # never across groups, nor shell with honest
        if a in group_of:
            reasons[group_of[a]] |= shared
        else:
            assert shared in ({"shared_address"}, {"shared_director"})
    everything = {"shared_address", "shared_director", "shared_account", "renamed"}
    assert list(reasons.values()) == [
        everything, everything, {"shared_account"}, {"renamed"}, {"renamed"},
        {"shared_address", "shared_director"}, {"shared_address"}, {"shared_director"}]


def test_honest_companies_share_a_building_or_a_director():
    companies, groups = generate_companies()
    honest = set(groups[0])
    shared = {reason for pair, reasons in network.find_shared_items(companies).items()
              if honest.issuperset(pair) for reason in reasons}
    assert shared == {"shared_address", "shared_director"}


@pytest.mark.parametrize("count", [50, 5000])
def test_company_details_are_messy(count):
    companies, groups = generate_companies(count)
    table = companies.set_index("tin")
    shells = table.drop(index=groups[0])
    # Several names in one field, for honest companies too, so ";" is no sign of a shell company.
    assert shells.previous_names.str.contains(";").any()
    assert table.loc[groups[0], "directors"].str.contains(";").any()
    assert table.loc[groups[0], "previous_names"].ne("").any()
    # Another company's current name appears as a previous name.
    current = set(companies.company_name.map(network.clean_company_name))
    previous = set().union(*(network.clean_list(text, network.clean_company_name) for text in shells.previous_names))
    assert previous & current
    # The same account is written in more than one way.
    accounts = shells.groupby(shells.bank_account.map(network.clean_account)).bank_account
    assert accounts.nunique().max() > 1


def test_company_details_do_not_change_payments():
    normal, _ = generate(50)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(generator, "DETAIL_TYPO_SHARE", 1)
        changed, _ = generate(50)
    assert not normal["companies"].equals(changed["companies"])
    for name in ["payments", "declarations", "labels"]:
        pd.testing.assert_frame_equal(normal[name], changed[name])

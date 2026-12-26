"""Generate synthetic TradeGuard inputs (Role 2).

Quick development run (illustrative prices, NOT BACI-derived):
    python src/generate_data.py --payments 50 --out samples --demo-prices

Real reference run, using matching files from one BACI release:
    python src/generate_data.py --baci path/to/BACI.csv --countries path/to/country_codes.csv --products path/to/product_codes.csv

BACI v is thousands of USD and q is tonnes, so v/q is USD/kg.
No generator input contains fraud labels. Labels are written only for evaluation.
"""

import argparse
import math
import random
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pandas as pd


SNAPSHOT = date(2026, 12, 1)
START = date(2024, 1, 1)
SCHEMAS = {
    "payments": ["payment_id", "importer_tin", "supplier_name", "supplier_country",
                 "supplier_account", "amount_usd", "payment_date", "payment_terms",
                 "invoice_no", "goods_description", "hs_code"],
    "declarations": ["cusdec_id", "importer_tin", "supplier_name", "origin_country",
                     "hs_code", "goods_description", "quantity_kg", "declared_value_usd",
                     "invoice_no", "arrival_date", "payment_ref"],
    "companies": ["tin", "company_name", "registration_date", "address", "directors",
                  "bank_account", "previous_names"],
    "reference_prices": ["hs_code", "median_usd_per_kg", "low_usd_per_kg",
                         "high_usd_per_kg", "usual_origin_countries"],
    "labels": ["payment_id", "fraud_type", "is_legitimate_delay", "is_open"],
}
# Seven cases total 100%. One percent is reserved for legitimate open payments.
CASE_SHARES = {"normal": .78, "legitimate_delay": .06, "phantom": .05,
               "undervalued": .04, "wrong_goods": .03, "overpriced": .03, "open": .01}
FRAUD_TYPES = {"phantom", "undervalued", "wrong_goods", "overpriced"}
# These are simulation assumptions, not verified route schedules.
TRANSIT_DAYS = {"China": 35, "India": 14, "Singapore": 18, "Germany": 55,
                "United Arab Emirates": 25, "Japan": 40}


def demo_reference_prices():
    """Illustrative development fixtures; never describe these prices as BACI."""
    products = [
        ("100630", "Milled rice", .8), ("100199", "Wheat", .4),
        ("100590", "Maize", .35), ("170199", "Refined sugar", .7),
        ("040210", "Skimmed milk powder", 3.2), ("040221", "Whole milk powder", 4.0),
        ("071340", "Dried lentils", 1.2), ("071320", "Dried chickpeas", 1.1),
        ("090111", "Unroasted coffee", 4.5), ("090240", "Black tea", 3.8),
        ("151110", "Crude palm oil", 1.0), ("151211", "Crude sunflower oil", 1.2),
        ("250100", "Salt", .2), ("252329", "Portland cement", .15),
        ("310210", "Urea fertilizer", .5), ("390110", "Polyethylene resin", 1.4),
        ("390210", "Polypropylene resin", 1.3), ("400110", "Natural rubber latex", 1.8),
        ("401110", "Passenger car tyres", 4.0), ("480256", "Office paper", 1.1),
        ("520100", "Raw cotton", 2.0), ("520512", "Cotton yarn", 3.5),
        ("540233", "Polyester yarn", 2.2), ("630260", "Cotton towels", 6.5),
        ("690721", "Ceramic tiles", .9), ("720851", "Steel plate", .8),
        ("740311", "Copper cathodes", 9.0), ("760110", "Unwrought aluminium", 2.5),
        ("841810", "Refrigerator freezers", 6.0), ("850440", "Static converters", 15.0),
        ("851713", "Smartphones", 250.0), ("940360", "Wooden furniture", 4.5),
    ]
    references = []
    descriptions = {}
    origins = ";".join(TRANSIT_DAYS)
    for code, description, price in products:
        references.append(dict(zip(SCHEMAS["reference_prices"],
                                   [code, price, price * .6, price * 1.6, origins])))
        descriptions[code] = description
    return pd.DataFrame(references), descriptions


def load_product_descriptions(products_path, selected_codes):
    """Keep official descriptions and leading zeros from the matching HS edition."""
    products = pd.read_csv(products_path, dtype=str, keep_default_na=False)
    if not {"code", "description"}.issubset(products.columns):
        raise ValueError("Product CSV needs code and description columns")
    products["code"] = products.code.str.strip().str.zfill(6)
    products["description"] = products.description.str.strip()
    if products.code.duplicated().any():
        raise ValueError("Product CSV contains duplicate HS codes")
    descriptions = dict(zip(products.code, products.description))
    missing = [code for code in selected_codes if not descriptions.get(code)]
    if missing:
        raise ValueError("Missing product descriptions for HS codes: " + ", ".join(missing))
    return {code: descriptions[code] for code in selected_codes}


def baci_reference_prices(baci_path, countries_path, products_path=None):
    """Build 40 product references from positive Sri Lankan import flows.

    Use ONE annual file to avoid pooling different years. The range is the
    10th/90th percentile of partner-level unit values, not retail price bounds.
    Read in chunks so a large annual BACI file need not fit in memory.
    """
    countries = pd.read_csv(countries_path, dtype=str, keep_default_na=False)
    required = {"country_code", "country_name"}
    if not required.issubset(countries.columns):
        raise ValueError("Country CSV needs country_code and country_name columns")
    country_names = dict(zip(countries.country_code.str.lstrip("0"), countries.country_name))
    parts = []
    years = set()
    for chunk in pd.read_csv(baci_path, dtype=str, chunksize=100_000, keep_default_na=False):
        if not {"t", "i", "j", "k", "v", "q"}.issubset(chunk.columns):
            raise ValueError("BACI CSV needs t, i, j, k, v, q columns")
        years.update(chunk["t"].unique())
        imports = chunk.loc[chunk["j"].str.lstrip("0") == "144"].copy()
        imports["v"] = pd.to_numeric(imports["v"], errors="coerce")
        imports["q"] = pd.to_numeric(imports["q"], errors="coerce")
        imports = imports.loc[(imports.v > 0) & (imports.q > 0)].copy()
        imports["unit_price"] = imports.v / imports.q
        imports = imports.loc[imports.unit_price.map(math.isfinite)].copy()
        imports["origin"] = imports["i"].str.lstrip("0").map(country_names)
        imports = imports.dropna(subset=["origin"])
        parts.append(imports)
    if len(years) != 1:
        raise ValueError("Provide exactly one annual BACI CSV")
    flows = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    if flows.empty:
        raise ValueError("No valid Sri Lankan imports with quantities and known origins")
    # At least three partners makes the reference less dependent on one flow.
    eligible = flows.groupby("k")["origin"].nunique()
    flows = flows.loc[flows.k.isin(eligible[eligible >= 3].index)]
    top_codes = flows.groupby("k").v.sum().nlargest(40).index
    if len(top_codes) < 30:
        raise ValueError("BACI input needs at least 30 products with three supplier countries")
    references = []
    for code in sorted(top_codes):
        group = flows.loc[flows.k == code]
        prices = group.unit_price
        origins = group.groupby("origin").v.sum().nlargest(3).index
        references.append(dict(zip(SCHEMAS["reference_prices"], [
            code.zfill(6), float(prices.median()), float(prices.quantile(.1)),
            float(prices.quantile(.9)), ";".join(origins),
        ])))
    references = pd.DataFrame(references)
    # A supplied dictionary must cover every selected code; never silently mix
    # official descriptions with guessed names from another HS edition.
    descriptions = (load_product_descriptions(products_path, references.hs_code)
                    if products_path else
                    {code: f"Goods under HS {code}" for code in references.hs_code})
    return references, descriptions


def allocate_cases(count, rng):
    """Preserve all cases for N >= 7; approach target shares as N grows."""
    counts = {case: int(count * share) for case, share in CASE_SHARES.items()}
    remainder_order = sorted(CASE_SHARES,
                             key=lambda case: count * CASE_SHARES[case] - counts[case],
                             reverse=True)
    for case in remainder_order[:count - sum(counts.values())]:
        counts[case] += 1
    if count >= len(CASE_SHARES):
        for case in counts:
            if counts[case] == 0:
                donor = max(counts, key=counts.get)
                counts[donor] -= 1
                counts[case] = 1
    cases = [case for case, number in counts.items() for _ in range(number)]
    rng.shuffle(cases)
    return cases


def make_companies(count, rng):
    """500 firms at full size, with 40 shells in eight groups of five."""
    shell_count = min(40, max(5, round(count * .08)), count)
    companies = []
    for index in range(count):
        shell = index < shell_count
        group = index // 5
        companies.append({
            "tin": f"{index + 1:09d}",
            "company_name": f"Importer {index + 1:04d} Ltd",
            "registration_date": (START - timedelta(days=rng.randint(365, 3000))).isoformat(),
            "address": (f"Unit {group + 1}, Trade Centre, Colombo" if shell
                        else f"{index + 100}, Trade Road, Kandy"),
            "directors": f"Director {group + 1 if shell else index + 1:04d}",
            "bank_account": f"LK-{group + 1 if shell else index + 1:012d}",
            "previous_names": f"Former Imports {group + 1:04d} Ltd" if shell else "",
        })
    return companies, shell_count


def random_date(rng, earliest, latest):
    return earliest + timedelta(days=rng.randint(0, (latest - earliest).days))


def generate_tables(count, seed, references, descriptions):
    rng = random.Random(seed)
    cases = allocate_cases(count, rng)
    company_count = min(count, max(20, round(count / 10)))
    companies, shell_count = make_companies(company_count, rng)
    products = references.to_dict("records")
    # Messiness is independent of fraud, and no label is embedded in any ID.
    arrived_indices = [i for i, case in enumerate(cases) if case not in {"phantom", "open"}]
    messy_indices = rng.sample(arrived_indices, round(len(arrived_indices) * .20))
    messy_modes = {index: ("typo", "invoice", "split")[i % 3]
                   for i, index in enumerate(messy_indices)}
    payments, declarations, labels = [], [], []
    first_payment = {}
    for index, case in enumerate(cases):
        # Shells have genuine business too; fraud is not a company-name shortcut.
        if case == "phantom" and rng.random() < .8:
            company = companies[rng.randrange(shell_count)]
        else:
            company = rng.choice(companies)
        product = rng.choice(products)
        origin = rng.choice(product["usual_origin_countries"].split(";"))
        transit = TRANSIT_DAYS.get(origin, 45)
        duration = rng.randint(120, 330) if case == "legitimate_delay" else rng.randint(transit, transit + 14)
        if case == "open":
            paid = SNAPSHOT - timedelta(days=rng.randint(0, 5))
        elif case == "phantom":
            paid = random_date(rng, START, SNAPSHOT - timedelta(days=400))
        else:
            paid = random_date(rng, START, SNAPSHOT - timedelta(days=duration + 14))
        terms = "advance" if case in {"phantom", "open", "legitimate_delay"} else rng.choice(["advance", "on_arrival"])
        arrival = paid + timedelta(days=duration)
        if terms == "on_arrival":
            paid = arrival  # Existing matcher requires payment <= arrival.
        first_payment[company["tin"]] = min(first_payment.get(company["tin"], paid), paid)
        quantity = round(rng.uniform(1_000, 20_000), 3)
        unit_price = rng.uniform(product["low_usd_per_kg"], product["high_usd_per_kg"])
        if case == "overpriced":
            unit_price = product["high_usd_per_kg"] * rng.uniform(3, 6)
        amount = round(quantity * unit_price, 2)
        payment_id = f"PAY{index + 1:07d}"
        invoice = f"INV-{rng.getrandbits(64):016X}"
        supplier = f"{origin} Supplier {rng.randrange(1, 201):03d} Ltd"
        payments.append(dict(zip(SCHEMAS["payments"], [
            payment_id, company["tin"], supplier, origin, f"{origin}-{rng.randrange(1, 201):03d}",
            amount, paid.isoformat(), terms, invoice, descriptions[product["hs_code"]], product["hs_code"],
        ])))
        labels.append(dict(zip(SCHEMAS["labels"], [
            payment_id, case if case in FRAUD_TYPES else "none",
            case == "legitimate_delay", case == "open",
        ])))
        if case in {"phantom", "open"}:
            continue
        mode = messy_modes.get(index)
        # About 1.2 declarations per payment overall. Five-part shipments are
        # still one messy payment, rather than five independent payments.
        parts = 5 if mode == "split" else 1
        fractions = [1 / parts] * parts
        value = round(amount * rng.uniform(.2, .45), 2) if case == "undervalued" else amount
        shipped_product = rng.choice([p for p in products if p["hs_code"] != product["hs_code"]]) if case == "wrong_goods" else product
        value_left, quantity_left = value, quantity
        for part, fraction in enumerate(fractions):
            part_value = round(value * fraction, 2) if part < parts - 1 else value_left
            part_quantity = round(quantity * fraction, 3) if part < parts - 1 else quantity_left
            value_left = round(value_left - part_value, 2)
            quantity_left = round(quantity_left - part_quantity, 3)
            arrived = arrival + timedelta(days=part * 2) if terms == "advance" else arrival
            declarations.append(dict(zip(SCHEMAS["declarations"], [
                f"CUS{len(declarations) + 1:07d}", company["tin"],
                supplier.replace("Supplier", "Suplier") if mode == "typo" else supplier,
                origin, shipped_product["hs_code"], descriptions[shipped_product["hs_code"]],
                part_quantity, part_value, invoice + "-R" if mode == "invoice" else invoice,
                arrived.isoformat(), "" if mode else payment_id,
            ])))
    # All companies exist before their first payment; shells are younger.
    for index, company in enumerate(companies):
        if company["tin"] in first_payment and index < shell_count:
            company["registration_date"] = (first_payment[company["tin"]] - timedelta(days=rng.randint(7, 90))).isoformat()
    records = {"payments": payments, "declarations": declarations, "companies": companies,
               "reference_prices": references.to_dict("records"), "labels": labels}
    tables = {name: pd.DataFrame(rows, columns=SCHEMAS[name]) for name, rows in records.items()}
    return tables, Counter(cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--payments", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", default="data")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo-prices", action="store_true", help="illustrative fixtures, NOT BACI prices")
    source.add_argument("--baci", type=Path, help="one annual BACI CSV")
    parser.add_argument("--countries", type=Path, help="BACI country-code CSV (required with --baci)")
    parser.add_argument("--products", type=Path, help="product-code CSV from the same BACI HS edition/release")
    args = parser.parse_args()
    if args.payments < 1:
        parser.error("--payments must be at least 1")
    if args.baci and not args.countries:
        parser.error("--baci requires --countries")
    if args.products and not args.baci:
        parser.error("--products requires --baci")
    try:
        references, descriptions = (demo_reference_prices() if args.demo_prices
                                    else baci_reference_prices(args.baci, args.countries, args.products))
        tables, cases = generate_tables(args.payments, args.seed, references, descriptions)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    folder = Path(args.out)
    folder.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(folder / f"{name}.csv", index=False, encoding="utf-8")
        print(f"{name}.csv: {len(table)} rows")
    source_note = ("ILLUSTRATIVE PRICES - not BACI-derived; evaluation covers simulated cases only."
                   if args.demo_prices else f"BACI unit values from {args.baci.name}; country codes: {args.countries.name}.")
    if args.baci:
        source_note += (f" Product descriptions: {args.products.name}." if args.products else
                        " Product descriptions: generic HS placeholders (no dictionary supplied).")
    metadata_folder = Path(__file__).resolve().parent.parent / "docs" / "data_sources"
    metadata_folder.mkdir(parents=True, exist_ok=True)
    (metadata_folder / f"{folder.resolve().name}.txt").write_text(
        f"All companies, payments and declarations are synthetic.\n{source_note}\n"
        f"Seed: {args.seed}; snapshot: {SNAPSHOT}; payments: {args.payments}.\n"
        "Transit times are simulation assumptions. Legitimate delays: 120-338 days.\n"
        "No train/test assignment is generated; evaluation must split by company TIN.\n",
        encoding="utf-8",
    )
    print(source_note)
    print("Cases:", dict(cases))


if __name__ == "__main__":
    main()

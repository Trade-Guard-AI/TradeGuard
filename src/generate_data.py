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
MAX_PAYMENT_USD = 500_000
MAX_SHIPMENT_KG = 50_000
QUANTITY_SCALE = 1_000_000  # Six decimals preserve small, high-value shipments.
MESSY_MODES = ("split", "invoice_ocr", "missing_invoice", "split_alias",
               "reissued", "supplier_typo")
# How shell companies are connected. Each entry is one group of five: what companies 2 to 5
# share with the company before them. "renamed" means the former name is that company's
# current name. Smaller runs use the first entries only. The mix is a team assumption.
SHELL_GROUP_SIZE = 5
SHELL_GROUPS = (
    ("mixed", [("bank_account",), ("address", "directors"), ("previous_names",), ("renamed",)]),
    ("all four", [("address", "directors", "bank_account", "previous_names")] * 4),
    ("account only", [("bank_account",)] * 4),
    ("former name only", [("previous_names",)] * 4),
    ("renamed", [("renamed",)] * 4),
    ("address and director", [("address", "directors")] * 4),
    ("address only", [("address",)] * 4),
    ("director only", [("directors",)] * 4),
)
# Honest companies that share one harmless detail, also assumptions.
SHARED_BUILDING_SHARE, TENANTS_PER_BUILDING = .10, 3
SHARED_DIRECTOR_SHARE, COMPANIES_PER_DIRECTOR = .06, 2
SECOND_DIRECTOR_SHARE = .40
HONEST_FORMER_NAME_SHARE = .10
DETAIL_TYPO_SHARE = .08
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
        ("842611", "Overhead travelling cranes", 8.0),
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


def copy_detail(company, other, item):
    """Give company one of other's details. The shared one goes first in a list."""
    if item == "renamed":
        company["previous_names"].insert(0, other["company_name"])
    elif item in {"directors", "previous_names"}:
        company[item].insert(0, other[item][0])
    else:
        company[item] = other[item]


def typed_detail(value, column, rng):
    """Write one detail the way different clerks would, sometimes with a dropped letter."""
    if column == "bank_account":
        # Only the format varies: a payment to a wrong account number would fail.
        digits = value.removeprefix("LK-")
        return rng.choice([value, value, f"lk {digits}", f"LK {digits[:4]} {digits[4:8]} {digits[8:]}"])
    if rng.random() < DETAIL_TYPO_SHARE:
        position = rng.choice([i for i, char in enumerate(value) if char.isalpha()])
        return value[:position] + value[position + 1:]
    if column == "address":
        styles = [value.upper().replace(",", ""), "No. " + value.replace(" Road", " Rd.")]
    elif column == "directors":
        first, last = value.split()
        styles = [f"{last}, {first}".upper(), f"Mr. {value}"]
    else:
        styles = [value.replace(" Ltd", " Limited").upper(), value.replace(" Ltd", " (Pvt) Ltd")]
    return rng.choice([value, value, *styles])


def make_companies(count, rng, detail_rng, truth=None):
    """500 firms at full size, with 40 shells in eight groups of five.

    detail_rng draws only the details used to link companies, so changing them
    never changes a payment or declaration. truth optionally collects who really
    belongs together, in memory only.
    """
    shell_count = min(40, max(5, round(count * .08)), count)
    companies = []
    for index in range(count):
        shell = index < shell_count
        number = index + 1
        directors = [f"Director {number:04d}"]
        if detail_rng.random() < SECOND_DIRECTOR_SHARE:
            directors.append(f"Director {count + number:04d}")
        has_former_name = shell or detail_rng.random() < HONEST_FORMER_NAME_SHARE
        road = detail_rng.choice(["Trade", "Station", "Harbour", "Market"])
        city = detail_rng.choice(["Colombo", "Kandy", "Galle", "Negombo"])
        companies.append({
            "tin": f"{number:09d}",
            "company_name": f"Importer {number:04d} Ltd",
            "registration_date": (START - timedelta(days=rng.randint(365, 3000))).isoformat(),
            "address": f"{index + 100}, {road} Road, {city}",
            "directors": directors,
            "bank_account": f"LK-{number:012d}",
            "previous_names": [f"Former Imports {number:04d} Ltd"] if has_former_name else [],
        })

    groups = {}  # company index: (group number, how the group is connected)
    for index in range(shell_count):
        group, place = divmod(index, SHELL_GROUP_SIZE)
        name, links = SHELL_GROUPS[group]
        groups[index] = (group + 1, name)
        for item in links[place - 1] if place else ():
            copy_detail(companies[index], companies[index - 1], item)

    # Unrelated honest companies: some share a building, others a director's name, never both.
    honest = detail_rng.sample(range(shell_count, count), count - shell_count)
    tenants = max(TENANTS_PER_BUILDING, round(len(honest) * SHARED_BUILDING_SHARE))
    namesakes = max(COMPANIES_PER_DIRECTOR, round(len(honest) * SHARED_DIRECTOR_SHARE))
    for item, chosen, size in [("address", honest[:tenants], TENANTS_PER_BUILDING),
                               ("directors", honest[tenants:tenants + namesakes], COMPANIES_PER_DIRECTOR)]:
        for place, index in enumerate(chosen):
            if place % size:
                copy_detail(companies[index], companies[chosen[place - 1]], item)

    for index, company in enumerate(companies):
        if truth is not None:
            group, name = groups.get(index, (0, "honest"))
            truth.append({"tin": company["tin"], "group": group, "connected_by": name})
        for column in ["address", "bank_account"]:
            company[column] = typed_detail(company[column], column, detail_rng)
        for column in ["directors", "previous_names"]:
            values = detail_rng.sample(company[column], len(company[column]))  # any order
            company[column] = "; ".join(typed_detail(value, column, detail_rng) for value in values)
    return companies, shell_count


def random_date(rng, earliest, latest):
    return earliest + timedelta(days=rng.randint(0, (latest - earliest).days))


def invoice_error(invoice, rng):
    """Vary OCR, omitted characters and digit transpositions."""
    method = rng.randrange(3)
    if method == 0:
        changed = invoice.replace("0", "O").replace("1", "I")
        if changed != invoice:
            return changed
    positions = [i for i, char in enumerate(invoice) if char.isdigit()]
    position = rng.choice(positions)
    if method == 1:
        return invoice[:position] + invoice[position + 1:]
    if position < len(invoice) - 1 and invoice[position] != invoice[position + 1]:
        return invoice[:position] + invoice[position + 1] + invoice[position] + invoice[position + 2:]
    return invoice[:position] + str((int(invoice[position]) + 1) % 10) + invoice[position + 1:]


def supplier_error(supplier, rng):
    """Introduce different name edits instead of one universal typo."""
    method = rng.randrange(4)
    if method == 0:
        return supplier.replace(" Ltd", " Limited").upper()
    if method == 1:
        words = supplier.removesuffix(" Ltd").split()
        return " ".join(words[1:] + words[:1]) + " Co."
    positions = [i for i, char in enumerate(supplier[:-4]) if char.isalpha()]
    position = rng.choice(positions)
    if method == 2:
        return supplier[:position] + supplier[position + 1:]
    return supplier[:position] + supplier[position + 1] + supplier[position] + supplier[position + 2:]


def shipment_size(unit_price, rng):
    """Choose a bounded budget first, then scale weight to the product price.

    These bounds are simulation assumptions, not observed shipment distributions.
    Use floor rounding to keep the paid amount inside the budget even for gems.
    """
    budget = 10 ** rng.uniform(math.log10(5_000), math.log10(MAX_PAYMENT_USD))
    micro_kg = math.floor(min(MAX_SHIPMENT_KG, budget / unit_price) * QUANTITY_SCALE)
    if micro_kg < 1:
        raise ValueError("Unit price too high for the simulation's quantity precision")
    quantity = micro_kg / QUANTITY_SCALE
    return quantity, round(quantity * unit_price, 2)


def generate_tables(count, seed, references, descriptions, *, truth=None, company_truth=None):
    """Create input tables; optionally collect shipment truth IN MEMORY only.

    truth records are for generator checks, never written into model inputs.
    They avoid deriving the expected matches from deliberately corrupted fields.
    company_truth does the same for the shell group of each company.
    """
    rng = random.Random(seed)
    cases = allocate_cases(count, rng)
    # Reserve two percent of normal payments for honest outstanding orders.
    # Keep both age bands visible in the 50-payment demo.
    normal = [i for i, case in enumerate(cases) if case == "normal"]
    waiting_count = min(max(0, len(normal) - 1), max(2 if count >= 50 else 0, round(count * .02)))
    waiting = rng.sample(normal, waiting_count)
    for i in waiting:
        cases[i] = "waiting"
    older_waits = set(waiting[::2])
    machinery_waits = set(waiting[::2]) - set(waiting[8::10])
    def subset(case, share):
        indices = [i for i, value in enumerate(cases) if value == case]
        return set(rng.sample(indices, max(1, round(len(indices) * share)))) if indices else set()
    recent_phantoms = subset("phantom", .32)
    long_delays = subset("legitimate_delay", .10)
    company_count = min(count, max(20, round(count / 10)))
    companies, shell_count = make_companies(company_count, rng, random.Random(f"companies-{seed}"), company_truth)
    products = references.to_dict("records")
    machinery = [p for p in products if p["hs_code"].startswith(("8425", "8426", "8427", "8428", "8429", "8430"))]
    if machinery_waits and not machinery:
        raise ValueError("Reference selection needs lifting or heavy machinery for older waiting payments")
    # Messiness is independent of fraud, and no label is embedded in any ID.
    arrived_indices = [i for i, case in enumerate(cases) if case not in {"phantom", "open", "waiting"}]
    messy_indices = rng.sample(arrived_indices, round(len(arrived_indices) * .20))
    messy_modes = {index: MESSY_MODES[i % len(MESSY_MODES)]
                   for i, index in enumerate(messy_indices)}
    payments, declarations, labels = [], [], []
    first_payment = {}
    for index, case in enumerate(cases):
        # Shells have genuine business too; fraud is not a company-name shortcut.
        if case == "phantom" and rng.random() < .8:
            company = companies[rng.randrange(shell_count)]
        else:
            company = rng.choice(companies)
        product = rng.choice(machinery if index in machinery_waits else products)
        origin = rng.choice(product["usual_origin_countries"].split(";"))
        transit = TRANSIT_DAYS.get(origin, 45)
        duration = rng.randint(120, 330) if case == "legitimate_delay" else rng.randint(transit, transit + 14)
        if index in long_delays:
            duration = rng.randint(366, 722)  # Split shipments can add eight days.
        if case == "open":
            paid = SNAPSHOT - timedelta(days=rng.randint(0, 5))
        elif case == "phantom":
            paid = (SNAPSHOT - timedelta(days=rng.randint(60, 180)) if index in recent_phantoms
                    else random_date(rng, START, SNAPSHOT - timedelta(days=400)))
        elif case == "waiting":
            age = rng.randint(181, 364) if index in older_waits else rng.randint(60, 180)
            paid = SNAPSHOT - timedelta(days=age)
        else:
            paid = random_date(rng, START, SNAPSHOT - timedelta(days=duration + 14))
        terms = "advance" if case in {"phantom", "open", "waiting", "legitimate_delay"} else rng.choice(["advance", "on_arrival"])
        arrival = paid + timedelta(days=duration)
        if terms == "on_arrival":
            paid = arrival + timedelta(days=rng.randint(0, min(60, (SNAPSHOT - arrival).days)))
        first_payment[company["tin"]] = min(first_payment.get(company["tin"], paid), paid)
        unit_price = rng.uniform(product["low_usd_per_kg"], product["high_usd_per_kg"])
        if case == "overpriced":
            unit_price = product["high_usd_per_kg"] * rng.uniform(3, 6)
        quantity, amount = shipment_size(unit_price, rng)
        payment_id = f"PAY{index + 1:07d}"
        supplier_id = rng.randrange(1, 25)
        brand = ("Meridian Trading", "Harbour Exports", "Summit Goods", "Orchard Trading")[supplier_id % 4]
        supplier = f"{origin} {brand} {supplier_id:02d} Ltd"
        # Short business-style references can resemble other invoices; a TIN is
        # still necessary, and the invoice alone is not an artificial unique key.
        sequence = rng.randint(1, 999)
        invoice = rng.choice([f"INV/{paid.year}/{sequence:04d}",
                              f"PI-{paid.year % 100:02d}-{sequence:04d}",
                              f"{supplier_id:02d}-{sequence:04d}"])
        payments.append(dict(zip(SCHEMAS["payments"], [
            payment_id, company["tin"], supplier, origin, f"{origin}-{supplier_id:03d}",
            amount, paid.isoformat(), terms, invoice, descriptions[product["hs_code"]], product["hs_code"],
        ])))
        labels.append(dict(zip(SCHEMAS["labels"], [
            payment_id, case if case in FRAUD_TYPES else "none",
            case in {"legitimate_delay", "waiting"}, case == "open",
        ])))
        if case in {"phantom", "open", "waiting"}:
            continue
        mode = messy_modes.get(index)
        # About 1.2 declarations per payment overall. Five-part shipments are
        # still one messy payment, rather than five independent payments.
        parts = 5 if mode in {"split", "split_alias"} else 1
        # Unequal consignments rather than five identical copies. Integer
        # micro-kilograms preserve totals for tiny high-value shipments too.
        total_units = round(quantity * QUANTITY_SCALE)
        parts = min(parts, total_units)
        cuts = sorted(rng.sample(range(1, total_units), parts - 1))
        boundaries = [0] + cuts + [total_units]
        quantities = [(boundaries[i + 1] - boundaries[i]) / QUANTITY_SCALE for i in range(parts)]
        value = round(amount * rng.uniform(.2, .45), 2) if case == "undervalued" else amount
        shipped_product = rng.choice([p for p in products if p["hs_code"] != product["hs_code"]]) if case == "wrong_goods" else product
        value_left = value
        for part, part_quantity in enumerate(quantities):
            fraction = part_quantity / quantity
            part_value = round(value * fraction, 2) if part < parts - 1 else value_left
            value_left = round(value_left - part_value, 2)
            arrived = arrival + timedelta(days=part * 2) if terms == "advance" else arrival
            declared_supplier, declared_invoice = supplier, invoice
            payment_ref = payment_id if rng.random() < .35 else ""
            if mode:
                payment_ref = "" if part % 2 == 0 else payment_id[-4:]
                declared_supplier = supplier_error(supplier, rng)
                if mode == "invoice_ocr":
                    declared_invoice = invoice_error(invoice, rng)
                elif mode == "missing_invoice":
                    declared_invoice = ""
                elif mode == "reissued":
                    declared_invoice = f"RE/{paid.year}/{rng.randint(1000, 9999)}"
                elif mode in {"split", "split_alias"}:
                    declared_invoice = (f"DN-{rng.randint(100, 9999)}-{part + 1}"
                                        if mode == "split" else invoice_error(invoice, rng))
            cusdec_id = f"CUS{len(declarations) + 1:07d}"
            declarations.append(dict(zip(SCHEMAS["declarations"], [
                cusdec_id, company["tin"], declared_supplier,
                origin, shipped_product["hs_code"], descriptions[shipped_product["hs_code"]],
                part_quantity, part_value, declared_invoice, arrived.isoformat(), payment_ref,
            ])))
            if truth is not None:
                truth.append({"payment_id": payment_id, "cusdec_id": cusdec_id,
                              "messy_mode": mode or "clean"})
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
        "Simulated timing includes outstanding honest orders and some arrivals 366-730 days after payment.\n"
        "Shipment assumptions: USD 5,000-500,000 target budgets, at most 50,000 kg, six-decimal weights.\n"
        "Messiness includes OCR, missing/reissued invoices, name edits and unequal split consignments.\n"
        "No train/test assignment is generated; evaluation must split by company TIN.\n",
        encoding="utf-8",
    )
    print(source_note)
    print("Cases:", dict(cases))


if __name__ == "__main__":
    main()

"""Small made-up tables for testing rank.py and evaluate.py (Role 3).

This is only a stand-in for tests. The project's real synthetic data comes from
src/generate_data.py, so never quote results measured on these tables.
"""

import numpy as np
import pandas as pd

SNAPSHOT = pd.Timestamp("2026-12-01")
TRANSIT_DAYS = {"China": 30, "India": 12, "Germany": 45}
HIGH_PRICE = {"851713": 200.0, "520812": 10.0, "870323": 15.0}
CASES = ["normal", "delay", "phantom", "undervalued", "wrong_goods", "overpriced", "open"]
SHARES = [0.76, 0.06, 0.05, 0.04, 0.03, 0.03, 0.03]


def make_tables(payment_count=600, seed=1):
    """Return every input table, plus matches, flags and company_links, as text tables."""
    rng = np.random.default_rng(seed)
    company_count = max(payment_count // 10, 20)
    shell_count = max(company_count // 10, 4)
    tins = [f"{i:09d}" for i in range(1, company_count + 1)]
    shells, honest = tins[:shell_count], tins[shell_count:]

    companies = [
        {
            "tin": tin,
            "company_name": f"Company {tin}",
            "registration_date": "2023-11-01" if tin in shells else "2015-05-01",
            "address": "1 Shared Lane" if tin in shells else f"{tin} Main Street",
            "directors": f"Director {tin}",
            "bank_account": f"LK{tin}",
            "previous_names": "",
        }
        for tin in tins
    ]
    links = [
        {
            "tin": tin,
            "cluster_id": "G1",
            "cluster_size": shell_count,
            "linked_flagged_count": shell_count - 1,
            "link_reasons": "shared_address",
        }
        for tin in shells
    ]

    payments, declarations, labels, matches, flags = [], [], [], [], []
    for i in range(payment_count):
        # The first payments cover every case, so none is ever missing.
        case = CASES[i % 7] if i < 42 else rng.choice(CASES, p=SHARES)
        # Most phantoms come from shell companies, and shells do a little real trade too.
        from_shell = rng.random() < (0.8 if case == "phantom" else 0.03)
        payment_id = f"P{i:05d}"
        country = str(rng.choice(list(TRANSIT_DAYS)))
        hs_code = str(rng.choice(list(HIGH_PRICE)))
        amount = float(rng.integers(5_000, 200_000))
        days_ago = int(rng.integers(0, 10) if case == "open" else rng.integers(100, 1000))
        paid_on = SNAPSHOT - pd.Timedelta(days=days_ago)
        payments.append(
            {
                "payment_id": payment_id,
                "importer_tin": str(rng.choice(shells if from_shell else honest)),
                "supplier_name": f"Supplier {rng.integers(1, 500)} {country}",
                "supplier_country": country,
                "supplier_account": f"AC{i}",
                "amount_usd": amount,
                "payment_date": paid_on.strftime("%Y-%m-%d"),
                "payment_terms": "advance",
                "invoice_no": f"INV-{rng.integers(100_000, 999_999)}",
                "goods_description": f"Goods {hs_code}",
                "hs_code": hs_code,
            }
        )
        is_fraud = case in ["phantom", "undervalued", "wrong_goods", "overpriced"]
        labels.append(
            {
                "payment_id": payment_id,
                "fraud_type": case if is_fraud else "none",
                "is_legitimate_delay": case == "delay",
                "is_open": case == "open",
            }
        )

        wait = TRANSIT_DAYS[country] + int(rng.integers(-5, 15))
        if case == "delay":
            wait += int(rng.integers(60, 200))
        if case in ["phantom", "open"] or wait > days_ago:
            if case != "open":
                flags.append({"payment_id": payment_id, "flag_type": "no_arrival"})
            continue

        declared = amount * rng.uniform(0.9, 1.05)
        price = HIGH_PRICE[hs_code] * rng.uniform(0.5, 0.95)
        declared_hs_code = hs_code
        if case == "undervalued":
            declared = amount * rng.uniform(0.2, 0.5)
        if case == "overpriced":
            price = HIGH_PRICE[hs_code] * rng.uniform(1.8, 4)
        if case == "wrong_goods":
            declared_hs_code = "252329"
        declarations.append(
            {
                "cusdec_id": f"C{i:05d}",
                "importer_tin": payments[-1]["importer_tin"],
                "supplier_name": payments[-1]["supplier_name"],
                "origin_country": country,
                "hs_code": declared_hs_code,
                "goods_description": f"Goods {declared_hs_code}",
                "quantity_kg": round(amount / price, 1),
                "declared_value_usd": round(declared, 2),
                "invoice_no": payments[-1]["invoice_no"],
                "arrival_date": (paid_on + pd.Timedelta(days=wait)).strftime("%Y-%m-%d"),
                "payment_ref": "",
            }
        )
        matches.append(
            {
                "payment_id": payment_id,
                "cusdec_id": f"C{i:05d}",
                "match_score": 1.0,
                "match_method": "tin_exact",
            }
        )
        # Like a real rule, the flag misses some cases.
        if is_fraud and rng.random() < 0.9:
            flags.append({"payment_id": payment_id, "flag_type": case})

    prices = [
        {
            "hs_code": hs_code,
            "median_usd_per_kg": high * 0.7,
            "low_usd_per_kg": high * 0.4,
            "high_usd_per_kg": high,
            "usual_origin_countries": "China",
        }
        for hs_code, high in HIGH_PRICE.items()
    ]
    flags = [{**flag, "days_since_payment": 0, "detail": ""} for flag in flags]
    tables = {
        "payments": payments,
        "declarations": declarations,
        "companies": companies,
        "reference_prices": prices,
        "labels": labels,
        "matches": matches,
        "flags": flags,
        "company_links": links,
    }
    return {name: pd.DataFrame(rows).astype(str) for name, rows in tables.items()}


def save_tables(tables, folder):
    """Write the input tables to folder/in and the intermediate tables to folder/out."""
    for name, table in tables.items():
        part = "out" if name in ["matches", "flags", "company_links"] else "in"
        (folder / part).mkdir(parents=True, exist_ok=True)
        table.to_csv(folder / part / f"{name}.csv", index=False)

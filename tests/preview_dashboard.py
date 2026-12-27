"""Open the dashboard before every module exists (Role 5). For looking only, not for results.

Works in a temporary folder and never touches data/ or outputs/. It generates demo payments, runs
the real match.py, flags.py, rank.py and explain.py, and uses STAND-INS for what is not built yet:
no_arrival flags and company links. rank.py learns from those too, so its scores are not final either.
The dashboard shows a notice while stand-ins are in use.
Delete this file once run_pipeline.py runs all six modules.

Run from the repo root:  python tests/preview_dashboard.py
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd

SRC = Path(__file__).resolve().parent.parent / "src"
SNAPSHOT_DATE = pd.Timestamp("2026-12-01")
CONSUMER_GOODS = ("8415", "8418", "8450", "8471")


def waiting_limit(payment):
    """Days before no_arrival, as the team agreed in chat on 2026-12-26."""
    if payment["payment_terms"] == "on_arrival":
        return 30
    machinery = payment["hs_code"].startswith("84") and not payment["hs_code"].startswith(CONSUMER_GOODS)
    return 365 if machinery else 90


def add_stand_ins(folder):
    """Write the outputs that flags.py (no_arrival) and network.py will write later."""
    def read(name):
        return pd.read_csv(folder / f"{name}.csv", dtype=str, keep_default_na=False)

    payments, companies, flags, matches = read("payments"), read("companies"), read("flags"), read("matches")
    payments["days"] = (SNAPSHOT_DATE - pd.to_datetime(payments["payment_date"])).dt.days

    if "no_arrival" not in set(flags["flag_type"]):
        waiting = payments[~payments["payment_id"].isin(matches["payment_id"])]
        late = waiting[[row["days"] > waiting_limit(row) for row in waiting.to_dict("records")]]
        flags = pd.concat([flags, pd.DataFrame({
            "payment_id": late["payment_id"], "flag_type": "no_arrival",
            "days_since_payment": late["days"], "detail": "Stand-in"})])
        flags.to_csv(folder / "flags.csv", index=False)

    # Companies at the same address form a group.
    flagged_tins = set(payments.loc[payments["payment_id"].isin(flags["payment_id"]), "importer_tin"])
    links = companies[["tin"]].copy()
    links["cluster_id"] = companies.groupby("address").ngroup()
    groups = links.groupby("cluster_id")["tin"]
    links["cluster_size"] = groups.transform("size")
    links["linked_flagged_count"] = groups.transform(lambda tins: tins.isin(flagged_tins).sum())
    links["link_reasons"] = [
        "shared_address;shared_director;shared_account;renamed" if size > 1 else ""
        for size in links["cluster_size"]]
    links.to_csv(folder / "company_links.csv", index=False)


def main():
    parser = argparse.ArgumentParser(description="Open the dashboard with stand-in data")
    parser.add_argument("--payments", default="5000", help="how many demo payments to generate")
    parser.add_argument("--build-only", metavar="FOLDER", help="write the files there and do not open the dashboard")
    args = parser.parse_args()

    folder = Path(args.build_only or tempfile.mkdtemp(prefix="tradeguard_preview_")).resolve()
    folders = ["--input", str(folder), "--outputs", str(folder)]

    def run(script, *options):
        subprocess.run([sys.executable, str(SRC / script), *options], check=True)

    run("generate_data.py", "--payments", args.payments, "--out", str(folder), "--demo-prices")
    if not args.build_only:  # the generator also wrote a note about this temporary data; remove it
        (SRC.parent / "docs" / "data_sources" / f"{folder.name}.txt").unlink(missing_ok=True)
    run("match.py", *folders)
    run("flags.py", *folders)
    add_stand_ins(folder)
    run("rank.py", *folders)
    run("explain.py", *folders)
    if not args.build_only:
        subprocess.run([sys.executable, "-m", "streamlit", "run", str(SRC / "app.py"), "--", *folders, "--preview"])


if __name__ == "__main__":
    main()

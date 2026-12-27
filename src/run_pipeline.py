"""Run every TradeGuard module in order (Role 4).

Each module runs as its own process with the same --input and --outputs folders.
- A module that does not exist yet is skipped, and so is any module that needs its output.
- If a module fails, or writes the wrong columns, the pipeline stops with exit code 1.
- With --generate N, new data for N payments is written to data/ first, replacing what is there.
  generate_data.py also writes a note on the prices and seed to docs/data_sources/data.txt.
  It uses illustrative demo prices unless the three BACI files are given (see docs/DATA.md).
- With --llm, flags.py asks a language model for the note on wrong_goods flags (see llm_check.py).
  Off by default. It never changes which payments are flagged.

Run from the repo root:
  python src/run_pipeline.py --input samples
  python src/run_pipeline.py --input samples --llm
  python src/run_pipeline.py --generate 5000 --seed 42
  python src/run_pipeline.py --generate 5000 --baci TRADE.csv --countries COUNTRIES.csv --products PRODUCTS.csv
"""

import argparse
import csv
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent
DATA_FOLDER = "data"  # --generate always puts its tables here, so it can never replace samples/
DEFAULT_SEED = 42

# In run order: script, earlier outputs it needs, and each file it writes with that
# file's exact columns. Needs and columns are copied from CLAUDE.md sections 3 and 5.
STEPS = [
    ("match.py", [],
     {"matches.csv": ["payment_id", "cusdec_id", "match_score", "match_method"]}),
    ("flags.py", ["matches.csv"],
     {"flags.csv": ["payment_id", "flag_type", "days_since_payment", "detail"]}),
    ("network.py", ["flags.csv"],
     {"company_links.csv": ["tin", "cluster_id", "cluster_size", "linked_flagged_count", "link_reasons"]}),
    ("rank.py", ["matches.csv", "flags.csv", "company_links.csv"],
     {"scores.csv": ["payment_id", "risk_score", "rank"]}),
    ("explain.py", ["scores.csv", "flags.csv", "company_links.csv"],
     {"alerts.csv": ["payment_id", "importer_tin", "amount_usd", "risk_score", "rank", "reason"]}),
    ("evaluate.py", ["matches.csv", "flags.csv", "scores.csv"],
     {"results.csv": ["method", "precision", "recall", "false_positive_rate"],
      "results_by_type.csv": ["case", "payments", "ours", "baseline_180_days", "baseline_no_match", "flags_only"]}),
]


def modified_time(path):
    """When a file was last written, or None if it does not exist."""
    return path.stat().st_mtime_ns if path.exists() else None


def check_output(path, expected):
    """Return the number of data rows; raise ValueError if the columns are wrong."""
    with open(path, newline="", encoding="utf-8") as file:
        rows = csv.reader(file)
        found = next(rows, [])
        if found != expected:
            missing = [name for name in expected if name not in found]
            extra = [name for name in found if name not in expected]
            raise ValueError(
                f"{path.name} does not match CLAUDE.md sections 3 and 5\n"
                f"  expected: {', '.join(expected)}\n"
                f"  found:    {', '.join(found) or '(empty file)'}\n"
                f"  missing:  {', '.join(missing) or 'none'}\n"
                f"  extra:    {', '.join(extra) or 'none'}"
                + ("" if missing or extra else "\n  The names are right but the order is wrong.")
            )
        return sum(1 for _ in rows)


def run_step(script, outputs, input_folder, output_folder, options=()):
    """Run one module and check every file it writes.

    Returns the row count of each file; raises ValueError on failure.
    """
    before = {name: modified_time(output_folder / name) for name in outputs}
    command = [sys.executable, str(SRC / script),
               "--input", str(input_folder), "--outputs", str(output_folder), *options]
    exit_code = subprocess.run(command).returncode
    if exit_code != 0:
        raise ValueError(f"{script} failed with exit code {exit_code}; see its error above")
    # An old file from an earlier run must not pass as this run's result.
    for name in outputs:
        if modified_time(output_folder / name) == before[name]:
            raise ValueError(f"{script} finished but did not write {output_folder / name}")
    return {name: check_output(output_folder / name, columns) for name, columns in outputs.items()}


def generate_data(payments, seed, baci_files):
    """Write new input tables to data/. Returns which prices were used; raises ValueError on failure.

    baci_files is empty for demo prices, or {"baci": path, "countries": path, "products": path}.
    """
    command = [sys.executable, str(SRC / "generate_data.py"),
               "--payments", str(payments), "--seed", str(seed), "--out", DATA_FOLDER]
    if baci_files:
        for name, path in baci_files.items():
            command += [f"--{name}", str(path)]
        prices = f"real BACI trade prices from {baci_files['baci'].name}"
    else:
        command.append("--demo-prices")
        prices = "DEMO prices: illustrative, not real BACI prices"

    print(f"Generating {payments} payments in {DATA_FOLDER}/ with seed {seed}")
    print(f"Prices used: {prices}", flush=True)
    exit_code = subprocess.run(command).returncode
    if exit_code != 0:
        raise ValueError(f"generate_data.py failed with exit code {exit_code}; see its error above")
    return prices


def run_pipeline(input_folder, output_folder, llm=False):
    """Run every step in order. Returns True unless a module failed. llm is passed to flags.py only."""
    summary = []
    written = set()
    modules_run = 0
    failed = False
    for number, (script, needs, outputs) in enumerate(STEPS, start=1):
        print(f"\n[{number}/{len(STEPS)}] {script}", flush=True)
        not_written = [name for name in needs if name not in written]
        if not (SRC / script).exists():
            result = f"SKIPPED: src/{script} does not exist yet"
        elif not_written:
            result = f"SKIPPED: needs {', '.join(not_written)}, not written in this run"
        else:
            try:
                options = ["--llm"] if llm and script == "flags.py" else []
                counts = run_step(script, outputs, input_folder, output_folder, options)
                written.update(outputs)
                modules_run += 1
                files = "; ".join(f"{name}, {rows} rows" for name, rows in counts.items())
                result = f"OK: {files}, columns correct"
            except ValueError as error:
                print(f"ERROR: {error}", flush=True)
                result = "FAILED: pipeline stopped here"
                failed = True
        print(result, flush=True)
        summary.append((script, result))
        if failed:
            break

    print("\nSummary")
    for script, result in summary:
        print(f"  {script:<12} {result}")
    if not failed:
        print(f"{modules_run} of {len(STEPS)} modules ran.")
        # Skipped steps leave files from earlier runs behind; say so.
        old = [name for _, _, outputs in STEPS for name in outputs
               if name not in written and (output_folder / name).exists()]
        if old:
            print(f"Warning: from an earlier run, not this one: {', '.join(old)}")
    return not failed


def read_arguments():
    parser = argparse.ArgumentParser(description="Run every TradeGuard module in order")
    parser.add_argument("--input", default=DATA_FOLDER, help="folder with the input CSVs")
    parser.add_argument("--outputs", default="outputs", help="folder for the output CSVs")
    parser.add_argument("--generate", type=int, metavar="N",
                        help="first replace data/ with new data for N payments; "
                             "also writes docs/data_sources/data.txt")
    parser.add_argument("--seed", type=int, help=f"with --generate: random seed (default {DEFAULT_SEED})")
    parser.add_argument("--baci", type=Path, help="with --generate: annual BACI trade CSV, for real prices")
    parser.add_argument("--countries", type=Path, help="with --baci: BACI country-code CSV")
    parser.add_argument("--products", type=Path, help="with --baci: BACI product-code CSV")
    parser.add_argument("--llm", action="store_true",
                        help="let a language model write the note on wrong_goods flags; sends goods "
                             "descriptions and HS codes to Groq, so never use it on real records without permission")
    args = parser.parse_args()

    # Stop on a wrong combination instead of silently ignoring an option.
    baci_files = {name: getattr(args, name) for name in ["baci", "countries", "products"]
                  if getattr(args, name) is not None}
    if args.generate is None:
        if args.seed is not None or baci_files:
            parser.error("--seed, --baci, --countries and --products only work with --generate")
    else:
        if args.generate < 1:
            parser.error("--generate needs at least 1 payment")
        if Path(args.input) != Path(DATA_FOLDER):
            parser.error(f"--generate always puts its tables in {DATA_FOLDER}/, so do not combine it with --input")
        if len(baci_files) not in (0, 3):
            parser.error("real prices need all three files: --baci, --countries and --products")
        missing = [str(path) for path in baci_files.values() if not path.is_file()]
        if missing:
            parser.error(f"BACI file not found: {', '.join(missing)}. docs/DATA.md says where to get it; "
                         "leave out the three BACI options to use demo prices")
    return args, baci_files


def main():
    args, baci_files = read_arguments()
    prices = None
    if args.generate is not None:
        seed = DEFAULT_SEED if args.seed is None else args.seed
        try:
            prices = generate_data(args.generate, seed, baci_files)
        except ValueError as error:
            print(f"ERROR: {error}\nThe pipeline did not run.", flush=True)
            sys.exit(1)
    succeeded = run_pipeline(Path(args.input), Path(args.outputs), args.llm)
    if prices:
        print(f"Prices used: {prices}")
    if not succeeded:
        sys.exit(1)


if __name__ == "__main__":
    main()

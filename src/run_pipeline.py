"""Run every TradeGuard module in order (Role 4).

Each module runs as its own process with the same --input and --outputs folders.
- A module that does not exist yet is skipped, and so is any module that needs its output.
- If a module fails, or writes the wrong columns, the pipeline stops with exit code 1.

Run from the repo root:  python src/run_pipeline.py --input samples
"""

import argparse
import csv
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent

# In run order: script, earlier outputs it needs, file it writes, and that
# file's exact columns. Needs and columns are copied from CLAUDE.md sections 3 and 5.
STEPS = [
    ("match.py", [], "matches.csv",
     ["payment_id", "cusdec_id", "match_score", "match_method"]),
    ("flags.py", ["matches.csv"], "flags.csv",
     ["payment_id", "flag_type", "days_since_payment", "detail"]),
    ("network.py", ["flags.csv"], "company_links.csv",
     ["tin", "cluster_id", "cluster_size", "linked_flagged_count", "link_reasons"]),
    ("rank.py", ["flags.csv", "company_links.csv"], "scores.csv",
     ["payment_id", "risk_score", "rank"]),
    ("explain.py", ["scores.csv", "flags.csv", "company_links.csv"], "alerts.csv",
     ["payment_id", "importer_tin", "amount_usd", "risk_score", "rank", "reason"]),
    ("evaluate.py", ["matches.csv", "scores.csv"], "results.csv",
     ["method", "precision", "recall", "false_positive_rate"]),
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
                f"{path.name} does not match CLAUDE.md section 3\n"
                f"  expected: {', '.join(expected)}\n"
                f"  found:    {', '.join(found) or '(empty file)'}\n"
                f"  missing:  {', '.join(missing) or 'none'}\n"
                f"  extra:    {', '.join(extra) or 'none'}"
                + ("" if missing or extra else "\n  The names are right but the order is wrong.")
            )
        return sum(1 for _ in rows)


def run_step(script, output, columns, input_folder, output_folder):
    """Run one module and check its output. Returns the row count; raises ValueError on failure."""
    path = output_folder / output
    before = modified_time(path)
    command = [sys.executable, str(SRC / script),
               "--input", str(input_folder), "--outputs", str(output_folder)]
    exit_code = subprocess.run(command).returncode
    if exit_code != 0:
        raise ValueError(f"{script} failed with exit code {exit_code}; see its error above")
    # An old file from an earlier run must not pass as this run's result.
    if modified_time(path) == before:
        raise ValueError(f"{script} finished but did not write {path}")
    return check_output(path, columns)


def run_pipeline(input_folder, output_folder):
    """Run every step in order. Returns True unless a module failed."""
    summary = []
    written = set()
    failed = False
    for number, (script, needs, output, columns) in enumerate(STEPS, start=1):
        print(f"\n[{number}/{len(STEPS)}] {script}", flush=True)
        not_written = [name for name in needs if name not in written]
        if not (SRC / script).exists():
            result = f"SKIPPED: src/{script} does not exist yet"
        elif not_written:
            result = f"SKIPPED: needs {', '.join(not_written)}, not written in this run"
        else:
            try:
                rows = run_step(script, output, columns, input_folder, output_folder)
                written.add(output)
                result = f"OK: {output}, {rows} rows, columns correct"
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
        print(f"{len(written)} of {len(STEPS)} modules ran.")
        # Skipped steps leave files from earlier runs behind; say so.
        old = [output for _, _, output, _ in STEPS
               if output not in written and (output_folder / output).exists()]
        if old:
            print(f"Warning: from an earlier run, not this one: {', '.join(old)}")
    return not failed


def main():
    parser = argparse.ArgumentParser(description="Run every TradeGuard module in order")
    parser.add_argument("--input", default="data", help="folder with the input CSVs")
    parser.add_argument("--outputs", default="outputs", help="folder for the output CSVs")
    args = parser.parse_args()
    if not run_pipeline(Path(args.input), Path(args.outputs)):
        sys.exit(1)


if __name__ == "__main__":
    main()

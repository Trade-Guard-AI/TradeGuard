"""Tests for src/run_pipeline.py. Run from the repo root:  python -m pytest

Fake modules are written to a temporary folder, so no real module or data is used.
Only the last test runs the real generate_data.py, as a copy in that folder.
"""

import csv
import shutil
import sys
from pathlib import Path

import pytest

REAL_SRC = Path(__file__).parent.parent / "src"
sys.path.insert(0, str(REAL_SRC))
import run_pipeline

# A fake module that writes each given file with its header and one data row.
FAKE_MODULE = """
import argparse
from pathlib import Path
parser = argparse.ArgumentParser()
parser.add_argument("--input")
parser.add_argument("--outputs")
args = parser.parse_args()
for name, columns in {outputs}.items():
    (Path(args.outputs) / name).write_text(",".join(columns) + "\\nrow\\n")
"""


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """A temporary src/ holding a working fake of every module, and an empty outputs/."""
    src, outputs = tmp_path / "src", tmp_path / "outputs"
    src.mkdir()
    outputs.mkdir()
    for script, _, written in run_pipeline.STEPS:
        write_module(src, script, written)
    monkeypatch.setattr(run_pipeline, "SRC", src)
    monkeypatch.setattr(
        sys, "argv", ["run_pipeline.py", "--input", str(tmp_path), "--outputs", str(outputs)]
    )
    return src, outputs


def write_module(src, script, written):
    """written: {file name: its columns}"""
    (src / script).write_text(FAKE_MODULE.format(outputs=written))


def assert_stops_at_flags(outputs):
    """The run exits with code 1 and nothing after flags.py runs."""
    with pytest.raises(SystemExit) as stop:
        run_pipeline.main()
    assert stop.value.code == 1
    assert (outputs / "matches.csv").exists()
    assert not (outputs / "company_links.csv").exists()


def test_all_modules_run(folders, capsys):
    run_pipeline.main()
    assert "6 of 6 modules ran." in capsys.readouterr().out


def test_missing_module_is_skipped(folders, capsys):
    src, outputs = folders
    (src / "evaluate.py").unlink()
    run_pipeline.main()  # no SystemExit: a skip is not a failure
    printed = capsys.readouterr().out
    assert "SKIPPED: src/evaluate.py does not exist yet" in printed
    assert "5 of 6 modules ran." in printed


def test_module_needing_a_skipped_output_is_skipped(folders, capsys):
    src, outputs = folders
    (src / "network.py").unlink()
    # A file left from an earlier run must not count as this run's output.
    (outputs / "company_links.csv").write_text("old\n")
    run_pipeline.main()
    printed = capsys.readouterr().out
    assert "SKIPPED: needs company_links.csv, not written in this run" in printed
    assert "from an earlier run, not this one: company_links.csv" in printed
    assert (outputs / "flags.csv").exists()
    assert not (outputs / "scores.csv").exists()  # rank.py exists but did not run


def test_failing_module_stops_the_run(folders, capsys):
    src, outputs = folders
    (src / "flags.py").write_text("raise RuntimeError('broken')")
    assert_stops_at_flags(outputs)
    assert "flags.py failed with exit code 1" in capsys.readouterr().out


@pytest.mark.parametrize("columns, message", [
    (["payment_id", "flag_type", "detail"], "missing:  days_since_payment"),
    (["payment_id", "flag_type", "days_since_payment", "detail", "notes"], "extra:    notes"),
    (["flag_type", "payment_id", "days_since_payment", "detail"], "the order is wrong"),
])
def test_wrong_columns_stop_the_run(folders, capsys, columns, message):
    src, outputs = folders
    write_module(src, "flags.py", {"flags.csv": columns})
    assert_stops_at_flags(outputs)
    assert message in capsys.readouterr().out


@pytest.mark.parametrize("old_file", [False, True])
def test_module_that_writes_nothing_stops_the_run(folders, capsys, old_file):
    src, outputs = folders
    if old_file:  # a correct-looking file from an earlier run must not hide the problem
        (outputs / "flags.csv").write_text("payment_id,flag_type,days_since_payment,detail\n")
    (src / "flags.py").write_text("pass")
    assert_stops_at_flags(outputs)
    assert "flags.py finished but did not write" in capsys.readouterr().out


RESULTS = {"results.csv": ["method", "precision", "recall", "false_positive_rate"]}
BY_TYPE = ["case", "payments", "ours", "baseline_180_days", "baseline_no_match", "flags_only"]


def test_both_evaluation_files_are_checked(folders, capsys):
    run_pipeline.main()
    assert "OK: results.csv, 1 rows; results_by_type.csv, 1 rows, columns correct" in capsys.readouterr().out


@pytest.mark.parametrize("written, message", [
    ({**RESULTS, "results_by_type.csv": BY_TYPE[:-1]}, "missing:  flags_only"),
    (RESULTS, "evaluate.py finished but did not write"),
])
def test_bad_results_by_type_stops_the_run(folders, capsys, written, message):
    src, outputs = folders
    (outputs / "results_by_type.csv").write_text(",".join(BY_TYPE) + "\n")  # from an earlier run
    write_module(src, "evaluate.py", written)
    with pytest.raises(SystemExit) as stop:
        run_pipeline.main()
    assert stop.value.code == 1
    printed = capsys.readouterr().out
    assert message in printed
    assert "results_by_type.csv" in printed


@pytest.mark.parametrize("script, needs", [
    ("rank.py", {"matches.csv", "flags.csv", "company_links.csv"}),
    ("evaluate.py", {"matches.csv", "flags.csv", "scores.csv"}),
])
def test_steps_list_every_earlier_output_they_read(script, needs):
    assert {name: set(files) for name, files, _ in run_pipeline.STEPS}[script] == needs


# --- --generate ---

# A fake generator that only records the options it was given.
FAKE_GENERATOR = """
import sys
from pathlib import Path
folder = Path(sys.argv[sys.argv.index("--out") + 1])
folder.mkdir(exist_ok=True)
(folder / "options.txt").write_text(" ".join(sys.argv[1:]))
"""


@pytest.fixture
def generate(folders, tmp_path, monkeypatch):
    """Returns a function that runs the pipeline with the given options, inside tmp_path."""
    src, outputs = folders
    (src / "generate_data.py").write_text(FAKE_GENERATOR)
    monkeypatch.chdir(tmp_path)  # data/ is created here, not in the repo

    def run(*options):
        monkeypatch.setattr(sys, "argv", ["run_pipeline.py", "--outputs", str(outputs), *options])
        run_pipeline.main()
    return run


@pytest.mark.parametrize("options, seed", [([], 42), (["--seed", "7"], 7), (["--seed", "0"], 0)])
def test_generate_uses_demo_prices_by_default(generate, tmp_path, capfd, options, seed):
    generate("--generate", "20", *options)
    assert (tmp_path / "data" / "options.txt").read_text() == (
        f"--payments 20 --seed {seed} --out data --demo-prices")
    printed = capfd.readouterr().out
    assert printed.count("Prices used: DEMO prices: illustrative, not real BACI prices") == 2  # start and end
    assert "6 of 6 modules ran." in printed


def test_generate_with_baci_files(generate, tmp_path, capfd):
    for name in ["trade", "countries", "products"]:
        (tmp_path / f"{name}.csv").write_text("")
    generate("--generate", "20", "--baci", "trade.csv", "--countries", "countries.csv", "--products", "products.csv")
    assert (tmp_path / "data" / "options.txt").read_text().endswith(
        "--baci trade.csv --countries countries.csv --products products.csv")
    printed = capfd.readouterr().out
    assert "Prices used: real BACI trade prices from trade.csv" in printed
    assert "DEMO" not in printed


@pytest.mark.parametrize("options, message", [
    (["--generate", "20", "--baci", "a.csv", "--countries", "b.csv", "--products", "c.csv"], "BACI file not found"),
    (["--generate", "20", "--baci", "a.csv"], "need all three files"),
    (["--generate", "20", "--input", "samples"], "always puts its tables in data/"),
    (["--generate", "0"], "at least 1 payment"),
    (["--seed", "7"], "only work with --generate"),
    (["--baci", "a.csv"], "only work with --generate"),
])
def test_wrong_options_stop_before_anything_runs(generate, tmp_path, capsys, options, message):
    with pytest.raises(SystemExit) as stop:
        generate(*options)
    assert stop.value.code == 2
    assert message in capsys.readouterr().err
    assert not (tmp_path / "data").exists()
    assert not (tmp_path / "outputs" / "matches.csv").exists()


def test_failed_generation_stops_the_run(generate, folders, capsys):
    src, outputs = folders
    (src / "generate_data.py").write_text("raise RuntimeError('broken')")
    with pytest.raises(SystemExit) as stop:
        generate("--generate", "20")
    assert stop.value.code == 1
    assert "The pipeline did not run." in capsys.readouterr().out
    assert not (outputs / "matches.csv").exists()


def test_real_generator_accepts_our_options(generate, folders, tmp_path):
    src, _ = folders
    shutil.copy(REAL_SRC / "generate_data.py", src)
    generate("--generate", "20", "--seed", "7")
    with open(tmp_path / "data" / "payments.csv", newline="", encoding="utf-8") as file:
        assert len(list(csv.DictReader(file))) == 20
    for name in ["declarations", "companies", "reference_prices", "labels"]:
        assert (tmp_path / "data" / f"{name}.csv").exists()


# --- --llm ---

# A fake flags.py that also records the options it was given.
RECORD_OPTIONS = """
import sys
from pathlib import Path
Path(__file__).with_name("options.txt").write_text(" ".join(sys.argv[1:]))
sys.argv = [option for option in sys.argv if option != "--llm"]
"""


@pytest.mark.parametrize("llm", [False, True])
def test_llm_is_passed_to_flags_only(folders, monkeypatch, capsys, llm):
    src, _ = folders
    fake_flags = src / "flags.py"
    fake_flags.write_text(RECORD_OPTIONS + fake_flags.read_text())
    monkeypatch.setattr(sys, "argv", sys.argv + ["--llm"] * llm)
    run_pipeline.main()  # every other fake module would fail on an unknown option
    assert ("--llm" in (src / "options.txt").read_text().split()) == llm
    assert "6 of 6 modules ran." in capsys.readouterr().out

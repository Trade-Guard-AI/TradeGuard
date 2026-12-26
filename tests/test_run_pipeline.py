"""Tests for src/run_pipeline.py. Run from the repo root:  python -m pytest

Fake modules are written to a temporary folder, so no real module or data is used.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import run_pipeline

# A fake module that writes one output file with the given header and one data row.
FAKE_MODULE = """
import argparse
from pathlib import Path
parser = argparse.ArgumentParser()
parser.add_argument("--input")
parser.add_argument("--outputs")
args = parser.parse_args()
(Path(args.outputs) / "{output}").write_text("{header}\\nrow\\n")
"""


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """A temporary src/ holding a working fake of every module, and an empty outputs/."""
    src, outputs = tmp_path / "src", tmp_path / "outputs"
    src.mkdir()
    outputs.mkdir()
    for script, _, output, columns in run_pipeline.STEPS:
        write_module(src, script, output, columns)
    monkeypatch.setattr(run_pipeline, "SRC", src)
    monkeypatch.setattr(
        sys, "argv", ["run_pipeline.py", "--input", str(tmp_path), "--outputs", str(outputs)]
    )
    return src, outputs


def write_module(src, script, output, columns):
    (src / script).write_text(FAKE_MODULE.format(output=output, header=",".join(columns)))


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
    write_module(src, "flags.py", "flags.csv", columns)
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

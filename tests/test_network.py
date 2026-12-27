"""Tests for src/network.py. Run from the repo root:  python -m pytest

Every table is built here in memory; no data files are needed.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import network

OFFICE = "45 Galle Road, Colombo 3"
DIRECTOR = "Nimal Perera"


def company(number, **changes):
    """A company that shares nothing with the others; pass a column name to change its value."""
    row = {"tin": f"{number:09d}", "company_name": f"Importer {number} Ltd", "registration_date": "2024-01-01",
           "address": f"{number} Station Road, Kandy", "directors": f"Person{number} Silva",
           "bank_account": f"LK-9{number:07d}", "previous_names": ""}
    return {**row, **changes}


def run(companies, flagged=()):
    """flagged: (company number, flag type) pairs, one flagged payment each."""
    payments = pd.DataFrame([(f"P{i}", f"{number:09d}") for i, (number, _) in enumerate(flagged)],
                            columns=["payment_id", "importer_tin"])
    flags = pd.DataFrame([(f"P{i}", flag) for i, (_, flag) in enumerate(flagged)],
                         columns=["payment_id", "flag_type"])
    return network.find_links(pd.DataFrame(companies), payments, flags)


def clusters(result):
    """The linked companies as lists of company numbers."""
    linked = result[result["cluster_size"] > 1]
    return [[int(tin) for tin in group["tin"]] for _, group in linked.groupby("cluster_id")]


def linked(first, second):
    return clusters(run([company(1, **first), company(2, **second)])) == [[1, 2]]


def same_place(a, b):
    """With a shared director, the two companies are linked only if the addresses match."""
    return linked({"address": a, "directors": DIRECTOR}, {"address": b, "directors": DIRECTOR})


# --- link types ---

@pytest.mark.parametrize("shared, reasons", [
    ({"bank_account": "LK-000000000123"}, "shared_account"),
    ({"previous_names": "Old Imports Ltd"}, "renamed"),
    ({"address": OFFICE, "directors": DIRECTOR}, "shared_address;shared_director"),
    ({"address": OFFICE, "directors": DIRECTOR, "bank_account": "LK-000000000123", "previous_names": "Old Imports"},
     "shared_address;shared_director;shared_account;renamed"),
])
def test_link_types(shared, reasons):
    result = run([company(1, **shared), company(2, **shared), company(3)])
    assert clusters(result) == [[1, 2]]
    assert list(result["link_reasons"]) == [reasons, reasons, ""]


@pytest.mark.parametrize("shared", [{"address": OFFICE}, {"directors": DIRECTOR}])
def test_one_weak_item_does_not_link(shared):
    result = run([company(1, **shared), company(2, **shared)])
    assert clusters(result) == []
    assert list(result["link_reasons"]) == ["", ""]


def test_previous_name_is_another_companys_current_name():
    result = run([company(1, company_name="Lanka Star Imports (Pvt) Ltd"),
                  company(2, previous_names="First Name Ltd; LANKA STAR IMPORTS LIMITED")])
    assert clusters(result) == [[1, 2]]
    assert list(result["link_reasons"]) == ["renamed", "renamed"]


def test_company_that_kept_its_own_name_is_not_linked_to_itself():
    assert clusters(run([company(1, previous_names="Importer 1 Ltd"), company(2)])) == []


# --- messy data ---

@pytest.mark.parametrize("a, b, same", [
    ("12/A Temple Road, Kandy", "12A Temple Rd., Kandy", True),
    ("12/3 Main Street, Galle", "3/12 Main Street, Galle", False),
    ("8 Sea Street, Negombo", "8 New Sea Street, Negombo", False),
    ("8 Sea Street, Negombo", "8 Tea Street, Negombo", False),
    ("Unit 1, Trade Centre, Colombo", "UNIT 01 TRADE CENTER COLMBO", True),
    ("3rd Floor, 45 Galle Road", "Level 3, 45 Galle Rd", True),
    ("Unit 1, Trade Centre, Colombo", "Unit 2, Trade Centre, Colombo", False),
    ("Colombo", "Colombo", False),  # no number: too vague
])
def test_addresses(a, b, same):
    assert same_place(a, b) == same


@pytest.mark.parametrize("a, b, same", [
    ("Nimal Perera", "PERERA, NIMAL", True),
    ("Kamal Dias; Nimal Perera", "Mr. Nimal  Perera;Ruwan Silva", True),  # several in one field
    ("Kamal Dias; Nimal Perera", "Kamal Perera; Nimal Dias", False),  # names are not mixed up
    ("N. Perera", "Nimal Perera", False),
    ("Perera", "Perera", False),  # one word: too common
])
def test_directors(a, b, same):
    assert linked({"address": OFFICE, "directors": a}, {"address": OFFICE, "directors": b}) == same


@pytest.mark.parametrize("value", ["", " ", "N/A", "none", "-", "Unknown"])
def test_blanks_and_placeholders_do_not_link(value):
    blank = {column: value for column in ["address", "directors", "bank_account", "previous_names"]}
    assert not linked(blank, blank)


def test_placeholder_account_does_not_link():
    assert not linked({"bank_account": "0000000000"}, {"bank_account": "0000000000"})


def test_accounts_ignore_punctuation_but_keep_leading_zeros():
    assert linked({"bank_account": "LK-0012345678"}, {"bank_account": "lk 0012345678"})
    assert not linked({"bank_account": "0012345678"}, {"bank_account": "12345678"})


# --- groups ---

def test_shared_building_does_not_group_its_tenants():
    tenants = [company(i, address=OFFICE) for i in range(1, 21)]
    assert clusters(run(tenants)) == []


def test_links_form_chains():
    result = run([company(1, bank_account="LK-111222333"),
                  company(2, bank_account="LK-111222333", previous_names="Old Imports"),
                  company(3, previous_names="Old Imports")])
    assert clusters(result) == [[1, 2, 3]]
    assert list(result["link_reasons"]) == ["shared_account", "shared_account;renamed", "renamed"]


def two_groups(size, **changes):
    """Two groups at one address, each sharing an account, with one director in common."""
    rows = [company(i, address=OFFICE, bank_account=f"LK-55566{(i - 1) // size}") for i in range(1, 2 * size + 1)]
    for number in (1, size + 1):
        rows[number - 1].update({"directors": DIRECTOR, **changes})
    return rows


def test_weak_links_do_not_join_two_strong_groups():
    result = run(two_groups(3))
    assert clusters(result) == [[1, 2, 3], [4, 5, 6]]
    assert "shared_director" not in "".join(result["link_reasons"])


def test_weak_links_may_join_small_groups():
    assert clusters(run(two_groups(2))) == [[1, 2, 3, 4]]


def test_one_strong_link_joins_two_groups():
    assert clusters(run(two_groups(3, previous_names="Old Imports"))) == [[1, 2, 3, 4, 5, 6]]


# --- output ---

def test_count_excludes_the_company_itself_and_other_flag_types():
    group = [company(i, bank_account="LK-111222333") for i in (1, 2, 3)]
    result = run(group + [company(4)], flagged=[
        (1, "no_arrival"), (1, "no_arrival"), (2, "undervalued"), (2, "wrong_goods"), (3, "overpriced"),
        (4, "no_arrival")])
    assert list(result["linked_flagged_count"]) == [0, 1, 1, 0]


def test_every_company_gets_a_row_and_clusters_are_numbered_by_lowest_tin():
    result = run([company(5, bank_account="LK-111222333"), company(1), company(2, bank_account="LK-777888999"),
                  company(3, bank_account="LK-777888999"), company(4, bank_account="LK-111222333")])
    assert list(result.columns) == ["tin", "cluster_id", "cluster_size", "linked_flagged_count", "link_reasons"]
    assert list(result["tin"]) == [f"{n:09d}" for n in (5, 1, 2, 3, 4)]
    assert list(result["cluster_id"]) == ["C002", "", "C001", "C001", "C002"]
    assert list(result["cluster_size"]) == [2, 1, 2, 2, 2]


@pytest.mark.parametrize("flagged, count", [(True, 1), (False, 0)])
def test_main_writes_csv_without_labels(tmp_path, monkeypatch, flagged, count):
    # There is no labels.csv here, so reading it would fail. Without flags, flags.csv has only a header.
    pd.DataFrame([company(1, bank_account="0012345678"), company(2, bank_account="0012345678")]).to_csv(
        tmp_path / "companies.csv", index=False)
    pd.DataFrame({"payment_id": ["P1"], "importer_tin": ["000000001"]}).to_csv(tmp_path / "payments.csv", index=False)
    pd.DataFrame([("P1", "no_arrival", 100, "")] if flagged else [],
                 columns=["payment_id", "flag_type", "days_since_payment", "detail"]).to_csv(
        tmp_path / "flags.csv", index=False)
    monkeypatch.setattr(sys, "argv", ["network.py", "--input", str(tmp_path), "--outputs", str(tmp_path)])
    network.main()
    lines = (tmp_path / "company_links.csv").read_text(encoding="utf-8").splitlines()
    assert lines == ["tin,cluster_id,cluster_size,linked_flagged_count,link_reasons",
                     "000000001,C001,2,0,shared_account", f"000000002,C001,2,{count},shared_account"]

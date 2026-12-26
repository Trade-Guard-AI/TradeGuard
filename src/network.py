"""Group companies that look secretly connected (Role 4).

Reads companies.csv, payments.csv and flags.csv; writes company_links.csv, one row per company.
Two companies are linked when they share one strong item (a bank account or a previous name),
or both weak items (an address and a director). An address or a name alone is not enough:
unrelated firms share buildings, and unrelated people share names.
Connected companies form a cluster.

Run from the repo root, after flags.py:  python src/network.py --input samples
"""

import argparse
import re
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import networkx as nx
import pandas as pd
from rapidfuzz import fuzz

# All cutoffs and word lists are team choices.
STRONG_REASONS = {"shared_account", "renamed"}  # one of these links two companies
MIN_WEAK_REASONS = 2  # otherwise this many are needed: shared_address and shared_director
MIN_STRONG_GROUP = 3  # weak links may not join groups that each have this many strongly linked companies
SIMILAR_WORD = 90  # 0 to 100; address words at or above this are the same word with a typo
MIN_DIRECTOR_WORDS = 2  # a single name such as "Perera" is too common to compare
MIN_ACCOUNT_DIGITS = 6
COUNTED_FLAG = "no_arrival"  # the only flag type counted in linked_flagged_count

NAME_SEPARATOR = ";"  # between several directors or previous names in one field
REASON_SEPARATOR = ";"
REASON_ORDER = ["shared_address", "shared_director", "shared_account", "renamed"]

BLANK_VALUES = {"", "na", "n a", "none", "nil", "unknown", "not available", "tbc"}
ADDRESS_SHORT_FORMS = {
    "rd": "road", "st": "street", "ave": "avenue", "av": "avenue", "ln": "lane", "pl": "place",
    "mw": "mawatha", "bldg": "building", "ctr": "centre", "center": "centre",
    "flr": "floor", "fl": "floor", "level": "floor", "apt": "unit", "suite": "unit",
}
IGNORED_ADDRESS_WORDS = {"no", "unit"}
IGNORED_COMPANY_WORDS = {"ltd", "limited", "pvt", "private", "plc", "co", "company"}
IGNORED_TITLES = {"mr", "mrs", "ms", "miss", "dr"}

OUTPUT_COLUMNS = ["tin", "cluster_id", "cluster_size", "linked_flagged_count", "link_reasons"]


# --- cleaning: each function returns None when there is nothing usable to compare ---

def split_words(text):
    """Lower-case words without punctuation. Empty for blanks and placeholders such as N/A."""
    text = text.lower().replace("&", " and ").replace("'", "")
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    return [] if " ".join(words) in BLANK_VALUES else words


def clean_address(text):
    """Return (numbers in their order, other words sorted)."""
    text = re.sub(r"(\d+)(st|nd|rd|th)\b", r"\1", text.lower())  # 3rd floor -> 3 floor
    text = re.sub(r"(\d+)[\s/-]*([a-z])\b", r"\1\2", text)  # 12/A, 12-A and 12 A -> 12a
    words = [ADDRESS_SHORT_FORMS.get(word, word) for word in split_words(text)]
    numbers = tuple(word.lstrip("0") or "0" for word in words if word[0].isdigit())
    others = tuple(sorted(word for word in words
                          if not word[0].isdigit() and word not in IGNORED_ADDRESS_WORDS))
    # Without a number, "Colombo" alone would connect half the city.
    return (numbers, others) if numbers and others else None


def same_address(a, b):
    """Numbers must be identical; every other word may have a small typo."""
    return a[0] == b[0] and len(a[1]) == len(b[1]) and all(
        fuzz.ratio(x, y) >= SIMILAR_WORD for x, y in zip(a[1], b[1]))


def clean_director(text):
    """Word order is ignored, so 'PERERA, NIMAL' equals 'Mr Nimal Perera'."""
    words = sorted(word for word in split_words(text) if word not in IGNORED_TITLES)
    return " ".join(words) if len(words) >= MIN_DIRECTOR_WORDS else None


def clean_company_name(text):
    return " ".join(word for word in split_words(text) if word not in IGNORED_COMPANY_WORDS) or None


def clean_account(text):
    account = re.sub(r"[^A-Z0-9]", "", text.upper())
    digits = re.sub(r"\D", "", account)
    # All the same digit, such as 000000, is a placeholder.
    return account if len(digits) >= MIN_ACCOUNT_DIGITS and len(set(digits)) > 1 else None


def clean_list(text, clean):
    """Clean every name in a field that can hold several."""
    return {clean(part) for part in text.split(NAME_SEPARATOR)} - {None}


# --- links ---

def pairs_sharing(values):
    """Every pair of companies with a value in common. values: {tin: set of cleaned values}."""
    holders = defaultdict(set)
    for tin, items in values.items():
        for item in items:
            holders[item].add(tin)
    return {pair for tins in holders.values() for pair in combinations(sorted(tins), 2)}


def find_shared_items(companies):
    """Return {(tin, tin): set of reasons} for every pair sharing anything, linked or not."""
    tins = list(companies["tin"])
    accounts = {tin: {clean_account(text)} - {None} for tin, text in zip(tins, companies["bank_account"])}
    directors = {tin: clean_list(text, clean_director) for tin, text in zip(tins, companies["directors"])}
    previous = {tin: clean_list(text, clean_company_name) for tin, text in zip(tins, companies["previous_names"])}
    current = {tin: clean_company_name(text) for tin, text in zip(tins, companies["company_name"])}

    renamed = pairs_sharing(previous)
    holders = defaultdict(set)
    for tin, name in current.items():
        holders[name].add(tin)
    for tin, names in previous.items():
        for name in names:  # another company now uses this company's old name
            renamed |= {tuple(sorted((tin, other))) for other in holders.get(name, ()) if other != tin}

    # Only addresses with the same numbers can match, so compare within those.
    by_numbers = defaultdict(list)
    for tin, text in zip(tins, companies["address"]):
        address = clean_address(text)
        if address:
            by_numbers[address[0]].append((tin, address))
    addresses = {tuple(sorted((a[0], b[0]))) for group in by_numbers.values()
                 for a, b in combinations(group, 2) if same_address(a[1], b[1])}

    shared = defaultdict(set)
    for reason, pairs in [("shared_address", addresses), ("shared_director", pairs_sharing(directors)),
                          ("shared_account", pairs_sharing(accounts)), ("renamed", renamed)]:
        for pair in pairs:
            shared[pair].add(reason)
    return shared


def build_graph(companies):
    """Companies as nodes, accepted links as edges with their reasons."""
    graph = nx.Graph()
    graph.add_nodes_from(companies["tin"])
    for pair, reasons in find_shared_items(companies).items():
        strong = bool(reasons & STRONG_REASONS)
        if strong or len(reasons) >= MIN_WEAK_REASONS:
            graph.add_edge(*pair, reasons=reasons, strong=strong)

    # Weak links must not join two strongly linked groups: drop them from such a cluster.
    for cluster in list(nx.connected_components(graph)):
        links = list(graph.subgraph(cluster).edges(data="strong"))
        strong_only = nx.Graph([(a, b) for a, b, strong in links if strong])
        groups = [group for group in nx.connected_components(strong_only) if len(group) >= MIN_STRONG_GROUP]
        if len(groups) > 1:
            graph.remove_edges_from([(a, b) for a, b, strong in links if not strong])
    return graph


def find_links(companies, payments, flags):
    """Return the company_links table: one row per company, linked or not."""
    counted = flags.loc[flags["flag_type"] == COUNTED_FLAG, "payment_id"]
    flagged = set(payments.loc[payments["payment_id"].isin(counted), "importer_tin"])

    graph = build_graph(companies)
    clusters = sorted((c for c in nx.connected_components(graph) if len(c) > 1), key=min)
    cluster_of = {tin: (f"C{number:03d}", cluster)
                  for number, cluster in enumerate(clusters, start=1) for tin in cluster}

    rows = []
    for tin in companies["tin"]:
        cluster_id, cluster = cluster_of.get(tin, ("", {tin}))
        reasons = {reason for _, _, link in graph.edges(tin, data="reasons") for reason in link}
        rows.append((tin, cluster_id, len(cluster), len((cluster & flagged) - {tin}),
                     REASON_SEPARATOR.join(reason for reason in REASON_ORDER if reason in reasons)))
    return pd.DataFrame(rows, columns=OUTPUT_COLUMNS)


def read_table(path):
    """Read a CSV as text, so TINs and account numbers keep leading zeros."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def main():
    parser = argparse.ArgumentParser(description="Group companies that look secretly connected")
    parser.add_argument("--input", default="data", help="folder with the input CSVs")
    parser.add_argument("--outputs", default="outputs", help="folder with flags.csv, and for company_links.csv")
    args = parser.parse_args()

    input_folder, output_folder = Path(args.input), Path(args.outputs)
    links = find_links(read_table(input_folder / "companies.csv"),
                       read_table(input_folder / "payments.csv"),
                       read_table(output_folder / "flags.csv"))
    links.to_csv(output_folder / "company_links.csv", index=False, encoding="utf-8")

    linked = links[links["cluster_size"] > 1]
    print(f"Companies linked: {len(linked)} of {len(links)}, in {linked['cluster_id'].nunique()} cluster(s)")


if __name__ == "__main__":
    main()

"""Measure how many planted shell companies network.py finds, without reading labels.csv.

Run from the repo root:  python tests/check_generated_links.py
Writes docs/data_sources/links_check.txt. The true groups are collected in memory by
the generator. Company details do not depend on prices, so no BACI files are needed.
This is a diagnostic, not a test that expects every group to be found.
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
import generate_data as generator
import network

SEEDS = [7, 42, 101, 102, 103]  # the seeds behind paper section 5a
LINK_COLUMNS = ['tin', 'company_name', 'address', 'directors', 'bank_account', 'previous_names']


def generate(payments, seed):
    """Return the companies and {tin: (true group number, how it is connected)}; group 0 is honest."""
    truth = []
    tables, _ = generator.generate_tables(payments, seed, *generator.demo_reference_prices(), company_truth=truth)
    return tables['companies'], {row['tin']: (row['group'], row['connected_by']) for row in truth}


def measure(companies, truth):
    """Count per kind of group: shell companies, those linked to a true partner, groups, complete groups."""
    clusters = [c for c in nx.connected_components(network.build_graph(companies)) if len(c) > 1]
    cluster_of = {tin: number for number, cluster in enumerate(clusters) for tin in cluster}
    members = defaultdict(list)
    for tin, group in truth.items():
        members[group].append(tin)
    counts = defaultdict(Counter)
    for (group, kind), tins in members.items():
        if group == 0:
            counts['honest'].update(companies=len(tins), linked=sum(tin in cluster_of for tin in tins))
            continue
        together = Counter(cluster_of[tin] for tin in tins if tin in cluster_of)
        counts[kind].update(companies=len(tins), linked=sum(n for n in together.values() if n > 1),
                            groups=1, complete=int(max(together.values(), default=0) == len(tins)))
    counts['mixed-up clusters']['clusters'] = sum(len({truth[tin][0] for tin in c}) > 1 for c in clusters)
    return counts


def main():
    lines = ['Linked-company diagnostic (network.py on generated companies)',
             'True groups recorded in memory by the generator; labels.csv is not read.',
             'Linked: shell companies placed in a cluster with at least one true partner.',
             'Complete: groups whose five companies all ended up in one cluster.',
             'This is a synthetic diagnostic, not real-world accuracy.', '']
    sample, _ = generate(50, 42)
    saved = pd.read_csv(ROOT / 'samples' / 'companies.csv', dtype=str, keep_default_na=False)
    pd.testing.assert_frame_equal(saved[LINK_COLUMNS], sample[LINK_COLUMNS])

    total = defaultdict(Counter)
    lines.append('Per seed, 5,000 payments and 500 companies:')
    for seed in SEEDS:
        counts = measure(*generate(5000, seed))
        shells = sum((counts[kind] for kind, _ in generator.SHELL_GROUPS), Counter())
        lines.append(f"  seed {seed}: {shells['linked']}/{shells['companies']} shell companies linked; "
                     f"{shells['complete']}/{shells['groups']} groups complete; "
                     f"{counts['honest']['linked']}/{counts['honest']['companies']} honest companies linked")
        for kind, values in counts.items():
            total[kind].update(values)
    lines += ['', f'By kind of group, {len(SEEDS)} seeds together:']
    for kind, _ in generator.SHELL_GROUPS:
        row = total[kind]
        lines.append(f"  {kind}: {row['linked']}/{row['companies']} companies linked; "
                     f"{row['complete']}/{row['groups']} groups complete")
    shells = sum((total[kind] for kind, _ in generator.SHELL_GROUPS), Counter())
    lines += [f"  all shell companies: {shells['linked']}/{shells['companies']} linked "
              f"({shells['linked'] / shells['companies']:.1%}); {shells['complete']}/{shells['groups']} groups complete",
              f"  honest companies linked: {total['honest']['linked']}/{total['honest']['companies']}",
              f"  clusters that mix different true groups: {total['mixed-up clusters']['clusters']}"]
    text = '\n'.join(lines) + '\n'
    print(text)
    (ROOT / 'docs' / 'data_sources' / 'links_check.txt').write_text(text, encoding='utf-8')


if __name__ == '__main__':
    main()

"""Reproduce the seed-42 sample/full matching diagnostic without reading labels.csv.

Run from the repo root with --baci, --countries and --products pointing to the
same source files used for samples/ and data/. This is a diagnostic, not a
test requiring perfect matcher recovery; it records misses and false matches.
"""
import argparse
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
import generate_data as generator
import match

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--baci', type=Path, required=True)
parser.add_argument('--countries', type=Path, required=True)
parser.add_argument('--products', type=Path, required=True)
args = parser.parse_args()
references, descriptions = generator.baci_reference_prices(
    args.baci, args.countries, args.products,
)
lines = ['Matching diagnostic after generator review',
         f'Source: {args.baci.name}; seed: 42.',
         'Expected links recorded in memory before corruption; labels.csv is not read.',
         'Recovery is correct declaration-payment pairs / expected pairs.',
         'This is a synthetic matching diagnostic, not real-world fraud accuracy.', '']
for folder, count in [('samples', 50), ('data', 5000)]:
    truth = []
    tables, cases = generator.generate_tables(count, 42, references, descriptions, truth=truth)
    for name in ['payments', 'declarations']:
        saved = pd.read_csv(Path(folder) / f'{name}.csv', dtype=str, keep_default_na=False)
        numeric = ['amount_usd'] if name == 'payments' else ['quantity_kg', 'declared_value_usd']
        for column in numeric:
            saved[column] = pd.to_numeric(saved[column])
        pd.testing.assert_frame_equal(saved, tables[name], check_dtype=False, rtol=1e-12, atol=1e-9)
    payments, declarations = tables['payments'], tables['declarations']
    found = match.find_matches(payments, declarations)
    if folder == 'samples':
        Path('outputs').mkdir(exist_ok=True)
        found.to_csv('outputs/matches.csv', index=False)
    candidates = match.find_candidates(payments, declarations)
    exact = candidates.loc[(candidates.invoice_no_pay.map(match.clean_code) ==
                            candidates.invoice_no_dec.map(match.clean_code)) & candidates.invoice_no_dec.ne('')]
    expected = {(row['payment_id'], row['cusdec_id']) for row in truth}
    groups = {group: {(row['payment_id'], row['cusdec_id']) for row in truth
                      if (row['messy_mode'] == 'clean') == (group == 'clean')}
              for group in ['clean', 'messy']}
    groups['all'] = expected
    lines.append(f'{folder}: {len(payments)} payments; {len(declarations)} declarations')
    ages = (pd.Timestamp(generator.SNAPSHOT) - pd.to_datetime(payments.payment_date)).dt.days
    labels = tables['labels'].set_index('payment_id').loc[payments.payment_id]
    honest = set(labels.index[labels.fraud_type.eq('none') & ~labels.is_open])
    phantom = set(labels.index[labels.fraud_type.eq('phantom')])
    old = set(payments.loc[ages > 180, 'payment_id'])
    for name, arrived in [('known arrivals', {p for p, _ in expected}),
                          ('matcher output', set(found.payment_id))]:
        flagged = old - arrived
        lines.append(f'180-day rule ({name}): {len(flagged & phantom)}/{len(phantom)} phantoms; '
                     f'{len(flagged & honest)} honest alerts (open window excluded)')
    lines.append(f'Maximum payment USD {payments.amount_usd.max():,.2f}; maximum declaration weight kg {declarations.quantity_kg.max():,.6f}')
    diamond_ids = payments.loc[payments.hs_code == '710239', 'payment_id']
    diamond_weights = declarations.merge(pd.DataFrame(truth), on='cusdec_id').groupby('payment_id').quantity_kg.sum()
    arrived_diamonds = diamond_weights.index.intersection(diamond_ids)
    if len(arrived_diamonds):
        lines.append(f'Maximum diamond shipment weight kg {diamond_weights.loc[arrived_diamonds].max():.6f}')
    for method, frame in [('exact_TIN_invoice', exact), ('current_matcher', found)]:
        actual = set(zip(frame.payment_id, frame.cusdec_id))
        lines.append(f'{method}: incorrect assignments {len(actual - expected)}')
        for group, links in groups.items():
            correct = len(actual & links)
            lines.append(f'  {group}: {correct}/{len(links)} correct ({correct / len(links):.1%}); missing {len(links - actual)}')
    lines.append('')
text = '\n'.join(lines) + '\n'
print(text)
Path('docs/data_sources/matching_check.txt').write_text(text, encoding='utf-8')

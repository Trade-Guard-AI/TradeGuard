# Role 2: generating data

All companies, payments and declarations are synthetic. Current sample and full
datasets use real trade reference unit values, origin countries and official
product descriptions from CEPII BACI HS22 V202601, trade year 2024. The downloaded
release was successfully tested locally after the initial illustrative-price
prototype. Explicit `--demo-prices` mode remains available for offline development.
Every run writes source documentation under
`docs/data_sources/<output-folder-name>.txt`.
CSV values do not contain synthetic-data markers. The disclosure and price
provenance are kept in documentation rather than in the input data folders.
Results measure performance on planted cases and do not establish accuracy on
real transactions. BACI annual unit values are broad references, not verified
prices for individual shipments or historically available quotes for each payment.

## Current BACI commands (PowerShell, from the repo root)

```powershell
$baciFolder = 'C:\Users\Sathya\Desktop\BACI_HS22_V202601'
.\.venv\Scripts\python.exe src/generate_data.py --payments 50 --seed 42 --out samples --baci "$baciFolder/BACI_HS22_Y2024_V202601.csv" --countries "$baciFolder/country_codes_V202601.csv" --products "$baciFolder/product_codes_HS22_V202601.csv"
.\.venv\Scripts\python.exe src/generate_data.py --payments 5000 --seed 42 --out data --baci "$baciFolder/BACI_HS22_Y2024_V202601.csv" --countries "$baciFolder/country_codes_V202601.csv" --products "$baciFolder/product_codes_HS22_V202601.csv"
.\.venv\Scripts\python.exe src/match.py --input samples
.\.venv\Scripts\python.exe -m pytest -q --basetemp=.venv/pytest-temp
.\.venv\Scripts\python.exe tests/check_generated_matches.py --baci "$baciFolder/BACI_HS22_Y2024_V202601.csv" --countries "$baciFolder/country_codes_V202601.csv" --products "$baciFolder/product_codes_HS22_V202601.csv"
```

There are exactly N payments and N evaluation labels. Related declaration and
company tables have their own row counts; forcing each to 50 rows would break
relationships. For N >= 7, every case is included, so small-sample percentages
differ slightly from the full-run targets. The same seed and source reproduce
the same CSVs. Labels are written by the generator and read only by evaluation;
generator tests check the labels in memory, without reading `labels.csv`.

## Reference preparation

The source files come from one downloaded CEPII release. Keep raw files outside
the repository; only the selected reference table and generated samples belong
in version control. This avoids committing the large annual source CSVs.

Obtain one annual BACI trade CSV and the country/product-code CSVs from the same CEPII
release: https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37
For offline development without the download, use explicitly illustrative prices:

```powershell
.\.venv\Scripts\python.exe src/generate_data.py --payments 50 --out .venv/demo-sample --demo-prices
```

Expected BACI columns: `t,i,j,k,v,q`. Expected country columns:
`country_code,country_name`. Expected product columns: `code,description`.
Use the same HS edition/release for trade and product files; the loader cannot
infer edition compatibility from the numeric codes alone.
The loader keeps Sri Lankan imports (`j=144`),
ignores missing/nonpositive values and quantities, and selects up to 40 products
by import value, each with at least three supplier countries. At least 30
eligible products are required. It rejects pooled annual files.

BACI values are thousands of USD and quantities are tonnes; their ratio `v/q`
is USD per kg. The reference median and 10th/90th percentiles come from
partner-level unit values, and the three highest-value origins are retained.
These are broad product reference values, not exact shipment market prices.
Initial BACI processing scans the annual CSV and can take much longer than
synthetic record generation. The importer is tested with artificial input and
the downloaded 2024 file from HS22 V202601, yielding 40 reference products.

`--products` loads the official descriptions, preserving leading-zero HS codes
and CSV-quoted punctuation. Missing/blank descriptions and duplicate product
codes fail explicitly. Omitting `--products` is supported for compatibility but
produces generic `Goods under HS XXXXXX` descriptions; current datasets include
the official names.

## Timing and integration

- Snapshot: 2026-12-01. Arrived declarations never lie beyond this date.
- Transit times are simulation assumptions. Delays are 120-338 days including
  split shipments, within the existing matcher's 365-day limit.
- `on_arrival` payments are dated on arrival. Open payments are advance payments
  made in the last five days, with no declaration yet; they are not fraud.
- Full-size runs produce 500 firms, including 40 shells in eight linked groups.
- Company-level 70/30 train/test splitting belongs to ranking/evaluation; this
  script does not add a split column to the frozen input schema.
- `run_pipeline.py` does not exist yet, so full pipeline verification is pending
  Role 4's implementation. The generator and existing matcher can run separately.

## Shipment sizes and messy records

The original uniform 1,000-20,000 kg range was unsuitable for high-value products
and produced an approximately USD 49 billion diamond payment. The generator now
draws a log-uniform USD 5,000-500,000 target budget and derives weight from the
paid unit price, with a 50,000 kg maximum. Weight is floored to six decimal places
to preserve small high-value consignments and stay within the budget. The weight
cap can reduce the final payment below USD 5,000. These bounds are simulation
choices, not empirical estimates. Overpriced cases use an elevated price but
still respect the payment cap; the price anomaly is retained.

About 20% of payments with arriving goods receive a messy mode, independently
of fraud type. Modes cover varied OCR/omission/transposition errors, absent or
replacement invoices, supplier-name changes, and unequal five-part shipments
whose invoices can be replaced by delivery-note references. Missing/partial
payment references accompany these cases. Clean records can lack payment
references too. Supplier accounts are consistent with supplier identifiers.
Invoices use short business formats and can resemble other invoices; they are
not global random keys. More than 20% of declaration rows can be messy because
one payment can cover several consignments.

The generator optionally collects exact payment-to-declaration links in memory
before corruption. Tests and the diagnostic use these links, rather than
reconstructing truth from invoices. These links and messy-mode labels are never
exported to the model's input CSVs. `labels.csv` remains evaluation-only.

## Remaining work

1. Coordinate delay/transit assumptions with Roles 1 and 4.
2. Run the integrated pipeline once available, then commit reviewed samples.

Real-world detection validation still needs authorized bank/customs records.

## Verification of the current BACI datasets

- Sample: 50 payments, 58 declarations, 20 companies, 40 reference products and
  50 evaluation labels. All seven case types appear.
- Full run: 5,000 payments, 5,956 declarations, 500 companies, 40 reference
  products and 5,000 evaluation labels.
- Official product descriptions verified for every payment and declaration in
  both datasets, with no generic HS placeholders.
- Earlier perfect-recovery results applied to the easier dataset and are
  superseded by the revised diagnostic below. This diagnostic uses recorded
  in-memory truth and does not read `labels.csv`.
- Generator/matcher regression suite: 30 tests pass. Full pipeline verification
  remains pending because `src/run_pipeline.py` is not present.

| Data | Method | Correct links / expected | Recovery | Incorrect assignments |
| --- | --- | --- | --- | --- |
| Sample | Exact TIN + normalized invoice | 38 / 58 | 65.5% | 0 |
| Sample | Current matcher | 46 / 58 | 79.3% | 0 |
| Full | Exact TIN + normalized invoice | 3,949 / 5,956 | 66.3% | 2 |
| Full | Current matcher | 5,036 / 5,956 | 84.6% | 1 |

Both methods use the same TIN/date candidate filters. Correctness requires the
right payment/declaration pair, not merely any match. Current matcher recovery
on messy declarations alone is 9/21 (42.9%) in the sample and 1,276/2,196 (58.1%)
in full data; clean declarations are all correctly matched. Full details are in
`docs/data_sources/matching_check.txt`. These are seed-42 simulation diagnostics,
not real-world performance claims or fraud classification results. The generator
was not adjusted to force a perfect matcher result; Role 1's module is unchanged.

Maximum observed payments: USD 437,649.83 sample and USD 499,766.14 full.
Maximum diamond shipment weights (summing consignments per payment): 0.260528 kg
sample and 0.366514 kg full.

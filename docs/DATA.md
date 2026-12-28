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
- Transit times are simulation assumptions. The matcher accepts arrivals up to 730 days after payment.
- `on_arrival` payments are dated 0–60 days after arrival and capped at the snapshot. Open payments are advance payments
  made in the last five days, with no declaration yet; they are not fraud.
- Full-size runs produce 500 firms, including 40 shells in eight linked groups.
- Company-level 70/15/15 train/test splitting belongs to ranking/evaluation; this
  script does not add a split column to the frozen input schema.
- Run the integrated pipeline on samples before each push.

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

## Company details and links (issue 13)

Shell companies come in groups of five. Each group is connected in a different
way, listed in `SHELL_GROUPS` in `generate_data.py`:

| Group | What each company shares with the one before it |
| --- | --- |
| 1 mixed | Bank account, then address and director, then a former name, then a rename |
| 2 all four | Address, director, bank account and former name |
| 3 account only | Bank account |
| 4 former name only | A former name |
| 5 renamed | Its former name is the current name of the company before it |
| 6 address and director | Both |
| 7 address only | Address |
| 8 director only | One director |

Smaller runs use the first groups only, so the 50-payment sample has group 1.

- Several directors or previous names in one field are separated by `;`.
  About 40% of all companies have a second director.
- Each detail is typed in one of several styles, such as `100, Trade Road, Kandy`
  or `100 TRADE ROAD KANDY`. About 8% of addresses and names lose one letter.
  Account numbers change only in format.
- About 10% of honest companies share a building in threes, and about 6% share
  a director's name in pairs; never both. About 10% have a former name of their own.

These shares are team assumptions, not measurements of real companies. Company
details use their own random numbers, so changing them never changes payments,
declarations or labels. The true groups are kept in memory only
(`company_truth`), never in a CSV.

`python tests/check_generated_links.py` measures how many shell companies
`network.py` finds and writes `docs/data_sources/links_check.txt`. It needs no BACI files.

## Remaining work

No open tasks. The paper figures were measured on this data on 2026-12-28. If the data changes, regenerate `data/`
with the full BACI command above and measure them again.

Known limit (issue 15): older phantoms are at least 400 days old and recent ones 60–180 days, so none is 181–399 days old.
Honest waiting payments do fall in that range, which makes them easier to recognise. Paper section 6 reports the effect.

Real-world detection validation still needs authorized bank/customs records.

## Issue 8 timing and evaluation

The seed-42 full dataset contains 100 honest outstanding advances. Half are aged
60–180 days and half 181–364 days. At least 80% of the older half are lifting
or heavy machinery. Their goods have not arrived by the snapshot. Of the
250 phantoms, 80 are aged 60–180 days. Of the 300 completed honest delays,
30 have transit times of 366–730 days including any split consignments.

Encoding confirmed by Role 3: older outstanding advances have
fraud_type=none, is_legitimate_delay=True and is_open=False. The 50 recent open
payments keep is_open=True. This keeps honest older waits in the false-positive
denominator. A baseline using known arrivals and age strictly above 180 days
therefore flags 170 of 250 phantoms and 50 honest waits in the full dataset.

See docs/data_sources/matching_check.txt for seed-42 matching diagnostics.

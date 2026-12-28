# TradeGuard AI: How the Data Is Made

Real bank and customs records are confidential, so **all companies, payments and customs declarations in this project are simulated**. Only the reference prices, usual countries of origin and product descriptions are real. Results show how well TradeGuard finds the cases we planted, not its accuracy on real records.

## 1. What is generated

| Table | Rows in the full set | Notes |
| --- | --- | --- |
| Payments | 5,000 | 1 January 2024 to 1 December 2026, up to USD 500,000 each |
| Declarations | 5,828 | One payment can have several |
| Companies | 500 | Includes 40 shell companies in 8 linked groups |
| Reference prices | 40 | One price range per product |
| Labels | 5,000 | The true answer for each payment, used only for training and testing |

A sample of 50 payments with its related tables is in `samples/`. The same seed and source files always give the same data. All waiting times are counted to 1 December 2026.

### Planted cases in the full set

| Case | Payments | Meaning |
| --- | --- | --- |
| Phantom | 250 | Paid, but no goods ever arrive |
| Undervalued | 200 | Declared value is far below the amount paid |
| Wrong goods | 150 | The declared product differs from what was paid for |
| Overpriced | 150 | Price is far above the reference range |
| Honest, arrived late | 300 | Goods came, but after a long delay |
| Honest, still waiting | 100 | Paid 60 to 364 days ago, goods not here yet |
| Honest, just paid | 50 | Paid in the last five days; left out of testing |
| Normal | 3,800 | Goods arrive in the usual time and match |

## 2. Reference prices

The prices come from [CEPII BACI](https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37), a public trade database (HS22, release V202601, trade year 2024).

1. Keep only Sri Lanka's imports, and ignore missing or zero values and weights.
2. Choose up to 40 products by import value, each with at least three supplier countries.
3. For each supplier country, divide trade value by weight to get USD per kilogram.
4. Take the median, and the 10th and 90th percentiles as the normal range.
5. Keep the three largest countries of origin and the official product description.

These are yearly averages, so they are broad benchmarks, not exact market prices for a single shipment.

## 3. Generating the data

**Without a download,** using illustrative prices:

```bash
python src/generate_data.py --payments 5000 --out data --demo-prices
```

**With real BACI prices,** download the yearly trade file, country codes and product codes from the same release, then run:

```bash
python src/generate_data.py --payments 5000 --seed 42 --out data \
  --baci BACI_HS22_Y2024_V202601.csv \
  --countries country_codes_V202601.csv \
  --products product_codes_HS22_V202601.csv
```

On Windows, write the second command on one line without the `\`. Keep the downloaded files outside the repository, because they are too large for GitHub. The trade file needs the columns `t,i,j,k,v,q`, the country file `country_code,country_name` and the product file `code,description`.

`python src/run_pipeline.py --generate 5000` generates the data and runs every step. It accepts the same three BACI options. Each run records its source and seed in `docs/data_sources/`.

## 4. Making the data realistic

**Timing**

- Payments on arrival are dated 0 to 60 days after delivery.
- Most late arrivals take 120 to 338 days. Of the 300, 30 take 366 to 730 days.
- Of the 250 phantom payments, 80 were made only 60 to 180 days before the end date, so they look like honest waits.
- Half of the honest waiting payments are 60 to 180 days old, and half are 181 to 364 days old. Most of the older half are machinery.

**Amounts and weights.** Each shipment has a target value of USD 5,000 to 500,000. Its weight follows from the price per kilogram, up to 50,000 kg, so expensive goods such as diamonds have small, believable weights.

**Messy records.** About 20% of payments whose goods arrived have messy records:

- misspelt or changed supplier names
- typing errors in invoice numbers
- missing or replaced invoice numbers
- shipments split into unequal parts, some with a delivery-note number instead of an invoice

**Company details.** The eight shell groups have five companies each, and each group is connected in a different way:

| Group | What the companies share |
| --- | --- |
| 1 | A mix: bank account, address and director, former name, rename |
| 2 | Address, director, bank account and former name |
| 3 | Bank account only |
| 4 | Former name only |
| 5 | A former name that is the previous company's current name |
| 6 | Address and director |
| 7 | Address only |
| 8 | Director only |

Details are typed in different styles, and about 8% of addresses and names lose a letter. To make the test harder, about 10% of honest companies share a building, about 6% share a director's name, and about 10% have a former name of their own.

## 5. Keeping the test honest

- The true answers are in a separate file, `labels.csv`. The matching, flag and network programs never read it, and the ranking model learns only from the training companies.
- The true links between payments and shipments, and between shell companies, are never written to the input tables.
- Automated tests check the data, and two scripts measure matching and linking against the true links:

```bash
python tests/check_generated_links.py
python tests/check_generated_matches.py --baci <file> --countries <file> --products <file>
```

Their latest results are in [matching_check.txt](data_sources/matching_check.txt) and [links_check.txt](data_sources/links_check.txt).

## 6. Known limits

- The fraud share, delays, errors and shared details are our own assumptions, not measurements of real trade.
- Planted cases are clearer than real fraud. Overpriced goods, for example, cost three to six times the top of the normal range.
- No phantom payment is 181 to 399 days old, but honest waiting payments are, which makes honest waits easier to recognise. The effect is measured in [DESIGN.md](DESIGN.md), section 11.
- Payments include a product code, but banks must report only a description of the goods.
- Testing on real records needs permission from the bank or customs authority that owns them.

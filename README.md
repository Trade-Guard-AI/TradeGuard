# TradeGuard AI

**Following the money until the goods arrive.**

TradeGuard AI follows import payments leaving Sri Lanka and flags the ones whose goods never arrive, or arrive looking wrong. It gives investigators a ranked list, with a plain-language reason for every alert.

*AIconomy International AI Challenge 2026/27, Sri Lanka Edition*

![The dashboard: how much money needs checking, and the alerts ranked by risk (simulated data)](docs/images/dashboard_alerts.png)

> All companies, payments and customs declarations in this project are **simulated**. Every accuracy figure below is on simulated data, and results on real records may be worse.

## The problem

- About **USD 715 million** was sent abroad between 2023 and 2026 for imports that never arrived ([News 1st](https://english.newsfirst.lk/2026/07/22/how-715-million-quietly-left-sri-lanka-billion-rupee-scheme-investigators-say-fooled-the-system)).
- It went through **105 short-lived companies** that kept changing names ([Sunday Times](https://www.sundaytimes.lk/260621/news/govt-takes-prompt-action-to-stop-forex-fraud-646962.html)).
- Customs checks a payment only when goods arrive and are declared. **If nothing arrives, there is nothing to check.**

TradeGuard starts from the payment instead, and asks two questions: did the goods arrive, and do they match what was paid for?

## How it works

![Payments and customs declarations are matched, flagged, linked, ranked, explained and shown in a dashboard](docs/images/architecture.png)

| Step | What it does | Uses AI? |
| --- | --- | --- |
| 1. Match | Finds the shipment for each payment, even when names are misspelt or invoice numbers are missing | No, text similarity with weights set by hand |
| 2. Flag | Raises four kinds of flag: nothing arrived, undervalued, wrong goods, overpriced | No, fixed rules |
| 3. Link | Groups companies that share a bank account, a former name, or both an address and a director | No, graph analysis |
| 4. Rank | Gives every payment a risk score from 0 to 1 | **Yes**, a machine-learning model (gradient boosting) |
| 5. Explain | Writes the reason for each alert, using the numbers behind it | No, sentence templates |
| 6. Dashboard | Shows alerts, a watch list and linked companies | No |

An optional language-model note can comment on wrong-goods flags. It is off by default and never changes a flag or a score.

| An alert and its reason | A group of linked companies |
| --- | --- |
| ![An alert: USD 9,882 paid, nothing arrived in 741 days](docs/images/dashboard_alert_detail.png) | ![Five companies linked by one bank account](docs/images/dashboard_linked_companies.png) |

### Matching payments to shipments

This is the key step: if a real shipment is not found, an honest importer looks like a fraudster. A payment is compared only with declarations under the same importer number that arrived at a possible time. The score uses the invoice number (50%), supplier name (30%), product code (10%) and amount (10%). Product code and amount count little on purpose, so undervalued or wrong goods are still matched, then flagged. A second pass handles missing or replaced invoice numbers.

| On four simulated sets of 5,000 payments | Same invoice number only | TradeGuard |
| --- | --- | --- |
| Messy declarations linked correctly | 8.5% | **98.5%** |
| All declarations linked correctly | 66.3% | **99.4%** |
| Goods arrived but were not found | 16.1% | **0.1%** |
| Phantom payments (goods never came) wrongly matched | 0 of 1,000 | 0 of 1,000 |

### What raises a flag

| Flag | Raised when |
| --- | --- |
| No arrival | No matching goods after 90 days (advance payment), 365 days (advance payment for machinery) or 30 days (payment on arrival) |
| Undervalued | Declared value is below 50% of the amount paid |
| Wrong goods | At least half of the declared value is a different product |
| Overpriced | Price per kilogram is more than 1.5 times the top of the normal range |

These limits are team choices, not legal limits.

### Finding linked companies

A fraudster can close one company and continue with another. In five simulated sets, TradeGuard linked 142 of 200 shell companies (71%) and none of the 2,300 honest ones. Sharing only an address or only a director is not enough for a link, because unrelated firms share buildings and unrelated people share names. Shell companies linked only that way are missed.

## Results on simulated data

Average of 20 random company splits of 5,000 payments. The model is always tested on companies it has never seen.

| Method | Fraud caught | Alerts that were fraud | Honest payments flagged |
| --- | --- | --- | --- |
| **TradeGuard** | **98.7%** | **95.7%** | **0.8%** |
| Our flags without the model | 97.0% | 94.9% | 1.0% |
| Any payment unmatched after 180 days | 22.5% | 75.2% | 1.2% |
| Any unmatched payment | 32.4% | 70.8% | 2.3% |

![Share of payments flagged in each case, for TradeGuard, the flags alone and a 180-day rule (simulated data)](docs/images/results.png)

*Test companies of four simulated sets of 5,000 payments.*

**Main weakness:** TradeGuard also flags about a third of the honest payments that are still waiting for goods. A flag is a reason to check a payment, not proof of fraud, and a person always decides.

## Try it

You need Python 3.11 or later.

```bash
git clone https://github.com/Trade-Guard-AI/TradeGuard.git
cd TradeGuard
python3 -m venv .venv
source .venv/bin/activate        # Windows: py -m venv .venv, then .venv\Scripts\activate
pip install -r requirements.txt
```

**Quick look, using the 50 sample payments in this repo:**

```bash
python src/run_pipeline.py --input samples
streamlit run src/app.py -- --input samples
```

The dashboard opens in your browser. This sample is only for seeing how the system works. It is too small to measure accuracy, so ignore the accuracy figures it prints.

**Full run, with 5,000 newly generated payments:**

```bash
python src/run_pipeline.py --generate 5000
streamlit run src/app.py
```

This run uses illustrative prices, so its figures differ from the table above. To get the figures in the table, download the BACI trade data (see [docs/DATA.md](docs/DATA.md)) and run:

```bash
python src/run_pipeline.py --generate 5000 --baci BACI_HS22_Y2024_V202601.csv --countries country_codes_V202601.csv --products product_codes_HS22_V202601.csv
python src/evaluate.py --repeats 20
```

**Tests:** `python -m pytest -q`

## Data and limits

| Data | Rows | Source |
| --- | --- | --- |
| Payments | 5,000 | Simulated, January 2024 to 1 December 2026 |
| Customs declarations | 5,828 | Simulated; one payment can have several |
| Companies | 500 | Simulated, including 40 shell companies in 8 linked groups |
| Reference prices | 40 products | Real, from [CEPII BACI](https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37) (HS22, release V202601), Sri Lanka's imports in 2024 |

Real bank and customs records are confidential, so we simulated them and planted 750 known fraud cases (15% of payments) to measure accuracy. The honest payments include hard cases: 300 that arrived very late and 100 still waiting. About 20% of payments with arriving goods have messy records.

**Known limits**

- The fraud share, delays and errors are our own assumptions, and planted cases are clearer than real fraud.
- No simulated phantom payment is 181 to 399 days old, which makes honest waits easier to recognise. When we filled this gap as a test, TradeGuard still caught 98.0% of fraud and flagged 0.9% of honest payments, but it flagged more of the honest waiting payments (51.5%).
- Our simulated payments include a product code, but banks must report only a description. Without the code, correct matches fall from 99.4% to 85.8%.

## Responsible use

- **People decide.** TradeGuard never accuses a company or blocks a payment.
- **Fairness.** New companies and family firms could be ranked too high, so false alarms must be checked for them before real use.
- **Privacy.** The project contains no real company or payment records. The optional language-model note sends only goods descriptions and product codes to an outside service (Groq), so it must not be used on real records without the data owner's permission.

## Project files

```
src/        The programs for each step
samples/    50 sample payments and their related tables
tests/      Automated tests
docs/       Full design, data notes and pictures
data/       Generated data (created when you run it)
outputs/    Results (created when you run it)
```

**For full information:** [design document](docs/DESIGN.md) and [how the data is made](docs/DATA.md).

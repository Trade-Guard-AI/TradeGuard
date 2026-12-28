# TradeGuard AI: Design Document

AIconomy International AI Challenge 2026/27, Sri Lanka Edition.

This document explains what TradeGuard AI does, how each part works and why we built it this way. All accuracy figures are on simulated data. How the data is made is described in [DATA.md](DATA.md).

## 1. Summary

TradeGuard AI follows import payments that leave Sri Lanka and flags the ones whose goods never arrive, or arrive looking wrong. It matches bank payment reports to customs declarations, checks values against reference prices, links related companies, ranks every payment by fraud risk and explains each alert in plain language.

## 2. Problem

- About **USD 715 million** was sent abroad between 2023 and 2026 for imports that never arrived, according to the Criminal Investigation Department ([News 1st](https://english.newsfirst.lk/2026/07/22/how-715-million-quietly-left-sri-lanka-billion-rupee-scheme-investigators-say-fooled-the-system)).
- The money went through **105 companies** that kept changing names and closed after about six months ([Sunday Times](https://www.sundaytimes.lk/260621/news/govt-takes-prompt-action-to-stop-forex-fraud-646962.html)).
- Trade misinvoicing is estimated at **USD 4.1 billion a year** for Sri Lanka, average for 2009 to 2017 (Global Financial Integrity, reported by the [Sunday Times](https://www.sundaytimes.lk/220710/news/exporters-importers-shift-rs-13-2-trillion-overseas-via-dodgy-invoicing-488561.html)). This is the value misinvoiced, not the amount lost.
- Since **19 June 2026** (Gazette 2493/39), banks must report import payments to Customs ([Ministry of Finance](https://www.treasury.gov.lk/api/file/04b45c52-3ded-4621-86c7-b8c67455c9d8)). The payment data TradeGuard needs is therefore now being collected.

## 3. The gap

| | Check at the border | TradeGuard |
| --- | --- | --- |
| Starts when | A customs declaration is filed | A payment is made |
| Question asked | Does the payment listed on this declaration exist? | Did the goods for this payment arrive, and do they match? |
| Goods never arrive | No declaration, so nothing to check | Flagged after a set time |
| Linked companies | Not visible in one declaration | Grouped and shown together |
| Result | A decision on one shipment | A ranked list with reasons |

TradeGuard is meant to support Customs and the Central Bank, not replace their systems.

## 4. Records compared

| | Bank payment report | Customs declaration |
| --- | --- | --- |
| Shows | Money that left Sri Lanka | Goods that arrived |
| Key fields | Importer number (TIN), supplier, account, amount, date, payment terms, invoice, goods description, product code | Importer number (TIN), supplier, product code, goods, weight, declared value, invoice, origin, arrival date |

Two more tables support the checks: company records (registration date, address, directors, bank account, previous names) and reference prices per product.

## 5. Architecture

![Payments and customs declarations are matched, flagged, linked, ranked, explained and shown in a dashboard](images/architecture.png)

| Step | Program | Output |
| --- | --- | --- |
| 1. Match | `match.py` | Which declarations belong to which payment |
| 2. Flag | `flags.py` | What looks wrong, with the numbers behind it |
| 3. Link | `network.py` | Groups of connected companies |
| 4. Rank | `rank.py` | A risk score from 0 to 1 for every payment |
| 5. Explain | `explain.py` | One plain-language reason per alert |
| 6. Dashboard | `app.py` | Alerts, watch list and linked companies |

Each step is a separate program that reads and writes simple CSV files, so it can be checked, tested or replaced on its own. `run_pipeline.py` runs steps 1 to 5 and the evaluation in order.

**What uses AI.** The risk ranking is a trained machine-learning model. An optional note on wrong-goods flags is written by a language model. Everything else is text similarity, fixed rules, graph analysis and sentence templates, so it can be traced step by step.

## 6. Matching payments to shipments

This is the key step: if a real shipment is not found, an honest importer looks like a fraudster.

1. **Candidates.** A payment is compared only with declarations under the same TIN that arrived at a possible time: up to 730 days after the payment, or up to 60 days before it when the payment was made on arrival.
2. **First pass.** Each pair gets a score from 0 to 1 and is accepted from 0.60.

   | Evidence | Weight |
   | --- | --- |
   | Invoice number | 50% |
   | Supplier name | 30% |
   | Product code | 10% |
   | Amount | 10% |

3. **Second pass.** For declarations whose invoice number is missing or was replaced, the invoice is ignored. The supplier name must be clearly similar, and the product code must agree or the amount must be nearly the same.
4. **Split shipments.** One payment can match several declarations.

**Why these weights?** Product code and amount count little on purpose. Undervalued or wrong goods must still be matched, or they would be mistaken for goods that never arrived.

| On four simulated sets of 5,000 payments | Same invoice number only | TradeGuard |
| --- | --- | --- |
| Messy declarations linked correctly | 8.5% | **98.5%** |
| All declarations linked correctly | 66.3% | **99.4%** |
| Goods arrived but were not found | 16.1% | **0.1%** |
| Phantom payments (goods never came) wrongly matched | 0 of 1,000 | 0 of 1,000 |

**Known limits**

- Our simulated payments include a product code, but banks must report only a description. Without the code, correct links fall from 99.4% to 85.8%.
- A false "pay on arrival" payment could be linked to a recent, unclaimed shipment from the same supplier.

## 7. Flags

| Flag | Raised when |
| --- | --- |
| No arrival | No matching goods after 90 days (advance payment), 365 days (advance payment for machinery) or 30 days (payment on arrival) |
| Undervalued | Total declared value is below 50% of the amount paid |
| Wrong goods | At least half of the declared value is a different product: a different product family (first four digits of the code), or the same family with a different code and a clearly different description |
| Overpriced | Price per kilogram is more than 1.5 times the top of the reference range |

- **The limits are team choices.** By law, most goods have 180 days to arrive after an advance payment, and machinery has 365 days ([Gazette 1739/3](https://faolex.fao.org/docs/pdf/srl207782.pdf)). A flag at 90 days is an early warning, not proof that a rule was broken.
- **Machinery** means product chapter 84, except air conditioners, fridges, washing machines and computers, which use 90 days.
- **Codes before descriptions.** Product codes decide the duty, while descriptions are free text and vary for the same product. Goods described falsely under the correct code are therefore not flagged.

### Optional AI note

For payments already flagged as wrong goods, a language model (gpt-oss-120b, run by Groq) can judge whether the two descriptions may mean the same product. It is off by default, is always marked "AI note", and never adds, removes or changes a flag or a score.

- **What is sent:** only goods descriptions and product codes. Names, TINs and amounts are never sent.
- **If it is unavailable:** a simple spelling comparison is used instead, and the pipeline carries on.
- **Hidden instructions:** a description could try to give the model orders. The model is told to ignore them, text that looks like instructions is not sent, and a reply that gets either of two check questions wrong is discarded. This lowers the risk but cannot remove it.
- **Test:** on two simulated sets with product-code typos and trade-style wording added, it recognised 170 of 193 typos (88%) and 286 of 291 planted wrong goods (98%). We wrote the test wording ourselves, so this is likely optimistic.

## 8. Company network

A fraudster can close one company and continue with another. TradeGuard draws a graph in which each company is a point, and links two companies when they share:

- a bank account, or
- a former name, or one's former name is the other's current name, or
- both an address and a director.

Connected companies form a group, and each company shows how many others in its group have a no-arrival flag.

**Why not link on an address or a director alone?** Unrelated firms share buildings, and unrelated people share names.

| In five simulated sets | Shell companies linked | Honest companies linked |
| --- | --- | --- |
| Our rule | 142 of 200 (71%) | 0 of 2,300 |
| Address or director alone also counts | 195 of 200 | 339 of 2,300 |

We chose fewer false links. The cost is that shell companies sharing only an address or only a director are missed, and an honest family firm sharing both would be grouped. Group information did not clearly improve the ranking in our tests; its main use is to show investigators who is connected.

## 9. Risk ranking

A gradient boosting model (scikit-learn) gives every payment a score from 0 to 1. It combines many small decision trees, handles missing values such as the declared value of goods that never came, and needs no special hardware.

**What it looks at**

- whether goods were found, and how late they are compared with the usual time for that country and type of payment
- the declared value compared with the amount paid, and the price compared with the reference range
- the company's age when it paid
- the size of its linked group, and flagged companies in it
- the four flags

**Keeping the test fair.** Whole companies are split: 70% for training, 15% for choosing the alert cutoff and 15% for testing. A company the model has learned from is never used to test it. The cutoff allows at most 1% of honest payments in the second group to be flagged.

## 10. Explanations and dashboard

- **Reasons** come from sentence templates filled with the numbers behind each flag: amount, days, value gap, price ratio, company age and linked companies. No facts are generated.
- **Alerts** lists every flagged payment, whatever its score, with the riskiest first.
- **Watch list** shows payments with no flag yet, no matching goods and a risk score of 0.4 or more.
- **Linked companies** shows which details connect a group and how much money needs checking.

Example alert: "USD 9,882 was paid to a supplier in India on 20 November 2024. No matching goods were found after 741 days. The importer was registered 301 days before the payment. It is linked to 4 other companies by bank account. No matching goods were found for payments by 4 of them." (simulated data)

## 11. Evaluation

We compare TradeGuard with its own flags without the model, and with two simple rules. The figures are averages of 20 random company splits of 5,000 simulated payments.

| Method | Fraud caught | Alerts that were fraud | Honest payments flagged |
| --- | --- | --- | --- |
| **TradeGuard** | **98.7%** | **95.7%** | **0.8%** |
| Our flags without the model | 97.0% | 94.9% | 1.0% |
| Any payment unmatched after 180 days | 22.5% | 75.2% | 1.2% |
| Any unmatched payment | 32.4% | 70.8% | 2.3% |

![Share of payments flagged in each case, for TradeGuard, the flags alone and a 180-day rule (simulated data)](images/results.png)

- **The flags do most of the work.** The model adds most on missing goods, where it finds more phantom payments than the flags alone.
- **Honest delays rank lower.** An honest late or waiting payment scored below a fraudulent one in 99.7% of pairs.
- **New groups.** On linked company groups the model had never seen, it caught 98.2% of fraud and flagged 0.7% of honest payments.
- **Main weakness.** About a third of honest payments still waiting for goods are also flagged (35.6%).
- **A harder test.** No simulated phantom payment is 181 to 399 days old, which makes honest waits easier to recognise. With this gap filled, TradeGuard still caught 98.0% of fraud and flagged 0.9% of honest payments, but it flagged 51.5% of the honest waiting payments, against 39.4% for the flags alone.

### AI we tested and rejected

- **Predicting arrival times:** a trained model was no better than the usual time for each country.
- **Comparing descriptions by meaning:** a small language model missed 27 of 30 similar but different goods, such as cotton and polyester.

## 12. Responsible AI and limits

- **People decide.** A flag is a reason to check a payment, not proof of fraud. TradeGuard never accuses a company or blocks a payment.
- **Simulated data.** It cannot capture every real fraud pattern, and fraudsters adapt. Results on real records may be worse.
- **Fairness.** The ranking uses company age and links, so an honest new business or family firm could rank too high. False alarms must be checked for these groups before real use.
- **Privacy.** The project contains no real company or payment records. A real system should run inside the agency that owns the data, and no real description should go to an outside service without its permission.
- **Public information only.** Agencies may have internal tools we cannot see.

## 13. Next steps

1. **Pilot with real records** under a data-sharing agreement, and compare the alerts with known cases.
2. **Set the limits with investigators,** using real transit times and officers' workload.
3. **Strengthen matching** so that it works from descriptions when there is no product code.
4. **Learn from decisions:** each alert an officer confirms or dismisses becomes a new example.
5. **Prepare for safe use** with access control, a log of who viewed each alert, a data-protection review and regular checks for unfair false alarms.

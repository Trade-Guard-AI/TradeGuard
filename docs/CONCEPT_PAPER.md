<!--
HOW TO USE THIS FILE (this note will not appear in the PDF)

- All sections now have a full draft. Check and edit your own section; please do not write a second version.
- Limit: 3 to 5 pages in total, so if you add something, please shorten something else.
- Do not explain another section's topic again; write "see Section X" instead.
- Do not invent figures. Every number needs a source or a file in outputs/.
- Role 1 checks duplicates and mismatches at the end and makes the PDF.

USE THESE EXACT FACTS, so that all sections agree:
- Trade misinvoicing is estimated at USD 4.1 billion a year, average for 2009 to 2017 (Global Financial Integrity,
  reported by the Sunday Times). It is the value misinvoiced, so do not write "lost"
- About USD 715 million sent abroad between 2023 and 2026 for imports that never arrived (CID investigation)
- 105 short-lived companies that kept changing names
- Gazette 2493/39: since 19 June 2026, banks must report import payments to Customs
- Legal time for goods to arrive after an advance payment: 180 days for most goods, 365 days for
  machinery, up to 730 days with a bank guarantee (Gazette 1739/3, regulation 8)
- Data: synthetic companies, payments and declarations; reference prices from CEPII BACI HS22 V202601, trade year 2024
- Snapshot date 1 December 2026; about 5,000 payments
- Companies split 70% training, 15% validation, 15% test
- Always say "on simulated data" next to any accuracy figure

WHERE THE FIGURES COME FROM (measured 28 December 2026, after issues 11 and 13 and the supplier-name fix in match.py;
measure again if the data or code changes):
- Section 3: four generated sets of 5,000 payments with BACI prices, seeds 42, 101, 102 and 103
- Section 6, first table: seed 42, `python src/evaluate.py --repeats 20`, file results_repeated.csv, by_company rows
- Section 6, second table: results_by_type.csv added up over the same four sets
- Section 6, linked companies: results_repeated.csv, by_cluster rows, seed 42
- Section 6, ranking of honest delays: results_repeated.csv, by_company, delays_below_fraud_mean and
  waiting_below_phantom_mean, seed 42
-->

# TradeGuard AI: Following the Money Until the Goods Arrive

**AIconomy International AI Challenge 2026/27, Sri Lanka Edition**

*Team members: Ravindi Fernando, Sathya Abeytunge, Pasandi Ranganath, Nadhiya Nashath, Anuki Wanniarachchi*

## 1. Problem

When an importer pays a foreign supplier in advance, the dollars leave Sri Lanka before any goods arrive. Most of these payments are honest. A false one looks the same on the day it is made: an invoice, a supplier and a bank transfer. The difference shows only later, when the goods do not come.

This has already happened on a large scale. In July 2026 the Criminal Investigation Department (CID) told Parliament's Committee on Public Finance that about USD 715 million was sent abroad between 2023 and 2026 for imports that never arrived ([News 1st](https://english.newsfirst.lk/2026/07/22/how-715-million-quietly-left-sri-lanka-billion-rupee-scheme-investigators-say-fooled-the-system)). The money went through 105 short-lived companies, which kept changing names and closed after about six months ([Sunday Times](https://www.sundaytimes.lk/260621/news/govt-takes-prompt-action-to-stop-forex-fraud-646962.html)).

It is part of a wider problem. Trade misinvoicing, which means giving false details about traded goods, is estimated at USD 4.1 billion a year for Sri Lanka (Global Financial Integrity, average for 2009 to 2017, reported by the [Sunday Times](https://www.sundaytimes.lk/220710/news/exporters-importers-shift-rs-13-2-trillion-overseas-via-dodgy-invoicing-488561.html)). Foreign currency that leaves this way cannot pay for real imports.

The hard part is noticing in time. A customs declaration is filed only when goods arrive, so a payment for goods that never come has no declaration to be compared with (see Section 2). This paper asks a simple question: can we spot these payments early enough to act?

## 2. Existing systems and the gap

Controls are improving. Since 19 June 2026, banks must send Customs the details of every import payment, and an importer must register with Customs before paying in advance ([Ministry of Finance, 2026 fiscal report](https://www.treasury.gov.lk/api/file/04b45c52-3ded-4621-86c7-b8c67455c9d8)). The reporting fields include transaction identifiers, importer TINs, beneficiary accounts, payment amounts, dates and goods descriptions, providing inputs for payment-to-shipment reconciliation.

These rules collect better information, but someone must still notice when goods do not arrive. A Customs official explained, "We only get involved once goods arrive within our borders" ([Daily FT](https://www.ft.lk/front-page/Customs-says-alleged-1-b-phantom-imports-fell-outside-its-remit/44-793992)). Parliament's Committee on Public Finance found failures by banks, Customs and the Department of Import and Export Control in comparing payments with imports ([Daily FT](https://www.ft.lk/front-page/FIU-warned-of-phantom-imports-since-2021/44-795060)).

| | Check at the border | TradeGuard |
| --- | --- | --- |
| Starts when | Goods arrive and are declared | A payment is made |
| Goods never arrive | Nothing to check | Flagged after a set time |
| Linked companies | Not visible in one declaration | Grouped and shown together |
| Result | A decision on one shipment | A ranked list with reasons |

We found no public description of a system that automatically follows each payment until its goods arrive. Agencies may have internal tools that we cannot see. TradeGuard is meant to support them, not replace them.

## 3. Solution and architecture

TradeGuard AI starts from the payment, not from the customs declaration. For every import payment that leaves Sri Lanka it asks two questions: did the goods arrive, and do they match what was paid for? A payment with no goods behind it is therefore visible even though no declaration was ever filed.

```
Bank payment reports ---+
                        +--> 1 Match --> 2 Flag --> 3 Link companies --> 4 Rank --> 5 Explain --> 6 Dashboard
Customs declarations ---+                  ^
                                           |
Reference trade prices --------------------+
```

| Step | What it does | Method |
| --- | --- | --- |
| 1. Match | Finds the declarations that belong to each payment | Weighted fuzzy matching in two passes |
| 2. Flag | Marks missing goods, low declared values, wrong goods and high prices | Transparent rules (Section 5a) |
| 3. Link companies | Groups importers that share a bank account or an earlier name, or both an address and a director | Network graph (Section 5a) |
| 4. Rank | Puts the riskiest payments first | Machine-learning model (Section 5b) |
| 5. Explain | Gives the reason for each alert, with its numbers | Text templates |
| 6. Dashboard | Shows investigators the ranked alerts and the records behind them | Streamlit |

Each step is a separate program that reads and writes simple tables, so any step can be checked, tested or replaced on its own.

**Why matching is the key step.** If a genuine shipment is not found, an honest importer looks like a fraudster. The taxpayer number (TIN) identifies the company but not the shipment. Supplier names contain typing errors, invoice numbers go missing or are replaced, and one payment may arrive as several shipments. Banks report the *proforma* invoice number, which can differ from the invoice used at Customs.

**How it works.** The matcher compares each payment only with declarations under the same TIN that arrived at a possible time. The first pass scores each pair from 0 to 1 using the invoice number (50%), supplier name (30%), product code (10%) and amount (10%), and accepts scores of 0.60 or more. Product code and amount count little on purpose: goods that are undervalued or wrong must still be matched, or they would be mistaken for goods that never arrived. The second pass handles declarations whose invoice number is missing or was replaced. It ignores the invoice, and requires a clearly similar supplier name plus the same product code or nearly the same amount. The weights and limits are visible, so every match can be explained.

**Does it work?** We tested it on four simulated sets of 5,000 payments each, where the true links are known:

| On simulated data | Same invoice number only | TradeGuard |
| --- | --- | --- |
| Messy declarations linked correctly | 8.5% | **98.5%** |
| All declarations linked correctly | 66.3% | **99.4%** |
| Payments whose goods arrived but were not found | 16.1% | **0.1%** |
| Phantom payments wrongly given a shipment | 0 of 1,000 | 0 of 1,000 |

We designed the errors ourselves, so real records may be harder. Two limits are known. Our simulated payments include a product code, but banks are required to report only a description of the goods; without the code, correct links fall from 99.4% to 85.8%. Also, a false "pay on arrival" payment could be linked to a recent, unclaimed shipment from the same supplier.

## 4. Dataset

Real bank and customs records are confidential, so **all companies, payments and declarations in this project are synthetic**. Only the reference prices, usual countries of origin and product descriptions are real. They come from [CEPII BACI](https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37) (HS22, release V202601), a public trade database, using Sri Lanka's imports in 2024. We select 40 products by import value, each with at least three supplier countries. Reference prices are the median and 10th–90th percentiles of partner-level unit values, calculated as trade value divided by weight. Annual aggregate values provide broad benchmarks.

| Table | Rows | Notes |
| --- | --- | --- |
| Payments | 5,000 | January 2024 to 1 December 2026, up to USD 500,000 each |
| Declarations | 5,828 | One payment can have several |
| Companies | 500 | Includes 40 shell companies in 8 groups, each linked differently. Some honest companies share an address or a director |
| Reference prices | 40 | One per product code |

We planted known cases so that accuracy can be measured: 250 phantom payments, 200 undervalued, 150 with the wrong goods and 150 overpriced, which is 15% of all payments. The honest payments include hard cases too: 300 that arrived very late, 100 still waiting for goods after 60 to 364 days, and 50 made in the last few days.

Payments on arrival are dated 0 to 60 days after delivery. Of the phantom payments, 80 were made only 60 to 180 days before 1 December 2026, so they look like honest waits. Of the very late arrivals, 30 took one to two years. Section 5b explains how the data is split for testing.

About 20% of the payments whose goods arrived are deliberately messy, with misspelt suppliers, missing or replaced invoice numbers, and split shipments. The answers are kept in a separate file. The matching, flag and network programs never read it, and the ranking model learns only from the training companies.

**Limits.** The fraud share, delays and errors are our assumptions, not measurements of real trade. Planted cases are also clearer than real fraud: overpriced goods, for example, cost three to six times the top of the normal range.

## 5. Detection methods

### 5a. Flags and company network

**Flags.** Four fixed rules, not AI, check each payment against its matched declarations. Every flag states the numbers behind it.

| Flag | Raised when |
| --- | --- |
| No arrival | No matching goods after 90 days (advance payment), 365 days (advance payment for machinery) or 30 days (payment on arrival) |
| Undervalued | Total declared value is below 50% of the amount paid |
| Wrong goods | The declared product belongs to a different product family (first four digits of the code), or to the same family but with a different code and a clearly different description. These goods must make up at least half of the declared value |
| Overpriced | Price per kilogram is more than 1.5 times the top of the reference range |

These limits are team choices. By law, most goods have 180 days to arrive after an advance payment, and machinery has 365 days ([Gazette 1739/3](https://faolex.fao.org/docs/pdf/srl207782.pdf)). A no-arrival flag at 90 days is therefore an early warning, not proof that a rule was broken. One known gap is goods described falsely under the correct product code, which are not flagged.

**Company network.** A fraudster can close one company and continue with another. We draw a graph in which each company is a point, and link two companies if they share a bank account or a former name, or if they share both an address and a director. An address alone is not enough, because unrelated firms share buildings. Connected companies form a group, and we count how many other companies in it have a no-arrival flag.

We hid 8 groups of five shell companies in each of five simulated sets, each group connected in a different way and with details typed differently. The method linked 142 of the 200 shell companies (71%) to a partner, found 18 of the 40 groups completely, and linked none of the 2,300 honest companies. It misses groups that share only an address or only a director. Linking on one of these alone would find 195 shell companies, but also link 339 honest ones, so we chose fewer false links. Group information did not clearly improve the risk ranking in our tests; its use here is to show investigators which companies are connected.

<!-- Links: docs/data_sources/links_check.txt, seeds 7, 42, 101, 102 and 103.
Ranking with and without the two group features: seeds 7 and 42, 20 company splits each. -->

### 5b. Risk ranking

A list of flags does not say where to start. A machine-learning model therefore gives every payment a risk score from 0 to 1. It looks at whether the goods were found, how late they are compared with the usual time for that country and type of payment, the value and price ratios, the age of the company when it paid, the size of its linked group, flagged companies in that group, and the four flags.

We use gradient boosting (scikit-learn), which combines many small decision trees. It handles missing values, such as the declared value of goods that never arrived, and needs no special hardware.

**Keeping the test fair.** We split by company, never by payment: 70% of companies for training, 15% for choosing the alert cutoff and 15% for testing. A company the model has learned from is never used to test it. The cutoff is set so that at most 1% of honest payments in the middle group are flagged. Payments made in the last few days are left out of the test, because their goods could not have arrived yet.

## 6. Results

All results are on simulated data. We compare TradeGuard with two simple rules and with our own flags without the model. To avoid relying on one lucky split, we repeated training and testing on 20 random company splits of the 5,000 payments:

| Average of 20 splits | Fraud caught | Alerts that were fraud | Honest payments flagged |
| --- | --- | --- | --- |
| **TradeGuard** | **98.7%** | **95.7%** | **0.8%** |
| Our flags without the model | 97.0% | 94.9% | 1.0% |
| Any payment unmatched after 180 days | 22.5% | 75.2% | 1.2% |
| Any unmatched payment | 32.4% | 70.8% | 2.3% |

The two simple rules can find only missing goods, so the next table shows each case separately. It adds up the test companies of four simulated sets:

| Share flagged | Payments | TradeGuard | Flags only | 180-day rule |
| --- | --- | --- | --- | --- |
| Phantom (should be high) | 245 | **95.5%** | 89.4% | 66.1% |
| Undervalued, wrong goods, overpriced (should be high) | 297 | 100% | 100% | 1.0% |
| Honest, arrived late (should be low) | 174 | 0.6% | 0% | 0% |
| Honest, still waiting (should be low) | 59 | 35.6% | 42.4% | 42.4% |

**What this means.** The flags do most of the work. The model helps with the hardest question, whether missing goods are fraud or only late: it finds more phantom payments without raising more false alarms on honest importers who are still waiting. The extra phantom payments have no flag yet, because they are still within the waiting times in Section 5a; investigators see them on the dashboard's watch list. About one in three of the waiting payments is still picked out. The dashboard shows about half of them, because it lists every flagged payment as well as the watch list, so a person must check each one.

**Do honest delays rank lower?** Yes, on simulated data. We compared every honest delayed or waiting payment with every fraudulent one in the test companies. The honest payment had the lower risk score in 99.7% of these pairs (average of 20 splits). In the hardest comparison, honest payments still waiting against phantom payments, it was 96.9%.

**A harder test.** When the companies that we linked are kept together, so that the test groups are completely new to the model, it still catches 98.2% of fraud on average and flags 0.7% of honest payments. The flags alone catch 96.4% and flag 1.1%. The model can still miss a flagged fraud, so the dashboard always lists every flagged payment, whatever its score.

These results show that the method works on cases we designed. They do not predict accuracy on real records.

## 7. Impact

**Earlier warning.** Under the earlier process, missing goods could be verified only after 180 days ([EconomyNext, November 2026](https://economynext.com/sri-lanka-plugs-50000-import-advance-loophole-as-banks-customs-tighten-checks-290864/)). For most goods, TradeGuard flags an advance payment with no matching goods after 90 days, half that time. Its watch list shows risky payments even sooner.

**Who benefits:**

- **Customs and the Central Bank** get one ranked list, with the reason and the records for each payment, so officers can start with the riskiest.
- **Honest importers** face fewer needless questions, because genuine delays usually rank below suspicious payments. Section 6 measures this on simulated data.
- **The country** could keep more foreign currency. As an illustration, not a forecast, stopping 1% of the USD 715 million would have kept about USD 7 million in Sri Lanka.

This supports Sustainable Development Goal target 16.4, which calls for reducing illicit financial flows. Real impact can be measured only in a pilot (see Section 9).

## 8. Responsible AI and generative AI disclosure

**People decide.** A flag is a reason to check a payment, not proof of fraud. TradeGuard never accuses a company or blocks a payment. Each alert shows its reasons and the records behind it, and an officer decides what to do.

**What is AI and what is not.** Two parts use AI: the risk ranking, a model trained on labelled simulated payments (Section 5b), and an optional note written by a large language model. The rest is not AI. Matching uses text similarity with weights we set by hand, the flags are fixed rules, the company network is graph analysis, and alert explanations are sentence templates filled with numbers from the data.

**The optional AI note.** It is off by default. For payments already flagged as wrong goods, a language model (gpt-oss-120b, run by Groq) can judge whether the two descriptions may mean the same product. Its answer is marked "AI note" and never changes a flag or a score. Only goods descriptions and product codes are sent. Without a key, internet or a valid answer, a simple spelling comparison is used instead.

A description could hide instructions to the model. We tell the model to ignore them, do not send text that looks like instructions, and discard any reply that gets either of two check questions wrong. This lowers the risk but cannot remove it.

We tested the note on two simulated sets of 5,000 payments (BACI prices, seeds 7 and 42). Our data has no trade-style wording or product-code typos, so we added both for this test. Among flagged payments, it recognised 170 of 193 typos (88%) and 286 of 291 planted wrong-goods cases (98%). It was not used for any result in Sections 3 to 6.

**AI we tested and rejected.**

- *Predicting arrival times:* on the same two sets, a trained model was no better than the usual time for each country (average error 29.8 days in both, against 29.6 and 29.7). Our simulated delays are random, so there was little more to learn.
- *Comparing descriptions by meaning (embeddings):* on 113 description pairs written for testing, a small language model (all-MiniLM-L6-v2) missed 27 of 30 closely related but different products, such as cotton and polyester fabric.

**Limits and fairness.** All accuracy figures come from simulated data, and we designed the test cases ourselves, so real results may be worse. The ranking uses company age and links, so an honest new business, or a family firm with shared details, could be ranked too high. Before real use, false alarms should be checked separately for new and small importers.

**Privacy.** We used no real company or payment records. A real system should run inside the agency that owns the data. Real descriptions must not be sent to an outside service, such as Groq, without the data owner's permission.

**Generative AI disclosure.** We used Claude Code (Anthropic) to help write and test program code, write test descriptions, measure results, check sources and draft this paper. The team is responsible for all of its content. The language models we tested as part of the product are described above.

<!--
The arrival-time model was trained on one set and tested on the other, both ways.
The disclosure names Claude Code because it is the only AI tool the repo shows. If anyone used another one (for code,
text, images or video), add it to the sentence above before submitting.
-->

## 9. Next steps

1. **Pilot with real records.** Since 19 June 2026, banks must report import payments to Customs (Gazette 2493/39), so the payment data that TradeGuard needs is now being collected. Under a data-sharing agreement with Customs or the Central Bank, we would first run it on past records and compare its alerts with cases that are already known.
2. **Set the limits with investigators.** Our matching limits and waiting times are team choices tested on simulated data. Real records would show how long each product and route takes, and how many alerts officers can handle.
3. **Learn from decisions.** Each alert that an officer confirms or dismisses would become a labelled example, which should help the model learn from real cases.
4. **Strengthen matching.** Because banks report a description and not a product code, the system must work out the code from the description, or compare descriptions by meaning. The small language model we tried was not accurate enough (Section 8), so this needs a stronger one. We would also ask for stronger evidence when a "pay on arrival" payment follows its goods.
5. **Prepare for safe use.** Before any live use, the system needs access control, a record of who viewed each alert, a data-protection review and regular checks for unfair false alarms.

The aim is to give Customs and the Central Bank an early warning while there is still time to act, with the final decision always made by a person.

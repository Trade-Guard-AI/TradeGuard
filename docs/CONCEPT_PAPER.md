<!--
HOW TO USE THIS FILE (this note will not appear in the PDF)

- Write only in your own section. Replace the "To be written" line with your text.
- Limit: 3 to 5 pages in total, so please keep to the word limit in your section.
- Do not explain another section's topic again; write "see Section X" instead.
- Do not invent figures. Every number needs a source or a file in outputs/.
- Role 1 checks duplicates and mismatches at the end and makes the PDF.

USE THESE EXACT FACTS, so that all sections agree:
- USD 4.1 billion a year lost to trade misinvoicing (estimate, Global Financial Integrity)
- About USD 715 million sent abroad between 2023 and 2026 for imports that never arrived (CID investigation)
- 105 short-lived companies that kept changing names
- Gazette 2493/39: since 19 June 2026, banks must report import payments to Customs
- Legal time for goods to arrive after an advance payment: 180 days for most goods, 365 days for
  machinery, up to 730 days with a bank guarantee (Gazette 1739/3, regulation 8)
- Data: synthetic companies, payments and declarations; reference prices from CEPII BACI HS22 V202601, trade year 2024
- Snapshot date 1 December 2026; about 5,000 payments
- Companies split 70% training, 15% validation, 15% test
- Always say "on simulated data" next to any accuracy figure
-->

# TradeGuard AI: Following the Money Until the Goods Arrive

**AIconomy International AI Challenge 2026/27, Sri Lanka Edition**

*Team members: Ravindi Fernando, Sathya Abeytunge, Pasandi Ranganath, Nadhiya Nashath, Anuki Wanniarachchi*

## 1. Problem

When an importer pays a foreign supplier in advance, the dollars leave Sri Lanka before any goods arrive. Most of these payments are honest. A false one looks the same on the day it is made: an invoice, a supplier and a bank transfer. The difference shows only later, when the goods do not come.

This has already happened on a large scale. In July 2026 the Criminal Investigation Department (CID) told Parliament's Committee on Public Finance that about USD 715 million was sent abroad between 2023 and 2026 for imports that never arrived ([News 1st](https://english.newsfirst.lk/2026/07/22/how-715-million-quietly-left-sri-lanka-billion-rupee-scheme-investigators-say-fooled-the-system)). The money went through 105 short-lived companies, which kept changing names and closed after about six months ([Sunday Times](https://www.sundaytimes.lk/260621/news/govt-takes-prompt-action-to-stop-forex-fraud-646962.html)).

It is part of a wider problem. Trade misinvoicing, which means giving false details about traded goods, costs the country an estimated USD 4.1 billion a year (Global Financial Integrity, average for 2009 to 2018, reported by the [Sunday Times](https://www.sundaytimes.lk/220710/news/exporters-importers-shift-rs-13-2-trillion-overseas-via-dodgy-invoicing-488561.html)). Every dollar lost this way is foreign currency that cannot pay for real imports.

The hard part is noticing in time. A customs declaration is filed only when goods arrive, so a payment for goods that never come has no declaration to be compared with (see Section 2). This paper asks a simple question: can we spot these payments early enough to act?

## 2. Existing systems and the gap

*To be written by Role 2 (about 200 words).*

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

**Why matching is the key step.** If a genuine shipment is not found, an honest importer looks like a fraudster. The taxpayer number (TIN) identifies the company but not the shipment. Supplier names contain typing errors, invoice numbers go missing or are replaced, and one payment may arrive as several shipments.

**How it works.** The matcher compares each payment only with declarations under the same TIN that arrived at a possible time. The first pass scores each pair from 0 to 1 using the invoice number (50%), supplier name (30%), product code (10%) and amount (10%), and accepts scores of 0.60 or more. Product code and amount count little on purpose: goods that are undervalued or wrong must still be matched, or they would be mistaken for goods that never arrived. The second pass handles declarations whose invoice number is missing or was replaced. It ignores the invoice, and requires a clearly similar supplier name plus the same product code or nearly the same amount. The weights and limits are visible, so every match can be explained.

**Does it work?** We tested it on four simulated datasets of 5,000 payments each, where the true links are known:

| On simulated data | Same invoice number only | TradeGuard |
| --- | --- | --- |
| Messy declarations linked correctly | 8.8% | **97.1%** |
| All declarations linked correctly | 66.4% | **98.9%** |
| Payments whose goods arrived but were not found | 15.9% | **0.3%** |
| Phantom payments wrongly given a shipment | 0 of 1,000 | 0 of 1,000 |

We designed the errors in this data ourselves, so real records may be harder. One known limit is that a false "pay on arrival" payment could be linked to a recent, unclaimed shipment from the same supplier.

## 4. Dataset

*To be written by Role 2 (about 250 words).*

## 5. Detection methods

### 5a. Flags and company network

*To be written by Role 4 (about 250 words).*

### 5b. Risk ranking

*To be written by Role 3 (about 200 words).*

## 6. Results

*To be written by Role 3 (about 300 words). Matching accuracy is already in Section 3, so please do not repeat it.*

## 7. Impact

**Earlier warning.** Until now, missing goods could be confirmed only after 180 days, according to the Governor of the Central Bank ([EconomyNext, November 2026](https://economynext.com/sri-lanka-plugs-50000-import-advance-loophole-as-banks-customs-tighten-checks-290864/)). For most goods, TradeGuard flags an advance payment with no matching goods after 90 days, half that time. Its watch list shows risky payments even sooner.

**Who benefits:**

- **Customs and the Central Bank** get one ranked list, with the reason and the records for each payment, so officers can start with the riskiest.
- **Honest importers** face fewer needless questions, because genuine delays usually rank below suspicious payments. Section 6 measures this on simulated data.
- **The country** could keep more foreign currency. As an illustration, not a forecast, stopping 1% of the USD 715 million would have kept about USD 7 million in Sri Lanka.

This supports Sustainable Development Goal target 16.4, which calls for reducing illicit financial flows. Real impact can be measured only in a pilot (see Section 9).

## 8. Responsible AI and generative AI disclosure

*To be written by Role 4 (about 200 words).*

<!--
Role 1's input for the generative AI disclosure:
Claude Code (Anthropic) was used to write and test the matching program, to measure its accuracy on
simulated data, to look up the import payment regulations, and to draft Sections 3 and 9 and the
script for Role 1's video clip. The matcher itself uses no generative AI and no language model:
it is weighted fuzzy text comparison.
Other roles: please add your own use here.
-->

## 9. Next steps

1. **Pilot with real records.** Since 19 June 2026, banks must report import payments to Customs (Gazette 2493/39), so the payment data that TradeGuard needs is now being collected. Under a data-sharing agreement with Customs or the Central Bank, we would first run it on past records and compare its alerts with cases that are already known.
2. **Set the limits with investigators.** Our matching limits and waiting times are team choices tested on simulated data. Real records would show how long each product and route takes, and how many alerts officers can handle.
3. **Learn from decisions.** Each alert that an officer confirms or dismisses would become a labelled example for improving the ranking.
4. **Strengthen matching.** We would compare goods descriptions by meaning as well as by product code, and ask for stronger evidence when a "pay on arrival" payment follows its goods.
5. **Prepare for safe use.** Before any live use, the system needs access control, a record of who viewed each alert, a data-protection review and regular checks for unfair false alarms.

The aim is to give Customs and the Central Bank an early warning while there is still time to act, with the final decision always made by a person.

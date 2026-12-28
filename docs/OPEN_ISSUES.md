# Problems Found and How We Settled Them

Building TradeGuard meant testing each part against the others. This is a short record of the problems we found and what we decided. All figures are on simulated data.

**Open:** none.

## Settled

| # | Problem | How it was settled |
| --- | --- | --- |
| 1 | Payments on arrival were dated before their goods came, so they looked like missing goods. | They are now dated on or after delivery, and tests check this. |
| 2 | Goods arriving more than 365 days after payment were ignored. | The limit is now 730 days, the longest period the import rules allow. This does not delay no-arrival flags, which have their own limits. |
| 3 | The parts had not been run together. | One command now runs every step, on the sample and on 5,000 payments. |
| 4 | The prototype needed a source for reference prices. | CEPII BACI (HS22, release V202601, trade year 2024). An offline mode with illustrative prices is also available. |
| 5 | The waiting time before a no-arrival flag had to be chosen. | 30 days for payment on arrival, 90 days for advance payments and 365 days for machinery. These are team choices, not legal deadlines. |
| 6 | Random weights created a diamond payment of about USD 49 billion. | Weights now follow from the price, and each payment is at most USD 500,000. |
| 7 | With harder messy records, matching missed most shipments with a missing or replaced invoice number. | A second matching pass ignores the invoice and needs the same supplier plus matching goods or amount. On four test sets, correct links rose from 84.4% to 99.1%, and honest payments with no match fell from 6.2% to 0.3%. |
| 8 | Honest payments still waiting for goods were missing from the data. | 100 such payments were added, and results are reported for them separately. |
| 9 | Matches with a low score might be ignored by later steps. | Every row in `matches.csv` is an accepted match. With every score set to 0.01, all results stayed the same. |
| 10 | An honest importer who paid after delivery could be flagged. | Goods that arrived up to 60 days before a payment on arrival are now accepted, if the supplier, invoice or payment reference agrees. |
| 11 | Payments on arrival were all made on the delivery date, which is too neat. | They now vary from 0 to 60 days after delivery. |
| 12 | A false payment on arrival could match an unclaimed shipment from the same supplier. | Kept as a known limit. A stricter rule would wrongly flag honest payments whose invoice number is missing or was replaced. |
| 13 | Shell companies were too easy to find, because each group shared exactly the same details. | Groups are now connected in eight different ways, details are typed differently, and some honest companies share a building or a director's name. |
| 14 | The change in issue 13 made earlier results out of date. | All figures were measured again on 28 December 2026. |
| 15 | No simulated phantom payment is 181 to 399 days old, but honest waiting payments often are, so the model can partly learn an age gap. | Kept as a known limit and tested. With the gap filled, 98.0% of fraud was caught and 0.9% of honest payments were flagged. The model found more phantoms than the flags alone (96.6% against 86.9%) but flagged more honest waiting payments (51.5% against 39.4%). |

## Reference: legal time limits for advance payments

Goods must reach Sri Lanka within this time after an advance payment (Special Import License and Payment Regulations No. 1 of 2011, Gazette Extraordinary 1739/3 of 2 January 2012, regulation 8):

| Case | Limit |
| --- | --- |
| Most goods, regulation 8(1) | 180 days |
| Machinery and heavy equipment, regulation 8(1) | 365 days |
| Advance payment combined with a letter of credit, regulation 8(2) | 365 days |
| Longer periods covered by a bank guarantee or standby letter of credit, regulation 8(3) | Until the cover ends or 730 days, whichever is first |

Gazette 2493/39 of 18 June 2026 did not change these limits. It added bank reporting to Customs and importer registration. Sources: [2012 gazette](https://faolex.fao.org/docs/pdf/srl207782.pdf), [2026 gazette](https://media.adaderanaenglish.lk/articles/cmqkcg7im0000356qiz3rmj5s/documents/2493-39_20260619_083356_925.pdf), [Cabinet decision, July 2026](https://www.cabinetoffice.gov.lk/cab/index.php?option=com_content&view=article&id=16&Itemid=49&lang=en&dID=14052).

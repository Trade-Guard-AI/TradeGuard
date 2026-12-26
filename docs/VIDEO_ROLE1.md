# Video clip, Role 1: 1:30 to 3:30

Topic: the solution and how matching works. The script is about 270 words, which fits two minutes at a calm pace. The example is real output from `samples/`: payment `PAY0000027`.

| Time | On screen | Say |
| --- | --- | --- |
| 1:30 | Title: "Start from the payment" | Today, Customs checks a payment only when a customs declaration is filed. If the goods never arrive, there is no declaration, so there is nothing to check. TradeGuard AI turns this around. We start from the payment and ask: did the goods arrive, and are they what was paid for? |
| 1:50 | Architecture diagram (paper, Section 3) | There are six steps. We match payments to customs declarations. We flag what looks wrong. We link related companies. We rank the cases by risk, explain each one in plain language, and show them on a dashboard. |
| 2:10 | `PAY0000027` next to its five declarations | The first step, matching, is harder than it sounds. In our simulated data, this importer paid 24,566 dollars for one order. It arrived as five shipments. All five have a different invoice number, and the supplier's name is written differently every time. If we searched for the invoice number, we would find nothing, and an honest importer would look like a fraudster. |
| 2:35 | The four clues with their weights: 50, 30, 10, 10 | So we compare four clues: invoice, supplier name, product code and amount. If the invoice is missing or was replaced, a second pass uses the other three. Here, it finds all five shipments, and their values add up to exactly what was paid. |
| 2:55 | Results table (paper, Section 3) | We tested this on 20,000 simulated payments. Comparing invoice numbers alone linked only 9 percent of the messy declarations. Our matcher linked 97 percent. And none of the 1,000 phantom payments was wrongly given a shipment. |
| 3:15 | `PAY0000021`: no matching declaration | This payment is different: 120,506 dollars, paid in March 2024, and no matching goods. That is the kind of case we want investigators to see first. Next, we'll show you the data behind this. |

## Before recording

- Run `python src/match.py --input samples` and open `outputs/matches.csv`, filtered to `PAY0000027`.
- If Role 2 regenerates the samples, check that both payments still look like this.

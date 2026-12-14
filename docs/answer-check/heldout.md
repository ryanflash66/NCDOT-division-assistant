# Answer check off vs on: Held-out set

Off: `openai-site-dar748-check-off`. On: `openai-site-dar748-check-on`. 284 items answered in both runs.

| | Check off | Check on |
|---|---|---|
| Right value | 227/241 (94%) | 227/241 (94%) |
| Confident wrong answers | 6/284 (2%) | 8/284 (3%) |
| Wrong answers shown with no warning | 6/284 (2%) | 8/284 (3%) |
| Total time p50 / p95 | 5.0 s / 8.3 s | 5.4 s / 7.8 s |

- Answers checked: 262 of 262 answered
- Verdicts: not_supported 3, partially_supported 5, supported 254; flagged 8
- Catch rate (wrong answers flagged): 0/8 (0%)
- False alarm rate (right answers flagged): 8/241 (3%)
- Judge step: p50 2.0 s, p95 2.6 s
- Judge tokens per answer: 1598 in, 50 out; about $0.18 per 100 answers

Wrong answers caught: none

Wrong answers missed: tmsd-h053, tmsd-h114, tmsd-h116, utilities-h078, utilities-h109, utilities-h110, wztc-h102, wztc-h106

Right answers flagged: tmsd-h013, tmsd-h112, utilities-h026, utilities-h057, utilities-h081, utilities-h108, wztc-h016, wztc-h045

## Judge's reasons for the flagged answers

- tmsd-h013: The passage states that all fatal investigations were processed through the tracker as of July 2018, but does not establish when that practice began or rule out January 2016.
- tmsd-h112: The OCR lists “2/3 A,” “D,” and “Near Side Widening,” but does not establish that 2/3 A is the taper length ahead of D.
- utilities-h026: The UAM supports the 15-customer threshold for a utility providing service to the public, but the question does not establish that this water system provides service to the public.
- utilities-h057: The passage does not establish that the 60-inch minimum in the figure applies to the height of the Type III barricade.
- utilities-h081: The passage supports Section 1.14 and the no-expense compliance measure, but does not identify the section’s title as “Enforcement.”
- utilities-h108: The passage states that no reversion clause is required when property is sold at fair market value, but it does not identify that provision as 23 CFR 710.409.
- wztc-h016: The passage says reviews are “bi-annual,” which is ambiguous and does not establish that they must occur every two years.
- wztc-h045: The chart supports approximately 200 feet for exactly 35 mph, but the passage does not establish that the row is labeled “≤35 mph”; its extracted text reads “= 35.”

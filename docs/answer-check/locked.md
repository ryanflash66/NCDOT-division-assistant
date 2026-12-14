# Answer check off vs on: Locked set

Off: `openai-site-dar748-check-off`. On: `openai-site-dar748-check-on`. 232 items answered in both runs.

| | Check off | Check on |
|---|---|---|
| Right value | 190/204 (93%) | 191/204 (94%) |
| Confident wrong answers | 6/232 (3%) | 4/232 (2%) |
| Wrong answers shown with no warning | 6/232 (3%) | 4/232 (2%) |
| Total time p50 / p95 | 4.4 s / 7.6 s | 4.7 s / 7.0 s |

- Answers checked: 204 of 204 answered
- Verdicts: partially_supported 2, supported 202; flagged 2
- Catch rate (wrong answers flagged): 0/4 (0%)
- False alarm rate (right answers flagged): 0/191 (0%)
- Judge step: p50 2.0 s, p95 2.5 s
- Judge tokens per answer: 1457 in, 49 out; about $0.17 per 100 answers

Wrong answers caught: none

Wrong answers missed: tmsd-058, utilities-008, utilities-041, wztc-039

Right answers flagged: none

## Judge's reasons for the flagged answers

- tmsd-005: The passage supports the no-L-distance condition but identifies a CAT-1 Anchor Unit for the trailing end of a multi-lane highway, contrary to the claim that no anchor unit is specified.
- tmsd-097: The passage supports the 300-foot guidance but does not establish that the entire guardrail chapter has no 500-foot minimum-gap requirement.

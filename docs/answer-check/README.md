# Answer check (DAR-748): results

Two sets of test questions were run against the live app twice, once with the answer check off and once with it on (December 14, 2026). Details for each set are in [heldout.md](heldout.md) and [locked.md](locked.md). [flagged-answer-preview.jpg](flagged-answer-preview.jpg) shows how a flagged answer looks on the page.

## Summary for Dr. Namian

We added an optional second step that rereads each answer next to the manual pages it cites and warns the reader when the pages don't clearly back the answer up. We tested it on 445 questions that have a known right answer. It did not make answers more accurate (94% either way), and it did not catch any of the 12 wrong answers: it judged all 12 as backed by their pages. In the ones we read, the answer did repeat what its cited page says, but the page was the wrong one for the question or didn't cover the whole question. A check that compares the answer with its own pages can't see that kind of mistake. It also flagged 8 correct answers (about 2%) as unconfirmed. It adds about 2 seconds to each answer and costs about 17 to 18 cents per 100 questions, so cost is not a concern. Our recommendation is to leave it off in the live app for now and put the effort into finding the right pages in the first place, which is where the remaining mistakes come from.

| | Check off | Check on |
|---|---|---|
| Accuracy (right value, both sets) | 417/445 (94%) | 418/445 (94%) |
| Wrong answers caught by the check | n/a | 0 of 12 |
| Correct answers wrongly flagged | n/a | 8 of 432 (2%) |
| Added time per answer | n/a | 2.0 s typical, 2.6 s slow end |
| Cost per 100 questions (check only) | n/a | about $0.18 |

## Notes

- **Where the test ran.** The check-off runs used production. The check-on runs used a preview deploy with the same settings (`RERANK_CANDIDATES=20`) plus `ANSWER_JUDGE=on`. A preview has 1 CPU and production has 2, so total answer times from the two runs can't be compared directly. The added time above is the check's own step (`timing_ms.judge`), measured on every answer. It runs at the same time as the number cross-check, so when both run, the wait goes up by less than 2 seconds.
- **Run to run variation.** The model gives slightly different answers from one run to the next, so the off and on runs got a few different questions wrong (held-out: 6 off, 8 on; locked: 6 off, 4 on). The catch rate counts the wrong answers in the check-on run.
- **Not scored.** Two locked-set answers were flagged on questions without a right value to score (tmsd-005, tmsd-097). The tmsd-005 reason points to an actual contradiction with the cited page, so the check can still catch a few unscored mistakes.
- **Spend.** The four runs together (about 1,030 answers, about 470 of them checked) brought December's OpenAI spend from $2.57 to $9.49, against the $45 limit and $50 budget. The check runs only on the OpenAI model, never on free models, and stops when the monthly limit is reached.

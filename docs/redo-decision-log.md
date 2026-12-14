# Decision log: the table and figure retrieval redo (DAR-652)

This log records how the NCDOT division assistant's retrieval was redone (Linear DAR-652 and its sub-tickets DAR-653 to DAR-659). For every decision it gives:
- the question we were trying to settle;
- the options, including the rejected ones;
- the evidence;
- what we chose and why;
- what would change our mind;
- what went wrong or surprised us.

Failures are kept in.

## Summary in plain language

- **The problem.** Dr. Namian found answers that cited the right manual but the wrong page. Some citations were in fact correct but looked wrong: the page number printed on the paper differs from the PDF reader's page number. Others were real misses, mostly in tables and drawings that the text extraction read badly.
- **Fixed:**
  - Every citation now shows the printed page next to the PDF page.
  - Tables are stored row by row with their labels.
  - Tables that run over a page break are joined.
  - Captions and table numbers are searchable.
  - Numbers in an answer are checked against the cited page.
  - An answer that cites nothing is asked again for its source.
- **What we measured.** We wrote 280 questions with known answers and pages, and split them into 48 for tuning and 232 that are locked. On the locked questions, after versus before:
  - The value was right 183 of 204 times, against 179.
  - The cited page was right 120 of 190 times, against 94.
  - Both the value and the page were right 117 of 204 times, against 93.
- **Since then:** the citation fix took the cited page from 27 of 39 to 37 of 39 right, measured on the 48 tuning questions only.
- **What is still wrong:**
  - 8 of 232 locked answers state a wrong number with a citation: the model read the wrong cell of the right table.
  - 14 of 204 answerable locked questions are refused.
  - We read the locked questions' misses to find their causes, so they no longer give a clean after-number. A fresh set is next (DAR-661).

## How to read the numbers

- **Count, then interval.** "120/190 (56–70%)" means 120 right out of 190 cases where the measure applies. The range is the 95% Wilson interval: with this many questions, the true rate is probably inside it. Two numbers whose ranges overlap a lot are not clearly different.
- **The two splits.**
  - **Locked split:** 232 questions, 204 of them answerable. It is frozen by a hash (`evaluation/locked/LOCKED.sha256`) and never used to choose between options.
  - **Tuning split:** 48 questions, 41 answerable. Options are compared here.

  Unless a number says "tuning", it is from the locked split, one run each.
- **Metrics:**
  - **"Right page in top 5":** search found a chunk from the right page among the 5 passages the model reads.
  - **"Value right":** the answer contains the expected value after normalising units and number formats.
  - **"Cited page right":** every page the answer cites is the expected page.
  - **"Strict":** the value and the cited page are both right.
  - **"Confident wrong answer":** a wrong value shown with a citation.
- **Baseline caveat.** The "before" numbers ran the new answering code on the old index, with the new keyword field off and every chunk reranked. The old code has no test runner. So "before" is the old data and search, not the old prompts.

## Results table (locked split, one run each)

From `docs/locked-set/baseline-pre-answers.md` and `docs/locked-set/final.md`, section "By stratum / Split". 204 answerable questions and 28 unanswerable ones.

| | before the redo | after PR #41 |
|---|---|---|
| right page in top 5 | 183/204 (85–93%) | 183/204 (85–93%) |
| right page first | 144/204 (64–76%) | 152/204 (68–80%) |
| value right | 179/204 (83–92%) | 183/204 (85–93%) |
| cited PDF page right | 94/185 (44–58%) | 120/190 (56–70%) |
| cited printed page right | 0/145 (0–3%) | 84/147 (49–65%) |
| value and cited page right | 93/204 (39–52%) | 117/204 (50–64%) |
| confident wrong answer | 6/232 (1–6%) | 8/232 (2–7%) |
| answerable question refused | 19/204 (6–14%) | 14/204 (4–11%) |
| unanswerable question answered | 4/28 (6–31%) | 4/28 (6–31%) |

PR #42 (citation fix) was measured on the tuning split only: see D15.

---

## D1. How do we measure whether a change helps? (DAR-653)

- **Question:** Can we trust a before/after number at all?
- **Options:**
  - Keep the two hand-picked sets used in DAR-651: 15 image/table questions and 83 known-page questions.
  - Grade with an AI judge.
  - Write a larger set with known pages and grade it by rule.
- **Evidence:**
  - On 15 questions, one question is worth 6.7 percentage points, and those 15 were also the ones the DAR-651 fixes were tuned on.
  - A rule-based scorer gives the same grade every time and needs no paid model.
- **Chose:**
  - 280 questions (wztc 100, utilities 80, tmsd 100): 245 answerable, 35 that must be refused.
  - Each answerable question records the gold document, PDF page, printed page and value.
  - Split by hash into 48 tuning and 232 locked; the locked items are frozen with `LOCKED.sha256`.
  - A rule-based scorer with Wilson intervals (`evaluation/locked/score.py`).
  - Every run that touches the locked split is logged in `docs/locked-set/RUNS.md`.
- **Rejected:**
  - The 15/83 sets as the result: too small and already tuned on.
  - An AI judge as the main grader: it isn't deterministic, and the better judges are paid.
- **Would change our mind:** if open-ended answers became common, rules can't grade them, and a judge checked against hand grades would be needed.
- **Went wrong / surprised us:**
  - **Inconsistent edge-case labels.** The three division files label the same case differently (`rotated` vs `rotated_text`, `cross_ref` vs `cross_reference`), so edge-case counts split across labels.
  - **Scorer too strict on extra pages.** An answer that also cites a correct second page is failed; 10 such misses need a hand check.
  - **Locked split run 10 times.** That is 8 retrieval-only runs (the baseline, the final ranking and 6 reranker variants) and 2 answer runs (before and after), all logged in `RUNS.md`. The variant runs only reported options already picked on the tuning split (D10).
  - **Locked set no longer clean.** After the final run, we read the locked misses to find their causes (D15). See D17.

## D2. Printed page numbers in citations (DAR-654)

- **Question:** Why did a correct citation ("page 37") look wrong to Dr. Namian?
- **Options:**
  - Keep the PDF index only.
  - Use the PDF's own page labels only.
  - Read the number printed on the page.
- **Evidence:**
  - Only 988 of 5,924 pages have a PDF page label.
  - 840 of those labels differ from the PDF index.
  - Reading footers and headers as well, with a check that the numbers run in sequence through the document, found a printed number on 5,107 of 5,924 pages (86%).
  - Source: `docs/page-identity.md`.
- **Chose:**
  - Find the number from the PDF label first, then the footer, then the header, accepted only when it advances page by page.
  - Store it on every chunk.
  - Show "p.13 (PDF page 37)" in the answer, the API and the Sources panel; the link still opens the PDF at page 37.
- **Effect:** cited printed page right went from 0/145 to 84/147 (49–65%) on the locked split.
- **Rejected:** labels only, which would cover just 17% of pages.
- **Would change our mind:** if readers find the two numbers confusing, show the printed one only.
- **Surprised us:** 17 documents print no page number at all (scanned chapters, drawings, memos). Their citations show only the PDF page.

## D3. Page images in the Sources panel (DAR-654)

- **Question:** Should the reader see the cited page as an image?
- **Chose:** built it behind `RENDER_PAGES=1`, first off in production, then switched on in production on Dec 14 (DAR-665).
- **Why it was off:** the rendered pages could have added to the Vercel function bundle, which has a 500 MB limit and was about 340 MB before this work.
- **Why it fits:** the images are static files served from the CDN, outside the function. The `RENDER_PAGES=1` preview build kept the function at 135.21 MB, the same as production. 5,797 citable pages make 247.5 MB of images.
- **Cost:** each production build downloads the 58 PDFs and renders the pages, so it takes about 4 minutes instead of 21 s.
- **Cache:** `/pages/` images are cached for a week. The URLs are not content-hashed (`<division>/<document>/<page>.jpg`), so a re-rendered page can stay stale in a browser for up to that week.

## D4. How tables are written into the index (DAR-655)

- **Question:** How do we stop a table row losing its unit and header? Example: TMP Design Manual PDF p.37, where the rotated "Offset (ft)" header was attached to the first row only.
- **Options:**
  - Keep the plain Markdown grid.
  - Fill spanned headers forward and repair rotated row headers.
  - Also write each row as labelled text ("Offset (ft)=14 | … | Design Speed (mph): 40=27.42"), the common practice for searching tables.
- **Evidence:**
  - Tests show p.37, p.38 and the turn-radius table now return labelled rows.
  - Locked set, right page in top 5 on table questions: 53/58 after against 55/58 before (both splits). Value right on table questions improved.
- **Chose:** all three. Splits repeat the caption and header and keep a label's rows together.
- **Went wrong / surprised us:**
  - **Crowding.** The labelled rows add chunks per table page. On several questions one page filled 3 of the 5 slots and pushed the gold page out, so the "table questions improve or stay equal" target was not met on retrieval (inside the intervals).
  - **Header-joining risk.** A rule that rejoins header words cut by a column boundary reads `17a | x` as one word. It would also join a real "Speed | mph" header into "Speedmph". This is not yet fixed.
- **Would change our mind:** if a fresh set shows the crowding costs more than the labels gain, keep one labelled chunk per table page (see D11).

## D5. Tables that continue on the next page (DAR-655)

- **Question:** Should a table that runs over a page break be joined into one chunk?
- **Evidence:**
  - The corpus audit found 166 candidate breaks. 131 of them are in two documents: the Traffic Services Legal Guide and Division 11 Combined.
  - 20 breaks were opened by hand: 15 continue, 5 don't.
  - The first rule found 7 of the 15 continuations (precision 1.00, recall 0.47). After tuning it found 12 of 15, with no wrong merges (precision 1.00, recall 0.80). Source: `docs/table-merge-check.md`.
- **Chose:** the tuned rule. A joined chunk keeps both pages and cites "pp.13–14 (PDF pages 37–38)".
- **Caveat:** the rule was tuned on the same 20 breaks it was scored on, so 0.80 is optimistic.
- **Surprised us:** two of our own reports counted a joined table under its first page only, so 25 pages looked as if they had lost all their text: the build report, fixed in PR #41, and `docs/no-text-pages.md`, fixed with this log. None had.

## D6. Flag bad tables at index time instead of fixing them (DAR-655)

- **Chose:** flag empty headers, wrong column counts, very little text, broken header text, a missing caption and rotated pages, and write a build report per document (`docs/build-report-final.json`).
- **Result:**
  - 2,773 of 3,815 table chunks are flagged.
  - 1,717 have a flag other than "no caption", mostly empty headers (1,382).
- **Why flag only:** the flags show where extraction is weak. Fixing each class is separate work, and some may need a vision model (D7).

## D7. Which PDF reader (DAR-656)

- **Question:** Is our reader (pymupdf4llm with RapidOCR) the right one, or would Docling or MinerU do better on our hardest pages?
- **Evidence:** 117 hard pages from 38 documents, all run on CPU (`docs/extraction-bakeoff.md`):

| reader | table cells right (30 hand-checked) | numbers kept vs text layer | no-text pages read | CPU seconds per page |
|---|---|---|---|---|
| pymupdf4llm + RapidOCR (kept) | 24/30 | 0.95 | 21/26 | 2.5 |
| Docling 2.147 | 23/30 | 0.87 | 22/26 | 19.3 |
| MinerU 4.1.7 (medium) | 22/30 | 0.79 | 21/26 | 6.2 |

  MinerU's high mode (a vision model) took up to 1,219 s on one page and was no more accurate.
- **Chose:** keep the current reader for every page. Neither alternative wins any class of page.
- **Rejected:** Docling and MinerU. Both lose more numbers and are slower.
- **Not decided by us:** a paid vision model for drawings and failed scans. At list price that is about USD 4.7 to 7.8 for the 1,178 flagged pages. It needs Dr. Namian's approval and nothing was run.
- **Corrected claim:** a research note said Docling scores "99.8% vs 66.6%". That figure compares two chunking methods on 9 questions, not two PDF readers, so it was not used.

## D8. A keyword field for captions and table numbers (DAR-657)

- **Question:** How do we find "Table 3-2" or a document code like 04091 when meaning-based search treats them as noise?
- **Options:**
  - Keep the single keyword field.
  - Add a separate, boosted field with captions, table, figure and section numbers, document codes and titles (a "BM25F" field).
  - Filter by the ID instead of boosting.
- **Evidence:** on the 83 known-page development questions, right page in top 5 was 74/83 with the keyword search off and 77/83 with it on. Source: `docs/page-aggregation.md`, development set.
- **Chose:** the boosted field (boost 1.5), plus question parsing that boosts a named ID twice. It is a boost, never a filter, so a chunk without the ID can still win.
- **Rejected:** filtering. One wrong ID read from the question would hide the right page.

## D9. Rank whole pages instead of chunks? (DAR-657)

- **Question:** When a table is split into several chunks, should the page be scored as a whole?
- **Evidence:**
  - Locked split, right page first / in top 5: page-max 147 / 177, page-sum 138 / 178, no aggregation 147 / 180.
  - Tuning split: also no better.
  - Sources: `docs/locked-set/reranker-pick.md`, `docs/page-aggregation.md`.
- **Chose:** keep it off (`PAGE_AGGREGATION=off`).
- **Why it failed:** the top page's second chunk takes a slot that a different, sometimes correct, page held before.
- **Would change our mind:** the untested variant (sum, with at most one chunk per page) is worth a try against the crowding in D4.

## D10. Which reranker (DAR-657)

- **Question:** Does the reranker hurt on tables? A research note cited one benchmark where a similar reranker lowered scores.
- **Options:**
  - No reranker.
  - MiniLM-L-6 on every chunk (the old default).
  - MiniLM-L-6 on text chunks only.
  - MiniLM-L-12.
  - bge-reranker-base.
  - jina-turbo.
- **How we picked:** on the tuning split first, then reported once on the locked split.
- **Tuning evidence** (right page first / in top 5, 41 answerable): text-only 33 / 39, old default 32 / 38, no reranker 31 / 39, L-12 32 / 38.
- **Locked split** (`docs/locked-set/reranker-pick.md`):

| variant | right page first | right page in top 5 |
|---|---|---|
| MiniLM-L-6, every chunk | 147/204 (66–78%) | 180/204 (83–92%) |
| no reranker | 136/204 (60–73%) | 183/204 (85–93%) |
| **MiniLM-L-6, text chunks only (chosen)** | **152/204 (68–80%)** | **183/204 (85–93%)** |
| MiniLM-L-12 | 147/204 (66–78%) | 180/204 (83–92%) |

- **Chose:** `RERANK_TEXT_ONLY=on`. Tables keep their search order and are not sent to the reranker. The gain is inside the intervals: small, not proven.
- **Rejected:**
  - MiniLM-L-12: the same results at about 6 times the size.
  - bge-reranker-base: too large for the Vercel bundle.
  - jina-turbo: ranked below no reranker on the development sets.
- **Corrected claim:** the research note's "reranker drop" is one small model on one benchmark. It was a reason to test, not evidence on its own.
- **Surprised us:** timings were measured on a machine at 100% CPU, so `docs/reranker-ab.md` gives relative times only.

## D11. Pages with no text: scans, drawings, sideways pages (DAR-658)

- **Question:** How do we search pages whose text layer is empty or sideways?
- **Options:**
  - OCR as before.
  - OCR that retries other orientations when the first reading is poor.
  - Add a caption chunk for each figure.
  - Have a vision model describe each drawing (paid).
- **Chose:**
  - OCR with the orientation retry.
  - Flags on low-confidence and rotated OCR (17 chunks).
  - A figure chunk per caption, holding the caption, nearby lines and the drawing's OCR labels.
  - No generated descriptions, since those need Dr. Namian's approval.
- **Evidence:** locked and tuning splits, right page in top 5: scan 17/19 against 16/19 before; figure 17/17 against 16/17.
- **Correction to the DAR-658 ticket comment.** The "32 image-only and 7 text-loss pages" were counted against an index from before DAR-651. Against the pre-redo index (after DAR-651's OCR), the audit leaves 6 image-only and 5 text-loss pages, and the redo fixed none of them (`docs/no-text-pages.md`, regenerated against the final index):
  - 5 are blank scanned pages.
  - 1 is a photo page.
  - 4 are tables with rotated header text, or a form whose boxes are dropped.
  - 1 is a sideways map legend.

  The rotated ones need a text-layer fix, not OCR.

## D12. Checking the numbers in an answer (DAR-659)

- **Question:** In a safety setting, a wrong number is worse than "I could not find it". Can we catch one?
- **Chose:**
  - Every number with its unit in the answer must appear in the passages the answer cites, after normalising commas, fractions and unit spellings.
  - If not, the model is asked once more.
  - If the number is still missing, the answer is shown with an "unverified" warning.
- **Evidence:**
  - A test with a deliberately wrong number is caught.
  - The turn-radius question was right 3 of 3 times.
  - Locked split: 2 of 132 cited answers flagged, and both flags were false alarms.
  - 8 of 232 answers were confident and wrong, and the check caught none of them. In all 8 the wrong number is on the cited page; the model read the wrong cell or row.
- **Lesson:** the check catches made-up numbers, not misread tables. That needs a second opinion (DAR-663).

## D13. Merge 16 pull requests on one branch, rebuild once

- **Question:** Merge the 16 sub-ticket PRs one by one, or together?
- **Chose:** one integration branch (PR #41), one full index rebuild, one before and one after run.
- **Why:** many PRs touch the same files (`ingest.py`, `loader.py`, `retrieval.py`). Merging one at a time would mean 16 rebuilds of about 44 minutes each, and numbers measured on in-between states.
- **Went wrong:**
  - The first rebuild was killed when the session ended; it was rerun detached.
  - Two merges needed hand fixes: the OCR flags and the table flags, and the figure chunks' printed pages.

## D14. Answers that cite nothing (PR #42)

- **Question:** Why was the cited page right only 120/190 times on the locked split?
- **Evidence:** reading the final run's misses:
  - **Locked split:** 61 of the 70 citation misses, 61/70 (77–93%), cited nothing at all. When the model did cite, the page was right 120/129 (87–96%).
  - **Both splits:** 72/82 (79–93%) and 147/157 (89–97%). These are the figures the earlier ticket comments quoted.
  - The free model replied with the bare value ("5 feet"). Over both splits the value was right in 69 of the 72 uncited answers.
- **Options:**
  1. Cite the best-ranked passage that contains the answer's numbers. Replayed on the cached answers: 43 right pages, 19 wrong.
  2. The same, but only when exactly one passage contains them: 33 right, 1 wrong, 38 left uncited.
  3. Ask the model once more to cite its passage.
- **Chose:** 3, then 2 as a fallback.
- **Rejected:** 1, which gave the wrong page 19 times in 62.
- **Went wrong:** asked again, the model sometimes re-read the table and changed a right value (Detail 3-2A: 5 ft became 6 ft, 330 ft became 290 ft; tuning split). Fix: the second answer is kept only if it keeps every number of the first.
- **Tuning split only** (`docs/locked-set/tuning-final2.md`, `tuning-cite2.md`):

| | before | after PR #42 |
|---|---|---|
| cited PDF page right | 27/39 (54–81%) | 37/39 (83–99%) |
| value right | 39/41 (84–99%) | 39/41 (84–99%) |
| value and cited page right | 27/41 (51–78%) | 37/41 (77–96%) |
| confident wrong answer | 0/48 (0–7%) | 0/48 (0–7%) |

- **Caveat:** 39 questions are few, and the interval runs from 83% to 99%. The locked split was not rerun: its misses were read to design this fix, so it would flatter it (D17).

## D15. Give the model 8 passages instead of 5?

- **Evidence:**
  - The right page is in the top 8 for 231 of 245 answerable questions (both splits), and in the top 40 for 241.
  - On the tuning split, 8 passages gave 0 refusals instead of 2.
  - But one first answer read the wrong row of Detail 3-2A, a confident wrong answer (1/48 against 0/48). Source: `docs/locked-set/tuning-cite2-k8.md`.
- **Chose:** keep `TOP_K=5`.
- **Would change our mind:** a guard against wrong-row reads (DAR-664, with DAR-663).

## D16. One gold-label fix on the tuning split

wztc-088 expected "2 submissions", and the scorer failed the answer "2". "2" was added as an accepted answer. This is a tuning item; the locked items are unchanged, and `python -m evaluation.locked.run check` passes.

## D17. The locked set is no longer a clean test

- **Question:** Can the locked split give the after-number for PR #42?
- **What happened:** to find why citations failed, we read the locked misses after the final run. Any fix designed from them will look better on those questions than it really is.
- **Chose:**
  - Report #42 on the tuning split only.
  - Write a fresh held-out set before claiming an after-number (DAR-661).
- **Related:** DAR-651's 15-question image/table set (15/15 after the redo) is only a regression check: it was the set DAR-651 was tuned on. It is not a result.

## D18. The methods document and one report per ticket (DAR-660)

- **Question:** Can a reader with no context follow how the redo was done, without reading every ticket?
- **Chose:**
  - `docs/redo-methods.md`: the plain summary first, then the pipeline, the test-set protocol, the corpus audit, the edge-case matrix (what the test set covers), limits, and sources marked independent or vendor. The same text is published as a Claude Doc tab.
  - `docs/redo-reports/`: one short report per sub-ticket, with before and after on the same questions, the raw results files, and the command and commit.
- **Evidence it needed:** the edge-case matrix was counted from `final.json`, merging the labels the division files spell differently. 20 of the 32 edge cases in the research note have 8 or more locked questions, 3 have 1 to 7, and 9 have none (degraded scans, ranges, superseded editions, multi-column order, symbols, duplicate sections across divisions, lists over a page break, missing variables, revision marks).
- **Surprised us:**
  - **Footnote questions moved the wrong way:** value right went from 10/13 (50–92%) to 8/13 (36–82%) on the locked split, and 2 of the 8 confident wrong answers are footnote questions (0 before). That is inside the intervals, but it is the one type that got worse.
  - **Not every question is cross-division:** 17 of the 280 are asked from the target division itself.
- **Not done:** nothing was rerun for this entry; every number comes from the runs already logged in `docs/locked-set/RUNS.md`.

## D19. A held-out test set, and the first clean number (DAR-661, DAR-718)

- **Question:** How good is the assistant on questions nobody tuned for?
- **Chose:**
  - A new set, `evaluation/heldout/`: 311 questions (286 locked, 25 tuning) on pages no older test set uses, written from the PDF pages by three authors who could not see the old questions, any run report or the index.
  - The 12 edge cases the old set had no or few questions for go into the same set before the freeze (DAR-718), so there is one clean set, not two.
  - A `behaviour` field per question: answer, refuse, correct a false premise, or ask for a missing variable. Lists need every item. Missing-variable questions get their own score and stay out of the value rate.
  - One fixed tag per edge case, enforced, so the coverage matrix is generated and not merged by hand.
  - Frozen by hash in commit 34eb374 before the one scored run.
- **Evidence (locked split, one run, free models):**
  - value right 201/242 (78–87%); cited PDF page right 207/237 (83–91%); both right 180/242 (69–79%).
  - confident wrong 31/286 (8–15%); answerable refused 19/256 (5–11%); must-refuse answered 4/30 (5–30%).
  - missing variable handled 9/14 (39–84%); no answer without a citation.
  - 31 of 32 edge cases have 8 or more locked questions.
- **Surprised us:**
  - **Confident wrong answers are much more common than the old set showed** (8/232 there). The new set has more hard cases, so the two are not a before and after, but 25 of the 31 are on ordinary answer questions.
  - **The citation fix held:** 72 of the old set's 82 citation misses were uncited answers; here none is uncited.
  - **Lists over a page break:** 6 of 14 came back cut short, with a citation.
  - **Superseded editions and marked-up revisions are rare in these documents:** 9 real old/new pairs in all, and no strikethrough or revision bars.
- **Not done:**
  - The OpenAI path is not scored: the key is only in Vercel.
  - No person reviewed the questions; 32 gold values were read off page images with no machine check.
  - The tuning split is small (25), because the authors chose pages that hash to the locked side for the priority cases.
  - Out of scope has 7 locked questions, one short of the bar.
- **Report:** `docs/redo-reports/dar-661-heldout-set.md`; run `docs/heldout-set/baseline.md`.

## Corrected claims from the research notes

Three claims in `.handoff/redo-nov4/` were checked against the original sources and corrected before use:
1. **Docling "99.8 vs 66.6":** a chunking comparison on 9 questions, not a reader comparison (D7).
2. **MinerU's licence:** Apache 2.0 with extra terms, not AGPL.
3. **The reranker drop:** one small model on one benchmark (T2-RAGBench, arXiv 2506.12071), not a general finding (D10).

## How to reproduce

Windows, from the repository root, with `OPENROUTER_API_KEY` in `.env`. The answer runs use free models; the free daily quota is shared, so a run may stop and resume.

```bash
.venv\Scripts\python -m pytest tests/
.venv\Scripts\python -m evaluation.locked.run check
.venv\Scripts\python -m evaluation.locked.run run --label tune-check --split tuning --stage all
.venv\Scripts\python -m evaluation.locked.run run --label tune-retrieval --split tuning --stage retrieval
.venv\Scripts\python -m prototype.ingest --ocr --reuse hosted/index
.venv\Scripts\python -m prototype.build_report --index hosted/index --markdown
.venv\Scripts\python -m prototype.no_text_pages --baseline <pre-redo index> --index hosted/index
```

- **The locked split** is run with `--split locked` (or `all`), at release only. Each such run is appended to `docs/locked-set/RUNS.md`.
- **Changed answering code** gets `--tag NAME`, so cached answers are not reused. `TOP_K` other than 5 is added to the cache key automatically.

| run | commit | index | settings |
|---|---|---|---|
| before (`baseline-pre`, `baseline-pre-answers`) | d0868dc, e7574ac | pre-redo index, 10,746 chunks (main at 8feefe6) | keyword field off, every chunk reranked |
| after #41 (`final`) | e7574ac | `hosted/index`, 13,240 chunks | defaults below |
| reranker variants (`locked-retrieval-*`) | d60f7d0 | same | `RERANK_MODEL`, `RERANK_TEXT_ONLY`, `PAGE_AGGREGATION` per variant |
| #42 tuning (`tuning-final2`, `tuning-cite2`, `tuning-cite2-k8`) | 3d0adb9 | same | `--tag cite2`; `TOP_K=8` for the last |

Shipped defaults:

| setting | value |
|---|---|
| `TOP_K` | 5 |
| `RERANK_CANDIDATES` | 40 |
| `KEYWORD_SEARCH` | on |
| `KEYWORD_FIELD_BOOST` | 1.5 |
| `KEYWORD_ID_BOOST` | 2 |
| `RERANK_TEXT_ONLY` | on |
| `PAGE_AGGREGATION` | off |
| `FUSION_WEIGHTS` | 1,1 |
| RRF k | 60 |
| BM25 k1 / b | 1.2 / 0.75 |
| `RENDER_PAGES` | on in production since Dec 14 (D3, DAR-665) |

Models: `nvidia/nemotron-3-ultra-550b-a55b:free`, then `nvidia/nemotron-3.5-super-vl:free`, then `google/gemma-4-31b-it:free`.

## Known limits and open risks

Each item maps to a Sprint 5 ticket.

| limit | numbers | ticket |
|---|---|---|
| No clean after-number: the locked split was read for causes | — | DAR-661: a fresh held-out set of 200+ questions |
| Answerable questions refused | 14/204 locked (4–11%) | DAR-662 |
| Wrong cell read from the right table, shown with a citation | 8/232 locked (2–7%), none caught by the number check | DAR-663: two-model agreement on numbers |
| The model sees 5 passages while the right page is often 6th to 8th | in top 8 for 231/245 (both splits) | DAR-664: 8 passages with a wrong-row guard |
| Page images not in production | — | DAR-665 |

Also open, without a ticket yet:
- **Scorer:** it fails an answer that also cites a correct second page (10 misses to hand-check).
- **Edge-case labels:** inconsistent across divisions.
- **Header rule:** the "Speed | mph" joining risk (D4).
- **Table crowding:** labelled rows crowd the top 5 (D4).
- **Unfixed pages:** the 5 text-loss and 6 image-only pages (D11).
- **Paid vision model:** the decision is with Dr. Namian (D7).

## DAR-662. Why does the assistant refuse questions its documents answer, and what should the retry do?

- **Question:** 16 of 245 answerable questions were refused in the final run (14/204 on the locked split). Is that the model, the search, the retry rule, or the pages?
- **Evidence** (`docs/redo-reports/dar-662-refusals.md`, retrieval only on the cached final run):
  - In 14 of the 16, the chunk holding the answer was not among the passages the model read: 13 ranked 6th or lower (6th to 25th, two not in the 40), and 2 pages have no useful text (tmsd-022, tmsd-026).
  - Only wztc-029 was a plain model miss: the answer cell was in the passages and both models refused.
  - The old retry re-read the same 5 passages with the next model. 12 of the 16 got it; all 12 refused again.
  - 4 of the 16 never got a retry: their top reranker score (-1.61 to 0.48) was under the 1.0 bar. On the tuning split the 7 must-refuse questions scored -1.51 to 3.96, so the score no longer separates the two.
  - The user-reported "What are the NC-PCB dimensions?" was refused because 12 labelled-row chunks of one Standard Specifications table (bolt washer dimensions) took ranks 1 to 12; the TMP manual's sentence was 34th.
- **Chose:**
  - A refused question's retry also shows up to 15 more chunks from the reranked 40 (`SECOND_LOOK_PASSAGES`), in rank order, at most 2 table chunks per page, numbered after the first five, with a rule to look again at table cells, figure text and table notes.
  - Retry down to a top score of -2.0 (`RETRY_MIN_SCORE`, was 1.0).
  - `TOP_K` stays 5: the first answer reads exactly what it read before.
- **Results** (tuning split, `dar-662-before` against `dar-662-after`): answerable refused 2/41 (1–16%) → 1/41 (0–13%); unanswerable answered 0/7 (0–35%) → 0/7 (0–35%); value right 39/41 (84–99%) → 40/41 (87–100%); critical 0/48 (0–7%) both. The NC-PCB question answered 10 ft long, 24 in wide at the base, 32 in high, cited to PDF p.32 (printed p.8), 3 of 3 runs.
- **Surprised us:**
  - Capping every chunk of a page, not only tables, would have dropped wztc-053's table note: its page had already given two table chunks.
  - The remaining tuning refusal (wztc-037) did get the second look; the free provider timed out on it.
- **Not done:**
  - No table cap on the first top 5 (it changes every answer; with DAR-664).
  - The no-text pages (tmsd-022, tmsd-026) need an index rebuild or a vision model.
  - The held-out after-number (DAR-661 set) is for the coordinator.

## DAR-717. Why are footnote questions answered from the table instead of its note?

- **Question:** Footnote questions were the one type that got worse in the redo (D18): value right 10/13 (50–92%) → 8/13 (36–82%) on the locked split. Was the note missing from what the model saw, or did the model read past it?
- **Evidence:** the three locked misses were read for the cause only (D17). In all three the note never reached the model (chunk numbers on main, 5d6f713):
  - FHWA road user cost report p.50: "Note: Reported for work zones with active work and temporary lane closure." became the caption of Table 25 (#4835, #4836); Table 24's chunk #4834 had no note.
  - Same report p.41: Table 12's "Source: … Current year CPI: 193.396" began the next prose chunk (#4772), apart from the table chunks #4760–#4771.
  - Standard Specifications p.580: pymupdf4llm dropped "A. Use a 5% acetic acid solution …" from the sideways table; the page's text layer has it.
- **Options:**
  1. A prompt rule only ("answer from the note"). It cannot help when the note is not in the passages, which was all three cases.
  2. Keep the note lines under a table in the table's chunks, put back a note the reader dropped, and add the prompt rule for questions that name a note.
  3. Put the notes in a separate chunk tagged with the table number. The passage merge would still have to bring it next to the right rows, and retrieval would have to rank it.
- **Chose:** 2. Notes go at the end of every piece of the table as a "Notes:" block (left as prose when longer than a third of a chunk); a table joined over a page break takes the notes under its continued part; chunks with notes are tagged `notes` and get "table notes footnotes" in the keyword field; `NOTE_RULE` is added only when the question says note, footnote or superscript, so every other prompt is unchanged.
- **Went wrong:** the first rebuild took section headings ("A. Control Strategies", trans_mgmt_plans.pdf) and hollow bullets ("o Pickups & vans", FHWA report) as notes. Fix: a lettered line counts only when the table marks a cell with its letter. One false positive is left (trans_mgmt_plans.pdf p.94, a repeated heading).
- **Index:** 13,240 → 13,272 chunks; 523 chunk texts added and 491 removed on 101 pages; 418 chunks on 100 pages carry notes.
- **Tuning split** (`docs/locked-set/dar-717-before.md`, `dar-717-after.md`; 14 of 48 items asked again, the 34 with identical model input carried over):

| | before | after |
|---|---|---|
| footnote, value right | 1/1 (21–100%) | 1/1 (21–100%) |
| table and table_id, value and cited page right | 11/11 (74–100%) | 11/11 (74–100%) |
| all, value right | 38/41 (81–97%) | 38/41 (81–97%) |
| all, right document in top 5 | 41/41 (91–100%) | 40/41 (87–100%) |
| confident wrong answer | 1/48 (0–11%) | 1/48 (0–11%) |

- **Surprised us:** two of the three misses were fixed by the index alone; their questions never say "note" (Table 24's conditions, Table 12's CPI), so the prompt rule does not fire for them. On the local app all three now answer right with the right page (3/3, 44–100%), but these are the items the fix was designed from.
- **Not done:** no held-out after-number yet (the coordinator runs it); the locked split was not rerun; p.581's note is still glued into the table's first header cell; notes printed at the page foot, below other prose, are not moved.

## DAR-664. Show 8 passages instead of 5, with a wrong-row guard?

- **Question:** does a row-label check make it safe to give the model 8 passages (D15)?
- **Chose:**
  - Built the check (`hosted/divrag/rowcheck.py`, setting `ROW_GUARD`, default off). `TOP_K` stays 5; the held-out run decides.
  - It flags a number that sits in a table row the question's labels do not point to, when another row of that table carries them; it stays quiet when it cannot tell.
- **Evidence** (tuning split, 48 items; report `docs/redo-reports/dar-664-top-k-8.md`):
  - refusals on answerable items: 2/41 (1-16%) at 5 passages, 0/41 (0-9%) at 8;
  - value right 39/41 (84-99%) and 40/41 (87-100%); value and cited page right 38/41 (81-97%) and 36/41 (74-95%);
  - confident wrong 0/48 (0-7%) and 1/48 (0-11%), the Detail 3-2A answer again (290 ft, the 50 mph row);
  - median answer time 6.1 s and 9.3 s; the passages block is 47% longer (median 9,092 and 13,338 characters).
  - The guard changed no column: flagged 0 and false flag 0 with it on, at both settings (computed on the same answers).
- **Surprised us:** Detail 3-2A is a scanned drawing; its cited text is OCR with the table's rows jumbled, so there are no rows for a row check to read. Across the 80 cited answers, 23 cite a passage with a parsable table row and 8 have the answer's number in one, so the check applies to few questions.
- **Not done:**
  - A live run with `ROW_GUARD=on`; the guard columns are offline on the same answers (call budget).
  - A check on conditions the answer restates ("50 mph, ADT 600-2000" against the question's 60 mph, 800-2000) would catch Detail 3-2A, but it also flags answers that mention another speed legitimately.
  - Column labels.

## DAR-663. Can a second model catch a number read from the wrong cell?

- **Question:** 8 of 232 locked-split answers were confident and wrong with the wrong number printed on the cited page, so the number check (D12) passes them. If a second free model answers the same question from the same passages, does a disagreement on the numbers catch those, and at what cost?
- **Chose:**
  - `NUMBER_AGREEMENT` (default `off`). When on and the final answer states numbers, the next free model in `OPENROUTER_MODELS` after the one that answered (never that model, never one that refused before a retry, never OpenAI) is asked the same messages. Code: `hosted/divrag/agreement.py`, hooked at the end of `Answerer._answer`.
  - Compared: the numbers that answer the question. Left out: citation markers, page references, identifiers ("Table 6-1", "Detail 3-2A"), and numbers the question gave. Normalization is `numbers.py`'s, with inches and feet compared as lengths.
  - A first-answer number is flagged when the second answer leaves it out **and** states a number of the same kind the first doesn't. Only leaving a number out is not a disagreement.
  - Flagged numbers go into `unverified`, so the scorer's `flagged` and `false_flag` count them. The payload's `second_opinion` (`model`, `agreed`, `numbers`, `disagreed`, `instead`) lets the page say "A second model reading the same pages gave … instead" instead of "the cited pages don't contain this".
  - Runs **after** the answer is final, not alongside the first call. Only numeric answers need it, a refusal needs none, and the numbers compared are the final answer's (after retry, recite, recheck). Alongside, every question would spend a second call of the shared daily free quota. It needs 15 s of the budget left (as the retry does), gets at most 20 s, uses a plain (non-streamed) call so the second answer never replaces the text on the page, and shows a live step, "Asking a second model to check the numbers…". A failed, late, refused or number-free second answer leaves the answer as it is.
- **Evidence** (tuning split; `docs/locked-set/dar-663-off.md`, `dar-663-on.md`). "Off" covers 47 of the 48 items: one call failed to connect. "On" covers the first 24 items (`--limit 24`, all TMSD and 8 Utilities items), because the 120-call cap allowed no more.

| | off (n=47) | on (first 24) |
|---|---|---|
| value right | 38/40 (83–99%) | 22/22 (85–100%) |
| confident wrong answer (critical) | 0/47 (0–8%) | 0/24 (0–14%) |
| cited answers flagged | 0/38 (0–9%) | 1/22 (1–22%) |
| right-value answers wrongly flagged (false_flag) | 0/38 (0–9%) | 1/22 (1–22%) |
| answer time, median / p90 | 6.0 s / 16.6 s | 15.1 s / 18.8 s |

  - **Catches:** none were possible. Neither run had a cited answer with a wrong value, so the catch rate is 0 of 0 and the tuning split can't measure it. Even the locked split's 8 cases would give an interval about 60 points wide. The held-out set has to say whether the check catches anything.
  - **The one flag was a false alarm.** utilities-042, a phone number: the first model gave (919) 733-4420, which is right, and Nemotron 3.5 Super gave 733-4440.
  - **The second model was mostly unavailable.** The check ran on 20 numeric answers, and the second model answered only 5/20 (11–47%): 4 agreed, 1 disagreed. The other 15/20 (53–89%) failed after about 13 s each. Nemotron 3.5 Super returned 504 ("operation was aborted"), and the fallback, Gemma 4 31B, was "temporarily rate-limited upstream". The refusal retries in the "off" run failed the same way.
  - **Added time.** The `agree` step took a median of 13.0 s (p90 14.2 s) over the 20 numeric answers. When the second model answered, it took 0.6–1.3 s. Paired by item, total time on minus off had a median of +4.5 s and p90 +12.9 s (n=23). The paired figure is noisy because the first call's time varies between runs.
  - End to end on port 8063 with the setting on, the numeric question tmsd-029 took 14.7 s on `/api/ask` (second model agreed after 10.7 s) and 16.1 s on `/api/ask/stream` (second model failed; skipped silently). The stream ended with `done`, and its payload had the same keys as `/api/ask`.
- **Surprised us:** the code review found that "each states a number the other doesn't" would flag context numbers of other kinds ("45 mph" against "12 %") and "18 in" against "1.5 ft". Pairing by unit and comparing lengths fixed both before the run was scored. The 5 opinions the run got come out the same under the fixed rules.
- **Not done:**
  - The default stays `off`. That changes only after the coordinator's held-out measurement, and only once a second free model answers reliably. As of Nov 11 it doesn't, so the check mostly adds about 13 s and catches nothing.
  - No paid second model was tried (free models only).
  - The held-out catch and false-flag rates are the coordinator's to run.

## DAR-732. Where do the confident wrong answers come from?

- **Question:** the held-out run of production on OpenAI (PR #60, rescored by PR #61) has 28/286 confident wrong answers. Before more fixes, which part of the pipeline produces them: retrieval, reading tables, maps and drawings, the PDF-to-text step, pictures, or documents that disagree?
- **Chose:**
  - Read all 28 (reply, gold item, retrieved and cited pages, indexed text of the gold page at the run's index) and put each in one bucket: A never found, B misread, C must-refuse answered, D test wrong, E documents disagree. A vs B: A if any part of the answer was in a passage that never reached the model.
  - A second label per item says how bad it is: wrong value, incomplete, wrong refusal behaviour, or not an error.
  - Report for Dr. Namian in plain language: `docs/redo-reports/dar-732-accuracy-investigation.md`; per item: `dar-732-buckets.json`.
- **Evidence:**
  - Buckets: A 10/28, B 5/28, C 4/28, D 9/28, E 0/28.
  - 12/28 are not errors: 9 reworded right answers the scorer's wording match missed, 2 declines in the model's own words ("The UAM does not specify ..."), 1 right formula cited from the FHWA guide instead of the UAM. Real problems: 16/286 (wrong value 6, incomplete 7, wrong refusal behaviour 3).
  - Page type for A and B (15): list over a page break 5, plain text 4, map or drawing 2, rotated 2, scanned 1, table 1.
  - 5 of the 6 wrong values are on pages with no text layer (OCR): a lost ½ (tmsd-h009, utilities-h056), a chart label next to the arrow (tmsd-h049), reversed column order on sideways tables (tmsd-h052, tmsd-h019). Image-read items: 5/31 critical against 23/255 for the rest.
  - Page-break lists: 8/15 critical against 20/271; 5 real (incomplete), 3 scorer misses. `with_following` adds one following chunk for the top two pages only, and that chunk is often on the same page.
  - The free retry model ended 26 questions; 3 of them are in the 28 (tmsd-h019, h082, h100), all real.
  - Documents disagreeing caused none of the 28. 4 were answered from another document because the named one never arrived; 3 of those agree with it. The locked run's wztc-075 (NCDOT buffer 240 ft vs MUTCD 425 ft at 50 mph) is the one real state-vs-federal conflict seen.
- **Surprised us:** the scorer still misses 11/28. PR #61's rules were not widened on the held-out set on purpose (that would tune them on it); the wording misses ("75 and 90 degrees" vs "75 degrees", "prohibits" vs "prohibited") should be fixed from the tuning split.
- **Not done:**
  - Only the image-read gold values among the 28 were rechecked (tmsd-h049 against the page image: 3:1 is right); the other 26 image-read gold values were not.
  - These 28 held-out items were read in detail, so by the held-out rules they are development items now. They need replacing (or leaving out, said so) before the next clean held-out number. Left for the PM.
  - No fixes; DAR-733 (page images for drawing and table pages) is the next ticket this one unblocks.

## DAR-737. Fix the scorer's 11 misses and replace the 28 read items

- **Question:** DAR-732 found 11 of the 28 confident wrong answers on the OpenAI held-out run were right replies the scorer missed (9 reworded values, 2 declines in the model's words). Which general rules fix them without accepting wrong answers, and what does the saved run score with them?
- **Chose:** six scorer-only rules (`evaluation/locked/normalize.py`, `score.py`; the hosted number guardrail's `normalize()` is unchanged). None names an item; each is tested with a negative case.
  - A range or list states its first number with the unit of its last: "between 75 and 90 degrees" states 75 degrees, "15 to 50 feet" states 15 feet (tmsd-h016, tmsd-h085).
  - A phrase value's words side by side in another order, with nothing else between them: "crossings at grade" / "at-grade crossings", "long project duration" / "the project has a long duration" (tmsd-h089, wztc-h079). Never for values with a number ("Class 2 or 3" is not "Class 3 or 2").
  - A leading quantifier takes up to two modifiers before its noun, as a number already did: "all projects" / "all Federal-aid projects" (utilities-h066).
  - Words compare without one plural or past-tense ending (-es, -ed, -s, -d, -e; not -ing): "prohibited" / "prohibits" (utilities-h087).
  - An acronym and its spelled-out form are the same on either side, and once per match a second word joined by "and"/"or" may sit inside the value: "Implement the TMP" / "implement the transportation management plan (TMP)", "Revise the TMP" / "revise and implement the TMP" (wztc-h097).
  - A decline may use a contraction ("The documents don't state ...", wztc-h072) or name the document by its acronym as the subject ("The UAM does not specify ...", utilities-h090). "require" is left out of the acronym form: "FHWA does not require ..." is a rule, not a gap.
- **Evidence (rescore of the saved answers, no new calls):**
  - Locked set (`docs/locked-set/`, 14 reports): no item changes under any rule.
  - Held-out OpenAI run (`openai-site-main`): confident wrong 28 -> 18 /286, value right 213 -> 220 /242, strict 197 -> 204 /242, answerable declined 6 -> 8 /256, must-refuse answered 4 -> 2 /30. Of the 11 misses, 9 now score right; utilities-h058 (a decline in the model's words, real per DAR-732) moves from confident wrong to declined; one other held-out answer, uncited and without the value, now counts as declined (not read). Left as misses: tmsd-h097 ("currently connect" answered "existing ... connect") and wztc-h031 ("appropriate action" answered "an appropriate TMP"): paraphrases no general rule separates from wrong answers.
  - Free-model held-out runs: baseline 25 -> 21 /286, after-dar-662 25 -> 21, after-dar-663 26 -> 22 /274, after-dar-664-k8 28 -> 24 /281, after-dar-717 22 -> 19 /285; every change is one of the 28 read items.
  - The 18 remaining include 3 non-errors (tmsd-h097, wztc-h031, utilities-h080 cited from the FHWA guide instead of the UAM), so the real rate on this run is 15/286 confident wrong plus utilities-h058 declined.
- **Second part: the 28 read items.** DAR-732 read 28 held-out items in detail (its 28 confident wrong answers), so they are development items now (README, "Rules"). They are retired to `evaluation/heldout/retired/dar-737.json` (each with `replaced_by`; not loaded by any command) and replaced by 28 new items of the same kind, written blind (no model replies, run reports or index read) on pages no held-out, locked or development item uses. Authoring notes: `docs/heldout-set/authoring-dar-737.md`. Back to 286 locked items (311 with tuning); `HELDOUT.sha256` re-frozen (`f9666e88...`).

  | Retired | New | Kind |
  |---|---|---|
  | wztc-h031 | wztc-h101 | list over a page break |
  | wztc-h032 | wztc-h102 | list over a page break, appendix |
  | wztc-h033 | wztc-h103 | list over a page break |
  | wztc-h043 | wztc-h104 | refusal, revision marks ("(Vacant)" contact) |
  | wztc-h072 | wztc-h105 | refusal, not in the documents |
  | wztc-h079 | wztc-h106 | multipage table continuation |
  | wztc-h086 | wztc-h107 | cross-reference |
  | wztc-h097 | wztc-h108 | chapter page |
  | utilities-h056 | utilities-h106 | stamped scan |
  | utilities-h058 | utilities-h107 | same section in two divisions |
  | utilities-h066 | utilities-h108 | false premise, two-column page |
  | utilities-h072 | utilities-h109 | list over a page break |
  | utilities-h073 | utilities-h110 | list over a page break |
  | utilities-h074 | utilities-h111 | slide figures, list over a page break |
  | utilities-h080 | utilities-h112 | symbols (inch marks) |
  | utilities-h087 | utilities-h113 | false premise |
  | utilities-h090 | utilities-h114 | refusal, not in the documents |
  | tmsd-h009 | tmsd-h107 | scanned drawing |
  | tmsd-h016 | tmsd-h108 | threshold |
  | tmsd-h019 | tmsd-h109 | sideways scanned table, merged header |
  | tmsd-h024 | tmsd-h110 | clarify (area type) |
  | tmsd-h049 | tmsd-h111 | scanned figure, equation |
  | tmsd-h052 | tmsd-h112 | sideways drawing with a near-identical twin |
  | tmsd-h082 | tmsd-h113 | clarify (speed) |
  | tmsd-h085 | tmsd-h114 | list over a page break, units |
  | tmsd-h089 | tmsd-h115 | same section in two divisions |
  | tmsd-h097 | tmsd-h116 | list over a page break |
  | tmsd-h100 | tmsd-h117 | refusal, not in the documents |

  - Where a spec could not be matched: wztc has no unused "Reserved" section left, so wztc-h104 asks for a contact printed as "(Vacant)"; utilities-h107 drops `multi_column` (no unused two-column utilities page shares text with another division); tmsd-h112 drops `not_first_row_col` (its twin is a drawing, not a table).
  - Six new values rest on reading the rendered page (scans, sideways pages, drawings: utilities-h106, utilities-h111, tmsd-h107, tmsd-h109, tmsd-h111, tmsd-h112); every other value and list part matches its gold page's text.
  - Six kept locked items share a gold page with a retired one (tmsd-h058, tmsd-h092, utilities-h055, utilities-h081, wztc-h057, wztc-h080). Their own replies were not read for DAR-732, so they stay; the page was seen.
  - Runs before this change were scored on the old 28; a run after it is not comparable item for item on those 28, only as a rate.

## DAR-736. Bring the next page when a list or table runs over a page break

- **Question:** 5 of the 7 incomplete answers on the OpenAI held-out run were lists that continue on the next page (DAR-732), and `with_following` often adds a chunk from the same page. How can every passage whose list or table runs over a page break bring its continuation, without paying for every page end?
- **Chose:** for every passage the model reads, add the next page's first chunk when the page's last line (after dropping folios, footnotes and running footers) is a list item or table row or leads on (`:`, `;`, `,`, "and", "or"), **and** the next page's first line is a list item or table row; mirror it for a passage that starts a page mid-list. Contents pages (leader dots) never count. When the continuation is missing, the passage is marked "may continue" and the prompt tells the model to say so. Report: `docs/redo-reports/dar-736-page-break.md`.
- **Evidence:**
  - Retrieval on the 286 held-out questions: 137 change; mean passage text 10,536 -> 12,097 characters (+14.8%); chunks 6.34 -> 7.29; gold pages among the passages 239 -> 245 of 272. About +$0.0004 a question on gpt-6.1-terra.
  - Paired free-model run on those 137 (main vs this branch, DAR-737 scorer): confident wrong 10 -> 5, value right 101 -> 105 /112, strict 89 -> 95, over-refusal 3 -> 3 /117, must-refuse answered 2 -> 1 /20. Nothing got worse. All 5 gains are DAR-732-read items (development); the other 132 changed questions didn't move.
  - The five DAR-732 page-break items answer with the full list locally (5/5).
- **Rejected:** counting an unfinished sentence at a page end as running over: 194 questions changed instead of 137, +34% context instead of +15%, for 2 more gold pages.

## DAR-733. Show the model the page image for scanned, sideways, table and figure pages

- **Question:** do page images sent with the passages lower confident wrong answers and raise value right on the held-out set, and at what cost?
- **Chose:** keep `PAGE_IMAGES_TO_MODEL` **off**. The code is on main behind the setting (PR #67). The ticket's rule (on only if confident wrong goes down and value right goes up) is not met. Report: `docs/redo-reports/dar-733-page-images-run.md`.
- **Evidence:** two OpenAI runs on the same 286 locked items (before DAR-737's swap), same night, DAR-737 scorer. Control: live site, images off (`openai-site-dar735`). Images: CLI preview with images on (`openai-site-dar733-images`).
  - Confident wrong 16 -> 17 /286; value right 222 -> 222 /242; strict 202 -> 199; answerable declined 6 -> 6; must-refuse answered 1 -> 2 /30.
  - The images fixed the 3 scan or sideways misreads DAR-732 found (tmsd-h009, tmsd-h019, tmsd-h052); 3 other questions lost their value. That is within the run-to-run spread: the control differs from Nov 16 by as much.
  - Cost about +80% a question (about $0.0027 -> $0.0049). The estimate said +21%: gpt-6.1-terra billed about 1,300 input tokens an image, not 404.
  - Mean answer time 6.8 s -> 8.5 s.
- **Found:** `includeFiles: public/**` put the 247.5 MB of rendered pages into the function (547 MB > 500 MB), so `RENDER_PAGES=1` could never deploy. Fixed in PR #67 (`public/{*,assets/**}`).
- **Next, if wanted:** images for scans and sideways pages only (the 3 fixes are all of that kind; about half the images), measured on the new held-out set with a repeated control.

## DAR-738. Held-out run on the new 286-item set with production as of Nov 17

- **Question:** what does production score on the held-out set now that DAR-736's page-break fix is live and DAR-737 has swapped the 28 read items?
- **Chose:** record `openai-site-dar738` as the current production number. Nothing changes in the code. Report: `docs/heldout-set/openai-site-dar738.{md,json}`.
- **Run:** Nov 17, live site (deployment `dpl_4To5cpHgfCvnctAPDYK879yBFVoe`, main at b7de568 with #69 and #70, `PAGE_IMAGES_TO_MODEL` off), the 286 locked items after DAR-737 (hash check passes), DAR-737 scorer, fresh cache tag so no earlier answer was reused. gpt-6.1-terra answered all 286; the free backup never answered; 0 errors. Median answer 7.2 s, p90 9.6 s. Cost about $1.32 (site spend ledger $4.56 -> $5.88; the ledger is shared, so this is an upper bound; estimate was $1.10-1.30).
- **Numbers (95% Wilson):**

  | | this run (new set) | `openai-site-dar735` (old set, before #69) |
  |---|---|---|
  | Value right | 226/242 (90-96%) | 222/242 (88-95%) |
  | Cited PDF page right | 228/249 (87-94%) | 223/251 (84-92%) |
  | Confident wrong | 7/286 (1-5%) | 16/286 (3-9%) |
  | Answerable declined | 8/256 (2-6%) | 6/256 (1-5%) |
  | Must-refuse answered | 0/30 (0-11%) | 1/30 (1-17%) |
  | Strict (value and page) | 209/242 (81-90%) | 202/242 (78-88%) |
  | Clarify right | 14/14 | 12/14 |

- **How to read the comparison:** as rates only. 28 of the 286 items changed, and the 28 removed were picked because they had failed (DAR-732), so part of the drop in confident wrong comes from the swap, not from the code. The intervals for confident wrong overlap. The page-break strata moved the expected way (list over a page break: value right 10/14, confident wrong 4/14; before 7/14 and 7/14), but that edge case also had items swapped.
- **Not read:** per the held-out rules, only the tables were read; no item's reply was opened, so all 286 stay locked.

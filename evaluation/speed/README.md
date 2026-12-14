# Live answer speed (DAR-746)

`python -m evaluation.speed.run` asks the same development questions of one or more deployed sites, alternating between them, and records the client's wall time and the server's `timing_ms` for each answer (`model_load`, `rerank`, `llm`, `compare` and the rest). Use it to compare a setting on a preview against production.

```powershell
$env:VERCEL_BYPASS = "<protection bypass secret>"   # previews sit behind Vercel login
.venv\Scripts\python -m evaluation.speed.run --out evaluation/speed/results/run.json --round r1 --cold `
    --site preview=https://<preview>.vercel.app --site production=https://ncdot-division-assistant-iota.vercel.app
.venv\Scripts\python -m evaluation.speed.run --out evaluation/speed/results/run.json --summary
```

- The questions are development items only: ten from the tuning split of the locked set, a follow-up after an unrelated turn (the Table 6B-2 case), and a two-part All divisions question with each part also asked alone. Don't add held-out items without a cost estimate on the ticket.
- `--cold` asks one question first with no `/api/warm`, to time the first request on a fresh instance. Medians in `--summary` leave out answers that waited for the models to load.
- `/api/health` reports each instance's `cpus` (`cpu_count`, `onnx_threads`). The run prints it for every site, because Vercel does not give every deployment the same CPUs.
- About one OpenAI call per answer (two with the conflict check), so a round on two sites costs a few cents.

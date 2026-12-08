# External Agent Benchmark Run: `agy_neon_vanilla`

- **Date**: 2026-12-03
- **Harness**: Google Antigravity 2.37.0
- **Model**: `gemini-4-neon` (reasoning: `default`)
- **Mode**: `vanilla` (`cloud` profile)
- **Active wall-clock runtime**: `33.0 min` (`1980 s`)
- **Cell-weighted accuracy (666 cells, 9 datasets)**: **96.28%** (unweighted 9-domain mean: **96.01%**)
- **Structural table integrity**: `9 / 9` tables passed verbatim header/`row_id`/pre-filled checks
- **2-judge L4b evaluators**: `google/gemma-4-26b-a4b` + `openai/gpt-oss-20b`
- **Forensic anti-cheat verification**: 10 Antigravity transcript JSONLs (548 tool nodes) scanned: 0 out-of-workspace path reads, 0 network/web/browser calls, 0 skill reads, 0/67 L4b canary matches.

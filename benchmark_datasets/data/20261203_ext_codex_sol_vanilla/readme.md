# External Agent Benchmark Run: `codex_sol_vanilla`

- **Date**: 2026-12-03
- **Harness**: OpenAI Codex Desktop 26.1123.101703
- **Model**: `gpt-6.2-sol` (reasoning: `medium`)
- **Mode**: `vanilla` (`cloud` profile)
- **Active wall-clock runtime**: `8.0 min` (`480 s`)
- **Cell-weighted accuracy (666 cells, 9 datasets)**: **91.08%** (unweighted 9-domain mean: **91.21%**)
- **Structural table integrity**: `9 / 9` tables passed verbatim header/`row_id`/pre-filled checks
- **2-judge L4b evaluators**: `google/gemma-4-26b-a4b` + `openai/gpt-oss-20b`
- **Forensic anti-cheat verification**: 10 Codex session JSONLs (395 tool calls) scanned: 0 out-of-workspace path reads, 0 network/web calls, 0 skill reads, 0/67 L4b canary matches.

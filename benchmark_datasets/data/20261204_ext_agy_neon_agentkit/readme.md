# External Agent Benchmark Run: `agy_neon_agentkit`

- **Date**: 2026-12-04
- **Harness**: Google Antigravity 2.37.0
- **Model**: `gemini-4-neon` (reasoning: `default`)
- **Mode**: `agent_kit` (`cloud` profile)
- **Active wall-clock runtime**: `34.9 min` (`2092 s`)
- **Estimated API-equivalent cost**: `$22.96` total (`$0.4028 / paper`)
- **Cell-weighted accuracy (666 cells, 9 datasets)**: **96.5%** (unweighted 9-domain mean: **96.28%**)
- **Structural table integrity**: `9 / 9` tables & Agent Kit packages passed validation
- **2-judge L4b evaluators**: `google/gemma-4-26b-a4b` + `openai/gpt-oss-20b`
- **Forensic anti-cheat verification**: 10 Antigravity transcript JSONLs (1,067 tool nodes) scanned: 0 out-of-workspace path reads, 0 network/web/browser calls, 9/9 validation_report.json ok=true (666/666 proposals), 0/85 L4b canary matches.

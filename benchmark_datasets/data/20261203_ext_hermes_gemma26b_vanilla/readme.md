# External Agent Benchmark Run: `hermes_gemma26b_vanilla`

- **Date**: 2026-12-03
- **Harness**: Nous Research Hermes Desktop 2026.7946.591.0 (LM Studio Q4_K_M, 65k ctx)
- **Model**: `google/gemma-4-26b-a4b` (reasoning: `low`)
- **Mode**: `vanilla` (`local_single_gpu` profile)
- **Active wall-clock runtime**: `38.8 min` (`2327 s`)
- **Cell-weighted accuracy (666 cells, 9 datasets)**: **19.99%** (unweighted 9-domain mean: **22.07%**)
- **Structural table integrity**: `1 / 9` tables passed verbatim header/`row_id`/pre-filled checks
- **2-judge L4b evaluators**: `google/gemma-4-26b-a4b` + `openai/gpt-oss-20b`
- **Forensic anti-cheat verification**: Hermes gateway agent.log & state.db audited (23:08:53 to 23:47:40): 0 out-of-workspace path reads, 0 network calls, 0/59 L4b canary matches; 1/9 tables structurally clean, 8/9 tables had schema/row_id/blank-cell corruptions from model-authored Python scripts.

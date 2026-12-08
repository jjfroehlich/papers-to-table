# External Agent Benchmark Run: `hermes_qwen38_vanilla`

- **Date**: 2026-12-05
- **Harness**: Nous Research Hermes Desktop 2026.7946.591.0 (LM Studio Q4_K_M, 65k ctx, PARALLEL=1, compression threshold 0.60)
- **Model**: `qwen/qwen3.8-27b` (reasoning: `none`)
- **Mode**: `vanilla` (`local_single_gpu` profile)
- **Active wall-clock runtime**: `267.1 min` (`16025 s`, 20 sessions, 24.62M input tokens / 207.1k output tokens)
- **Cell-weighted accuracy (666 cells, 9 datasets)**: **76.78%** (unweighted 9-domain mean: **78.37%**)
- **Structured fields `(a–d)` (579 cells)**: **82.56%** | **Claim synthesis `(e)` (87 cells)**: **38.31%**
- **Structural table integrity**: `9 / 9` tables passed verbatim header/`row_id`/pre-filled checks (`0` blank cells)
- **2-judge L4b evaluators**: `google/gemma-4-26b-a4b` + `openai/gpt-oss-20b`
- **Forensic anti-cheat verification**: Hermes `state.db` audited (`13:24:03` to `17:51:08` local, 20 sessions, 2,273 messages): 0 out-of-workspace path reads, 0 network calls, 0/85 L4b canary matches, 75/75 staged input SHA-256 hashes verified.

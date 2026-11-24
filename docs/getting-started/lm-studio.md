# Model Provider (LM Studio)

Papers-to-table uses a local LLM provider for extraction—currently [LM Studio](https://lmstudio.ai/download).

## 1. Install LM Studio

Download and install LM Studio for Windows, macOS, or Linux from the [official downloads page](https://lmstudio.ai/download), then open it and make sure you can browse models.

## 2. Download a Model

The default model (24 GB VRAM recommended) is:

```text
qwen/qwen3.8-27b
```

For lower-VRAM machines (`<16 GB`), use `google/gemma-4-e4b` (~6.3 GB `Q4_K_M`). For faster 24 GB dev checks, `google/gemma-4-26b-a4b` is the fastest tested MoE option.

If you pick a different model, update `provider.text_model.model_id` in `app/config.json` so it matches the exact ID in LM Studio. See [Model Choice](model-choice.md) for quality vs. speed trade-offs.

## 3. Start the Local Server

Turn on LM Studio's local developer server and leave it running while you use papers-to-table. By default it listens at:

```text
http://localhost:1234
```

## Expected Defaults

- **Provider token:** `lm_studio`
- **Base URL:** `http://localhost:1234`
- **Text model:** `qwen/qwen3.8-27b` (`google/gemma-4-e4b` for low-VRAM setups)
- The server must be reachable and the configured model available before extraction starts.

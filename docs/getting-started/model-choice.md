# LM Studio and models

Papers-to-table runs local open-weights models through [LM Studio](https://lmstudio.ai/download) so your PDFs and tables stay on your machine.

## LM Studio setup

1. Download and install LM Studio for Windows, macOS, or Linux from [lmstudio.ai/download](https://lmstudio.ai/download).
2. Download a `Q4_K_M` model that fits your GPU from the table below. All five models support both text extraction and optional figure review.
3. Open LM Studio's **Developer** tab and turn **Start Server** on at `http://localhost:1234` (you can check `http://localhost:1234/v1/models` in a browser). Papers-to-table loads your configured model at the required context length (`16384` tokens in `app/config.example.json`), so you do not need to load weights manually.

## Recommended models by GPU

Benchmarked on 9 scientific datasets (57 PDFs, 666 cells) at `Q4_K_M` and `temperature: 0.0` on an RTX 3090 (24 GB VRAM):

<table class="metric-table">
  <thead>
    <tr>
      <th>Model ID (Q4_K_M)</th>
      <th>GPU tier</th>
      <th class="num">Accuracy (%)</th>
      <th class="num">Synthesis (%)</th>
      <th class="num">Runtime (min)</th>
      <th>Notes</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><code>qwen/qwen3.8-27b</code></td>
      <td>24 GB (default)</td>
      <td class="num" style="background:#99d6cf">88.6</td>
      <td class="num" style="background:#a7dcd6">58.7</td>
      <td class="num" style="background:#d6ecea">199</td>
      <td>Highest accuracy; reliable abstention</td>
    </tr>
    <tr>
      <td><code>thinkingmachines/inkling-2-mini</code></td>
      <td>24 GB</td>
      <td class="num" style="background:#a4dad4">87.2</td>
      <td class="num" style="background:#99d6cf">61.5</td>
      <td class="num" style="background:#f4f6f9">386</td>
      <td>Best local synthesis (~2× slower)</td>
    </tr>
    <tr>
      <td><code>google/gemma-4-26b-a4b</code></td>
      <td>24 GB (fast)</td>
      <td class="num" style="background:#bfe5e0">80.2</td>
      <td class="num" style="background:#cae7e4">45.9</td>
      <td class="num" style="background:#a7dcd6">135</td>
      <td>Fast 24 GB model for quick iteration</td>
    </tr>
    <tr>
      <td><code>google/gemma-4-e4b</code></td>
      <td>&lt;16 GB (~6.3 GB)</td>
      <td class="num" style="background:#eef4f5">63.1</td>
      <td class="num" style="background:#f4f6f9">24.4</td>
      <td class="num" style="background:#99d6cf">123</td>
      <td>Compact model for 8–12 GB GPUs</td>
    </tr>
    <tr>
      <td><code>mistralai/ministral-3-14b-reasoning</code></td>
      <td>24 GB</td>
      <td class="num" style="background:#f4f6f9">60.9</td>
      <td class="num" style="background:#e0efee">35.2</td>
      <td class="num" style="background:#c4e6e2">164</td>
      <td>14B baseline; trails 26–27B models</td>
    </tr>
  </tbody>
</table>

See [Approaches compared](../approaches-compared.md) for runtime and cost charts alongside cloud coding agents.

## Switching models

Copy the exact model identifier from LM Studio into `provider.text_model.model_id` (and `provider.vision_model.model_id` if using figure review) in `app/config.json`, then verify readiness:

```bash
python scripts/papers_to_table.py preflight --config app/config.json
```

To test a candidate model on a fast slice first, run `python scripts/papers_to_table.py optimizer dev-check --model MODEL_ID` (see [Optimizer](../tools/optimizer.md#development-check)). Record the exact GGUF quantization (such as `Q4_K_M` vs. `Q4_0`) when sharing benchmark results.

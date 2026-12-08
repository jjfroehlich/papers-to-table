# Approaches compared

We tested cloud coding agents, the standalone [Agent Kit](tools/papers-to-table-agent-kit.md), general local coding agents, and local papers-to-table on 9 blind scientific datasets (57 PDFs, 666 target cells).

<table class="metric-table">
  <thead>
    <tr>
      <th>Approach</th>
      <th>Model</th>
      <th class="num">Accuracy (%)</th>
      <th class="num">Synthesis (%)</th>
      <th class="num">Runtime (min)</th>
      <th class="num">Cost (¢/paper)</th>
      <th class="center">PDF UI</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Cloud + <a href="../tools/papers-to-table-agent-kit/">Agent Kit</a></td>
      <td>Gemini 4 Neon (Antigravity)</td>
      <td class="num" style="background:#99d6cf">97.8</td>
      <td class="num" style="background:#99d6cf">91.4</td>
      <td class="num" style="background:#bfe5e0">35</td>
      <td class="num" style="background:#f4f6f9">40.3</td>
      <td class="center" style="background:#d4ece9">Yes</td>
    </tr>
    <tr>
      <td>Cloud</td>
      <td>Gemini 4 Neon (Antigravity)</td>
      <td class="num" style="background:#99d6cf">97.6</td>
      <td class="num" style="background:#9cd8d1">90.7</td>
      <td class="num" style="background:#bce3de">33</td>
      <td class="num" style="background:#eef3f6">22.3</td>
      <td class="center" style="background:#f4f6f9">No</td>
    </tr>
    <tr>
      <td>Cloud</td>
      <td>GPT-6.2 Sol (Codex)</td>
      <td class="num" style="background:#addfd9">92.6</td>
      <td class="num" style="background:#dcefed">53.6</td>
      <td class="num" style="background:#99d6cf">8</td>
      <td class="num" style="background:#d8edea">4.2</td>
      <td class="center" style="background:#f4f6f9">No</td>
    </tr>
    <tr>
      <td>Cloud + <a href="../tools/papers-to-table-agent-kit/">Agent Kit</a></td>
      <td>GPT-6.2 Sol (Codex)</td>
      <td class="num" style="background:#addfd9">92.4</td>
      <td class="num" style="background:#d4ece9">57.5</td>
      <td class="num" style="background:#addfd9">20</td>
      <td class="num" style="background:#e6f2f0">10.3</td>
      <td class="center" style="background:#d4ece9">Yes</td>
    </tr>
    <tr>
      <td><a href="../main-app/browser-review/">Papers-to-table</a></td>
      <td>Qwen 3.8 27B</td>
      <td class="num" style="background:#bce3de">88.6</td>
      <td class="num" style="background:#d2ebe8">58.7</td>
      <td class="num" style="background:#ebf3f4">199</td>
      <td class="num" style="background:#addfd9">0.6</td>
      <td class="center" style="background:#d4ece9">Yes</td>
    </tr>
    <tr>
      <td><a href="../main-app/browser-review/">Papers-to-table</a></td>
      <td>Inkling 2 Mini 26B</td>
      <td class="num" style="background:#c1e5e1">87.2</td>
      <td class="num" style="background:#cce8e5">61.5</td>
      <td class="num" style="background:#f4f6f9">386</td>
      <td class="num" style="background:#bce3de">1.1</td>
      <td class="center" style="background:#d4ece9">Yes</td>
    </tr>
    <tr>
      <td><a href="../main-app/browser-review/">Papers-to-table</a></td>
      <td>Gemma 4 26B A4B</td>
      <td class="num" style="background:#d4ece9">80.2</td>
      <td class="num" style="background:#e3f1ef">45.9</td>
      <td class="num" style="background:#e2f0ef">135</td>
      <td class="num" style="background:#a3dad4">0.4</td>
      <td class="center" style="background:#d4ece9">Yes</td>
    </tr>
    <tr>
      <td><a href="../main-app/browser-review/">Papers-to-table</a></td>
      <td>Gemma 4 E4B</td>
      <td class="num" style="background:#e6f2f0">63.1</td>
      <td class="num" style="background:#eef4f5">24.4</td>
      <td class="num" style="background:#dff0ee">123</td>
      <td class="num" style="background:#9ed9d2">0.3</td>
      <td class="center" style="background:#d4ece9">Yes</td>
    </tr>
    <tr>
      <td>Local Agent</td>
      <td>Qwen 3.8 27B (Hermes)</td>
      <td class="num" style="background:#d8edea">78.5</td>
      <td class="num" style="background:#dff0ee">51.2</td>
      <td class="num" style="background:#eff4f6">267</td>
      <td class="num" style="background:#b3e1db">0.7</td>
      <td class="center" style="background:#f4f6f9">No</td>
    </tr>
    <tr>
      <td>Local Agent</td>
      <td>Gemma 4 26B A4B (Hermes)</td>
      <td class="num" style="background:#f4f6f9">20.2</td>
      <td class="num" style="background:#f4f6f9">5.9</td>
      <td class="num" style="background:#c3e6e2">39</td>
      <td class="num" style="background:#99d6cf">0.1</td>
      <td class="center" style="background:#f4f6f9">No</td>
    </tr>
  </tbody>
</table>

## Structured fields vs. claim synthesis

Both cloud agents and 27B local models score well on structured fields (`a`–`d`), while most errors happen in claim synthesis (`e`). Even with high overall accuracy, those harder cells still need a human check.

![Accuracy across field difficulty tiers from (a) direct lookups to (e) claim synthesis](plots/20261130_9dataset_release/9dataset_complexity_tiers.png)

## Adding verifiable quotes to cloud agents

The results would not include page numbers or quotes, so to verify any extraction you would need to search a PDF by hand. With the [Agent Kit skill](tools/papers-to-table-agent-kit.md), an agent adds reviewable PDF quotes and a review interface while keeping its accuracy.

![Cloud agents Vanilla CSV versus Portable Agent Kit across accuracy, synthesis (e), and anchored quotes](plots/20261130_9dataset_release/9dataset_agent_kit_payoff.png)

*Impact of adding Agent Kit to Antigravity (gemini-4-neon) and Codex (gpt-6.2-sol).*

## Why local 24 GB models need a dedicated pipeline

In general coding agents (Hermes, OpenCode), 24 GB local models stalled or broke tables on 7 of 8 runs. Papers-to-table handles PDF parsing, search, and quote linking in Python so the model only answers one question at a time. Using the same local model, this makes runs faster, more reliable, and more accurate.

![Local 24 GB models in a general coding agent versus inside papers-to-table](plots/20261130_9dataset_release/9dataset_local_harness_gap.png)

*Same 24 GB Q4_K_M models running inside Hermes versus inside papers-to-table.*

## Cost and runtime

Local runs take longer per paper on a single GPU. In return, unpublished PDFs stay offline and the cost per paper is roughly 10–70× lower (electricity instead of cloud API tokens).

![Score versus estimated marginal cost per paper across 9 benchmarks](plots/20261130_9dataset_release/9dataset_score_vs_cost.png)

*Accuracy versus estimated cost per paper (cloud API-equivalent tokens vs. local GPU electricity).*

![Cell-weighted accuracy versus active runtime per paper on a log10 scale across 9 benchmarks](plots/20261130_9dataset_release/9dataset_score_vs_runtime.png)

*Accuracy versus active runtime per paper across 57 benchmark PDFs.*

## Summary

Use a cloud coding agent with [Agent Kit](tools/papers-to-table-agent-kit.md) for public PDFs when you want the highest accuracy and fast turnaround with PDF quote review; use the local [papers-to-table app](main-app/browser-review.md) when papers must stay private or you want low-cost runs on your own GPU.

Commercial platforms such as [Google Labs Literature Insights](https://labs.google/science/#literature-insights), [Elicit](https://elicit.com/), [Scite](https://scite.ai/), and Google's recently added [Dataset Curator for Antigravity](https://deepmind.google/blog/scientific-data-curation-citation-verification-with-google-antigravity/) also support scientific literature extraction on public papers, though most require paid subscriptions or specific program access rather than running free and offline on local hardware.

## Benchmark setup

- **Local hardware:** NVIDIA RTX 3090 (24 GB VRAM), AMD Ryzen 9 5950X, 32 GB RAM, Windows 11 Pro.
- **Local models:** All local models ran at `Q4_K_M` quantization via LM Studio at `temperature: 0.0`. The 26–27B models (`qwen/qwen3.8-27b`, `thinkingmachines/inkling-2-mini`, `google/gemma-4-26b-a4b`) use a 24 GB GPU; `google/gemma-4-e4b` (~6.3 GB weights) fits on GPUs under 16 GB VRAM.
- **Agent harnesses:** Antigravity 2.37.0 (`gemini-4-neon`), Codex Desktop 26.1123 (`gpt-6.2-sol`), Hermes Desktop 2026.7946, and OpenCode 2.4.5, each run in isolated blind workspaces.
- **Cost per paper:** Cloud costs use logged session tokens (uncached input, cached input, and output) across 57 PDFs priced at standard API rates (`$3.00` / `$0.20` / `$15.00` per 1M tokens for `gemini-4-neon`; `$2.00` / `$0.10` / `$10.00` for `gpt-6.2-sol`). Local runs have no API fees and show workstation electricity (`0.38 kW` active draw at `25¢/kWh`).

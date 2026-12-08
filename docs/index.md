# Papers-to-table

Papers-to-table extracts structured data from scientific PDFs into spreadsheets using language models, highlighting every source quote in the PDF for human review.

![Illustrative papers-to-table workflow from source PDF to reviewed table](diagrams/refined_svg/01_readme_user_overview_refined_larger.svg)

## Choose your workflow

<table class="metric-table">
  <thead>
    <tr>
      <th>Workflow</th>
      <th>Use case</th>
      <th class="center">Local install</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><a href="getting-started/installation/">Local app</a> (<a href="main-app/browser-review/">Browser review</a>)</td>
      <td>Extract privately on your GPU and verify cells beside the PDF</td>
      <td class="center">Yes</td>
    </tr>
    <tr>
      <td><a href="tools/papers-to-table-agent-kit/">Agent Kit</a></td>
      <td>Extract and review PDF quotes with Codex, Claude, or Antigravity</td>
      <td class="center">No</td>
    </tr>
    <tr>
      <td><a href="main-app/headless/">Headless mode</a></td>
      <td>Run batch extractions from a terminal or script</td>
      <td class="center">Yes</td>
    </tr>
    <tr>
      <td><a href="tools/papers-to-table-local-app/">Local App skill</a></td>
      <td>Let an AI agent run your local LM Studio pipeline</td>
      <td class="center">Yes</td>
    </tr>
    <tr>
      <td><a href="tools/eval/">Eval</a> &amp; <a href="tools/optimizer/">Optimizer</a></td>
      <td>Score models, prompts, and settings against gold tables</td>
      <td class="center">Yes</td>
    </tr>
  </tbody>
</table>

## Review interface

Every proposed cell is linked to its source quote and page highlight in the PDF viewer so you can accept, edit, reject, or mark no data before exporting. You can fill blank tables from scratch or audit pre-filled spreadsheets (`verify_mode`); your original files are never modified, and only accepted values are written to the exported workbook.

![Three-pane browser review workspace showing proposal queue, evidence card, and highlighted PDF page](screenshots/review-workspace.png)

## How well does it work?

Across our 9-domain benchmark (57 PDFs, 666 target cells), cloud coding agents reach 92.6–97.8%, and with [Agent Kit](tools/papers-to-table-agent-kit.md) an agent adds reviewable PDF quotes and a review interface while keeping its accuracy. Running locally on a single 24 GB GPU, papers-to-table reaches 88.6% with Qwen 3.8 27B (`Q4_K_M`).

![Benchmark scores across 9 scientific domains for cloud coding agents and local papers-to-table models](plots/20261130_9dataset_release/9dataset_main_plot_summary.png)

*Unweighted 9-domain scores across 57 PDFs and 666 target cells. See [Approaches compared](approaches-compared.md) for local coding-agent baselines, cost, and runtime plots.*

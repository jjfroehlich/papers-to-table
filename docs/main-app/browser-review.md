# Browser Review

Browser review is the main way to use papers-to-table: you launch runs, inspect every proposed value alongside its highlighted PDF passage, and export only what you accept.

## Start the App

From the repository root:

```bash
python scripts/papers_to_table.py review
```

Open the complete URL printed in your terminal (including the `#` fragment) and keep it private. Each server restart prints a fresh URL.

To browse existing runs in another folder without copying them into the repo:

```bash
python scripts/papers_to_table.py review --runs-dir "C:/path/to/project/runs"
```

## Before You Start

1. Make sure LM Studio is running with your chosen model available.
2. Have your table and schema ready.
3. Keep `app/config.json` for model, parser, retrieval, and figure-review settings (you can leave the input/output paths blank if you prefer choosing them in the browser).

Optional sanity check:

```bash
python scripts/papers_to_table.py preflight --config app/config.json
```

## Setting Up a Run

![Run setup screenshot](../screenshots/run-setup.png)

- On the **Run** tab, pick your table, schema, PDFs, and output folder (or keep defaults from `app/config.json`).
- Click **Check inputs** to preview your table/schema and catch blocking issues before starting. Approve folder/file access when prompted—inputs are copied into the new run so your originals stay untouched.
- Use **Runs directory** above the run list to switch which existing run bundles you're browsing (**Browse...** opens the native folder picker on Windows/macOS; **Reset to default** returns to `app/runs/`). This is independent of the **Output directory** for new runs.
- Click any run to inspect its runtime details (models, mode, inputs). Once a run finishes, click **Start human review** to jump straight into the review workspace.

![Run screen screenshot](../screenshots/run-screen-cleanup.png)

## Reviewing Proposals

![Review workspace screenshot](../screenshots/review-workspace.png)

The workspace has three panes (drag the dividers or use arrow keys when focused):

- **Left:** browse proposals as a table, or group them by paper or column. Search filters the visible list.
- **Middle:** read the proposed value, rationale, and evidence. Expand **Details** for field/paper info or **Diagnostics** for warnings.
- **Right:** view the source PDF jumped straight to the cited passage, with **Fit width**, **Fit page**, and **Focus evidence** controls.

Below the proposal, accept, edit, reject, or mark it as **No data**. Unsaved drafts stay attached to their own cells during the session, and `Ctrl/Cmd+Enter` saves multiline edits. **Undo last action** reverses the most recent single or bulk decision.

**Bulk actions:** select multiple proposals with `Ctrl/Cmd`-click, `Shift`-click, or dragging across table cells, then accept, reject, or mark them as No data from the selection bar. Already-reviewed cells are skipped unless you check **Replace the existing decision**.

**Keyboard shortcuts:** `A`/Left and `D`/Right move between proposals, `W`/Up accepts, `S`/Down rejects, `Ctrl/Cmd` + Left/Right cycles evidence items, and `E` focuses the editor (shortcuts pause while typing).

## Reading Evidence Labels

- **Exact text match:** the quote was found verbatim in the PDF (note: this verifies quote grounding, not scientific truth).
- **Approximate highlight:** region-level highlight when exact quote alignment wasn't possible.
- **Quote plus page:** quote text and page number when highlight coordinates aren't available.
- **Inferred reasoning or calculation:** shown distinctly from direct quotes.
- **Figure evidence:** labeled separately whenever a vision pass contributed evidence.

## Diagnostics Drawer

Run warnings live in **Diagnostics**, grouped with matching, proposal, review, and runtime summaries.

![Diagnostics screenshot](../screenshots/review-diagnostics-open.png)

## Scrollable Review Surfaces

![Queue scrolled screenshot](../screenshots/review-queue-scrolled.png)

![Evidence scrolled screenshot](../screenshots/review-evidence-scrolled.png)

## Linked Reruns

Want to retry specific cells? Select pending or rejected proposals and click **Rerun selected cells**. The app creates a new linked run carrying over your accepted values and frozen PDF mappings, and re-extracts only the selected cells (optionally with a different JSON config). Your parent run is never overwritten.

## Exporting Your Table

![Export and diagnostics screenshot](../screenshots/export-diagnostics.png)

1. Accept only the values you want in your final table.
2. Click **Export reviewed workbook**, check the before/after preview, and confirm.
3. Download the workbook and audit JSON, or grab them from `{output_dir}/{run_id}/exports/`.

Only explicitly accepted values are written to the export—rejected, pending, and no-data cells are left out.

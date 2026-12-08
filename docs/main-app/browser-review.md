# Browser review

Browser review is the main workspace for running papers-to-table locally: launch extraction runs, check each proposed cell beside its highlighted PDF quote, and export a fresh spreadsheet containing only accepted values.

## Start the app

From the repository root:

```bash
python scripts/papers_to_table.py review
```

To browse existing runs stored in another folder:

```bash
python scripts/papers_to_table.py review --runs-dir "C:/path/to/project/runs"
```

Open the complete URL printed in your terminal, including the `#` session token fragment (the token authorizes your local browser session and resets whenever the server restarts). For first-time setup, see [Install and quickstart](../getting-started/installation.md#try-a-5-minute-test-run) and [LM Studio and models](../getting-started/model-choice.md).

## Launching a run

![Run setup form](../screenshots/run-setup.png)

1. On the **Run** tab, choose your table, schema, PDF folder, and output directory (or keep the paths from `app/config.json`).
2. Click **Check inputs** to preview the first 10 rows and schema fields. Approved inputs copy into the new run folder so your original files stay untouched.
3. Click **Start run** to start extraction and track progress.

The **Runs directory** selector above the run list controls which folder of existing runs you browse, independent of the **Output directory** where new runs are written. Select any completed run and click **Start human review** to open the workspace.

![Run detail and status panel](../screenshots/run-screen-cleanup.png)

## Reviewing proposals

![Three-pane browser review workspace](../screenshots/review-workspace.png)

The workspace has three resizable panes:

- **Left (queue):** Switch between a table view and a list grouped by paper or column, with search filtering.
- **Middle (decision):** View the column definition, proposed value, rationale, quotes, and expandable details. Choose **Accept**, **Edit**, **Reject**, or **No data** (`Ctrl/Cmd+Enter` saves multiline edits, and **Undo last action** reverses the latest single or bulk decision).
- **Right (PDF viewer):** Jumps directly to the cited page and highlight box with **Fit width**, **Fit page**, and **Focus evidence** controls.

To apply **Accept**, **Reject**, or **No data** in bulk, select multiple cells with `Ctrl/Cmd`-click, `Shift`-click, or table drag selection. Already-reviewed cells are skipped unless you check **Replace the existing decision**.

### Keyboard shortcuts

Shortcuts pause while typing inside an input or editor.

| Shortcut | Action |
| --- | --- |
| `A` or `←` | Previous proposal |
| `D` or `→` | Next proposal |
| `W` or `↑` | Accept current proposal |
| `S` or `↓` | Reject current proposal |
| `E` | Focus the value editor |
| `Ctrl/Cmd` + `←` / `→` | Cycle through evidence items on the current cell |
| `Ctrl/Cmd` + `Enter` | Save multiline edit |

### Evidence labels

| Label | Meaning | What to check |
| --- | --- | --- |
| Exact text match | Quote matched a parsed PDF block verbatim with exact coordinates | Confirm the quoted value answers your column definition |
| Approximate highlight | Region highlight via token overlap (for instance, across line wraps) | Read the surrounding sentence in the PDF |
| Quote plus page | Quote and page number saved without bounding-box coordinates | Scan the cited page to verify context |
| Inferred reasoning / calculation | Derived from cited passages (calculation or protocol absence check) | Verify both the cited numbers or text and the reasoning |
| Figure evidence | Produced by a selective vision check on a figure crop or page | Inspect the cited figure in the PDF pane |

Run warnings, PDF matching summaries, and runtime metrics are available in the **Diagnostics** drawer:

![Open diagnostics drawer](../screenshots/review-diagnostics-open.png)

## Verifying an already-filled table (verify mode)

To audit an existing populated spreadsheet against its PDFs instead of filling only blank cells, set `"verify_mode": true` in `app/config.json` and launch a run. Each pre-filled cell opens a side-by-side comparison of the existing table value, the proposed value, and the highlighted PDF quote; reject to keep the existing value, or accept/edit to update the exported copy.

## Linked selective reruns

To retry pending or rejected cells without re-running the entire batch, select them and click **Rerun selected cells**. The app creates a linked child run that keeps your accepted values and frozen PDF mappings while re-extracting only the selected cells.

## Exporting your table

![Export preview and diagnostics](../screenshots/export-diagnostics.png)

Click **Export reviewed workbook**, inspect the before/after change preview, and confirm to download the workbook and audit JSON (also saved under `{output_dir}/{run_id}/exports/`). Only accepted values are written; rejected, pending, and no-data cells are left out, and your original spreadsheet is never modified.

# Browser Review

Browser review is the primary workflow where the user can inspect evidence, and accept or edit proposals. 

## Start The App

From the repository root:

```bash
python scripts/papers_to_table.py review
```

Open the complete URL printed by the launcher and keep it private. After restarting the server, open the newly printed URL.

To open the app with another existing runs directory selected for this launch:

```bash
python scripts/papers_to_table.py review \
  --runs-dir "C:/path/to/project/runs"
```

## Before You Start

1. Confirm LM Studio is running with the configured model loaded or available.
2. Prepare a table and schema.
3. Keep `app/config.json` for provider, parser, retrieval, prompt, diagnostics, and figure-review settings.
4. Leave `table_path`, `schema_path`, `pdf_dir`, and `output_dir` blank if you prefer to select them in the browser.

```bash
python scripts/papers_to_table.py preflight --config app/config.json
```

## Run Setup

![Run setup screenshot](../screenshots/run-setup.png)

- Start from the Run tab. Choose inputs, click **Check inputs**, approve the selected files, then resolve any blocking errors before **Start run**. The preview shows table-wide counts; PDF matching happens during parsing.
- Select the table, schema, PDF files, and output directory in the interface, or type backend-readable paths.
- Approve access when prompted. The app copies selected inputs into the new run, leaving the originals unchanged.
- If those paths are already present in `app/config.json`, they are used as defaults and can still be overridden for a single run.
- The **Runs directory** above the run list controls which existing run bundles are shown. Type a backend-readable path and press Enter or leave the field, or click **Browse...** for the native folder chooser on Windows or macOS. If a graphical chooser is unavailable, enter the path manually. The last successfully used directory is remembered; **Reset to default** returns to `app/runs/`.
- The Runs directory does not change the separate **Output directory** in Create Run. Existing bundles are read in place and are never copied into the repository.
- Use the selected-run detail pane to confirm labeled runtime details such as run mode, provider mode, provider, models, and resolved input locators without relying on ambiguous chips.
- Completed and completed-with-warnings runs expose **Start human review** in the selected-run header as a direct route to the existing Review workspace.

![Run screen screenshot](../screenshots/run-screen-cleanup.png)

## Review Workspace

![Review workspace screenshot](../screenshots/review-workspace.png)

- **Left:** browse proposals as a table or group them by paper or column.
- **Middle:** inspect the proposed value, rationale and evidence. Open **Details** for field and paper information, or **Diagnostics** for warnings.
- **Right:** read the source PDF at the cited passage.
- Accept, edit or reject the selected proposal using the controls below it. Edits start from the current value, and unsaved drafts stay with their own cells for this browser session. Use Ctrl/Command+Enter to save a multiline edit.
- **Undo last action** restores the previous decisions for the latest individual or bulk action from this session. If another action changed the review, reload before continuing.
- Search papers, fields or values to narrow the current filter. Bulk actions use the visible filtered selection.
- Use **Fit width**, **Fit page**, or **Focus evidence** to read the PDF. Resize handles also accept arrow keys when focused.

Select several proposals with Ctrl/Command-click, Shift-click, or a drag across table cells. The selection bar can accept, reject or mark them as No data. Already reviewed cells are skipped unless you check **Replace the existing decision**.

Keyboard shortcuts: `A`/left and `D`/right move between proposals, `W`/up accepts, `S`/down rejects, Ctrl/Command plus left/right switches evidence, and `E` focuses editing. Shortcuts are disabled while typing.

## Evidence Semantics

- `"Exact text match"`: the quoted text was located in the PDF. This is not a probability that the extracted answer is correct.
- `"Approximate highlight"`: region-level fallback when exact quote alignment fails.
- `"Quote plus page"`: text fallback with page reference when highlight geometry is unavailable.
- `"Inferred reasoning or calculation"`: reviewer-visible evidence statuses that stay distinct from direct quotes.
- `"Figure evidence"`, when present, is labeled separately from text evidence.

## Diagnostics Drawer

Run warnings appear only in Diagnostics, with their count, category, and message alongside the matching, proposal, review, and runtime summaries.

![Diagnostics screenshot](../screenshots/review-diagnostics-open.png)

## Scrollable Review Surfaces

![Queue scrolled screenshot](../screenshots/review-queue-scrolled.png)

![Evidence scrolled screenshot](../screenshots/review-evidence-scrolled.png)

## Linked Reruns

Select pending or rejected proposals and choose **Rerun selected cells**. The app creates a new run containing the original rows and accepted values, then extracts only the selected cells using their established PDF mappings. Accepted and confirmed-no-data cells are excluded. The parent run remains unchanged. You can choose another JSON configuration for processing settings; the source table, schema and selected PDFs remain inherited.

## Explicit Export

![Export and diagnostics screenshot](../screenshots/export-diagnostics.png)

1. Review proposals in the browser.
2. Accept only the values you want recorded.
3. Click **Export reviewed workbook**, inspect the before/after preview, and confirm export. A changed review requires a refreshed preview.
4. Download the workbook and JSON artifacts, or open them directly from `{output_dir}/{run_id}/exports/`.

Only explicitly accepted values are exported. Rejected, unreviewed, and confirmed-no-data outcomes are excluded.
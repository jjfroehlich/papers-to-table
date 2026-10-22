"""Playwright coverage for the fast review loop and explicit export workflow."""
from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from .demo_stack import DemoRunIds

pytestmark = pytest.mark.e2e


def _open_review_workspace(page: Page, frontend_url: str, run_id: str) -> None:
    page.goto(frontend_url)
    run_item = page.locator("[data-testid='run-item']", has_text=run_id)
    expect(run_item).to_be_visible()
    run_item.click()
    review_tab = page.get_by_role("button", name="Review", exact=True)
    expect(review_tab).to_be_enabled()
    review_tab.click()
    expect(page.locator("[data-testid='review-workspace']")).to_be_visible()
    expect(page.locator("[data-testid='review-toolbar']")).to_contain_text("reviewed")


def test_fast_sequential_review_supports_auto_advance_and_evidence_cycling(
    page: Page,
    frontend_url: str,
    demo_run_ids: DemoRunIds,
):
    _open_review_workspace(page, frontend_url, demo_run_ids.review)

    expect(page.get_by_text("human", exact=True).first).to_be_visible()
    page.get_by_test_id("evidence-toolbar").get_by_role("button", name="Next evidence", exact=True).click()
    expect(page.get_by_text("Text fallback – exact highlighting unavailable")).to_be_visible()

    page.get_by_role("button", name="Accept", exact=True).click()

    expect(page.get_by_text("HEK293T", exact=True).first).to_be_visible()


def test_review_workspace_keeps_export_manual(
    page: Page,
    frontend_url: str,
    demo_run_ids: DemoRunIds,
):
    _open_review_workspace(page, frontend_url, demo_run_ids.export)

    expect(page.get_by_role("link", name="Workbook")).to_have_count(0)
    page.get_by_role("button", name="Accept", exact=True).click()
    expect(page.get_by_text("HEK293T", exact=True).first).to_be_visible()

    page.get_by_role("button", name="Export reviewed workbook").click()
    page.get_by_role("button", name="Confirm export", exact=True).click()

    expect(page.get_by_text("Export completed at")).to_be_visible()
    expect(page.get_by_role("link", name="Workbook")).to_be_visible()
    expect(page.get_by_role("link", name="Audit log")).to_be_visible()
    expect(page.get_by_role("link", name="Run summary")).to_be_visible()
    expect(page.get_by_role("link", name="Reviewer summary")).to_be_visible()


def test_review_workspace_exposes_warnings_and_matching_diagnostics(
    page: Page,
    frontend_url: str,
    demo_run_ids: DemoRunIds,
):
    _open_review_workspace(page, frontend_url, demo_run_ids.review)

    page.get_by_test_id("review-toolbar").get_by_role("button", name="Diagnostics", exact=True).click()
    expect(page.get_by_text("Parser fallback used for one paper; review highlighted evidence before export.", exact=False)).to_be_visible()

    expect(page.get_by_text("Unmatched", exact=True).locator("..")).to_have_text("Unmatched0")


def test_review_workspace_supports_guarded_multi_cell_selection(
    page: Page,
    frontend_url: str,
    demo_run_ids: DemoRunIds,
):
    _open_review_workspace(page, frontend_url, demo_run_ids.review)

    page.get_by_role("combobox", name="Table filter").select_option("all")
    cells = page.locator("button[data-proposal-id]")
    expect(cells).to_have_count(2)
    cells.nth(0).hover()
    page.mouse.down()
    cells.nth(1).hover()
    page.mouse.up()

    selection_bar = page.get_by_test_id("bulk-selection-bar")
    expect(selection_bar).to_contain_text("2 cells selected")
    selection_bar.get_by_role("button", name="Reject").click()
    expect(selection_bar).to_contain_text("recorded as a bulk action")
    expect(selection_bar.get_by_role("button", name="Confirm selected cells")).to_be_visible()


def test_pdf_worker_renders_real_evidence(page: Page, frontend_url: str, demo_run_ids: DemoRunIds):
    """Exercise PDF.js and its worker rather than the unit-test PDF mock."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    _open_review_workspace(page, frontend_url, demo_run_ids.screenshots)
    page.wait_for_function("""() => {
        const canvas = document.querySelector('canvas');
        if (!canvas || canvas.width < 400) return false;
        const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
        let dark = 0, light = 0;
        for (let i = 0; i < pixels.length; i += 16) {
            if (pixels[i + 3] && pixels[i] < 100) dark++;
            if (pixels[i + 3] && pixels[i] > 240) light++;
        }
        return dark > 100 && light > 1000;
    }""", timeout=30000)
    assert not errors


def test_search_undo_preview_and_reading_controls(page: Page, frontend_url: str, demo_run_ids: DemoRunIds):
    _open_review_workspace(page, frontend_url, demo_run_ids.screenshots)
    page.get_by_role("button", name="By Paper", exact=True).click()
    search = page.get_by_role("textbox", name="Search proposals")
    search.fill("Species")
    expect(page.get_by_text("1 pending proposal", exact=True)).to_be_visible()
    page.get_by_role("button", name="Accept", exact=True).click()
    page.get_by_role("button", name="Undo last action", exact=True).click()
    expect(page.get_by_text("1 pending proposal", exact=True)).to_be_visible()
    page.get_by_role("button", name="Export reviewed workbook", exact=True).click()
    preview = page.get_by_role("dialog", name="Export preview")
    expect(preview).to_contain_text("0 accepted changes")
    preview.get_by_role("button", name="Cancel", exact=True).click()
    page.get_by_role("button", name="Fit page", exact=True).click()
    page.get_by_role("button", name="Focus evidence", exact=True).click()
    expect(page.get_by_test_id("proposal-queue-scroll")).not_to_be_visible()
    page.get_by_role("button", name="Back to review", exact=True).click()
    page.get_by_role("button", name="Fit width", exact=True).click()
    separator = page.get_by_role("separator").first
    old = separator.get_attribute("aria-valuenow")
    separator.focus()
    page.keyboard.press("ArrowRight")
    assert separator.get_attribute("aria-valuenow") != old
    page.set_viewport_size({"width": 900, "height": 750})
    page.get_by_role("button", name="Focus evidence", exact=True).click()
    expect(page.get_by_test_id("evidence-scroll-region")).to_be_visible()
    page.get_by_role("button", name="Back to review", exact=True).click()

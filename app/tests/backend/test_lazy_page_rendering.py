from __future__ import annotations

import pathlib

from backend.app.config import ParserConfig
from backend.app.extraction.figures import _select_figure_image
from backend.app.parsing import ensure_page_artifact, get_parsed_dir, parse_pdf
from backend.app.review import get_page_image_path


def _sample_benchmark_pdf() -> pathlib.Path:
    repo_root = pathlib.Path(__file__).resolve().parents[3]
    pdfs = sorted((repo_root / "benchmark_datasets" / "genome_editing_tools" / "pdfs").glob("*.pdf"))
    assert pdfs, "Expected checked-in benchmark PDF for lazy page rendering test"
    return pdfs[0]


def test_lazy_page_rendering_default_and_on_demand_materialization(tmp_path: pathlib.Path) -> None:
    assert ParserConfig().lazy_page_rendering is True

    pdf_path = _sample_benchmark_pdf()
    pdf_id = "lazy_paper"
    doc, _diag, page_paths = parse_pdf(
        pdf_path=str(pdf_path),
        pdf_id=pdf_id,
        configured_parser="pypdfium2",
        allow_basic_fallback=True,
        ocr_enabled=False,
        ocr_language="en",
        run_dir=tmp_path,
        generate_pages=False,
    )
    assert page_paths == []
    pages_dir = get_parsed_dir(tmp_path, pdf_id) / "pages"
    assert not pages_dir.exists() or list(pages_dir.glob("page_*.png")) == []

    # Render only page 1 on demand
    rendered = ensure_page_artifact(tmp_path, str(pdf_path), pdf_id, 1)
    assert rendered is not None and rendered.exists()
    assert rendered.name == "page_0001.png"
    assert len(list(pages_dir.glob("page_*.png"))) == 1

    # Existing page is served immediately by get_page_image_path
    served = get_page_image_path(tmp_path, pdf_id, 1)
    assert served == rendered

    # Figure image selection lazily renders page 2 on demand when preferred_image="full_page"
    figure = {
        "figure_id": "Figure 1",
        "page_number": 2,
        "full_page_path": f"parsed/{pdf_id}/pages/page_0002.png",
    }
    selection = _select_figure_image(
        figure,
        tmp_path,
        column_name="Figure 1 panels",
        column_description="Count panels in Figure 1",
        preferred_image="full_page",
        pdf_id=pdf_id,
        doc_dict={"pdf_id": pdf_id, "pdf_path": str(pdf_path)},
    )
    assert selection.image_b64 is not None
    assert selection.image_source == "full_page_preferred"
    assert (pages_dir / "page_0002.png").exists()
    assert len(list(pages_dir.glob("page_*.png"))) == 2

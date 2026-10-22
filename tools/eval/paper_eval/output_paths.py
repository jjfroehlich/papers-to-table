from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from ._security import safe_id, contained, no_links


@dataclass(frozen=True)
class OutputLayout:
    root: Path
    per_run_root: Path
    compare_root: Path

    def run_dir(self, run_id: str) -> Path:
        return contained(self.per_run_root, safe_id(run_id))


def create_output_layout(root: Path) -> OutputLayout:
    root = no_links(root)
    root.mkdir(parents=True, exist_ok=True)
    per_run_root = root / "per-run"
    compare_root = root / "compare"
    per_run_root.mkdir(parents=True, exist_ok=True)
    compare_root.mkdir(parents=True, exist_ok=True)
    return OutputLayout(root=root, per_run_root=per_run_root, compare_root=compare_root)

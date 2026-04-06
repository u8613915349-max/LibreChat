from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Optional


class ArtifactStore:
    def __init__(self, data_root: Optional[str] = None) -> None:
        self.data_root = Path(data_root or os.getenv("PARAM_COMPARE_DATA_ROOT", "/app/data/param_compare"))
        self.uploads = self.data_root / "uploads"
        self.output = self.data_root / "output"
        self.cache = self.data_root / "cache"
        self.logs = self.data_root / "logs"
        for p in [self.uploads, self.output, self.cache, self.logs]:
            p.mkdir(parents=True, exist_ok=True)

    def run_dir(self, run_id: str) -> Path:
        path = self.output / run_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save_input_file(self, run_id: str, source_path: str) -> str:
        src = Path(source_path)
        dest = self.run_dir(run_id) / f"input_{src.name}"
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        return str(dest)

    def output_report_path(self, run_id: str) -> str:
        return str(self.run_dir(run_id) / f"param_compare_{run_id}.xlsx")

    def download_url(self, run_id: str) -> str:
        return f"/param-compare/download/{run_id}"

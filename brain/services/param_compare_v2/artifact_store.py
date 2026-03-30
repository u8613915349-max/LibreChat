from __future__ import annotations

from services.param_compare.artifact_store import ArtifactStore


class ArtifactStoreV2(ArtifactStore):
    def output_report_path(self, run_id: str) -> str:
        return str(self.run_dir(run_id) / f"param_compare_v2_{run_id}.xlsx")

    def download_url(self, run_id: str) -> str:
        return f"/param-compare-v2/download/{run_id}"

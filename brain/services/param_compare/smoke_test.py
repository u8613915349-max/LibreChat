from __future__ import annotations

import os
from pathlib import Path

from .workflow import ParamCompareWorkflow


def main() -> None:
    wf = ParamCompareWorkflow()
    data_root = Path(os.getenv("PARAM_COMPARE_DATA_ROOT", "/app/data/param_compare"))
    assert data_root.exists(), f"data root missing: {data_root}"
    assert (Path(__file__).parent / "config" / "sheet_profiles.json").exists()
    print("param_compare smoke_test ok")


if __name__ == "__main__":
    main()

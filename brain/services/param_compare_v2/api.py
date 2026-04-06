from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from .artifact_store import ArtifactStoreV2
from .models import ResumeRequest, StartRequest
from .workflow import ParamCompareV2Workflow


def mount_param_compare_v2(app) -> None:
    router = APIRouter(prefix="/param-compare-v2", tags=["param_compare_v2"])
    workflow = ParamCompareV2Workflow()
    artifacts = ArtifactStoreV2()

    @router.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @router.post("/start")
    async def start(req: StartRequest):
        result = workflow.start(req)
        return JSONResponse(result.model_dump())

    @router.post("/resume")
    async def resume(req: ResumeRequest):
        result = workflow.resume(req)
        return JSONResponse(result.model_dump())

    @router.get("/download/{run_id}")
    async def download(run_id: str):
        path = artifacts.output_report_path(run_id)
        if not path or not os.path.exists(path):
            raise HTTPException(status_code=404, detail="Report not found")
        return FileResponse(
            path,
            filename=f"param_compare_v2_{run_id}.xlsx",
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    app.include_router(router)

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from .models import ResumeRequest, StartRequest
from .workflow import ParamCompareWorkflow


def mount_param_compare(app) -> None:
    router = APIRouter(prefix="/param-compare", tags=["param_compare"])
    workflow = ParamCompareWorkflow()

    @router.get("/health")
    def health() -> dict:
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
        run = workflow.state.get_run(run_id)
        if not run or not run.output_file_ref or not run.output_file_ref.get("path"):
            raise HTTPException(status_code=404, detail="Report not found")
        return FileResponse(
            run.output_file_ref["path"],
            filename=f"param_compare_{run_id}.xlsx",
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @router.post("/upload")
    async def upload(file: UploadFile = File(...)):
        store = workflow.artifacts
        target = store.uploads / file.filename
        with target.open("wb") as f:
            f.write(await file.read())
        return {"path": str(target), "filename": file.filename, "content_type": file.content_type}

    app.include_router(router)

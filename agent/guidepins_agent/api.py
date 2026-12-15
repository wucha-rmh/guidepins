"""独立 Agent 的内部 HTTP 接口。"""

from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .guide_import.models import AnalysisError, AnalyzeRequest, AnalyzeResponse
from .guide_import.runs import GuideImportRuns
from .runtime import create_guide_import_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with create_guide_import_service() as service:
        app.state.guide_import_runs = GuideImportRuns(service)
        yield


app = FastAPI(title="GuidePins Agent", lifespan=lifespan)


def error_response(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@app.exception_handler(AnalysisError)
async def analysis_error(_request: Request, error: AnalysisError):
    return error_response(error.code, error.message, error.http_status)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, _error: RequestValidationError):
    return error_response("INVALID_REQUEST", "请检查任务 ID、攻略链接或正文、目标城市和查询额度", 422)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/internal/guide-imports/analyze", response_model=AnalyzeResponse)
async def analyze(body: AnalyzeRequest, request: Request):
    return await request.app.state.guide_import_runs.analyze(body)


@app.delete("/internal/guide-imports/{task_id}", status_code=204)
async def stop_analysis(task_id: UUID, request: Request):
    request.app.state.guide_import_runs.stop(task_id)

"""FastAPI 应用装配。"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from crm.api.companies import router as companies_router
from crm.services.merge import MergeError


def create_app() -> FastAPI:
    app = FastAPI(
        title="会员空间平台 CRM · 企业查重与合并",
        version="1.0.0",
        description="S2-CRM-033：uscc 与核心名相似度查重、预览与单事务合并。",
    )
    app.include_router(companies_router)

    @app.exception_handler(MergeError)
    async def _merge_error_handler(_request: Request, exc: MergeError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.as_detail()})

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict:
        return {"status": "ok"}

    return app


app = create_app()

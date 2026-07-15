from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_session
from services.report_pdf import render_report_pdf
from services.reporting import (
    ReportGenerationError,
    ReportValidationError,
    build_report_data,
    to_report_error,
    validate_report_payload,
)

router = APIRouter(prefix="/api", tags=["reports"])
logger = logging.getLogger(__name__)


@router.post("/reports/generate")
async def generate_report(
    payload: Any = Body(...),
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        parsed_payload = validate_report_payload(payload)
        report_data = await build_report_data(session, payload=parsed_payload)
        pdf_bytes = render_report_pdf(report_data)
    except ReportValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ReportGenerationError as exc:
        logger.exception("report generation failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        normalized_error = to_report_error(exc)
        if isinstance(normalized_error, ReportValidationError):
            raise HTTPException(status_code=400, detail=str(normalized_error)) from exc
        logger.exception("unexpected report generation error")
        raise HTTPException(status_code=500, detail="Failed to generate report PDF") from exc

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{report_data.request.filename}"',
        },
    )

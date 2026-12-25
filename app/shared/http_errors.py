"""ردود الأخطاء العامة للواجهة: مدخل لا يصلح نصاً رفض 422 برسالة عربية، لا خطأ داخلي (T-214).

حالتان لا يراهما نموذج الطلب: محرف NUL في معامل أو جسم (تقبله Pydantic وترفضه PostgreSQL)، وبديل
UTF-16 منفرد (ترفضه Pydantic، ثم يتعذر ترميز ردها الذي يعيد المدخل). وكان الخطأ الداخلي يكتب في
السجل تتبعاً فيه المدخل نفسه.
"""

from __future__ import annotations

import psycopg
from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

MESSAGE_AR = "في الطلب محرف لا يصلح في نص. احذفه وأعد المحاولة"


def _refused() -> JSONResponse:
    return JSONResponse({"detail": {"code": "invalid_text", "message": MESSAGE_AR}}, 422)


async def _validation(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, RequestValidationError)  # noqa: S101 - النوع المسجَّل
    try:
        return await request_validation_exception_handler(request, exc)
    except UnicodeEncodeError:
        return _refused()


async def _data(request: Request, exc: Exception) -> Response:
    """رفض psycopg نفسه قبل الإرسال وحده (NUL). خطأ بيانات من الخادم (له ``sqlstate``) خلل عندنا
    فيبقى خطأ داخلياً ظاهراً."""
    if type(exc) is not psycopg.DataError or exc.sqlstate is not None or "NUL" not in str(exc):
        raise exc
    return _refused()


def install(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(psycopg.DataError, _data)

"""إعدادات المستأجر لمدير النظام: ``GET`` و ``PATCH /admin/tenant/settings``
(Q-75، Q-83، Q-242، Q-310؛ T-014-cont، T-109-cont2، T-119-cont).

خلف ``authorize()`` (``settings.read`` و ``settings.manage``) وحالة الرخصة، وفي ``tenant_scope``
الفاعل: لا معرّف مستأجر من العميل. قيمة مرفوضة ← 422، ورفض الصلاحية أو الرخصة ← 403.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import Actor
from app.identity import tenant_settings
from app.identity.web import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, denial_detail
from app.shared.tenancy import tenant_scope

router = APIRouter(prefix="/admin/tenant/settings", tags=["tenant"])


class SettingsOut(BaseModel):
    timezone: str | None
    """``null`` = UTC."""
    sovereign_adapters: list[str]
    market: str | None
    """``ae`` أو ``sa`` (قيد migrations/0035)؛ ``null`` لمستأجر قائم قبل ضبط السوق، وبوابة النص لا
    تعمل له حتى يُضبط."""
    entity_jurisdiction: str | None
    """``uae_federal`` أو ``abu_dhabi`` أو ``dubai`` (قيد migrations/0050)؛ ``null`` = غير محدد."""
    digits: str
    """``western`` أو ``arabic_indic``: صورة الأرقام في ملفات التصدير (قيد migrations/0051)."""

    @classmethod
    def of(cls, s: tenant_settings.TenantSettings) -> SettingsOut:
        return cls(
            timezone=s.timezone, sovereign_adapters=list(s.sovereign_adapters), market=s.market,
            entity_jurisdiction=s.entity_jurisdiction,
            digits=s.digits,
        )  # fmt: skip


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    sovereign_adapters: list[str] | None = Field(default=None, max_length=50)
    market: str | None = Field(default=None, max_length=8)
    entity_jurisdiction: str | None = Field(default=None, max_length=20)
    digits: str | None = Field(default=None, max_length=20)


def _errors(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionDenied):
        return HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision))
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


_HANDLED = (PermissionDenied, tenant_settings.SettingsInvalid)


@router.get("", response_model=SettingsOut)
def get_settings(subject: SubjectDep, conn: ConnDep) -> SettingsOut:
    try:
        with tenant_scope(conn, subject.tenant_id):
            return SettingsOut.of(tenant_settings.get_settings(conn, subject))
    except _HANDLED as exc:
        raise _errors(exc) from exc


@router.patch("", response_model=SettingsOut)
def patch_settings(
    body: SettingsPatch, request: Request, subject: SubjectDep, conn: ConnDep
) -> SettingsOut:
    """تعديل جزئي: ``timezone: null`` يعيدها إلى UTC، و ``sovereign_adapters: []`` يسحب كل
    اعتماد، و ``market`` يغيّر سوق بوابة النص (``ae`` أو ``sa``، لا ``null``)،
    و ``entity_jurisdiction: null`` يعيد اختصاص الجهة إلى غير محدد."""
    changes = {field: getattr(body, field) for field in body.model_fields_set}
    if "sovereign_adapters" in changes and changes["sovereign_adapters"] is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "قائمة المحولات لا تكون فارغة القيمة"
        )
    # السوق لا يُمحى (Q-242): null يصل إلى الخدمة فترفضه برسالة عربية
    actor = Actor(type="user", id=str(subject.user_id), ip=client_ip(request))
    try:
        with tenant_scope(conn, subject.tenant_id):
            updated, _ = tenant_settings.update_settings(conn, subject, changes, actor)
    except _HANDLED as exc:
        raise _errors(exc) from exc
    return SettingsOut.of(updated)

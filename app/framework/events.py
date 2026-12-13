"""حدث النطاق ``framework.published`` (C3 ← C24؛ Q-264؛ DS-03.R027، DS-09.R009؛ T-104-cont).

يُنشر في معاملة النشر نفسها (Outbox، DS-10.R003): يُثبَّت مع النسخة المقفلة أو يتراجع معها. مستهلكه
محرك البحث والتطوير (C24، T-209) بإشارة «فروق الأطر»: يقرأ الفروق بـ ``GET /frameworks/{id}/diff``
من ``previous_version_no`` إلى ``version_no``.

الحمولة معرّفات وأعداد وبصمة فقط، بلا عناوين ولا نصوص ولا أسماء أشخاص.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import define_event

PUBLISHED_EVENT = "framework.published"
_UUID = r"^[0-9a-f-]{36}$"


class FrameworkPublished(BaseModel):
    """حمولة ``framework.published`` (الإصدار 1). ``previous_version_no`` آخر نسخة منشورة قبلها،
    و ``None`` لأول نشر."""

    model_config = ConfigDict(extra="forbid")
    framework_id: str = Field(pattern=_UUID)
    framework_code: str = Field(pattern=r"^[A-Za-z0-9._-]{1,40}$")
    framework_type: str = Field(pattern=r"^[a-z_]{1,40}$")
    version_id: str = Field(pattern=_UUID)
    version_no: int = Field(ge=1)
    previous_version_no: int | None = Field(ge=1)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    nodes: int = Field(ge=0)


define_event(PUBLISHED_EVENT, FrameworkPublished)

"""حدث النطاق ``org.graph_changed`` (C2، C18؛ Q-240؛ DS-02.R001 البند 4؛ T-102d).

يُنشر في معاملة الاستيراد نفسها (Outbox) كلما غيّر الاستيراد شيئاً في الهيكل أو الاختصاصات أو الإجراءات
أو RACI؛ الاستيراد الذي لا يغيّر شيئاً لا ينشر. علامات المراجعة على RACI تُكتب في المعاملة نفسها قبل
النشر (السياق نفسه يملك RACI، فلا فجوة يبقى فيها صف قديم سارياً)، والحدث لغير هذا السياق: تسكين
الوكلاء، والسجل، وغرفة القيادة.

الحمولة معرّفات وأعداد فقط، بلا أسماء ولا نصوص: ``units`` و ``positions`` معرّفات المُنشأ والمُحدَّث.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import define_event

GRAPH_CHANGED = "org.graph_changed"


class Counts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    created: int = Field(ge=0)
    updated: int = Field(ge=0)


class GraphChanged(BaseModel):
    """حمولة ``org.graph_changed`` (الإصدار 1). ``raci_marked`` صفوف RACI المعلَّمة للمراجعة."""

    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    counts: dict[str, Counts]
    units: list[str] = Field(max_length=100_000)
    positions: list[str] = Field(max_length=100_000)
    raci_marked: int = Field(ge=0)


define_event(GRAPH_CHANGED, GraphChanged)

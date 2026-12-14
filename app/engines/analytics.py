"""محرك التحليلات ``analytics.query`` بتعابير Polars (C17، T-107؛ DS-10.R023، DS-10.R032،
DS-03.R025).

**Code-to-Data بلا SQL (Q-281):** المدخل صفوف وصفية لأدلة **معتمدة** من فهرس الأدلة (بلا عنوان ولا
وصف ولا اسم ملف ولا بايتات؛ ``sources.analytics_rows``) ومواصفة استعلام من مفردات مغلقة: أبعاد
التجميع، والمقاييس، والمرشحات، ومدى التاريخ. لا نص استعلام ولا تعبير من مستخدم أو نموذج: كل تعبير
Polars يُبنى في هذا الملف من قيمة معدودة، فلا وصول إلى ملف أو شبكة ولا تنفيذ لنص.

- **الأبعاد** (حتى 3): المعيار، والمتطلب، والوحدة، والنوع، ونوع الملف، والسنة، والربع.
- **المقاييس:** ``count`` و ``size_bytes_sum`` و ``earliest_date`` و ``latest_date``.
- **المرشحات:** ``eq`` أو ``in`` على الأبعاد، و ``date_from`` و ``date_to`` (شاملان).
- **الترتيب** بالأبعاد تصاعدياً والفارغ أولاً، ثم ``limit``؛ فالنتيجة واحدة في كل تشغيل.
- **الإسناد:** كل مجموعة تحمل معرّفات أدلتها مرتبة، والمجاميع كذلك (CLAUDE.md §3.1).

الحالة في كل صف ``approved`` بالعقد: المعلّق والمرفوض لا يصلان إلى المحرك أصلاً.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

import polars as pl
from pydantic import AfterValidator, Field, StringConstraints, model_validator

from app.engines.numbers import EvidenceIds, Frozen, sorted_by
from app.engines.port import Engine, EngineResult

Dimension = Literal[
    "criterion_key", "requirement_id", "unit_id", "kind", "media_type", "year", "quarter"
]
Metric = Literal["count", "size_bytes_sum", "earliest_date", "latest_date"]
Text = Annotated[str, StringConstraints(min_length=1, max_length=120)]
COLUMNS = ("evidence_item_id", "criterion_key", "requirement_id", "unit_id", "kind", "media_type",
           "size_bytes", "evidence_date")  # fmt: skip
SCHEMA: dict[str, Any] = {
    "evidence_item_id": pl.String, "criterion_key": pl.String, "requirement_id": pl.String,
    "unit_id": pl.String, "kind": pl.String, "media_type": pl.String, "size_bytes": pl.Int64,
    "evidence_date": pl.Date,
}  # fmt: skip


def _unique(values: list[Any]) -> list[Any]:
    if len(set(values)) != len(values):
        raise ValueError("قيمة مكررة")
    return values


class Row(Frozen):
    evidence_item_id: UUID
    status: Literal["approved"]
    criterion_key: Text
    requirement_id: UUID | None = None
    unit_id: UUID | None = None
    kind: Text
    media_type: Text | None = None
    size_bytes: Annotated[int, Field(ge=0)] | None = None
    evidence_date: date | None = None


class Filter(Frozen):
    field: Dimension
    op: Literal["eq", "in"]
    values: Annotated[list[Text], Field(min_length=1, max_length=100), AfterValidator(sorted)]

    @model_validator(mode="after")
    def _arity(self) -> Filter:
        if self.op == "eq" and len(self.values) != 1:
            raise ValueError("eq بقيمة واحدة")
        return self


class Query(Frozen):
    group_by: Annotated[list[Dimension], Field(max_length=3), AfterValidator(_unique)] = Field(
        default_factory=list
    )
    metrics: Annotated[list[Metric], Field(min_length=1), AfterValidator(_unique)]
    filters: Annotated[list[Filter], sorted_by("field")] = Field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None
    limit: Annotated[int, Field(ge=1, le=1000)] = 100


class AnalyticsInputs(Frozen):
    rows: Annotated[list[Row], sorted_by("evidence_item_id")]
    query: Query


class Group(Frozen):
    key: dict[str, str | None]
    count: int | None = None
    size_bytes_sum: int | None = None
    earliest_date: date | None = None
    latest_date: date | None = None
    evidence_item_ids: EvidenceIds


class AnalyticsOutput(Frozen):
    rows_considered: int
    groups: list[Group]
    truncated: bool
    evidence_item_ids: EvidenceIds


def frame(rows: list[Row]) -> pl.DataFrame:
    data = [tuple(None if (v := getattr(r, c)) is None else v if isinstance(v, (int, date))
                  else str(v) for c in COLUMNS) for r in rows]  # fmt: skip
    df = pl.DataFrame(data, schema=SCHEMA, orient="row")
    year = pl.col("evidence_date").dt.year().cast(pl.String)
    quarter = pl.format("{}-Q{}", year, pl.col("evidence_date").dt.quarter())
    return df.with_columns(year.alias("year"), quarter.alias("quarter"))


def _where(df: pl.DataFrame, q: Query) -> pl.DataFrame:
    for f in q.filters:
        df = df.filter(pl.col(f.field).is_in(f.values))
    if q.date_from is not None:
        df = df.filter(pl.col("evidence_date") >= q.date_from)
    if q.date_to is not None:
        df = df.filter(pl.col("evidence_date") <= q.date_to)
    return df


AGG = {
    "count": pl.len().alias("count"),
    "size_bytes_sum": pl.col("size_bytes").sum().alias("size_bytes_sum"),
    "earliest_date": pl.col("evidence_date").min().alias("earliest_date"),
    "latest_date": pl.col("evidence_date").max().alias("latest_date"),
}


class AnalyticsQuery(Engine[AnalyticsInputs, AnalyticsOutput]):
    engine_id = "analytics.query"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = AnalyticsInputs
    outputs_model = AnalyticsOutput

    def compute(self, inputs: AnalyticsInputs, seed: int | None) -> EngineResult[AnalyticsOutput]:
        q = inputs.query
        df = _where(frame(inputs.rows), q)
        ids = pl.col("evidence_item_id").sort().alias("ids")
        aggs = [AGG[m] for m in q.metrics]
        if q.group_by:
            grouped = df.group_by(q.group_by).agg([*aggs, ids])
            grouped = grouped.sort(q.group_by, nulls_last=False)
        else:
            grouped = df.select([*aggs, ids.implode()])
        records = grouped.to_dicts()
        groups = [
            Group(
                key={d: r[d] for d in q.group_by},
                evidence_item_ids=r["ids"],
                **{m: r[m] for m in q.metrics},
            )
            for r in records[: q.limit]
        ]
        output = AnalyticsOutput(
            rows_considered=df.height,
            groups=groups,
            truncated=len(records) > q.limit,
            evidence_item_ids=sorted(df["evidence_item_id"].to_list()),
        )
        keys = tuple(f"group:{'|'.join(str(v) for v in g.key.values())}" for g in groups)
        return EngineResult(output, keys)

"""التقدير بالوكالة (B-05، DS-04.R004): حساب حتمي بثقته ومدخلاته، ولا يصير قياساً.

- ``observed_count`` للحجم السنوي: عدد سجلات مرتبطة (تذاكر أو بريد أو معاملات) في فترة، مقسوماً على
  عدد السجلات التي تولّدها المعاملة الواحدة، ثم منسوباً إلى السنة. من يقدّم الطلب يذكر القسمة صراحة.
- ``peer_median`` لأرقام الخطوة: وسيط القيم **المقيسة** لخطوات من النوع نفسه، في المسودة نفسها وفي
  آخر خط أساس مجمّد لإجراءات الوحدة نفسها. التقدير لا يدخل وسيطاً، فلا يُبنى تقدير على تقدير.

الثقة «متوسطة» من حد في الإعداد فأعلى، ودونه «منخفضة»؛ وليست «عالية» أبداً. الحدود ``[تقدير]``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any

from app.shared.config import Setting, load_defaults
from app.zero_bureaucracy.content import (
    MAX_VALUE,
    METRIC_AR,
    VOLUME,
    Draft,
    Figure,
    Issue,
    rounded,
)

DAYS_PER_YEAR = 365


@dataclass(frozen=True)
class Peer:
    """قيمة مقيسة من خط أساس مجمّد."""

    step_type: str
    metric: str
    value: Decimal


@dataclass(frozen=True)
class EstimateSettings:
    observed_medium_days: int
    peer_min_samples: int
    peer_medium_samples: int

    def __post_init__(self) -> None:
        if self.observed_medium_days < 1 or not (
            1 <= self.peer_min_samples <= self.peer_medium_samples
        ):
            raise ValueError(
                "حدود zero_bureaucracy.estimate.* موجبة، وحد العينة الأدنى لا يفوق المتوسط"
            )

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> EstimateSettings:
        s = load_defaults() if settings is None else settings
        prefix = "zero_bureaucracy.estimate."
        return cls(
            int(s[prefix + "observed_medium_days"].value),
            int(s[prefix + "peer_min_samples"].value),
            int(s[prefix + "peer_medium_samples"].value),
        )


def observed(figure: Figure, settings: EstimateSettings) -> Figure:
    inputs: Mapping[str, Any] = figure.inputs or {}
    count, days, per = inputs["count"], inputs["days"], inputs["per_transaction"]
    yearly = count * DAYS_PER_YEAR / (days * per)
    confidence = "medium" if days >= settings.observed_medium_days else "low"
    return replace(
        figure, value=yearly.quantize(Decimal(1), ROUND_HALF_UP), confidence=confidence,
        inputs={"records": inputs["records"], "count": int(count), "days": int(days),
                "per_transaction": float(per)},
    )  # fmt: skip


def resolve(
    draft: Draft, peers: Iterable[Peer], settings: EstimateSettings
) -> tuple[Draft, list[Issue]]:
    """المسودة بعد حساب تقديراتها، أو أخطاء ما لا تكفي عينته."""
    samples: dict[tuple[str, str], list[Decimal]] = {}
    for peer in peers:
        samples.setdefault((peer.step_type, peer.metric), []).append(peer.value)
    for step in draft.steps:
        for f in step.figures.values():
            if step.step_type is not None and f.basis == "measured" and f.value is not None:
                samples.setdefault((step.step_type, f.metric), []).append(f.value)
    issues, steps = [], []
    for step in draft.steps:
        figures = dict(step.figures)
        for metric, f in step.figures.items():
            if f.method != "peer_median":
                continue
            path = f"step:{step.step_no}.{metric}"
            if step.step_type is None:
                issues.append(Issue(path, "type_required", "وسيط الأقران يلزمه نوع الخطوة"))
                continue
            values = samples.get((step.step_type, metric), [])
            if len(values) < settings.peer_min_samples:
                issues.append(Issue(
                    path, "insufficient_peers",
                    f"القيم المقيسة لـ«{METRIC_AR[metric]}» من هذا النوع {len(values)}، وأقلها "
                    f"{settings.peer_min_samples}؛ اترك الرقم ناقصاً أو قدّره بمصدر"))  # fmt: skip
                continue
            medium = len(values) >= settings.peer_medium_samples
            figures[metric] = replace(
                f, value=rounded(median(values)), confidence="medium" if medium else "low",
                inputs={"samples": len(values), "step_type": step.step_type},
            )  # fmt: skip
        steps.append(replace(step, figures=figures))
    volume = draft.volume
    if volume is not None and volume.method == "observed_count":
        volume = observed(volume, settings)
        if volume.value is not None and volume.value > MAX_VALUE:
            issues.append(Issue(VOLUME, "invalid_number", "الحجم المحسوب أكبر من المعقول؛ راجع"
                                " العدد والفترة والقسمة"))  # fmt: skip
    return replace(draft, steps=tuple(steps), volume=volume), issues

"""مادة التقرير قبل كتابته (C27، T-207): أرقام بمصادرها، وما ينقص بسببه، وجداول السياق والأثر.

**الرقم** (``Figure``) لا يوجد بلا سجل قرار ودليل: ``terms`` موضع كل حد منه في سجل قراره، والرقم
مجموعها. الفاحص (``check``) يقرأ السجلات من جديد ويعيد الجمع على الملف الناتج.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID


@dataclass(frozen=True)
class Term:
    record_id: UUID
    path: str
    """موضع القيمة في السجل، كـ ``output.amount``."""


@dataclass(frozen=True)
class Figure:
    key: str
    label: str
    claim_ar: str
    basis_ar: str
    value: Decimal
    places: int
    """خانات كل حد قبل الجمع، كما يجمعها الدفتر."""
    unit_ar: str
    engines: tuple[str, ...]
    terms: tuple[Term, ...]
    evidence: tuple[str, ...]
    factor: int = 1
    """يضرب به كل حد قبل تقريبه: مئة لنسبة تُعرض مئوية، ويطبقه الفاحص نفسه."""

    @property
    def shown(self) -> str:
        return plain(self.value, 2 if self.key in MONEY else 0)

    def as_dict(self) -> dict[str, Any]:
        return {"ref": self.label, "key": self.key, "claim_ar": self.claim_ar,
                "basis_ar": self.basis_ar, "value": self.shown, "unit_ar": self.unit_ar,
                "engines": list(self.engines),
                "decision_records": [{"id": str(t.record_id), "path": t.path} for t in self.terms],
                "evidence_item_ids": list(self.evidence)}  # fmt: skip


MONEY = {"direct", "net", "model_cost", "avoidance", "avoidance_low", "avoidance_high", "cascade"}


@dataclass(frozen=True)
class Missing:
    code: str
    about_ar: str
    reason_ar: str


@dataclass(frozen=True)
class Refs:
    """أدلة معتمدة تُعرض مراجعها في الملحق."""

    ids: tuple[str, ...]


Cell = str | Figure | Refs | None


@dataclass(frozen=True)
class Table:
    head: tuple[str, ...]
    rows: Sequence[tuple[Cell, ...]]
    widths: tuple[int, ...]


@dataclass(frozen=True)
class Prose:
    """مسودات اعتمدها إنسان، كتبها نموذج: تُعرض موسومة ``llm_assisted`` ولا نص غيرها من نموذج."""

    titles: Mapping[str, str]
    sections: Sequence[Mapping[str, Any]]
    references: Sequence[Mapping[str, Any]]


@dataclass(frozen=True)
class Proposal:
    """اقتراح في التقرير له بطاقة تبرير (C26): مصدره ومعرّفه، وما يمنع ضمها إن عُرف."""

    kind: str
    id: UUID
    title_ar: str
    barred: str | None = None
    """رمز من ``justify.BARRED``؛ ``None`` لاقتراح اعتمده إنسان."""


@dataclass(frozen=True)
class CardLink:
    """بطاقة ضُمّت بمرجعها وبصمتها، أو سبب غيابها."""

    proposal: Proposal
    card: Mapping[str, Any] | None = None
    sha256: str | None = None
    code: str | None = None
    reason_ar: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.proposal.kind, "id": str(self.proposal.id),
                "title_ar": self.proposal.title_ar, "embedded": self.card is not None,
                "sha256": self.sha256, "card": self.card, "code": self.code,
                "reason_ar": self.reason_ar}  # fmt: skip


@dataclass
class Story:
    subject_id: UUID | None = None
    details: list[tuple[str, str]] = field(default_factory=list)
    context: list[Figure | Table] = field(default_factory=list)
    effect: list[Figure | Table] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)
    missing: list[Missing] = field(default_factory=list)
    awaiting: list[Table] = field(default_factory=list)
    """مقترحات مفتوحة تنتظر قرار إنسان، بإجراءاتها كما في الصندوق."""
    evidence: list[Table] = field(default_factory=list)
    """جداول قسم الدليل."""
    references: Sequence[Mapping[str, Any]] = ()
    prose: Prose | None = None
    proposals: list[Proposal] = field(default_factory=list)
    cards: list[CardLink] = field(default_factory=list)

    def figure(
        self, key: str, claim_ar: str, basis_ar: str, unit_ar: str, places: int,
        sources: Iterable[tuple[Mapping[str, Any], str, Decimal]], evidence: Iterable[str],
        factor: int = 1,
    ) -> Figure:  # fmt: skip
        """``sources``: درج إثبات كل حد، وموضعه في سجله، وقيمته."""
        found = list(sources)
        made = Figure(
            key, f"F-{len(self.figures) + 1}", claim_ar, basis_ar,
            sum((rounded(v * factor, places) for _, _, v in found), Decimal(0)), places, unit_ar,
            tuple(dict.fromkeys(f"{p['engine_id']} {p['engine_version']}" for p, _, _ in found)),
            tuple(Term(UUID(p["decision_record_id"]), path) for p, path, _ in found),
            tuple(dict.fromkeys(evidence)), factor,
        )  # fmt: skip
        self.figures.append(made)
        return made

    def cited(self) -> list[str]:
        """أدلة الأرقام، ثم الجداول، ثم البطاقات المضمومة."""
        rows = [row for table in self.evidence for row in table.rows]
        return [*(i for f in self.figures for i in f.evidence),
                *(i for row in rows for c in row if isinstance(c, Refs) for i in c.ids),
                *(i for c in self.cards if c.card
                  for i in c.card["sources"]["evidence_item_ids"])]  # fmt: skip

    def lacks(self, code: str, about_ar: str, reason_ar: str) -> None:
        self.missing.append(Missing(code, about_ar, reason_ar))


def rounded(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def plain(value: Decimal, least: int = 0) -> str:
    """بلا أصفار زائدة ولا صيغة علمية، وبخانتين على الأقل للمبلغ."""
    bare = value.normalize() + 0
    exponent = bare.as_tuple().exponent
    places = max(least, -exponent if isinstance(exponent, int) else 0)
    return format(bare.quantize(Decimal(1).scaleb(-places)), "f")


def at(record: Mapping[str, Any], path: str) -> Decimal:
    """قيمة الموضع في سجل القرار."""
    found: Any = record
    for part in path.split("."):
        found = found[int(part)] if isinstance(found, list) else found[part]
    return Decimal(str(found))

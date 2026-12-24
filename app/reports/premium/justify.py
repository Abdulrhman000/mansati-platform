"""بطاقات التبرير المعتمدة داخل التقرير (C27 ← C26، T-207-cont؛ DS-05.R004، DS-05.R008).

تُضم البطاقة كما تبنيها ``CardService`` لسجل قارئ التقرير، بمرجع اقتراحها وبصمة SHA-256 لمحتواها
بصيغته القانونية: من يقرأ البطاقة نفسها بالسجل نفسه يعيد البصمة ما لم يتغير فيها شيء. **لا يُضم إلا**
ما اعتمده إنسان، وما زال على أحدث أساس، ودليله كله محتسب الآن. وغيره يُسمى بسببه.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any, Protocol
from uuid import UUID

from app.engines.api import canonical_json
from app.evidence.api import counted_items
from app.policy.api import Subject
from app.register.api import MatrixConflict
from app.register.cards import STEP
from app.reports.premium.story import CardLink, Proposal, Story
from app.shared.contracts import validate
from app.shared.tenancy import Connection

MAX_CARDS = 50
"""أكثر ما يُضم في تقرير واحد [افتراض]؛ ما زاد يُسمى ولا يُحذف بصمت."""
APPROVED = ("approved", "accepted")
BARRED = {
    "pending": "لم يعتمده إنسان بعد، فلا تُضم بطاقته",
    "open": "مقترح مفتوح ينتظر قرار إنسان، فلا تُضم بطاقته",
    "deferred": "مقترح أجّل إنسان البت فيه، فلا تُضم بطاقته",
    "rejected": "رفضه إنسان، فلا تُضم بطاقته",
    "not_observed": "لم يعد سببه ملحوظاً في آخر حساب",
    "superseded": "صدر بعد اعتماده فرز أو خط أساس أحدث",
    "evidence_lapsed": "دليل في البطاقة لم يعد يُحتسب",
    "over_limit": "تجاوز عدد البطاقات سعة التقرير؛ تُقرأ البطاقة من شاشتها",
}


class CardSource(Protocol):
    """``app.register.cards.CardService``."""

    def card(
        self, conn: Connection, subject: Subject, kind: str, subject_id: UUID,
        reader_code: str | None = None, audience_level: str | None = None,
    ) -> dict[str, Any]: ...  # fmt: skip


def fingerprint(card: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json(dict(card))).hexdigest()


def attach(
    cards: CardSource, conn: Connection, subject: Subject, register: str, story: Story
) -> None:
    """يملأ ``story.cards`` من اقتراحاته: كل اقتراح إما ببطاقته أو بسبب غيابها."""
    held = 0
    for p in story.proposals:
        made = _link(cards, conn, subject, register, p, held)
        held += made.card is not None
        story.cards.append(made)


def _link(
    cards: CardSource, conn: Connection, subject: Subject, register: str, p: Proposal, held: int
) -> CardLink:
    code = p.barred or ("over_limit" if held >= MAX_CARDS else None)
    if code is not None:
        return CardLink(p, code=code, reason_ar=BARRED[code])
    try:
        card = cards.card(conn, subject, p.kind, p.id, audience_level=register)
    except MatrixConflict as exc:
        return CardLink(p, code=exc.code, reason_ar=exc.message)
    if (code := _lapse(conn, card)) is not None:
        return CardLink(p, code=code, reason_ar=BARRED[code])
    validate("justification-card", card)
    return CardLink(p, card, fingerprint(card))


def _lapse(conn: Connection, card: Mapping[str, Any]) -> str | None:
    codes = {m["code"] for m in card["missing"]}
    if card["status"] not in APPROVED:  # تغيّر بين قراءة الاقتراح وبناء بطاقته
        return "pending"
    if "superseded" in codes:
        return "superseded"
    ids = {UUID(i) for i in card["sources"]["evidence_item_ids"]}
    # رقم خطوة لا يجتاز المدقق سقط دليله المربوط. ورقم المقترح قد لا يطابق دليلاً قائماً، فيغيب وحده
    unproved = card["kind"] == STEP and "not_provable" in codes
    if unproved or ids - set(counted_items(conn, ids)):
        return "evidence_lapsed"
    return None

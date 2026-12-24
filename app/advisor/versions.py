"""تتبع الفجوة عبر نسخ الإطار (C23؛ T-209-cont، Q-291 البند 10، Q-303 البند 6).

معرّف الفجوة في المحرك من نسخة الإطار، فكل نسخة جديدة كانت تعيد الإنذارات كلها. هنا يبقى موضوع
الإنذار هو نفسه ما بقي **مكانه**: النوع ورمز البند والمتطلب والفترة والموضوع. والمتطلب يُعرف بنظيره
في النسخة الجديدة كما ينتقل الدليل (``match_requirement``).

- بند تغيّر محتواه: الإنذار باقٍ، وعليه رقم النسخة التي غيّرته.
- بند انتقل إلى معيار آخر: يتغير من يقرؤه، فالمفتوح يحل محله إنذار جديد بمعياره.
- بند حُذف: يُغلق مقترحه غير المبتوت بسبب ``node_removed``، بأول تشغيل فجوات على النسخة الجديدة.
  ما بتّ فيه إنسان يبقى على قراره. وإن عاد البند لاحقاً فالفجوة عائدة.

حالة سُجلت قبل الهجرة 0070 بلا مكان: أول تشغيل على النسخة نفسها يكمله.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.advisor.record import Seen
from app.evidence.api import match_requirement
from app.framework.api import VersionStep, version_step
from app.shared.tenancy import Connection

Place = tuple[str | None, ...]
"""(النوع، رمز البند، المتطلب، الفترة، الموضوع)."""


def place_of(gap: Mapping[str, Any]) -> Place:
    return (gap["type"], gap["node_code"], gap.get("requirement_id"), gap["period"],
            gap.get("subject"))  # fmt: skip


@dataclass
class Track:
    version_id: UUID
    version_no: int | None = None
    """رقم النسخة إن اختلفت عن نسخة شيء رآه الرادار."""
    subjects: dict[Place, UUID] = field(default_factory=dict)
    changed: set[UUID] = field(default_factory=set)
    removed: set[UUID] = field(default_factory=set)

    def subject(self, gap_id: UUID, place: Place, before: Mapping[UUID, Seen]) -> UUID:
        return gap_id if gap_id in before else self.subjects.get(place, gap_id)


def follow(conn: Connection, before: Mapping[UUID, Seen], version_id: UUID) -> Track:
    """``before`` بترتيب الأقدم فالأحدث: عند تطابق مكانين يغلب آخر ما ظهر."""
    track, steps = Track(version_id), dict[UUID, VersionStep]()
    for subject, seen in before.items():
        if seen.version_id is None or seen.version_id == version_id:
            if seen.place is not None:
                track.subjects[seen.place] = subject
            continue
        if seen.version_id not in steps:
            steps[seen.version_id] = version_step(conn, seen.version_id, version_id)
        step = steps[seen.version_id]
        track.version_no = step.to_version
        if seen.node_code is not None and seen.node_code not in step.new:
            track.removed.add(subject)
            continue
        if seen.node_code in step.changed:
            track.changed.add(subject)
        place = None if seen.place is None else _carried(seen.place, step)
        if place is not None:
            track.subjects[place] = subject
    return track


def _carried(place: Place, step: VersionStep) -> Place | None:
    """المكان نفسه في النسخة الجديدة. متطلب بلا نظير ← ``None``: فجوته الجديدة إنذار جديد."""
    type_, code, requirement, period, subject = place
    if requirement is None or code is None:
        return place
    found = match_requirement(step.old[code], step.new[code], UUID(requirement))
    return None if found is None else (type_, code, str(found), period, subject)

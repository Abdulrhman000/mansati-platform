"""ما ينتظر قرار الفاعل (C30، T-211؛ DS-08.R001): القرار لـ ``authorize`` نفسها التي يسألها مسار
البت، فلا قاعدة ثانية هنا. ``own``: للفاعل منحة القرار ويمنعه فصل المهام، فيقرره غيره.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Hashable
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from app.policy.authorize import Resource, Subject, authorize

Verdict = Literal["yes", "own", "no"]


@dataclass
class Awaiting:
    """ما يقرره الفاعل الآن، وعدد ما هو من عمله هو فلا يقرره."""

    items: list[dict[str, Any]] = field(default_factory=list)
    own: int = 0

    def add(self, verdict: Verdict, item: Callable[[], dict[str, Any]]) -> None:
        if verdict == "yes":
            self.items.append(item())
        elif verdict == "own":
            self.own += 1


class Deciding:
    """قرار واحد لكل موضع (``key``) ولكونه من يد الفاعل أو من يد غيره، لا لكل صف."""

    def __init__(self, subject: Subject, action: str) -> None:
        self._subject, self._action = subject, action
        self._seen: dict[tuple[Hashable, bool], bool] = {}

    def verdict(
        self, key: Hashable, place: Callable[[], Resource], authors: Collection[UUID | None] = ()
    ) -> Verdict:
        if not self._may(key, place, False):
            return "no"
        if self._subject.user_id in authors and not self._may(key, place, True):
            return "own"
        return "yes"

    def _may(self, key: Hashable, place: Callable[[], Resource], own: bool) -> bool:
        if (key, own) not in self._seen:
            context = {"submitted_by": self._subject.user_id} if own else {}
            found = authorize(self._subject, self._action, place(), context)
            self._seen[key, own] = found.allowed
        return self._seen[key, own]

"""لا خلط بين الأدلة (C3، T-119؛ DS-06.R002، DS-06.R004): أوزان الأطر وقواعدها أمام سجل المراجع،
والسجل أمام خريطة المراجع. صافٍ: يستعمله فحص CI والحزم والخدمة معاً."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from app.framework.issues import Issue
from app.framework.model import Draft, ordered
from app.framework.registry import Registry, default_registry

RULE_AR: Mapping[str, str] = {"weight": "الوزن", "caps": "السقوف", "bands": "النطاقات",
                              "stars": "النجوم", "levels": "المستويات",
                              "formula": "المعادلة"}  # fmt: skip
REGISTRY_NAME = "config/references/registry.json"
_MAP_ROW = re.compile(r"^\| `([a-z0-9.-]+)` \|(.*)$", re.MULTILINE)


def rule_issue(
    rule: str, reference_id: str, edition: str, code: str, framework_type: str,
    registry: Registry | None = None,
) -> tuple[str, str] | None:  # fmt: skip
    """هل يجوز أن تأخذ مسطرة الإطار ``code`` قاعدة ``rule`` من هذا المرجع؟ ``None``: نعم."""
    row = (registry or default_registry()).rows.get(reference_id)
    if row is None:
        return "reference_unregistered", f"المرجع {reference_id} ليس في سجل المراجع"
    if not row.knows(edition):
        return "edition_unregistered", f"الطبعة {edition} من {reference_id} ليست في السجل"
    if not row.governs(code, framework_type):
        return "reference_mixed", (f"المرجع {reference_id} يخص إطاراً آخر، فلا تُستعمل قيمه في "
                                   f"الإطار {code}")  # fmt: skip
    if rule not in row.provides:
        return "rule_not_published", (f"المرجع {reference_id} لا ينشر قاعدة "
                                      f"«{RULE_AR.get(rule, rule)}»")  # fmt: skip
    return None


def weight_issues(
    code: str, framework_type: str, draft: Draft, registry: Registry | None = None
) -> list[Issue]:
    """أوزان النسخة أمام أدلتها: وزن من دليل إطار آخر مرفوض، وإطار رسمي لم ينشر دليله أوزاناً يبقى
    بلا أوزان. وزن المستأجر بلا مصدر في إطار غير ذلك مسموح، ويظهر «بلا مصدر» (Q-306)."""
    source = registry or default_registry()
    owner = source.owner(code)
    silent = owner is not None and "weight" not in owner.provides
    issues = []
    for n in ordered(draft.nodes):
        s = n.weight_source
        if s is not None:
            found = rule_issue("weight", s.reference_id, s.edition, code, framework_type, source)
            if found is not None:
                issues.append(Issue("البنود", 0, found[0], f"وزن البند {n.code}: {found[1]}"))
        elif silent and (n.weight is not None or any(e.weight is not None for e in n.evidence)):
            issues.append(Issue("البنود", 0, "weight_unpublished",
                                f"وزن البند {n.code}: الدليل الرسمي للإطار لا ينشر أوزاناً، "
                                "فيبقى الوزن فارغاً"))  # fmt: skip
    return issues


def manifest_issues(
    manifest: Mapping[str, Any], frameworks: Sequence[tuple[str, str, Draft]], where: str,
    registry: Registry | None = None,
) -> list[Issue]:  # fmt: skip
    """مراجع حزمة أمام السجل: معرّف وطبعة معروفان، والملغى أو الانتقالي معلن بحاله، ولا قاعدة ولا
    وزن من دليل إطار آخر."""
    source = registry or default_registry()
    declared = manifest.get("edition_status") or {}
    issues = []
    for ref in manifest.get("references", ()):
        rid, edition = str(ref.get("reference_id")), str(ref.get("edition"))
        row = source.rows.get(rid)
        if row is None:
            issues.append(Issue(where, 0, "reference_unregistered",
                                f"المرجع {rid} ليس في سجل المراجع"))  # fmt: skip
            continue
        if not row.knows(edition):
            issues.append(Issue(where, 0, "edition_unregistered",
                                f"الطبعة {edition} من {rid} ليست في السجل"))  # fmt: skip
            continue
        told = (declared.get("status"), declared.get("superseded_by"))
        if row.status != "current" and told != (row.status, row.superseded_by):
            issues.append(Issue(where, 0, "superseded_undeclared",
                                f"المرجع {rid} ليس سارياً، والبيان لا يعلن حاله وبديله"
                                ))  # fmt: skip
        if edition in row.superseded_editions and told[0] != "superseded":
            issues.append(Issue(where, 0, "superseded_undeclared",
                                f"الطبعة {edition} من {rid} ملغاة، والبيان لا يعلن ذلك"
                                ))  # fmt: skip
    types = {code: framework_type for code, framework_type, _ in frameworks}
    for rule in manifest.get("rule_sources", ()):
        code = str(rule.get("framework"))
        if rule.get("status") != "published" or code not in types:
            continue
        found = rule_issue(str(rule.get("rule")), str(rule.get("reference_id")),
                           str(rule.get("edition")), code, types[code], source)  # fmt: skip
        if found is not None:
            issues.append(Issue(where, 0, found[0], f"قاعدة الإطار {code}: {found[1]}"))
    for code, framework_type, draft in frameworks:
        issues += [Issue(where, 0, i.code, i.message)
                   for i in weight_issues(code, framework_type, draft, source)]  # fmt: skip
    return issues


def map_issues(registry: Registry, text: str) -> list[Issue]:
    """السجل وخريطة المراجع (``docs/inputs/reference-map.md``) بالمعرّفات نفسها وحد النشر نفسه.
    المعرّف قد يتكرر في أكثر من جدول في الخريطة."""
    listed: dict[str, str] = {}
    for i, rest in _MAP_ROW.findall(text):
        listed[i] = listed.get(i, "") + rest
    rows = registry.rows
    issues = [Issue(REGISTRY_NAME, 0, "registry_missing", f"المرجع {i} في الخريطة وليس في السجل")
              for i in sorted(set(listed) - set(rows))]  # fmt: skip
    issues += [Issue(REGISTRY_NAME, 0, "registry_extra", f"المرجع {i} في السجل وليس في الخريطة")
               for i in sorted(set(rows) - set(listed))]  # fmt: skip
    for level, mark in (("restricted", "مقيدة النشر"), ("internal", "**داخلي**")):
        for i in sorted(set(listed) & set(rows)):
            if (mark in listed[i]) != (rows[i].publishability == level):
                issues.append(Issue(REGISTRY_NAME, 0, "publishability",
                                    f"حد نشر المرجع {i} في السجل لا يطابق الخريطة"))  # fmt: skip
    return issues

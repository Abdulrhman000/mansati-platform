"""فحص الحزم المرجعية للأطر (C3، T-105؛ DS-06.R002، DS-06.R003، DS-06.R005، DS-03.R020).

على غرار ``scripts/ci/style_pack.py``، لكل حزمة في ``config/framework_packs/``:

1. **المحرك والعقود** (``app.framework.packs``): القراءة بمحلل قالب T-104 نفسه، والبنية، ومجموع
   أوزان الإخوة = 100 لكل مستوى إن وُجدت، والمسطرة، وعقد ``framework-criterion``، والبيان.
2. **الأنطولوجيا المغلقة (G-23):** أنواع العقد والعلاقات وقيم البيان من مفرداتها وحدها.
3. **بوابة النص** لسوق الحزمة نفسها (``market`` في بيانها؛ كلها ``ae`` اليوم): كل عنوان عربي
   بلا ملاحظة، أو مذكور حرفياً في ``verbatim_exceptions`` بيانَ حزمته (نص رسمي يُنقل كما ورد،
   CLAUDE.md §5)؛ واستثناء لا يحتاجه نص قائم يُرفض حتى لا تتراكم الاستثناءات. الحزمة بيانات
   مرجعية لا مستأجر لها، فتُفحص بالبوابة الداخلية مباشرة؛ نص المستأجر يمر بـ ``app.drafting.api``
   بسوقه من إعداده (Q-242، T-109-cont2).
4. **المصادر:** بصمة SHA-256 في البيان تطابق الملف تحت ``docs/inputs/``.
5. **مصدر كل رقم** (T-105-cont2): لا وزن بلا مرجع وإصدار وصفحة، ولا وزن في معيار أيزو، ولا سقف ولا
   نطاق ولا معادلة ولا نجوم ولا مستوى بلا صفحة أو إعلان أنه غير منشور؛ وكل مرجع في
   ``docs/inputs/reference-map.md``.
6. **سجل المراجع** (T-119): معرّفات ``config/references/registry.json`` هي معرّفات الخريطة، وكل مرجع
   وطبعة في حزمة معروفان في السجل، والملغى أو الانتقالي معلن بحاله، ولا قاعدة من دليل إطار آخر.

الاستعمال من جذر المستودع::

    python -m scripts.ci.framework_packs          # تقرير لكل حزمة
    python -m scripts.ci.framework_packs --check  # يفشل عند أول مخالفة (CI)
"""

from __future__ import annotations

import re
import sys
from collections.abc import Mapping
from pathlib import Path

from app.drafting.text_gate.gate import default_gate
from app.drafting.text_gate.ruleset import MARKETS
from app.framework.issues import Issue
from app.framework.packs import (
    MANIFEST,
    Pack,
    arabic_texts,
    load_all,
    references,
    source_issues,
    validate_all,
)
from app.framework.registry import read as read_registry
from app.framework.registry_rules import REGISTRY_NAME, map_issues
from app.framework.service import FrameworkSettings

ROOT = Path(__file__).resolve().parents[2]
PACKS = Path("config/framework_packs")
REFERENCE_MAP = Path("docs/inputs/reference-map.md")


def gate_issues(pack: Pack) -> list[Issue]:
    where = f"{pack.pack_id}/{MANIFEST}"
    exceptions = {e["text"] for e in pack.manifest.get("verbatim_exceptions", ())}
    market = pack.manifest.get("market")
    if market not in MARKETS:
        return [Issue(where, 0, "market", f"سوق الحزمة ليس ae أو sa: {market!r}")]
    gate = default_gate(market)
    flagged: set[str] = set()
    issues = []
    for place, text in arabic_texts(pack):
        findings = gate.check(text).findings
        if not findings:
            continue
        flagged.add(text)
        if text not in exceptions:
            codes = "، ".join(sorted({f"{f.code} «{f.text}»" for f in findings}))
            issues.append(Issue(where, 0, "text_gate", f"{place}: {codes}"))
    for text in sorted(exceptions - flagged):
        issues.append(Issue(where, 0, "stale_exception",
                            f"استثناء حرفي لا يحتاجه أي نص في الحزمة: «{text[:60]}»"))  # fmt: skip
    return issues


def reference_issues(pack: Pack, root: Path) -> list[Issue]:
    text = (root / REFERENCE_MAP).read_text(encoding="utf-8")
    known = set(re.findall(r"^\| `([a-z0-9.-]+)` \|", text, flags=re.MULTILINE))
    return [Issue(f"{pack.pack_id}/{MANIFEST}", 0, "reference_unknown",
                  f"المرجع {r} ليس في خريطة المراجع")
            for r, _ in sorted(references(pack)) if r not in known]  # fmt: skip


def run(root: Path = ROOT) -> tuple[Mapping[str, Pack], list[Issue]]:
    packs = load_all(FrameworkSettings.from_defaults().max_depth, root / PACKS)
    registry = read_registry(root / REGISTRY_NAME)
    issues = map_issues(registry, (root / REFERENCE_MAP).read_text(encoding="utf-8"))
    issues += validate_all(packs, registry)[1]
    for pack in packs.values():
        issues += gate_issues(pack)
        issues += source_issues(pack, root)
        issues += reference_issues(pack, root)
    return packs, issues


def main(argv: list[str], root: Path = ROOT) -> int:
    packs, issues = run(root)
    for issue in issues:
        print(issue.as_dict()["message"])
    if "--check" not in argv:
        for pack in packs.values():
            s = pack.summary()
            print(f"{s['pack_id']} {s['pack_version']} ({s['framework_type']}، {s['weights']}): "
                  f"{'، '.join(s['frameworks'])}")  # fmt: skip
    if issues:
        print(f"{len(issues)} مخالفة في {PACKS.as_posix()}")
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  # طرفية Windows
    sys.exit(main(sys.argv[1:]))

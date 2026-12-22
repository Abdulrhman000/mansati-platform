"""الحزم المرجعية كبيانات (C3 «حزم مرجعية في V1.0»؛ DS-06.R002، DS-06.R003، DS-06.R004، DS-06.R005،
DS-06.R006، DS-03.R020، DS-03.R027): صافٍ بلا قاعدة ولا شبكة.

**الصيغة.** كل حزمة مجلد في ``config/framework_packs/<pack_id>/``: ``manifest.json`` (المصادر
وبصماتها، والإصدار، واللغة، والسوق، وحالة الأوزان، وما لا يعبّر عنه المحرك بعد كالمعادلات وشروط
الأهلية) وملف JSON لكل إطار بأوراق قالب XLSX نفسه (``xlsx.SHEETS``) وأسماء أعمدته الإنجليزية. JSON
لا XLSX: يُراجع سطراً بسطر في الـ PR، والقراءة تمر بمحلل القالب نفسه (``xlsx.parse``) فلا محلل موازٍ
ولا كود لكل إطار.

**لا وزن ولا قاعدة بلا مصدر** (T-105-cont2). كل وزن في حزمة يحمل مرجعه وإصداره وصفحته، والمرجع
مذكور في ``references`` البيان. وكل جزء حساب في المسطرة (``RULES``) له سطر في ``rule_sources``:
منشور بصفحته، أو معلن ``not_published``. وما لا وزن له في وثيقته بلا وزن، لا بوزن متساوٍ. والمرجع
وإصداره في سجل المراجع، ولا قاعدة من دليل إطار آخر (T-119، ``registry_rules.py``).

**الأنطولوجيا المغلقة (G-23).** حزمة ``domain-ontology`` (``methodology``): المنهجيات لكل مجال عقداً،
وفي بيانها مفردات مغلقة بإصدار: أنواع العقد وأنواع الإطار وأنواع العلاقات وقيم البيانات. كل حزمة
تُفحص بها: نوع عقدة أو علاقة أو قيمة خارجها ← خطأ.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.framework import preparation
from app.framework.issues import Issue
from app.framework.model import KINDS, Draft, ordered, weight_text
from app.framework.registry import Registry, cite
from app.framework.registry_rules import manifest_issues
from app.framework.rubric import Rubric
from app.framework.xlsx import KIND_VALUES, SHEETS, TYPES, Parsed, parse
from app.integration.api import Table
from app.shared.contracts import ContractError, list_contracts, load_schema, validate

PACKS_DIR = Path(__file__).resolve().parents[2] / "config" / "framework_packs"
ONTOLOGY_PACK = "domain-ontology"
MANIFEST_CONTRACT = "framework-pack-manifest"
FORMAT_VERSION = 1
MANIFEST = "manifest.json"
REQUIRED = ("format_version", "pack_id", "pack_version", "kind", "framework_type", "title_ar",
            "languages", "market", "license_pack", "ontology_version", "relations", "sources",
            "frameworks", "weights", "verbatim_exceptions")  # fmt: skip
RULES = ("caps", "bands", "stars", "levels", "formula")
"""أجزاء المسطرة التي تحدد درجة أو تحدّها؛ الخصائص والأبعاد تسميات لا تدخل الحساب."""
MANIFEST_1_1 = ("references", "rule_sources", "clause_pages", "edition_status")
"""حقول مقترح ``framework-pack-manifest`` 1.1.0: لا تُفحص بالعقد حتى يضمها."""
_NAMESPACE = uuid.UUID("6f0b8f3e-5b1a-4d0e-9c55-0d3f5e2b7a10")


class PackError(ValueError):
    """مجلد حزمة لا يُقرأ: بيان أو ملف مفقود أو JSON غير صالح."""


@dataclass(frozen=True)
class PackFramework:
    code: str
    file: str
    meta: Mapping[str, Any]
    parsed: Parsed
    raw: Mapping[str, Any]


@dataclass(frozen=True)
class Pack:
    pack_id: str
    manifest: Mapping[str, Any]
    frameworks: tuple[PackFramework, ...]
    sha256: str
    """بصمة البيان وملفات الأطر وملف الأسئلة معاً: هوية محتوى الحزمة في التدقيق."""
    questions: Mapping[str, Any] | None = None
    """أسئلة الدليل وقنواتها لتقدير الإعداد (``preparation``)، لحزمة نظام النجوم."""

    def preparation(self) -> preparation.Preparation | None:
        if self.questions is None:
            return None
        reference, framework = self.manifest["references"][0], self.frameworks[0]
        return preparation.Preparation(
            framework.code, self.manifest["framework_type"], self.questions,
            reference["reference_id"], reference["edition"],
            {"pack_id": self.pack_id, "pack_version": self.manifest["pack_version"],
             "pack_sha256": self.sha256},
        )  # fmt: skip

    def summary(self) -> dict[str, Any]:
        m = self.manifest
        return {"pack_id": self.pack_id, "pack_version": m["pack_version"], "kind": m["kind"],
                "framework_type": m["framework_type"], "title_ar": m["title_ar"],
                "title_en": m.get("title_en"), "market": m["market"],
                "license_pack": m["license_pack"], "weights": m["weights"]["status"],
                "owner_confirmation_required": bool(
                    m["weights"].get("owner_confirmation_required")),
                "edition_status": m.get("edition_status"),
                "references": [cite(r["reference_id"], edition=r["edition"])
                               for r in m.get("references", ())],
                "frameworks": [f.code for f in self.frameworks], "sha256": self.sha256}  # fmt: skip


@dataclass(frozen=True)
class Ontology:
    version: str
    kinds: frozenset[str]
    types: frozenset[str]
    relations: frozenset[str]
    vocabularies: Mapping[str, frozenset[str]]
    tags: Mapping[str, Mapping[str, str]]

    @classmethod
    def of(cls, pack: Pack) -> Ontology:
        data = pack.manifest.get("ontology")
        if not isinstance(data, Mapping):
            raise PackError(f"الحزمة {pack.pack_id} بلا قسم ontology")
        try:
            return cls(
                data["version"], frozenset(k["id"] for k in data["node_kinds"]),
                frozenset(t["id"] for t in data["framework_types"]),
                frozenset(r["id"] for r in data["relation_types"]),
                {k: frozenset(v) for k, v in data["vocabularies"].items()},
                {k: dict(v) for k, v in data.get("node_tags", {}).items()},
            )  # fmt: skip
        except (KeyError, TypeError) as exc:
            raise PackError(f"قسم ontology في {pack.pack_id} لا يطابق الصيغة") from exc


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PackError(f"تعذرت قراءة {path.parent.name}/{path.name}") from exc


def tables(doc: Mapping[str, Any]) -> list[Table]:
    """أوراق ملف الإطار ← جداول المحلل: الرؤوس أسماء أعمدة القالب، والقيم نصوص كخلايا XLSX."""
    out = []
    for sheet, rows in doc.get("sheets", {}).items():
        entity = next((e for e, (ar, en, _) in SHEETS.items() if sheet in (ar, *en)), None)
        names = (
            [c.field for c in SHEETS[entity][2]] if entity else sorted({k for r in rows for k in r})
        )
        body = [tuple("" if r.get(n) is None else str(r[n]) for n in names) for r in rows]
        out.append(Table(sheet, (tuple(names), *body)))
    return out


def load(folder: Path, max_depth: int) -> Pack:
    manifest = _json(folder / MANIFEST)
    if not isinstance(manifest, dict):
        raise PackError(f"بيان {folder.name} ليس كائناً")
    digest = hashlib.sha256()
    digest.update((folder / MANIFEST).read_bytes())
    frameworks = []
    for entry in manifest.get("frameworks", ()):
        path = folder / str(entry.get("file", ""))
        if path.parent != folder or not path.is_file():
            raise PackError(f"ملف الإطار {entry.get('file')} غير موجود في {folder.name}")
        digest.update(path.read_bytes())
        raw = _json(path)
        parsed = parse(tables(raw), max_depth)
        frameworks.append(PackFramework(str(entry.get("code")), path.name, entry, parsed, raw))
    try:
        questions = preparation.read(folder)
    except ValueError as exc:
        raise PackError(f"تعذرت قراءة {folder.name}/{preparation.QUESTIONS_FILE}") from exc
    if questions is not None:
        digest.update((folder / preparation.QUESTIONS_FILE).read_bytes())
    return Pack(folder.name, manifest, tuple(frameworks), digest.hexdigest(), questions)


def load_all(max_depth: int, root: Path = PACKS_DIR) -> dict[str, Pack]:
    return {p.name: load(p, max_depth) for p in sorted(root.iterdir())
            if (p / MANIFEST).is_file()}  # fmt: skip


# --- الفحص ---


def check(pack: Pack, ontology: Ontology, registry: Registry | None = None) -> list[Issue]:
    """البيان، ثم سجل المراجع، ثم كل إطار بالمحرك والعقد والأنطولوجيا."""
    where = f"{pack.pack_id}/{MANIFEST}"
    m = pack.manifest
    issues = [Issue(where, 0, "manifest_field", f"الحقل {k} إلزامي في البيان")
              for k in REQUIRED if k not in m]  # fmt: skip
    if issues:
        return issues
    issues += _manifest(pack, ontology, where)
    if MANIFEST_CONTRACT in list_contracts():  # مقترح T-105-cont: يُفحص به حين يضمه المعماري
        known = load_schema(MANIFEST_CONTRACT)["properties"]
        try:
            validate(MANIFEST_CONTRACT, {k: v for k, v in m.items()
                                         if k in known or k not in MANIFEST_1_1})  # fmt: skip
        except ContractError as exc:
            issues.append(Issue(where, 0, "manifest_contract", str(exc)[:500]))
    issues += _rule_sources(pack, where)
    parsed = [(f.code, f.parsed.framework_type, f.parsed.draft) for f in pack.frameworks
              if f.parsed.draft is not None and f.parsed.framework_type is not None]  # fmt: skip
    issues += manifest_issues(m, parsed, where, registry)
    used: set[str] = set()
    for fw in pack.frameworks:
        issues += _framework(pack, fw, ontology, used)
    if pack.questions is not None:
        issues += preparation.source_issues(
            f"{pack.pack_id}/{preparation.QUESTIONS_FILE}", pack.questions,
            (s.get("sha256") for s in m["sources"]),
            [(n.code, n.parent_code, n.title_ar) for _, _, d in drafts(pack) for n in d.nodes],
        )  # fmt: skip
    for relation in sorted(used - set(m["relations"])):
        issues.append(Issue(where, 0, "relation_undeclared",
                            f"العلاقة {relation} مستعملة ولم يذكرها البيان"))  # fmt: skip
    return issues


def _manifest(pack: Pack, ontology: Ontology, where: str) -> list[Issue]:
    m, vocab = pack.manifest, ontology.vocabularies
    issues = []
    values = {"pack_kind": [m["kind"]], "language": m["languages"], "market": [m["market"]],
              "license_pack": [m["license_pack"]],
              "weights_status": [m["weights"].get("status")]}  # fmt: skip
    for name, given in values.items():
        for value in given:
            if value not in vocab.get(name, ()):
                issues.append(
                    Issue(
                        where,
                        0,
                        "vocabulary",
                        f"القيمة «{value}» ليست في مفردات {name} في الأنطولوجيا",
                    )
                )
    if m["pack_id"] != pack.pack_id:
        issues.append(Issue(where, 0, "pack_id", "pack_id في البيان لا يطابق اسم المجلد"))
    if m["format_version"] != FORMAT_VERSION or m["ontology_version"] != ontology.version:
        issues.append(Issue(where, 0, "version", "إصدار الصيغة أو الأنطولوجيا لا يطابق المحمَّل"))
    if m["framework_type"] not in ontology.types:
        issues.append(
            Issue(where, 0, "unknown_type", f"النوع {m['framework_type']} خارج الأنطولوجيا")
        )
    if m["weights"].get("status") != "stated_by_source" and not m["weights"].get(
        "owner_confirmation_required"
    ):
        issues.append(
            Issue(
                where,
                0,
                "weights_confirmation",
                "أوزان لم تذكرها الوثيقة تتطلب owner_confirmation_required",
            )
        )
    if "rule" in m["weights"]:
        issues.append(Issue(where, 0, "weights_rule",
                            "لا قاعدة لتوليد الأوزان: وزن غير منشور يبقى بلا وزن"))  # fmt: skip
    for relation in m["relations"]:
        if relation not in ontology.relations:
            issues.append(Issue(where, 0, "unknown_relation",
                                f"العلاقة {relation} خارج الأنطولوجيا"))  # fmt: skip
    if not pack.frameworks:
        issues.append(Issue(where, 0, "no_framework", "الحزمة بلا إطار"))
    for source in m["sources"]:
        if not {"path", "sha256", "language"} <= set(source):
            issues.append(Issue(where, 0, "source_field", "لكل مصدر path و sha256 و language"))
    return issues


def _framework(pack: Pack, fw: PackFramework, ontology: Ontology, used: set[str]) -> list[Issue]:
    where = f"{pack.pack_id}/{fw.file}"
    issues = [Issue(f"{where}: {i.sheet}", i.line, i.code, i.message) for i in fw.parsed.issues]
    for i, row in enumerate(fw.raw.get("sheets", {}).get("nodes", ()), start=2):
        raw = str(row.get("kind", ""))
        kind = KIND_VALUES.get(raw.casefold(), raw)
        if kind not in ontology.kinds:
            issues.append(Issue(f"{where}: nodes", i, "unknown_kind",
                                f"نوع العقدة «{raw}» ليس في أنطولوجيا المجال"))  # fmt: skip
    if fw.parsed.draft is None or fw.parsed.framework_type is None:
        return issues
    draft, ftype = fw.parsed.draft, fw.parsed.framework_type
    if fw.parsed.code != fw.code:
        issues.append(Issue(where, 0, "code_mismatch", "رمز الإطار في الملف لا يطابق البيان"))
    if ftype != pack.manifest["framework_type"] or ftype not in ontology.types:
        issues.append(Issue(where, 0, "type_mismatch", "نوع الإطار لا يطابق البيان أو الأنطولوجيا"))
    if "scoring" in fw.meta and (draft.rubric is None or draft.rubric.formula is None):
        issues.append(Issue(where, 0, "formula_missing",
                            "البيان يذكر معادلة مطبوعة ولا معادلة في بيانات الإطار"))  # fmt: skip
    issues += _weight_sources(pack, draft, where)
    used.update(relations(draft))
    codes = {n.code for n in draft.nodes}
    for tag, values in ontology.tags.items():
        if pack.pack_id != ONTOLOGY_PACK:
            continue
        for code, value in values.items():
            if code not in codes or value not in ontology.vocabularies.get(tag, ()):
                issues.append(Issue(where, 0, "unknown_tag", f"الوسم {tag} للبند {code} غير صالح"))
    try:
        for doc in contract_docs(fw.code, ftype, draft):
            validate("framework-criterion", doc)
    except ContractError as exc:
        issues.append(Issue(where, 0, "contract", str(exc)[:500]))
    return issues


def references(pack: Pack) -> set[tuple[str, str]]:
    """(المعرّف، الإصدار) لكل مرجع يذكره البيان."""
    return {(r.get("reference_id"), r.get("edition")) for r in pack.manifest.get("references", ())}


def _weight_sources(pack: Pack, draft: Draft, where: str) -> list[Issue]:
    known = references(pack)
    issues = []
    for n in ordered(draft.nodes):
        source = n.weight_source
        if any(e.weight is not None for e in n.evidence) or (n.weight is not None
                                                             and source is None):  # fmt: skip
            issues.append(Issue(where, 0, "weight_source_missing",
                                f"وزن البند {n.code} أو أدلته بلا مرجع وصفحة"))  # fmt: skip
        elif source is not None and (source.reference_id, source.edition) not in known:
            issues.append(Issue(where, 0, "weight_reference_unknown",
                                f"مرجع وزن البند {n.code} ليس في references البيان"))  # fmt: skip
    if pack.manifest["weights"].get("status") != "stated_by_source" and any(
        n.weight is not None for n in draft.nodes
    ):
        issues.append(Issue(where, 0, "weights_status",
                            "البيان يعلن أن الأوزان غير منشورة وفي البيانات أوزان"))  # fmt: skip
    return issues


def _rule_sources(pack: Pack, where: str) -> list[Issue]:
    """كل قاعدة حساب مستعملة لها سطر واحد في ``rule_sources``، ولا سطر لقاعدة غير مستعملة."""
    known, issues, listed = references(pack), [], []
    for row in pack.manifest.get("rule_sources", ()):
        key = (str(row.get("framework")), str(row.get("rule")))
        listed.append(key)
        page = row.get("page")
        published = (row.get("status") == "published"
                     and (row.get("reference_id"), row.get("edition")) in known
                     and isinstance(page, int) and not isinstance(page, bool)
                     and page > 0)  # fmt: skip
        if not published and not (row.get("status") == "not_published" and page is None):
            issues.append(Issue(where, 0, "rule_source_invalid",
                                f"مصدر القاعدة {key[1]} للإطار {key[0]}: منشورة بمرجع وإصدار "
                                "وصفحة، أو not_published بلا صفحة"))  # fmt: skip
    used = set()
    for fw in pack.frameworks:
        draft = fw.parsed.draft
        if draft is None:
            continue
        for rubric in (draft.rubric, *(n.rubric for n in draft.nodes)):
            used |= {(fw.code, r) for r in RULES if rubric is not None and getattr(rubric, r)}
    for code, rule in sorted(used - set(listed)):
        issues.append(Issue(where, 0, "rule_source_missing",
                            f"القاعدة {rule} في الإطار {code} بلا مصدر في البيان"))  # fmt: skip
    for code, rule in sorted(set(listed) - used):
        issues.append(Issue(where, 0, "rule_source_unused",
                            f"البيان يذكر مصدراً لقاعدة {rule} غير موجودة في {code}"))  # fmt: skip
    if len(listed) != len(set(listed)):
        issues.append(Issue(where, 0, "rule_source_repeated", "قاعدة بمصدرين في البيان"))
    return issues


def relations(draft: Draft) -> set[str]:
    """أنواع العلاقات التي تستعملها النسخة فعلاً، لا ما يعلنه البيان."""
    found = set()
    if any(n.parent_code for n in draft.nodes):
        found.add("contains")
    rubrics = [draft.rubric, *(n.rubric for n in draft.nodes)]
    if any(r is not None and r.caps for r in rubrics):
        found.add("caps")
    if any(n.evidence for n in draft.nodes):
        found.add("evidenced_by")
    return found


def contract_docs(code: str, framework_type: str, draft: Draft) -> list[dict[str, Any]]:
    """عقد النسخة بصيغة ``framework-criterion`` بمعرّفات حتمية (uuid5)، للتحقق دون قاعدة."""
    version = uuid.uuid5(_NAMESPACE, code)
    ids = {n.code: str(uuid.uuid5(version, n.code)) for n in draft.nodes}
    props = load_schema("framework-criterion")["properties"]
    # قبل ضم 1.6.0 الوزن نص إلزامي: يُفحص بقية العقد بصفر بديل، ولا يُحفظ ولا يُعرض
    absent = None if "null" in props["weight"]["type"] else "0"
    scale = None if draft.rubric is None else draft.rubric.star_scale()
    docs = []
    for n in ordered(draft.nodes):
        evidence = [{"id": str(uuid.uuid5(version, f"{n.code}#{i}")), **e.as_dict(),
                     "weight": weight_text(e.weight) or absent}
                    for i, e in enumerate(n.evidence)]  # fmt: skip
        doc = {"id": ids[n.code], "framework_version_id": str(version), "code": n.code,
               "title_ar": n.title_ar, "kind": n.kind,
               "parent_id": None if n.parent_code is None else ids[n.parent_code],
               "weight": weight_text(n.weight) or absent,
               "weight_source": None if n.weight_source is None else n.weight_source.as_dict(),
               "results_periods_required": list(n.results_periods),
               "evidence_requirements": evidence, "framework_type": framework_type,
               "clause_ref": n.clause_ref,
               "star_scale": scale if framework_type == "star_rating" else None,
               "title_en": n.title_en, "ordinal": n.ordinal, "parent_code": n.parent_code,
               "llm_assisted": False, "review_status": "not_required",
               "rubric": contract_rubric(n.rubric),
               "intent_ar": n.intent_ar, "obligation": n.obligation}  # fmt: skip
        docs.append({k: v for k, v in doc.items() if k in props})
    return docs


def contract_rubric(rubric: Rubric | None) -> dict[str, Any] | None:
    """مسطرة العقدة بالأجزاء التي يضمها العقد المحمَّل (``dimensions`` و ``formula`` منذ 1.5.0)."""
    if rubric is None:
        return None
    known = load_schema("framework-criterion")["properties"]["rubric"]["properties"]
    return {k: v for k, v in rubric.as_dict().items() if k in known}


def arabic_texts(pack: Pack) -> Iterable[tuple[str, str]]:
    """(الموضع، النص) لكل نص عربي في الحزمة: الأسماء والعقد وإرشادها والمسطرة."""
    yield f"{pack.pack_id}: title_ar", pack.manifest["title_ar"]
    for fw in pack.frameworks:
        draft = fw.parsed.draft
        if draft is None:
            continue
        yield f"{fw.code}: name_ar", draft.name_ar
        for n in ordered(draft.nodes):
            yield f"{fw.code}/{n.code}", n.title_ar
            if n.intent_ar:
                yield f"{fw.code}/{n.code}: intent_ar", n.intent_ar
        for owner, rubric in [(None, draft.rubric), *((n.code, n.rubric) for n in draft.nodes)]:
            if rubric is None:
                continue
            label = f"{fw.code}/{owner or '*'}"
            for a in rubric.attributes:
                yield f"{label}: attribute {a.code}", a.label_ar
            for b in rubric.bands:
                yield f"{label}: band {b.code}", b.label_ar
            for lv in rubric.levels:
                yield f"{label}: level {lv.code}", lv.label_ar
            for d in rubric.dimensions:
                yield f"{label}: dimension {d.code}", d.label_ar
            for s in rubric.stars:
                if s.label_ar:
                    yield f"{label}: stars {s.stars}", s.label_ar


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_issues(pack: Pack, root: Path) -> list[Issue]:
    """بصمة كل مصدر في البيان تطابق الملف في المستودع (``docs/inputs/``) ولا ملف خارجه."""
    where = f"{pack.pack_id}/{MANIFEST}"
    issues = []
    for source in pack.manifest.get("sources", ()):
        rel = str(source.get("path", ""))
        path = (root / rel).resolve()
        inputs = (root / "docs" / "inputs").resolve()
        if inputs not in path.parents or not path.is_file():
            issues.append(
                Issue(where, 0, "source_missing", f"المصدر {rel} غير موجود تحت docs/inputs")
            )
        elif sha256_file(path) != source.get("sha256"):
            issues.append(
                Issue(
                    where,
                    0,
                    "source_sha256",
                    f"بصمة المصدر {rel} لا تطابق الملف؛ الوثيقة تغيرت أو البيان",
                )
            )
    return issues


TYPE_VALUES = frozenset(TYPES.values())
ENGINE_KINDS = frozenset(KINDS)


def ontology_issues(ontology: Ontology) -> list[Issue]:
    """الأنطولوجيا لا تعرّف نوعاً لا يعرفه المحرك: المغلق داخل ما يمثّله المحرك."""
    where = f"{ONTOLOGY_PACK}/{MANIFEST}"
    issues = [Issue(where, 0, "kind_outside_engine", f"النوع {k} لا يعرفه المحرك")
              for k in sorted(ontology.kinds - ENGINE_KINDS)]  # fmt: skip
    issues += [Issue(where, 0, "type_outside_engine", f"نوع الإطار {t} لا يعرفه المحرك")
               for t in sorted(ontology.types - TYPE_VALUES)]  # fmt: skip
    return issues


def validate_all(
    packs: Mapping[str, Pack], registry: Registry | None = None
) -> tuple[Ontology | None, list[Issue]]:
    if ONTOLOGY_PACK not in packs:
        return None, [Issue(ONTOLOGY_PACK, 0, "ontology_missing", "حزمة الأنطولوجيا غير موجودة")]
    ontology = Ontology.of(packs[ONTOLOGY_PACK])
    issues = ontology_issues(ontology)
    for pack in packs.values():
        issues += check(pack, ontology, registry)
    return ontology, issues


def drafts(pack: Pack) -> Sequence[tuple[str, str, Draft]]:
    """(الرمز، النوع، المسودة) لكل إطار سليم في الحزمة."""
    return [(fw.code, fw.parsed.framework_type, fw.parsed.draft) for fw in pack.frameworks
            if fw.parsed.draft is not None and fw.parsed.framework_type is not None
            and not fw.parsed.issues]  # fmt: skip

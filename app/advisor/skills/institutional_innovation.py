"""``skill-institutional-innovation`` (DS-03.R023): أين يلزم حل جديد، لا ما هو الحل.

المبني: بنود الإطار بلا ممارسة مغطاة بدليل معتمد (``graph.capability_gap``). توليد الأفكار يلزمه
نموذج معتمد عبر البوابة ومراجعة بشرية، وإشارات البحث والتطوير في T-209؛ فيُعلنان غير متاحين.
"""

from __future__ import annotations

from app.advisor.steps import Finding, SkillRun

NAME, ENGINE = "بنود بلا ممارسة مغطاة", "graph.capability_gap"


def run(r: SkillRun) -> None:
    if r.view.lens == "micro":
        r.stop("capabilities", NAME, ENGINE, "no_data",
               "التغطية تُقاس على الإطار كله؛ استعمل العدسة العابرة للوحدات")  # fmt: skip
    else:
        _capabilities(r)
    r.stop("ideas", "توليد أفكار الممارسات", None, "unavailable",
           "لا نموذج لغوي معتمد لهذه الخطوة، ولا تُكتب أفكار بقالب")  # fmt: skip
    r.stop("signals", "إشارات البحث والتطوير", None, "unavailable",
           "محرك البحث والتطوير لم يُبنَ بعد (T-209)")  # fmt: skip


def _capabilities(r: SkillRun) -> None:
    rows = r.rows("capabilities", NAME, ENGINE, "coverage")
    if rows is None:
        return
    nodes = {n["node_code"]: n for n in rows[0]}
    inputs = {
        "required": [{"capability": c} for c in nodes],
        "covered": [{"capability": c, "evidence_item_ids": n["evidence_ids"]}
                    for c, n in nodes.items() if n["covered"] and n["evidence_ids"]],
    }  # fmt: skip
    for record in r.engine("capabilities", NAME, ENGINE, [inputs]):
        missing = record.output["missing"]
        if missing:
            sources = [{"kind": "framework_node", "ref": nodes[c]["node_id"]} for c in missing]
            r.findings.append(Finding("capability_missing", "nodes", record, sources))

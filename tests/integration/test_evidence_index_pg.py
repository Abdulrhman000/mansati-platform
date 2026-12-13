# ruff: noqa: F811 - تجهيزات pytest مستوردة من tests.evidence_helpers و test_evidence_pg
"""T-106 على PostgreSQL حقيقي: فهرس Code-to-Data بألف دليل لمعيار واحد بلا ملف خام في حمولة بوابة
النماذج (DS-10.R032، DS-10.R023)، ومنفذ ``EvidenceLookup`` للمدقق الرقمي بقراءات حقيقية (Q-232،
Q-233؛ CLAUDE.md §3.1)."""

from __future__ import annotations

import json
import time
import uuid

import pytest

from app.drafting.api import run_gates
from app.evidence.api import EvidenceIndex, IndexTooLarge, LedgerLookup
from app.identity.api import TenantMarkets
from app.integration.api import FileStore
from app.model_gateway.api import CallContext
from app.policy.api import Role
from tests import file_samples as s
from tests.evidence_helpers import KEY, person
from tests.integration.test_evidence_pg import approved, run, upload, world  # noqa: F401
from tests.unit.test_model_gateway import Harness

COUNT = 1000
MARKER = "RAW-FILE-CONTENT-MUST-NOT-REACH-THE-MODEL"


def _bulk(database, world, source: uuid.UUID, count: int) -> None:
    """ألف دليل لمعيار واحد عبر الصفوف نفسها التي تكتبها الخدمة: مسودة ← مرسل ← معتمد، كلها تشير إلى
    ملف حقيقي فيه علامة خام؛ الحفظ ضمن الدورة نفسها (المحفزات تعمل)."""
    org = world["org"]
    with database.app_scope(org.id) as conn:
        row = conn.execute(
            "SELECT framework_id, subcriterion_id, criterion_key, file_id, sha256,"
            " media_type, size_bytes, title_enc, submitted_by FROM evidence.items"
            " WHERE id = %s",
            (source,),
        ).fetchone()
        ids = [uuid.uuid4() for _ in range(count)]
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO evidence.items (tenant_id, id, kind, framework_id, subcriterion_id,"
                " criterion_key, file_id, sha256, media_type, size_bytes, title_enc, status,"
                " submitted_by, evidence_date, created_at) VALUES (%s, %s, 'file', %s, %s, %s, %s,"
                " %s, %s, %s, %s, 'draft', %s, '2025-01-01', now())",
                [(org.id, i, *row) for i in ids],
            )
        conn.execute(
            "UPDATE evidence.items SET status = 'submitted', submitted_at = now()"
            " WHERE id = ANY(%s)",
            (ids,),
        )
        conn.execute(
            "UPDATE evidence.items SET status = 'approved', decided_by = %s,"
            " decided_at = now() WHERE id = ANY(%s)",
            (uuid.uuid4(), ids[: count // 2]),
        )


def test_thousand_items_on_one_criterion_without_raw_files_in_model_context(
    database, world, monkeypatch
):
    data = s.csv_file([["المؤشر", "القيمة"], [MARKER, "1"]])
    source = approved(database, world, data, "raw.csv", title_ar="عنوان-سري-للدليل")
    _bulk(database, world, source, COUNT)

    def forbidden(*args, **kwargs):
        raise AssertionError("الفهرس لا يقرأ ملفاً خاماً")

    monkeypatch.setattr(FileStore, "get", forbidden)
    owner = person(world["org"], Role.CRITERION_OWNER, KEY)
    svc = world["svc"]
    started = time.perf_counter()
    summary = run(database, svc.summary, owner, KEY)
    messages = run(database, svc.context, owner, KEY)
    elapsed = time.perf_counter() - started
    assert elapsed < svc.settings.index.budget_seconds  # ميزانية سخية من الإعداد (DS-10.R032)
    assert summary["total"] == COUNT + 1 and summary["counted"] == COUNT // 2 + 1
    assert summary["by_status"] == {"approved": COUNT // 2 + 1, "submitted": COUNT // 2}
    refs = json.loads(messages[1]["content"].split("\n")[1])["approved_evidence"]
    assert len(refs) == svc.settings.index.context_items
    harness = Harness()
    result = harness.gateway.generate(
        "draft_subcriterion",
        messages,
        100,
        "confidential",
        "executive_staff",
        ctx=CallContext(tenant_id=world["org"].id),
    )
    assert result.status == "generated"
    payloads = [
        json.dumps(c["body"], ensure_ascii=False)
        for t in harness.transports.values()
        for c in t.calls
    ]
    assert payloads and all(MARKER not in p for p in payloads)
    assert all("raw.csv" not in p and "عنوان-سري" not in p for p in payloads)  # لا اسم ولا عنوان


def test_index_reports_its_input_budget(database, world):
    approved(database, world)
    small = type(world["svc"].settings.index)(0, 1.0, 1)
    with database.app_scope(world["org"].id) as conn, pytest.raises(IndexTooLarge):
        EvidenceIndex.load(conn, small)


def test_numeric_auditor_reads_real_evidence(database, world):
    """PC-001 بلا وسم، و PC-003 لغير الموجود (أو لمستأجر آخر)، و PC-004 لغير المعتمد، و
    PC-005 لملف معتمد، و PC-006 لقيمة لا تطابق المؤشر؛ و ``[[DR:…]]`` وحده لا يكفي (Q-232)."""
    svc, org = world["svc"], world["org"]
    file_ok = approved(database, world, code="3.1")
    draft = uuid.UUID(upload(database, world, s.png(), "d.png")["id"])
    contributor = person(org, Role.EVIDENCE_CONTRIBUTOR)
    body = {
        "subcriterion_id": str(world["nodes"]["3.1"].id),
        "name_ar": "الرضا",
        "unit": "percent",
        "direction": "higher_is_better",
        "baseline": {"period": "2023", "value": "70", "source_evidence_item_id": str(file_ok)},
    }
    series = run(database, svc.create_series, contributor, body)
    run(
        database,
        svc.add_values,
        contributor,
        uuid.UUID(series["id"]),
        {"values": [{"period": "2024", "value": "86.0", "source_evidence_item_id": str(file_ok)}]},
    )
    kpi = uuid.UUID(series["evidence_id"])
    run(database, svc.submit, contributor, kpi)
    run(database, svc.approve, person(org, Role.REVIEWER), kpi)
    lookup = LedgerLookup(database.app_conn)

    def codes(text):
        outcome = run_gates(org.id, text, lookup, TenantMarkets(database.app))
        return [f.code for f in outcome.provenance.findings], outcome.next_state

    assert codes(f"بلغ الرضا 86 [[EV:{kpi}]].") == ([], "awaiting_review")
    assert codes(f"بلغ الرضا 70 [[EV:{kpi}]].")[0] == []  # خط الأساس من قيم الدليل
    assert codes(f"بلغ الرضا 91 [[EV:{kpi}]].")[0] == ["PC-006"]
    assert codes(f"بلغ الرضا 86 [[EV:{file_ok}]].") == (["PC-005"], "awaiting_review")
    assert codes(f"بلغ الرضا 86 [[EV:{draft}]].")[0] == ["PC-004"]
    assert codes(f"بلغ الرضا 86 [[EV:{uuid.uuid4()}]].")[0] == ["PC-003"]
    assert codes("بلغ الرضا 86.")[0] == ["PC-001"]
    assert codes(f"بلغ الرضا 86 [[DR:{uuid.uuid4()}]].")[0] == ["PC-001"]
    stranger = LedgerLookup(database.app_conn).facts(world["other"].id, {kpi, file_ok})
    assert stranger == {}
    assert lookup.facts(org.id, set()) == {}

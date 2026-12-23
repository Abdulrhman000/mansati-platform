# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-112 على PostgreSQL حقيقي (C7؛ DS-05.R003، DS-05.R007، DS-10.R018؛ CLAUDE.md §3.1–§3.3 و §3.5
و §3.7): تمريرة الناقد بعد البوابات مهمة مستقلة، وملاحظاتها مشورة لا تغيّر نصاً ولا حالة."""

from __future__ import annotations

import json
import re
import uuid

import psycopg
import pytest

from app.drafting import jobs as drafting_jobs
from app.drafting.base import DraftingUnavailable
from app.drafting.critic import CRITIC
from app.model_gateway.api import RoutingBlocked, TokenCapReached
from app.model_gateway.caps import CapLimit
from app.model_gateway.transport import AdapterError
from app.shared.contracts import validate
from tests.drafting_helpers import drafting, output, work
from tests.evidence_helpers import T0, audits
from tests.integration.test_drafting_pg import (  # noqa: F401
    _as,
    body,
    call,
    decide,
    draft_id,
    drafted,
    http,
    owner,
    refused,
    replace_evidence,
    reviewer,
    world,
)
from tests.integration.test_evidence_pg import approved, run
from tests.integration.test_gap_engine_pg import kpi
from tests.proposed_contracts import proposed_critic, without_critic_contracts  # noqa: F401


def said(**changes):
    """ناقد يعلّق على أول جملة في النص."""

    def reply(sent):
        first = sent["sentences"][0]
        return {"notes": [{"sentence": first["id"], "kind": "word_order", "rule": None,
                           "quote_ar": first["text_ar"].split()[0],
                           "comment_ar": "ابدأ بما يخص القارئ", "suggestion_ar": None,
                           **{k: v(first["text_ar"]) if callable(v) else v
                              for k, v in changes.items()}}]}  # fmt: skip

    return reply


def stored(database, world, view):
    with database.app_scope(world["org"].id) as conn:
        return conn.execute(
            "SELECT to_jsonb(d) - 'updated_at' FROM drafting.drafts d WHERE id = %s",
            (draft_id(view),),
        ).fetchone()[0]


def edited(database, service, who, view, text=None):
    return run(database, service.edit, who, draft_id(view),
               {"text_ar": text or view["draft"]["text_ar"],
                "revision": view["draft"]["revision"]})  # fmt: skip


def test_the_critic_advises_and_the_human_decides(database, world, proposed_critic):
    approved(database, world)
    service, model, harness = drafting(
        database, world, critic=said(suggestion_ar=lambda t: t.replace("تتوفر وثيقة", "توجد وثيقة"))
    )
    who = owner(world)
    first = run(database, service.request, who, body(world))
    assert first["critique"] is None  # لا نص بعد
    work(database, world, service)
    view = run(database, service.get, who, draft_id(first))
    found = view["critique"]
    validate("editorial-critique", found)
    assert view["draft"]["status"] == "awaiting_review" and found["status"] == "completed"
    [note] = found["notes"]
    assert found["kind"] == "llm_assisted" and "ملاحظات بمساعدة نموذج" in found["message_ar"]
    assert "توجد وثيقة" not in view["draft"]["text_ar"] and view["draft"]["revision"] == 1
    assert note["suggestion_ar"].startswith("توجد وثيقة")
    [call_] = [r for r in harness.log.records
               if r.task_type == "editorial_critique" and r.status == "success"]  # fmt: skip
    assert found["model_invocation_id"] == str(call_.id) != view["draft"]["model_invocation_id"]
    [event] = audits(database, world["org"], "draft.critiqued")
    assert event[1]["notes"] == 1 and event[1]["status"] == "completed"
    assert "توجد" not in json.dumps(event[1], ensure_ascii=False)
    # المحرر البشري يطبقه بيده: نسخة جديدة وبوابات وتمريرة جديدة
    text = view["draft"]["text_ar"]
    text = text[: note["offset"]] + note["suggestion_ar"] + text[note["end_offset"] :]
    again = edited(database, service, who, view, text)
    assert again["draft"]["status"] == "awaiting_review"
    assert again["critique"]["status"] == "requested" and again["critique"]["revision"] == 2
    work(database, world, service)
    assert len(model.critic_calls) == 2


def test_the_critic_never_writes_the_draft(database, world, proposed_critic):
    approved(database, world)
    service, model, _ = drafting(database, world, critic=said())
    who = owner(world)
    view = run(database, service.request, who, body(world))
    with database.app_conn() as conn:
        service.generate(conn, world["org"].id, draft_id(view))
    before = stored(database, world, view)
    work(database, world, service)
    assert len(model.critic_calls) == 1 and stored(database, world, view) == before
    assert before["status"] == "awaiting_review"


def test_the_critic_context_is_narrower_than_the_drafters(database, world, proposed_critic):
    kpi(database, world, {"2023": "70", "2024": "75", "2025": "82"}, code="1.1.1")
    service, model, harness = drafting(database, world)
    run(database, service.request, owner(world), body(world))
    work(database, world, service)
    [sent] = model.critic_calls
    assert not {"tools", "functions", "tool_choice"} & set(sent)
    system, user = (m["content"] for m in sent["messages"])
    payload = json.loads(user.split("\n", 1)[1].rsplit("\n", 1)[0])
    assert set(payload) == {"sentences", "rules", "max_notes"}
    drafter = model.calls[0]["messages"][-1]["content"]
    title = json.loads(drafter.split("\n", 1)[1].rsplit("\n", 1)[0])["approved_evidence"][0]
    assert title["title_ar"] not in system + user  # لا أدلة ولا فجوات
    records = [r for r in harness.log.records if r.task_type == "editorial_critique"]
    assert {r.data_classification for r in records} == {"confidential"}
    assert {r.status for r in records if r.adapter_name == "pub"} == {"blocked_by_classification"}
    assert harness.calls("pub") == 0 and CRITIC in harness.log.actors


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda t: re.sub(r"\d+ \[", "95 [", t), "أرقام"),
        (lambda t: t.replace("سجل المؤشر", "سُجلت من قبل الإدارة للمؤشر"), "البوابات"),
    ],
)
def test_an_unsupported_suggestion_never_reaches_the_reader(
    database, world, proposed_critic, change, why
):
    kpi(database, world, {"2023": "70", "2024": "75", "2025": "82"}, code="1.1.1")

    def critic(sent):
        line = next(s for s in sent["sentences"] if "سجل المؤشر" in s["text_ar"])
        note = said(suggestion_ar=change)({"sentences": [line]})
        return note

    service, _, _ = drafting(database, world, critic=critic)
    who = owner(world)
    view = run(database, service.request, who, body(world))
    work(database, world, service)
    seen = run(database, service.get, who, draft_id(view))
    [note] = seen["critique"]["notes"]
    assert note["suggestion_ar"] is None and why in note["suggestion_refused_ar"]
    [event] = audits(database, world["org"], "draft.critiqued")
    assert event[1]["refused_suggestions"] == 1


def test_an_invented_number_in_a_comment_is_dropped_visibly(database, world, proposed_critic):
    approved(database, world)
    _, view, _ = drafted(database, world, critic=said(comment_ar="النسبة الصحيحة 95"))
    found = view["critique"]
    assert found["notes"] == [] and found["dropped_notes"] == 1
    assert "لم تجتز" in found["message_ar"]
    _, view, _ = drafted(database, world)
    assert view["critique"]["message_ar"].startswith("لم يسجل")


def test_a_failed_draft_is_not_critiqued(database, world, proposed_critic):
    approved(database, world)
    service, model, _ = drafting(database, world, lambda c: output(c, text_ar="السياسة مطبقة."))
    who = owner(world)
    view = run(database, service.request, who, body(world))
    work(database, world, service)
    seen = run(database, service.get, who, draft_id(view))
    assert seen["draft"]["status"] == "gate_failed" and seen["critique"] is None
    assert model.critic_calls == []


# --- ما يوقف التمريرة لا يوقف المراجعة ---


def pending_critic(database, world, **kw):
    """مسودة تنتظر المراجعة ومهمة ناقدها لم تُنفَّذ بعد."""
    service, model, _ = drafting(database, world, **kw)
    who = owner(world)
    view = run(database, service.request, who, body(world))
    with database.app_conn() as conn:
        service.generate(conn, world["org"].id, draft_id(view))
    return service, model, who, run(database, service.get, who, draft_id(view))


def test_approval_waits_for_the_critic_unless_the_human_waives_it(database, world, proposed_critic):
    """DS-05.R003: التقرير لا يُعتمد قبل تمريرة المحرر، إلا بإقرار يُسجل (Q-320)."""
    approved(database, world)
    service, model, who, view = pending_critic(database, world)
    assert view["critique"]["status"] == "requested"
    refused("critique_pending", decide, database, service, reviewer(world), view,
            without_critique=False)  # fmt: skip
    assert run(database, service.get, who, draft_id(view))["draft"]["status"] == "awaiting_review"
    done = decide(database, service, reviewer(world), view)
    assert done["draft"]["status"] == "approved"
    [event] = audits(database, world["org"], "draft.review_decided")
    assert event[1]["critique"] == "requested"  # ما كان أمام المراجع
    work(database, world, service)
    seen = run(database, service.get, who, draft_id(view))["critique"]
    assert (seen["status"], seen["code"], model.critic_calls) == ("failed", "decided", [])


def test_the_critic_never_holds_a_change_request_or_a_finished_pass(
    database, world, proposed_critic
):
    approved(database, world)
    service, _, _, view = pending_critic(database, world)
    back = decide(database, service, reviewer(world), view, "request_changes",
                  notes_ar="أعد الصياغة", without_critique=False)  # fmt: skip
    assert back["draft"]["status"] == "changes_requested"
    service, second, _ = drafted(database, world, critic=lambda sent: "ليس JSON")
    assert second["critique"]["status"] == "failed"  # تعذر الناقد لا يوقف العمل
    done = decide(database, service, reviewer(world), second, without_critique=False)
    assert done["draft"]["status"] == "approved"


def test_an_edited_draft_replaces_the_pass_and_a_stale_one_is_not_sent(
    database, world, proposed_critic
):
    item = approved(database, world)
    service, model, who, view = pending_critic(database, world)
    again = edited(database, service, who, view)
    replace_evidence(database, world, item)
    work(database, world, service)
    with database.app_scope(world["org"].id) as conn:
        rows = conn.execute("SELECT revision, status, code FROM drafting.critiques"
                            " ORDER BY revision").fetchall()  # fmt: skip
    assert rows == [(1, "failed", "superseded"), (2, "failed", "stale")]
    assert again["draft"]["revision"] == 2 and model.critic_calls == []


def test_an_unavailable_model_keeps_the_pass_pending_then_resumes(database, world, proposed_critic):
    approved(database, world)
    answers = iter([AdapterError("timeout")])
    service, _, who, view = pending_critic(
        database, world, critic=lambda sent: next(answers, {"notes": []})
    )
    work(database, world, service)
    waiting = run(database, service.get, who, draft_id(view))["critique"]
    assert waiting["status"] == "requested" and waiting["retry_at"]
    world["clock"].advance(days=1)
    work(database, world, service)
    done = run(database, service.get, who, draft_id(view))["critique"]
    assert done["status"] == "completed" and done["retry_at"] is None


def refusing(error):
    class Gateway:
        def __init__(self, real):
            self.real = real

        def generate(self, task_type, *args, **kwargs):
            if task_type == "editorial_critique":
                raise error
            return self.real.generate(task_type, *args, **kwargs)

    return Gateway


def with_gateway(service, wrapper):
    object.__setattr__(service.ports, "gateway", wrapper(service.ports.gateway))


@pytest.mark.parametrize(
    ("error", "code"),
    [(RoutingBlocked("no_eligible_adapter"), "no_eligible_adapter"),
     (TokenCapReached(CapLimit("tenant", "t", 1, T0), 1, 1), "token_cap_reached")],
)  # fmt: skip
def test_a_policy_refusal_is_visible_and_final(database, world, proposed_critic, error, code):
    approved(database, world)
    service, _, who, view = pending_critic(database, world)
    with_gateway(service, refusing(error))
    work(database, world, service)
    seen = run(database, service.get, who, draft_id(view))
    assert (seen["critique"]["status"], seen["critique"]["code"]) == ("failed", code)
    assert code in seen["critique"]["message_ar"] and seen["draft"]["status"] == "awaiting_review"


def test_an_uncertified_model_never_criticises(database, world, proposed_critic):
    """G2 (DS-05.R007، P-09): بلا نموذج مجتاز لا تمريرة، ولو كانت المسودة جاهزة."""
    approved(database, world)
    service, model, who, view = pending_critic(database, world)
    routing = service.ports.gateway.routing
    routing.adapters["local"].models["m1"] = (
        routing.adapters["local"]
        .models["m1"]
        .__class__(**{**vars(routing.adapters["local"].models["m1"]), "g2_certified": False})
    )
    work(database, world, service)
    seen = run(database, service.get, who, draft_id(view))["critique"]
    assert seen["code"] == "model_not_certified" and model.critic_calls == []
    assert "غير معتمد بعد لهذا الجمهور" in seen["message_ar"]


@pytest.mark.parametrize("reply", ["لا كائن", {"notes": 1}])
def test_an_unreadable_output_is_not_used(database, world, proposed_critic, reply):
    approved(database, world)
    _, view, _ = drafted(database, world, critic=lambda sent: reply)
    assert view["critique"]["code"] == "unreadable_output" and view["critique"]["notes"] == []
    assert view["critique"]["model_invocation_id"]


def test_an_unexpected_error_ends_as_a_visible_failure(database, world, proposed_critic):
    approved(database, world)
    service, _, who, view = pending_critic(database, world)
    with_gateway(service, refusing(RuntimeError("bug")))
    for _ in range(drafting_jobs.MAX_ATTEMPTS):
        work(database, world, service)
        world["clock"].advance(days=1)
    assert run(database, service.get, who, draft_id(view))["critique"]["code"] == "job_failed"


def test_a_critique_whose_service_cannot_be_built_ends_visibly(database, world, proposed_critic):
    approved(database, world)
    service, _, who, view = pending_critic(database, world)

    def broken():
        raise LookupError

    for _ in range(drafting_jobs.MAX_ATTEMPTS):
        work(database, world, service, broken)
        world["clock"].advance(days=1)
    seen = run(database, service.get, who, draft_id(view))
    assert (seen["critique"]["status"], seen["critique"]["code"]) == ("failed", "job_failed")
    assert seen["draft"]["status"] == "awaiting_review"


def test_the_worker_without_a_gateway_retries_and_a_repeat_is_harmless(
    database, world, proposed_critic
):
    approved(database, world)
    bare, _, _ = drafting(database, world, gateway=None)
    with pytest.raises(DraftingUnavailable), database.app_conn() as conn:
        bare.critique(conn, world["org"].id, uuid.uuid4())
    with pytest.raises(DraftingUnavailable):
        drafting_jobs.handle_critique(None, None)
    service, view, _ = drafted(database, world)
    with database.app_conn() as conn:
        found = uuid.UUID(view["critique"]["id"])
        assert service.critique(conn, world["org"].id, found) == "completed"
        assert service.critique(conn, world["org"].id, uuid.uuid4()) is None


# --- القاعدة والعزل والحجب ---


def test_the_database_fixes_a_finished_pass_and_isolates_tenants(database, world, proposed_critic):
    approved(database, world)
    _, view, _ = drafted(database, world, critic=said())
    with database.app_scope(world["other"].id) as conn:
        assert conn.execute("SELECT count(*) FROM drafting.critiques").fetchone()[0] == 0
    changes = {
        "UPDATE drafting.critiques SET dropped_notes = 9": psycopg.errors.RestrictViolation,
        "UPDATE drafting.critiques SET revision = 9": psycopg.errors.InsufficientPrivilege,
        "DELETE FROM drafting.critiques": psycopg.errors.InsufficientPrivilege,
        "INSERT INTO drafting.critiques (tenant_id, id, draft_id, revision, status, critic_version,"
        " code, created_at, finished_at) SELECT tenant_id, gen_random_uuid(), draft_id, 7,"
        " 'failed', 1, 'made_up', now(), now()"
        " FROM drafting.critiques": psycopg.errors.RestrictViolation,
    }
    for sql, error in changes.items():
        with pytest.raises(error), database.app_scope(world["org"].id) as conn:
            conn.execute(sql)
    with database.app_scope(world["org"].id) as conn:
        blob = conn.execute("SELECT content_enc FROM drafting.critiques").fetchone()[0]
    assert view["critique"]["notes"][0]["comment_ar"].encode() not in bytes(blob)


def test_whoever_reads_the_draft_reads_its_notes_and_nobody_else(
    database, world, http, proposed_critic
):
    approved(database, world)
    _, view, _ = drafted(database, world, critic=said())
    _as(http, reviewer(world))
    for operation in ("read", "trace"):
        assert call(http, world, operation, view).json()["critique"]["notes"]
    _as(http, reviewer(world, "criterion:other"))
    assert call(http, world, "read", view).status_code == 403


def test_before_the_contracts_nothing_is_asked_or_shown(database, world, without_critic_contracts):
    approved(database, world)
    service, model, _ = drafting(database, world, critic=said())
    who = owner(world)
    view = run(database, service.request, who, body(world))
    work(database, world, service)
    seen = run(database, service.get, who, draft_id(view))
    assert seen["draft"]["status"] == "awaiting_review" and seen["critique"] is None
    decide(database, service, reviewer(world), seen)
    assert model.critic_calls == []
    [event] = audits(database, world["org"], "draft.review_decided")
    assert "critique" not in event[1]

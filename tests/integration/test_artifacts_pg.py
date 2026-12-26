# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-426 على PostgreSQL حقيقي: خطوة تكتب مخرجاً ونسخه، والواجهة تقرؤها لأعضاء المشروع."""

import json
import uuid

import pytest

from app.policy.api import Role
from app.shared.contracts import validate
from app.work.api import (
    Block,
    PersonNeeded,
    StepResult,
    configure,
    digest,
    restore_artifact,
    write_artifact,
)
from tests.integration.test_auth_pg import _org
from tests.integration.test_work_api_pg import code
from tests.integration.test_work_runs_pg import read, sample
from tests.proposed_contracts import (  # noqa: F401
    artifact_contracts,
    control_contracts,
    run_contracts,
    without_artifact_contracts,
    work_contracts,
)
from tests.work_control_helpers import ControlBench

SOURCE = {"type": "file_segment", "id": str(uuid.uuid4()), "sha256": "a" * 64,
          "place": "صفحة 3، الفقرة 2"}  # fmt: skip
RECORD = {"type": "decision_record", "id": str(uuid.uuid4()), "sha256": "b" * 64, "place": None}


def finding(basis="source", sources=(SOURCE,), **changes):
    return {"subject": "البند 1.1", "text": "الإجراء موثق", "status": "met", "basis": basis,
            "sources": list(sources), "numbers": []} | changes  # fmt: skip


def blocks(**changes):
    """كتلة من كل نوع. ``changes`` يبدل محتوى كتلة باسمها، و ``None`` يسقطها."""
    content = {
        "intro": ("paragraph", {"text": "قُرئت 3 ملفات", "numbers": [
            {"number_text": "3", "offset": 6, "source": RECORD}]}),
        "coverage": ("table", {"caption": "التغطية", "columns": ["البند", "النسبة"], "rows": [
            [{"text": "1.1", "source": None}, {"text": "50%", "source": RECORD}]]}),
        "met": ("finding", finding()),
        "guess": ("finding", finding("assumption", ())),
        "missing": ("gap", {"subject": "البند 1.2", "text": "لا محضر اعتماد", "numbers": []}),
    }  # fmt: skip
    return [Block(key, kind, changes.get(key, value)) for key, (kind, value) in content.items()
            if changes.get(key, value) is not None]  # fmt: skip


def writes(name="review", title="مراجعة", artifact=None, made=blocks, **changes):
    """خطوة تكتب مخرجاً، أو نسخة تالية من ``artifact()``."""

    def step(ctx):
        done = write_artifact(ctx, name, title, made(**changes), artifact and artifact(ctx))
        return StepResult(outputs=(done,))

    return step


def last(ctx):
    """المخرج الذي كتبته الخطوة السابقة."""
    return next(r.id for r in ctx.inputs if r.type == "artifact")


class ArtifactBench(ControlBench):
    needs = ("L2", "L2")

    def done(self, name, first, second=read, reason=None):
        item = self.finish(self.run(name, first=first, second=second))
        assert item["reason"] == reason, item
        return item

    def artifact(self, item, position=0):
        return next(o["id"] for o in item["steps"][position]["outputs"] if o["type"] == "artifact")

    def get(self, artifact, who=None, **params):
        return self.call(who or self.owner, "GET", f"/artifacts/{artifact}", params=params)

    def view(self, artifact, **params):
        found = self.get(artifact, **params)
        assert found.status_code == 200, found.text
        validate("artifact", found.json())
        return found.json()

    def counts(self):
        return self.rows("SELECT (SELECT count(*) FROM work.artifacts),"
                         " (SELECT count(*) FROM work.artifact_versions),"
                         " (SELECT count(*) FROM work.artifact_blocks)")[0]  # fmt: skip


@pytest.fixture
def bench(database, tmp_path, artifact_contracts):
    made = ArtifactBench(database, tmp_path)
    yield made
    configure(None)
    with database.owner_conn() as conn:  # لا مهمة باقية لعامل ملف آخر
        conn.execute("DELETE FROM audit.jobs WHERE tenant_id = %s", (made.org.id,))


def by_id(view):
    return {b["id"]: b for b in view["blocks"]}


# --- القبول ---


def test_a_second_version_with_one_changed_block(bench):
    """المعياران 1 و 2: المعرّفات ثابتة، وبصمة ما لم يتغير كما هي، والنسخة الأولى لم تتغير."""
    better = finding(text="الإجراء موثق ومعتمد")
    item = bench.done("second", writes(), writes(artifact=last, met=better))
    artifact = bench.artifact(item)
    assert bench.artifact(item, 1) == artifact and bench.counts() == (1, 2, 6)
    one, two = bench.view(artifact, version=1), bench.view(artifact)
    assert [b["type"] for b in one["blocks"]] == ["paragraph", "table", "finding", "finding", "gap"]
    assert {b["change"] for b in one["blocks"]} == {"new"}
    assert [b["id"] for b in one["blocks"]] == [b["id"] for b in two["blocks"]]
    changed = [i for i, b in by_id(two).items() if b["change"] == "changed"]
    assert len(changed) == 1 and by_id(two)[changed[0]]["content"] == better
    for block, new in by_id(two).items():
        old = by_id(one)[block]
        assert (new["sha256"] == old["sha256"]) == (block not in changed)
        assert new["sha256"] == digest({"type": new["type"], "content": new["content"]})
    assert two["version"]["changes"] == {"new": 0, "changed": 1, "unchanged": 4, "dropped": 0}
    assert (one["version"]["number"], two["version"]["number"], one["latest_version"]) == (1, 2, 2)
    assert one["version"]["sha256"] == item["steps"][0]["outputs"][0]["sha256"]
    assert one["run_kind"] == "trial" and one["version"]["status"] == "draft"


def test_a_block_leaves_another_enters_and_the_old_version_returns_as_a_new_one(bench):
    def swap(ctx):
        found = [b for b in blocks(guess=None)]
        extra = Block("late", "gap", {"subject": "البند 2", "text": "لا مالك", "numbers": []})
        first = write_artifact(ctx, "swap", "مراجعة ثانية", [extra, *found], last(ctx))
        back = restore_artifact(ctx, "back", first.id, 1)
        return StepResult(outputs=(back,))

    artifact = bench.artifact(bench.done("back", writes(), swap))
    one, two, three = (bench.view(artifact, version=n) for n in (1, 2, 3))
    assert two["version"]["changes"] == {"new": 1, "changed": 0, "unchanged": 4, "dropped": 1}
    [gone] = two["dropped"]
    assert gone == {n: one["blocks"][3][n] for n in ("id", "type", "sha256")}
    assert three["version"]["restored_from"] == 1 and two["version"]["restored_from"] is None
    assert three["version"]["sha256"] == one["version"]["sha256"] != two["version"]["sha256"]
    assert three["version"]["title"] == one["version"]["title"]
    keep = ("id", "type", "sha256", "content")
    assert [{n: b[n] for n in keep} for b in three["blocks"]] == [
        {n: b[n] for n in keep} for b in one["blocks"]]  # fmt: skip
    assert three["version"]["changes"] == {"new": 1, "changed": 0, "unchanged": 4, "dropped": 1}


# --- نسخة واحدة للخطوة الواحدة ---


def test_a_retried_or_resumed_step_writes_one_version(bench):
    """محاولة ماتت بعد الكتابة، ثم سؤال أوقف التشغيل بعدها، ثم كتابة مكررة في المحاولة نفسها."""
    seen = []

    def step(ctx):
        first = write_artifact(ctx, "review", "مراجعة", blocks())
        seen.append(first)
        if len(seen) == 1:
            raise RuntimeError("موت بعد الكتابة")
        if "go" not in ctx.answers:
            raise PersonNeeded("go", "هل أكمل؟")
        assert write_artifact(ctx, "review", "مراجعة", blocks()) == first
        return StepResult(outputs=(first,))

    item = bench.run("retried", first=step)
    assert bench.step() == "retry" and bench.step(ahead=86400) == "succeeded"
    assert bench.read(item)["reason"] == "person" and bench.counts() == (0, 0, 0)
    assert bench.answer(item, "نعم").status_code == 200
    assert bench.finish(item)["status"] == "succeeded"
    assert len(seen) == 3 and len(set(seen)) == 1 and bench.counts() == (1, 1, 5)
    names = [a for a, _, _ in bench.events(seen[0].id)]
    assert names == ["artifact.version_written"]


def test_the_same_key_with_other_content_is_refused(bench):
    def twice(ctx):
        write_artifact(ctx, "review", "مراجعة", blocks())
        write_artifact(ctx, "review", "عنوان آخر", blocks())

    bench.done("twice", twice, reason="artifact_key_reused")
    assert bench.counts() == (0, 0, 0)


# --- ما لا يُكتب ---


@pytest.mark.parametrize(("changes", "reason"), [
    ({"met": finding(sources=())}, "artifact_finding_basis"),
    ({"met": {n: v for n, v in finding().items() if n != "basis"}}, "artifact_finding_basis"),
    ({"met": finding("assumption")}, "artifact_invalid"),
    ({"met": finding(status="excellent")}, "artifact_invalid"),
    ({"met": finding(sources=({"type": "x", "id": "y", "sha256": "z"},))}, "artifact_invalid"),
    ({"intro": {"text": "قُرئت 3 ملفات", "numbers": [
        {"number_text": "3", "offset": 0, "source": RECORD}]}}, "artifact_invalid"),
    ({"coverage": {"caption": None, "columns": ["أ", "ب"], "rows": [
        [{"text": "1", "source": None}]]}}, "artifact_invalid"),
])  # fmt: skip
def test_a_wrong_block_is_not_written(bench, changes, reason):
    bench.done("wrong", writes(**changes), reason=reason)
    assert bench.counts() == (0, 0, 0)


@pytest.mark.parametrize(("made", "reason"), [
    ([Block("a", "chart", {"text": "رسم"})], "artifact_block_type"), ([], "artifact_blocks_listed"),
    ([Block("a", "gap", {"subject": "س", "text": "ن", "numbers": []})] * 2,
     "artifact_blocks_listed")])  # fmt: skip
def test_an_unknown_type_an_empty_and_a_repeated_block_are_refused(bench, made, reason):
    bench.done("list", writes(made=lambda: made), reason=reason)
    assert bench.counts() == (0, 0, 0)


def test_a_block_keeps_its_type_and_an_artifact_its_task(bench):
    other = bench.artifact(bench.done("other", writes()))
    note = [Block("met", "paragraph", {"text": "نص", "numbers": []})]
    bench.done("typed", writes(), writes(artifact=last, made=lambda: note),
               reason="artifact_block_type")  # fmt: skip
    bench.done("foreign", writes(artifact=lambda ctx: uuid.UUID(other)), reason="artifact_step")
    bench.done("unknown", writes(artifact=lambda ctx: uuid.uuid4()), reason="unknown_artifact")
    lost = restores(uuid.UUID(other), 9)
    bench.done("lost", lost, reason="unknown_artifact")
    assert bench.view(other)["latest_version"] == 1


def restores(artifact, version):
    return lambda ctx: StepResult(outputs=(restore_artifact(ctx, "back", artifact, version),))


def test_a_later_run_of_the_task_continues_the_artifact(bench):
    """ما يحتاجه T-427: تشغيل جديد للمهمة نفسها يكتب نسخة تالية بالمعرّفات نفسها."""
    item = bench.done("one", writes())
    artifact = bench.artifact(item)
    bench.pipelines.register(sample("two", first=writes(
        artifact=lambda ctx: uuid.UUID(artifact), missing=None),
        second=read, needs=bench.needs))  # fmt: skip
    again = bench.finish(bench.started({"id": item["task_id"]}, pipeline="two"))
    assert again["status"] == "succeeded"
    two = bench.view(artifact)
    assert (two["version"]["number"], two["version"]["run_id"]) == (2, again["id"])
    assert two["version"]["changes"] == {"new": 0, "changed": 0, "unchanged": 4, "dropped": 1}


# --- القراءة ---


def test_only_project_members_read_an_artifact(bench, database):
    artifact = bench.artifact(bench.done("read", writes()))
    project = bench.view(artifact)["project_id"]
    member, stranger = bench.user(), bench.user()
    assert bench.join(bench.owner, {"id": project}, member).status_code == 200
    for path in (f"/artifacts/{artifact}", f"/artifacts/{artifact}/versions"):
        for role in Role:
            expected = bench.call(member, "GET", f"/projects/{project}", role=role).status_code
            assert bench.call(member, "GET", path, role=role).status_code == expected, role
            assert code(bench.call(stranger, "GET", path, role=role)) == (404, "unknown_artifact")
        away = _org(database, "artifacts-other")
        assert code(bench.call(away.admin_id, "GET", path, org=away)) == (404, "unknown_artifact")
    assert code(bench.get(uuid.uuid4())) == (404, "unknown_artifact")
    assert code(bench.get(artifact, version=2)) == (404, "unknown_version")
    assert bench.get(artifact, version=0).status_code == 422


def test_versions_are_listed_newest_first_in_pages(bench):
    def many(ctx):
        for n in range(4):
            done = write_artifact(ctx, f"v{n}", f"عنوان {n}", blocks(), last(ctx))
        return StepResult(outputs=(done,))

    artifact = bench.artifact(bench.done("many", writes(), many))
    path, numbers, cursor = f"/artifacts/{artifact}/versions", [], {}
    while True:
        page = bench.ok(bench.owner, "GET", path, params={"limit": 2} | cursor)
        assert set(page) == {"items", "next_cursor"} and len(page["items"]) <= 2
        numbers += [v["number"] for v in page["items"]]
        assert page["items"][0] == bench.view(artifact, version=page["items"][0]["number"])[
            "version"]  # fmt: skip
        if page["next_cursor"] is None:
            break
        cursor = {"cursor": page["next_cursor"]}
    assert numbers == [5, 4, 3, 2, 1]
    wrong = bench.call(bench.owner, "GET", path, params={"cursor": str(uuid.uuid4())})
    assert code(wrong) == (422, "invalid_cursor")


# --- السرية والتدقيق ---


def test_texts_are_encrypted_and_absent_from_audit(bench):
    mark = f"علامة {uuid.uuid4()}"
    secret = finding(text=mark, sources=(SOURCE | {"place": mark},))
    artifact = bench.artifact(bench.done("secret", writes(title=mark, met=secret)))
    raw = bench.rows("SELECT to_jsonb(a)::text FROM work.artifacts a UNION ALL"
                     " SELECT to_jsonb(b)::text FROM work.artifact_blocks b UNION ALL"
                     " SELECT to_jsonb(v)::text FROM work.artifact_versions v")  # fmt: skip
    blobs = b"".join(bytes(r[0]) for r in bench.rows(
        "SELECT content_enc FROM work.artifact_blocks UNION ALL"
        " SELECT title_enc FROM work.artifact_versions"))  # fmt: skip
    assert mark not in str(raw) and mark.encode() not in blobs
    assert mark in json.dumps(bench.view(artifact), ensure_ascii=False)
    [(action, details, actor)] = bench.events(artifact)
    assert (action, actor) == ("artifact.version_written", "work.runs")
    assert set(details) == {"task_id", "run_id", "step_id", "version", "run_kind",
                            "restored_from", "blocks", "findings"}  # fmt: skip
    assert details["findings"] == {"source": 1, "assumption": 1}
    assert details["blocks"] == {"new": 5, "changed": 0, "unchanged": 0, "dropped": 0}


# --- قبل ضم العقد ---


def test_before_the_contract_is_merged_nothing_is_written_or_read(
    bench, without_artifact_contracts
):
    bench.done("pending", writes(), reason="contract_pending")
    assert bench.counts() == (0, 0, 0)
    for path in ("", "/versions"):
        found = bench.call(bench.owner, "GET", f"/artifacts/{uuid.uuid4()}{path}")
        assert code(found) == (409, "contract_pending")

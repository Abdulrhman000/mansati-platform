"""بيانات مصطنعة لاختبارات الاحتفاظ (T-213-cont): جهتان، وصفوف قديمة وحديثة من كل فئة."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from psycopg import sql

from app.audit.api import check_chain
from app.audit.jobs import REGISTRY, JobSettings, JobWorker
from app.audit.retention import runs
from app.commercial.licensing.state import LicenseState
from app.evidence.api import EvidenceService, EvidenceSettings
from app.identity import web
from app.integration.sources import coverage
from app.integration.sources import record as sources
from app.main import create_app
from app.policy.api import Grant, Role, Subject
from app.shared import keyring
from app.subscribers import streams
from tests import file_samples as s
from tests.evidence_helpers import KEY, files, person, publish_framework
from tests.integration.test_audit_api_pg import States
from tests.integration.test_auth_pg import _org
from tests.licensing_helpers import StaticLicence
from tests.work_helpers import seed_project

NOW = datetime.now(UTC)
OLD = NOW - timedelta(days=400)
JOBS = JobSettings.from_defaults()
CLASSES = ("evidence_unapproved", "drafts_unapproved", "model_invocations", "finished_jobs",
           "domain_events", "persona_versions", "projects_archived",
           "source_files")  # fmt: skip
TABLES = {
    "evidence_unapproved": "evidence.items", "drafts_unapproved": "drafting.drafts",
    "model_invocations": "model_gateway.invocations", "finished_jobs": "audit.jobs",
    "domain_events": "audit.domain_events",
    "persona_versions": "organization.knowledge_versions",
    "projects_archived": "work.projects",
    "source_files": "integration.source_items",
}  # fmt: skip


def insert(conn: Any, table: str, **values: Any) -> uuid.UUID:
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(*table.split(".")),
        sql.SQL(", ").join(map(sql.Identifier, values)),
        sql.SQL(", ").join(sql.Placeholder() * len(values)),
    )
    conn.execute(query, list(values.values()))
    return values["id"]


class Bench:
    """جهة بمديرها ومراجعها، وعامل حقيقي على سجل المهام نفسه."""

    def __init__(self, database: Any, tmp_path: Any, name: str = "ret") -> None:
        self.db, self.tmp, self.org = database, tmp_path, _org(database, name)
        self.app = create_app()
        runs.configure(streams)  # كما يهيئها بدء الخدمة والعامل
        self.app.state.db_settings, self.app.state.licensing = database.app, States()
        self.http = TestClient(self.app, base_url="https://testserver")
        self.admin, self.reviewer = self.org.admin(), self.subject(Role.REVIEWER)
        self.licence = StaticLicence()
        self.framework: dict[str, Any] | None = None

    def subject(self, role: Role, user_id: Any = None) -> Subject:
        return Subject(user_id or uuid.uuid4(), self.org.id, frozenset({Grant(role)}),
                       LicenseState.ACTIVE)  # fmt: skip

    def call(self, who: Subject, method: str, path: str = "", **kw: Any) -> Any:
        self.app.dependency_overrides[web.current_subject] = lambda: who
        return self.http.request(method, f"/audit/retention{path}", **kw)

    def status(self) -> dict[str, Any]:
        found = self.call(self.admin, "GET")
        assert found.status_code == 200, found.text
        return found.json()

    # --- المدد والمعاينة ---

    def save(self, periods: dict[str, int], who: Subject | None = None) -> Any:
        state = self.status()
        known = state["draft"] or state["policy"]
        body = {"periods": periods, "basis_ar": "بند تجريبي",
                "base_version": known and known["version"]}  # fmt: skip
        return self.call(who or self.admin, "PUT", "/policy", json=body)

    def period(self, **periods: int) -> None:
        """مدد معتمدة من شخصين."""
        saved = self.save(periods)
        assert saved.status_code == 200, saved.text
        done = self.approve_policy(saved.json()["draft"])
        assert done.status_code == 200, done.text

    def approve_policy(self, draft: dict[str, Any], who: Subject | None = None) -> Any:
        body = {k: draft[k] for k in ("version", "content_sha256")}
        return self.call(who or self.reviewer, "POST", "/policy/approve", json=body)

    def preview(self) -> dict[str, Any]:
        found = self.call(self.admin, "POST", "/preview")
        assert found.status_code == 200, found.text
        return found.json()["run"]

    def approve(self, run: dict[str, Any], who: Subject | None = None) -> Any:
        return self.call(who or self.reviewer, "POST", f"/runs/{run['id']}/approve",
                         json={"items_sha256": run["items_sha256"]})  # fmt: skip

    def approved(self) -> dict[str, Any]:
        run = self.preview()
        done = self.approve(run)
        assert done.status_code == 200, done.text
        return done.json()["run"]

    def hold(self, name: str | None = None, item: Any = None) -> str:
        before = {h["id"] for h in self.status()["holds"]}
        body = {"class": name, "item_id": item and str(item), "reason_ar": "قضية تجريبية"}
        done = self.call(self.reviewer, "POST", "/holds", json=body)
        assert done.status_code == 200, done.text
        return next(h["id"] for h in done.json()["holds"] if h["id"] not in before)

    # --- العامل ---

    def worker(self, **kw: Any) -> JobWorker:
        return JobWorker(lambda: self.db.app.connect(), REGISTRY, JOBS, licensing=self.licence,
                         **kw)  # fmt: skip

    def work(self, limit: int = 60) -> int:
        worker = self.worker()
        try:
            for done in range(limit):
                if worker.step() is None:
                    return done
        finally:
            worker.close()
        raise AssertionError("العامل لا يهدأ")

    def delete(self) -> dict[str, Any]:
        """معاينة واعتماد وحذف كامل."""
        self.approved()
        self.work()
        return self.status()["run"]

    # --- ما في القاعدة ---

    def ids(self, name: str) -> set[uuid.UUID]:
        with self.db.owner_conn() as conn:
            query = sql.SQL("SELECT id FROM {} WHERE tenant_id = %s").format(
                sql.Identifier(*TABLES[name].split(".")))  # fmt: skip
            return {r[0] for r in conn.execute(query, (self.org.id,)).fetchall()}

    def has(self, name: str, item: uuid.UUID) -> bool:
        return item in self.ids(name)

    def events(self, action: str) -> list[dict[str, Any]]:
        with self.db.app_scope(self.org.id) as conn:
            return [
                r[0]
                for r in conn.execute(
                    "SELECT details FROM audit.events WHERE action = %s ORDER BY seq", (action,)
                )
            ]

    def intact(self) -> bool:
        with self.db.app_scope(self.org.id) as conn:
            return check_chain(conn, self.org.id).intact

    def enc(self, column: str, row: uuid.UUID, value: Any) -> bytes:
        with self.db.app_scope(self.org.id) as scoped:
            return keyring.encrypt_json(scoped, self.org.id, column, row, value)

    # --- البذور ---

    def seed(self, name: str, at: datetime = OLD, **changes: Any) -> uuid.UUID:
        return getattr(self, f"_{name}")(at, **changes)

    def _model_invocations(self, at: datetime, **changes: Any) -> uuid.UUID:
        with self.db.owner_conn() as conn:
            return insert(conn, "model_gateway.invocations", **{
                "tenant_id": self.org.id, "id": uuid.uuid4(), "task_type": "sample",
                "adapter_name": "mock", "adapter_class": "mock", "model": "m",
                "data_classification": "public", "reasoning_effort": "low", "max_tokens": 1,
                "status": "success", "started_at": at, "finished_at": at} | changes)  # fmt: skip

    def _finished_jobs(self, at: datetime, **changes: Any) -> uuid.UUID:
        with self.db.owner_conn() as conn:
            return insert(conn, "audit.jobs", **{
                "tenant_id": self.org.id, "id": uuid.uuid4(), "job_type": "sample.job",
                "max_attempts": 1, "run_at": at, "created_at": at, "finished_at": at,
                "status": "succeeded", "payload_enc": os.urandom(40)} | changes)  # fmt: skip

    def _domain_events(self, at: datetime, **changes: Any) -> uuid.UUID:
        with self.db.owner_conn() as conn:
            seq = conn.execute("SELECT coalesce(max(seq), 0) + 1 FROM audit.domain_events"
                               " WHERE tenant_id = %s", (self.org.id,)).fetchone()[0]  # fmt: skip
            return insert(conn, "audit.domain_events", **{
                "tenant_id": self.org.id, "seq": seq, "id": uuid.uuid4(),
                "event_type": "sample.happened", "schema_version": 1, "aggregate_type": "sample",
                "aggregate_id": "1", "actor_type": "system", "actor_id": "t", "occurred_at": at,
                "payload_enc": os.urandom(40)} | changes)  # fmt: skip

    def _persona_versions(self, at: datetime, **changes: Any) -> uuid.UUID:
        """نسخة محل نسخة أحدث منها."""
        person_id = changes.pop("person_id", None) or self.person()
        with self.db.owner_conn() as conn:
            version = conn.execute(
                "SELECT coalesce(max(version), 0) + 1 FROM organization.knowledge_versions"
                " WHERE entry_id = %s", (person_id,)).fetchone()[0]  # fmt: skip
        made = [uuid.uuid4(), uuid.uuid4()]
        blobs = [self.enc("organization.knowledge_versions.content", i, {"t": "x"})
                 for i in made]  # fmt: skip
        common = {"tenant_id": self.org.id, "kind": "persona", "entry_id": person_id,
                  "person_id": person_id, "created_by": uuid.uuid4(), "created_at": at}  # fmt: skip
        reason = self.enc("organization.knowledge_versions.reason", made[0], "سبب")
        with self.db.owner_conn() as conn:
            insert(
                conn,
                "organization.knowledge_versions",
                **common
                | {
                    "id": made[0],
                    "version": version,
                    "status": "rejected",
                    "content_enc": blobs[0],
                    "decided_by": uuid.uuid4(),
                    "decided_at": at,
                    "reason_enc": reason,
                }
                | changes,
            )
            insert(conn, "organization.knowledge_versions", **common | {
                "id": made[1], "version": version + 1, "status": "rejected",
                "content_enc": blobs[1], "decided_by": uuid.uuid4(), "decided_at": at,
                "reason_enc": self.enc("organization.knowledge_versions.reason", made[1],
                                       "سبب")})  # fmt: skip
        return made[0]

    def _projects_archived(self, at: datetime, **changes: Any) -> uuid.UUID:
        """مشروع مؤرشف بمهمتين بينهما تبعية."""
        return seed_project(self.db, self.org.id, self.org.admin_id, at, **changes).id

    def person(self) -> uuid.UUID:
        with self.db.owner_conn() as conn:
            return insert(conn, "organization.people", tenant_id=self.org.id, id=uuid.uuid4(),
                          code=f"p-{uuid.uuid4().hex[:8]}", name_ar="شخص تجريبي", created_at=OLD,
                          updated_at=OLD)  # fmt: skip

    def world(self) -> dict[str, Any]:
        if self.framework is None:
            self.framework = publish_framework(self.db, self.org, self.tmp)
        return self.framework

    def evidence(self, at: datetime = OLD) -> EvidenceService:
        return EvidenceService(files(self.tmp), EvidenceSettings.from_defaults(), clock=lambda: at)

    def upload(self, at: datetime = OLD, data: bytes | None = None, name: str = "a.png",
               ) -> dict[str, Any]:  # fmt: skip
        node = self.world()["nodes"]["1.1.1"]
        with self.db.app_conn() as conn:
            return self.evidence(at).create(
                conn, person(self.org, Role.EVIDENCE_CONTRIBUTOR), data or s.png(), name,
                {"subcriterion_id": str(node.id), "title_ar": "دليل"})  # fmt: skip

    def _evidence_unapproved(self, at: datetime, status: str = "rejected") -> uuid.UUID:
        """رفع ثم إرسال ثم بت، بالخدمة نفسها."""
        item, svc = uuid.UUID(self.upload(at)["id"]), self.evidence(at)
        with self.db.app_conn() as conn:
            if status != "draft":
                svc.submit(conn, person(self.org, Role.EVIDENCE_CONTRIBUTOR), item)
            if status == "rejected":
                svc.reject(conn, person(self.org, Role.REVIEWER), item, "سبب")
            if status == "approved":
                svc.approve(conn, person(self.org, Role.REVIEWER), item)
        return item

    def source(self) -> uuid.UUID:
        """مصدر جُرد مرة ولم يبق له جرد جارٍ. لا مجلد وراءه على القرص."""
        with self.db.app_scope(self.org.id) as conn:
            made = sources.insert(conn, self.org.id, "وثائق تجريبية", "documents",
                                  f"مجلد/{uuid.uuid4()}", "إقرار تجريبي", uuid.uuid4(),
                                  OLD)  # fmt: skip
            assert made is not None
            sources.start(conn, sources.load(conn, self.org.id, made), uuid.uuid4(), OLD)
            assert sources.close(conn, made, 1, None, OLD) == 0
        return made

    def _source_files(self, at: datetime, source: uuid.UUID | None = None,
                      data: bytes | None = None,
                      file_name: str = "a.png") -> uuid.UUID:  # fmt: skip
        """ملف حُفظ من مصدر ثم زال منه في ``at``."""
        source, path = source or self.source(), ("تقارير", f"{uuid.uuid4()}.png")
        data = data or s.png() + os.urandom(8)
        with self.db.app_conn() as conn:
            kept = files(self.tmp).import_file(conn, self.system(), data, file_name).file
        with self.db.app_scope(self.org.id) as conn:
            paths = sources.Paths(conn, self.org.id, source)
            paths.add(path, 1, "imported", "stored", len(data), at, kept.sha256, kept.id, 1, at)
            item = paths.current([paths.mac(path)])[paths.mac(path)].id
            sources.missing(conn, [item], at)
            coverage.decide(conn, self.org.id, item, coverage.EXCLUDE, "ملف شخصي", uuid.uuid4(),
                            at)  # fmt: skip
        return item

    def system(self) -> Subject:
        return Subject.for_system(self.org.id, LicenseState.ACTIVE)

    def _drafts_unapproved(self, at: datetime, **changes: Any) -> uuid.UUID:
        world, item = self.world(), uuid.uuid4()
        node = world["nodes"]["1.1.1"]
        blob = self.enc("drafting.drafts.context_enc", item, {"a": 1})
        status = changes.pop("status", "gate_failed")
        with self.db.owner_conn() as conn:
            version = conn.execute("SELECT id FROM framework.versions WHERE framework_id = %s",
                                   (world["framework_id"],)).fetchone()[0]  # fmt: skip
            insert(conn, "drafting.drafts", **{
                "tenant_id": self.org.id, "id": item, "framework_id": world["framework_id"],
                "framework_version_id": version, "node_id": node.id, "node_code": "1.1.1",
                "criterion_key": KEY, "status": "requested", "document_type": "submission",
                "register": "formal", "situation": "x", "register_matrix_version": 1,
                "market": "ae", "evidence_item_ids": [], "requested_by": uuid.uuid4(),
                "context_enc": blob, "created_at": at, "updated_at": at} | changes)  # fmt: skip
            conn.execute("UPDATE drafting.drafts SET status = %s WHERE id = %s", (status, item))
        return item

    def decision(self, output: Any, inputs: Any = None) -> uuid.UUID:
        """سجل قرار بمخرجات مشفرة."""
        item = uuid.uuid4()
        with self.db.owner_conn() as conn:
            return insert(
                conn, "engines.decision_records", tenant_id=self.org.id, id=item,
                engine_id="sample.engine", engine_version="1.0.0", determinism="exact",
                input_hash="0" * 64, output_hash="0" * 64, inputs_ref="r",
                inputs_enc=self.enc("engines.decision_records.inputs", item, inputs or {}),
                output_enc=self.enc("engines.decision_records.output", item, output),
                computed_at=NOW, triggered_by="user")  # fmt: skip


__all__ = ["CLASSES", "NOW", "OLD", "TABLES", "Bench", "insert"]

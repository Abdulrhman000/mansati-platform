"""جهة ومجلد مصطنع على القرص وعامل على طابور المصادر (T-410)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.audit.jobs import REGISTRY, JobSettings, JobWorker
from app.identity import web
from app.integration.api import SOURCES_QUEUE
from app.integration.sources import scan
from app.integration.sources.reading import ScanLimits
from app.integration.sources.service import SourceService
from app.integration.store import NAME_COLUMN
from app.main import create_app
from app.policy.api import Grant, Role, Subject
from app.shared.keyring import decrypt_field
from tests.evidence_helpers import Gate, files
from tests.integration.test_audit_api_pg import States
from tests.integration.test_auth_pg import _org
from tests.licensing_helpers import StaticLicence

JOBS = JobSettings.from_defaults()


class Bench:
    def __init__(self, database: Any, tmp_path: Path, name: str = "src", batch: int = 50) -> None:
        self.db, self.org = database, _org(database, name)
        self.root = tmp_path / f"{name}-root"
        self.root.mkdir(parents=True)
        self.store = files(tmp_path)
        self.app = create_app()
        self.app.state.db_settings, self.app.state.licensing = database.app, States()
        self.gate = Gate()
        self.app.state.sources = SourceService({"documents": self.root}, self.gate)
        self.http = TestClient(self.app, base_url="https://testserver")
        self.licence = StaticLicence()
        self.limits = ScanLimits(batch, 64 * 1024 * 1024)
        self.roots = {"documents": self.root}

    def use(self) -> None:
        """عملية الاستخراج لهذه الجهة: ما تحقنه الشريحة 3 عند بدئها."""
        scan.configure(lambda: scan.Runner(self.store, self.roots, self.licence.state_for,
                                           self.limits))  # fmt: skip

    # --- القرص ---

    def write(self, path: str, data: bytes) -> Path:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    # --- الواجهة ---

    def subject(self, role: Role = Role.SYSTEM_ADMIN) -> Subject:
        return Subject(uuid.uuid4(), self.org.id, frozenset({Grant(role)}),
                       self.licence.state)  # fmt: skip

    def call(self, method: str, path: str = "", who: Subject | None = None, **kw: Any) -> Any:
        who = who or self.org.admin()
        self.app.dependency_overrides[web.current_subject] = lambda: who
        return self.http.request(method, f"/sources{path}", **kw)

    def add(self, who: Subject | None = None, **changes: Any) -> Any:
        body = {"name": "وثائق تجريبية", "root": "documents", "folder": "",
                "not_from_previous_projects": True}  # fmt: skip
        return self.call("POST", who=who, json=body | changes)

    def source(self, **changes: Any) -> str:
        made = self.add(**changes)
        assert made.status_code == 201, made.text
        return str(made.json()["id"])

    def start(self, source: str, who: Subject | None = None) -> Any:
        return self.call("POST", f"/{source}/scan", who)

    def view(self, source: str, **params: Any) -> dict[str, Any]:
        found = self.call("GET", f"/{source}/items", params={"limit": 500} | params)
        assert found.status_code == 200, found.text
        view: dict[str, Any] = found.json()
        assert sum(n for r in view["counts"].values() for n in r.values()) == view["scan"]["found"]
        return view

    def scan(self, source: str) -> dict[str, Any]:
        """جرد كامل حتى يهدأ الطابور."""
        done = self.start(source)
        assert done.status_code == 202, done.text
        self.work()
        return self.view(source)

    # --- العامل ---

    def worker(self, queue: str = SOURCES_QUEUE, **kw: Any) -> JobWorker:
        return JobWorker(lambda: self.db.app.connect(), REGISTRY, JOBS, licensing=self.licence,
                         queue=queue, **kw)  # fmt: skip

    def work(self, limit: int = 200) -> int:
        self.use()
        worker = self.worker()
        try:
            for done in range(limit):
                if worker.step() is None:
                    return done
        finally:
            worker.close()
        raise AssertionError("العامل لا يهدأ")

    # --- القاعدة ---

    def rows(self, query: str, *params: Any) -> list[tuple[Any, ...]]:
        with self.db.app_scope(self.org.id) as conn:
            return list(conn.execute(query, params).fetchall())

    def snapshot(self) -> list[tuple[Any, ...]]:
        """كل صفوف الجرد والملفات بمعرّفاتها."""
        return self.rows("SELECT id, version, state, reason, file_id, missing_at, superseded_at"
                         " FROM integration.source_items ORDER BY id") + self.rows(
            "SELECT id, sha256, name_enc FROM integration.imported_files"
            " ORDER BY id")  # fmt: skip

    def names(self) -> dict[str, str]:
        """اسم كل ملف محفوظ وبصمة محتواه."""
        with self.db.app_scope(self.org.id) as conn:
            rows = conn.execute("SELECT id, name_enc, sha256 FROM integration.imported_files")
            return {decrypt_field(conn, self.org.id, NAME_COLUMN, r[0], r[1]): r[2]
                    for r in rows.fetchall()}  # fmt: skip

    def events(self, action: str) -> list[dict[str, Any]]:
        return [r[0] for r in self.rows(
            "SELECT details FROM audit.events WHERE action = %s ORDER BY seq", action)]  # fmt: skip


def by_path(view: dict[str, Any]) -> dict[str, tuple[str, str]]:
    return {i["path"]: (i["state"], i["reason"]) for i in view["items"]}


__all__ = ["Bench", "by_path"]

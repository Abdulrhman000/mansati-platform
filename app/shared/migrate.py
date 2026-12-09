"""منفّذ الهجرات (T-005): ملفات SQL مرقّمة في ``migrations/``، تُطبَّق بالترتيب مرة واحدة.

لماذا SQL مرقّم لا Alembic: الجداول في V1.0 قليلة والهجرات DDL صريحة (triggers وصلاحيات وأدوار)
يكتبها Alembic أصلاً كـ SQL خام؛ وAlembic يجرّ SQLAlchemy و Mako كتبعيات وظيفية بلا حاجة.
ما يطلبه DS-10.R012 من المنفّذ متحقق هنا: ترتيب صارم، وتطبيق متكرر آمن (Idempotent)، ومعاملة واحدة
تتراجع كاملة عند أي فشل، وبصمة لكل ملف مطبَّق ترفض تعديله لاحقاً.

التشغيل (خدمة ``migrate`` في compose.yaml، بدور المالك):

    python -m app.shared.migrate
"""

from __future__ import annotations

import hashlib
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import sql

from app.shared import keyring
from app.shared.db import DbSettings

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = ROOT / "migrations"
APP_GROUP_ROLE = "mansati_app"
_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
_LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('mansati.migrations', 0))"
_TABLE = """
CREATE TABLE IF NOT EXISTS public.schema_migrations (
    version    text        PRIMARY KEY,
    name       text        NOT NULL,
    checksum   text        NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
)
"""


# خطوات بيانات بلغة Python تجري بعد هجرة SQL بالرقم نفسه، في المعاملة نفسها (T-021): ما لا يكتبه
# SQL وحده، مثل تشفير الأسرار القائمة بمفتاح من مزود المفاتيح قبل أن تحذف 0006 العمود الصريح،
# وحمولات المهام القائمة قبل أن تحذف 0014 عمودها الصريح (T-024).
DataStep = Callable[[psycopg.Connection[tuple[object, ...]]], object]
DATA_STEPS: Mapping[str, DataStep] = {
    "0005": keyring.encrypt_plaintext_totp,
    "0013": keyring.encrypt_plaintext_job_payloads,
}


class MigrationError(RuntimeError):
    """ملفات هجرة غير صالحة، أو هجرة مطبَّقة تغيّر محتواها."""


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def discover(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    """الهجرات مرتبة: أسماء ``NNNN_name.sql`` متتالية من 0001 بلا فجوات ولا تكرار."""
    migrations: list[Migration] = []
    for path in sorted(directory.glob("*.sql")):
        match = _NAME.match(path.name)
        if not match:
            raise MigrationError(f"اسم هجرة غير صالح: {path.name} (المطلوب NNNN_name.sql)")
        migrations.append(Migration(match.group(1), path.name, path.read_text(encoding="utf-8")))
    for index, migration in enumerate(migrations, start=1):
        if int(migration.version) != index:
            raise MigrationError(
                f"ترقيم الهجرات غير متتالٍ عند {migration.name} (المتوقع {index:04d})"
            )
    return migrations


def apply(
    conn: psycopg.Connection[tuple[object, ...]],
    migrations: list[Migration],
    data_steps: Mapping[str, DataStep] = DATA_STEPS,
) -> list[str]:
    """يطبّق غير المطبَّق في معاملة واحدة ويعيد أسماءه. يرفض أي هجرة مطبَّقة تغيّرت بصمتها."""
    applied_now: list[str] = []
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(_LOCK)
        cur.execute(_TABLE)
        cur.execute("SELECT version, checksum FROM public.schema_migrations")
        applied = {str(row[0]): str(row[1]) for row in cur.fetchall()}
        for migration in migrations:
            recorded = applied.get(migration.version)
            if recorded is not None:
                if recorded != migration.checksum:
                    raise MigrationError(
                        f"الهجرة المطبَّقة {migration.name} تغيّر محتواها بعد تطبيقها"
                    )
                continue
            cur.execute(migration.sql.encode("utf-8"))
            if migration.version in data_steps:
                data_steps[migration.version](conn)
            cur.execute(
                "INSERT INTO public.schema_migrations (version, name, checksum) "
                "VALUES (%s, %s, %s)",
                (migration.version, migration.name, migration.checksum),
            )
            applied_now.append(migration.name)
    return applied_now


def ensure_login_role(
    conn: psycopg.Connection[tuple[object, ...]], user: str, password: str, owner: str
) -> None:
    """ينشئ مستخدم دخول التطبيق (أو يحدّث كلمة مروره) بعضوية ``mansati_app`` وحدها، دون أي امتياز."""
    if user in {owner, APP_GROUP_ROLE}:
        raise MigrationError(f"مستخدم التطبيق {user!r} يجب أن يختلف عن المالك وعن دور المجموعة")
    role = sql.Identifier(user)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,))
        verb = sql.SQL("ALTER ROLE") if cur.fetchone() else sql.SQL("CREATE ROLE")
        cur.execute(
            sql.SQL(
                "{} {} WITH LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION "
                "NOBYPASSRLS PASSWORD {}"
            ).format(verb, role, sql.Literal(password))
        )
        cur.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(APP_GROUP_ROLE), role))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    owner = DbSettings.from_env("owner")
    app = DbSettings.from_env("app")
    with owner.connect() as conn:
        applied = apply(conn, discover())
        ensure_login_role(conn, app.user, app.password, owner.user)
    print(f"الهجرات المطبَّقة الآن: {len(applied)}" + "".join(f"\n- {name}" for name in applied))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

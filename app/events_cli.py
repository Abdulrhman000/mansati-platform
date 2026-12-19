"""أداة المشغّل لتيارات الأحداث (C18، Q-120، Q-122؛ T-027d): ``python -m app.events_cli <أمر>``.

خارج السياقات كـ ``app/worker.py``: تركّب ``audit`` (العمليات) و ``identity`` (منح المستخدم) و
``policy`` (سجل القرارات)، فلا يستورد سياق داخليات غيره.

كل أمر يلزمه ``--tenant-id`` ومعرّف مستخدم المشغّل ``--user-id`` (``system_admin`` عبر ``authorize()``
بحالة رخصة المستأجر؛ ``streams.py``):

- ``blocked``: التيارات المتوقفة.
- ``head <المشترك>``: رأس التيار، الغلاف وحده بلا حمولة.
- ``skip <المشترك> --seq <الرأس> [--apply]``: تخطي الرأس.
- ``reset <المشترك> --to <seq> [--allow-replay] [--apply]``: نقل المؤشر.

التغيير **تجربة** بلا ``--apply`` (لا يُثبَّت شيء). بدور التطبيق ومتغيرات البيئة نفسها لـ ``worker``،
وبالمشتركين أنفسهم (``app/subscribers.py``، Q-206).
قرارات السياسة تُكتب في سجل القرارات قبل الخروج.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from app.audit.events import BUS
from app.audit.events import streams as ops
from app.audit.events.dispatch import EventBus
from app.audit.events.retry import BlockedStream
from app.audit.jobs import LicenseStates
from app.identity.users import load_grants
from app.policy import decision_log
from app.policy.api import PermissionDenied, Subject
from app.shared.tenancy import Connection, tenant_scope


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="app.events_cli",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--tenant-id", type=UUID, required=True, help="المستأجر")
    parser.add_argument("--user-id", type=UUID, required=True, help="مستخدم المشغّل")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("blocked", help="التيارات المتوقفة")
    head = commands.add_parser("head", help="رأس التيار بلا حمولة")
    head.add_argument("subscriber")
    skip = commands.add_parser("skip", help="تخطي رأس التيار")
    skip.add_argument("subscriber")
    skip.add_argument("--seq", type=int, required=True, help="seq الرأس كما عرضه head")
    reset = commands.add_parser("reset", help="نقل مؤشر التيار")
    reset.add_argument("subscriber")
    reset.add_argument("--to", type=int, required=True, help="seq موجود، أو 0 لأول التيار")
    reset.add_argument("--allow-replay", action="store_true", help="السماح بالرجوع (إعادة توصيل)")
    for sub in (skip, reset):
        sub.add_argument("--apply", action="store_true", help="التنفيذ فعلاً (الافتراضي تجربة)")
    return parser.parse_args(argv)


def operator_subject(
    conn: Connection, tenant_id: UUID, user_id: UUID, licensing: LicenseStates
) -> Subject:
    """فاعل المشغّل من القاعدة: مستخدم ``active`` في المستأجر بمنحه الحالية وحالة الرخصة."""
    with tenant_scope(conn, tenant_id):
        row = conn.execute("SELECT status FROM identity.users WHERE id = %s", (user_id,)).fetchone()
        if row is None or row[0] != "active":
            raise ops.OperatorRefused("المستخدم غير موجود في هذا المستأجر أو غير مفعّل")
        grants = load_grants(conn, user_id)
    return Subject(user_id, tenant_id, grants, licensing.state_for(tenant_id))


def run(
    args: argparse.Namespace,
    conn: Connection,
    licensing: LicenseStates,
    *,
    bus: EventBus = BUS,
    now: datetime | None = None,
) -> int:
    """ينفذ الأمر ويطبع نتيجته. 0 نجاح، 1 رفض (الصلاحية أو الرخصة أو الحدود)."""
    moment = now or datetime.now(UTC)
    try:
        subject = operator_subject(conn, args.tenant_id, args.user_id, licensing)
        if args.command == "blocked":
            _print_blocked(ops.list_blocked(conn, bus, subject))
        elif args.command == "head":
            _print_head(ops.show_head(conn, bus, subject, args.subscriber))
        elif args.command == "skip":
            _print_change(ops.skip_head(conn, bus, subject, args.subscriber, seq=args.seq,
                                        apply=args.apply, now=moment))  # fmt: skip
        else:
            _print_change(ops.reset_cursor(conn, bus, subject, args.subscriber, to=args.to,
                                           allow_replay=args.allow_replay, apply=args.apply,
                                           now=moment))  # fmt: skip
    except PermissionDenied as exc:
        print(f"مرفوض: {exc.decision.reason}", file=sys.stderr)
        return 1
    except ops.OperatorRefused as exc:
        print(f"لم يُنفذ: {exc}", file=sys.stderr)
        return 1
    return 0


def _print_blocked(streams: list[BlockedStream]) -> None:
    if not streams:
        print("لا تيارات متوقفة")
    for s in streams:
        print(f"{s.subscriber}: الموضع {s.position}، آخر حدث {s.head_seq}، جولات فاشلة {s.rounds}،"
              f" آخر فشل {s.failed_at.isoformat()} ({s.last_error or '-'})")  # fmt: skip


def _print_head(state: ops.StreamHead) -> None:
    print(f"المشترك: {state.subscriber}")
    print(f"الموضع: {state.position}، أحداث معلقة: {state.pending}")
    print(f"متوقف: {'نعم، جولات فاشلة ' + str(state.blocked.rounds) if state.blocked else 'لا'}")
    head = state.head
    if head is None:
        print("لا حدث معلق")
        return
    print(f"الرأس: seq {head.seq}، المعرّف {head.id}")
    print(f"النوع: {head.type} (الإصدار {head.schema_version})")
    print(f"التجميع: {head.aggregate[0]}:{head.aggregate[1]}")
    print(f"الفاعل: {head.actor[0]}:{head.actor[1]}")
    print(f"السبب: {head.causation_id or '-'}، الوقت: {head.occurred_at.isoformat()}")


def _print_change(change: ops.Change) -> None:
    mode = "نُفذ" if change.applied else "تجربة بلا تنفيذ (أضف --apply)"
    print(f"{change.subscriber}: المؤشر {change.from_position} ← {change.to_position}؛ {mode}")


def flush_decisions(conn: Connection) -> None:
    """قرارات هذه العملية إلى ``policy.decision_log`` (لا قرار بلا سجل)."""
    log = decision_log.current()
    if isinstance(log, decision_log.DecisionLog):
        decision_log.flush(log, conn, len(log))


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - غلاف العملية
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    args = parse_args(argv)
    from app import subscribers
    from app.audit.events import EVENTS
    from app.commercial.api import LicenseService
    from app.shared.db import DbSettings

    subscribers.install(EVENTS)  # القائمة نفسها التي يوصل إليها العامل (Q-206)
    licensing = LicenseService.from_env()
    with DbSettings.from_env("app").connect() as conn:
        try:
            return run(args, conn, licensing)
        finally:
            flush_decisions(conn)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

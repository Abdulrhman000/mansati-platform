"""سطر أوامر أداة G2 (T-010): ``python -m app.model_gateway.g2 run|certify ...``.

بدور التطبيق ومتغيرات البيئة نفسها لـ ``api`` (قاعدة البيانات، والرخصة، ومفاتيح المحولات)، داخل
شبكة ``backend`` كي يصل ``model-local`` (ملف تعريف Compose ``local-model``)::

    docker compose --profile local-model up -d model-local
    docker compose run --rm -v ./g2:/g2 api python -m app.model_gateway.g2 run \\
        --tenant-id <معرّف> --out /g2/run.csv

كل استدعاء يُسجَّل في ``model_gateway.invocations`` ويُدقَّق لمستأجر ``--tenant-id`` بالفاعل
``system/model_gateway.g2``. بعد أن يملأ المراجع الدرجات::

    python -m app.model_gateway.g2 certify --scores g2/run.csv

يطبع الحكم والتغيير المقترح في ``config/model-routing.yaml`` ولا يكتبه (بلا قاعدة ولا شبكة).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from uuid import UUID

from app.commercial.api import LicenseDenied, LicenseService
from app.model_gateway.g2.certify import (
    ScoresError,
    Threshold,
    candidate_outcomes,
    evaluate,
    proposed_changes,
    read_scores,
    render_report,
)
from app.model_gateway.g2.run import (
    PARAGRAPHS_PATH,
    G2InputError,
    Prober,
    load_paragraphs,
    run_matrix,
    select_candidates,
    select_registers,
    write_csv,
)
from app.model_gateway.gateway import ModelGateway
from app.model_gateway.routing import ROUTING_PATH, RoutingConfig, load_routing
from app.policy.api import CapabilityService, CatalogInvalid
from app.shared.config import load_defaults


def _names(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="app.model_gateway.g2", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="توليد CSV للمراجع البشري")
    run.add_argument("--paragraphs", type=Path, default=PARAGRAPHS_PATH, help="ملف فقرات public")
    run.add_argument("--registers", type=_names, help="سجلات مفصولة بفواصل؛ الافتراضي كلها")
    run.add_argument("--candidates", type=_names, help="adapter/model بفواصل؛ الافتراضي كلها")
    run.add_argument("--tenant-id", type=UUID, required=True, help="مستأجر السجل والتدقيق والسقف")
    run.add_argument("--out", type=Path, required=True, help="ملف CSV الناتج")
    certify = commands.add_parser("certify", help="حكم العتبة من درجات المراجع، بلا كتابة")
    certify.add_argument("--scores", type=Path, required=True, help="CSV بدرجات المراجع")
    certify.add_argument("--routing", type=Path, default=ROUTING_PATH, help="ملف التوجيه للمقارنة")
    return parser.parse_args(argv)


def certify_command(routing: RoutingConfig, args: argparse.Namespace, threshold: Threshold) -> int:
    try:
        verdicts = evaluate(read_scores(args.scores), threshold)
        changes = proposed_changes(candidate_outcomes(verdicts), routing)
    except ScoresError as exc:
        print(f"لا حكم: {exc}", file=sys.stderr)
        return 2
    print(render_report(verdicts, changes))
    return 0


def run_command(gateway: Prober, args: argparse.Namespace, max_tokens: int) -> int:
    try:
        paragraphs = load_paragraphs(args.paragraphs)
        registers = select_registers(args.registers)
        candidates = select_candidates(gateway.routing, args.candidates)
        if "g2_evaluation" not in gateway.routing.task_types:
            raise G2InputError("ملف التوجيه بلا task_types.g2_evaluation")
    except G2InputError as exc:
        print(f"رُفض التشغيل قبل أي استدعاء: {exc}", file=sys.stderr)
        return 2
    try:
        rows = run_matrix(
            gateway,
            paragraphs,
            registers,
            candidates,
            tenant_id=args.tenant_id,
            max_tokens=max_tokens,
        )
    except LicenseDenied as exc:
        print(f"أوقفت الرخصة التشغيل: {exc.decision.reason}", file=sys.stderr)
        return 1
    write_csv(rows, args.out)
    generated = sum(row.status == "generated" for row in rows)
    print(f"كُتب {args.out}: {len(rows)} صفاً، منها {generated} بنص مولَّد للمراجعة.")
    print("النص احتمالي (llm_assisted)؛ الدرجات يملؤها المراجع البشري ثم: certify --scores <الملف>")
    return 0


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    args = parse_args(argv)
    env = os.environ if env is None else env
    defaults = load_defaults()
    if args.command == "certify":
        try:
            routing = load_routing(env.get("MANSATI_ENVIRONMENT", ""), args.routing)
        except (OSError, ValueError) as exc:
            print(f"ملف التوجيه غير صالح: {exc}", file=sys.stderr)
            return 1
        return certify_command(routing, args, Threshold.from_defaults(defaults))
    try:
        licensing = LicenseService.from_env(env)
        gateway = ModelGateway.from_env(licensing, CapabilityService.from_env(licensing, env), env)
    except (ValueError, CatalogInvalid) as exc:  # الرخصة والكتالوج والتوجيه والقاعدة: فشل مغلق
        print(f"إعداد غير صالح: {exc}", file=sys.stderr)
        return 1
    return run_command(gateway, args, int(defaults["g2.max_output_tokens"].value))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

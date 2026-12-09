"""سطر أوامر أداة G2 (T-010): ``python -m app.model_gateway.g2 run ...``.

بدور التطبيق ومتغيرات البيئة نفسها لـ ``api`` (قاعدة البيانات، والرخصة، ومفاتيح المحولات)، داخل
شبكة ``backend`` كي يصل ``model-local`` (ملف تعريف Compose ``local-model``)::

    docker compose --profile local-model up -d model-local
    docker compose run --rm -v ./g2:/g2 api python -m app.model_gateway.g2 run \\
        --tenant-id <معرّف> --out /g2/run.csv

كل استدعاء يُسجَّل في ``model_gateway.invocations`` ويُدقَّق لمستأجر ``--tenant-id`` بالفاعل
``system/model_gateway.g2``.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from uuid import UUID

from app.commercial.api import LicenseDenied, LicenseService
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
    return parser.parse_args(argv)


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
    try:
        gateway = ModelGateway.from_env(LicenseService.from_env(env), env)
    except ValueError as exc:  # الرخصة والتوجيه والمحولات والقاعدة: فشل مغلق
        print(f"إعداد غير صالح: {exc}", file=sys.stderr)
        return 1
    return run_command(gateway, args, int(defaults["g2.max_output_tokens"].value))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

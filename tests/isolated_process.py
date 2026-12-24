"""يشغّل عملية ``api`` أو ``worker`` الحقيقية تحت حارس الاتصال الخارجي (T-214؛ A7).

``python -m tests.isolated_process {api|worker|probe}`` ببيئة ``compose.yaml`` نفسها، ومعها:

- ``MANSATI_TEST_ALLOWED``: ‏JSON بأزواج ``[host, port]`` المسموحة، وغيرها يُمنع ويُسجل في
  ``MANSATI_TEST_EGRESS_LOG``.
- ``MANSATI_TEST_ROUTING``: ملف توجيه للنموذج الوهمي؛ الملف المشحون لا نموذج فيه اجتاز G2.
- ``MANSATI_TEST_SETTINGS``: مدد أقصر من ``config/defaults.toml`` كي لا ينتظر الاختبار دقائق.

لا يُستبدل شيء غير ذلك، إلا محرك القرار حين لا ``MANSATI_OPA_URL``: مرآة Rego في Python، كبقية
الحزمة. ``probe`` ضابط سلبي: يحاول الخروج فيثبت أن الحارس يعمل داخل عملية مستقلة.
"""

from __future__ import annotations

import dataclasses
import json
import os
import sys
from pathlib import Path

from tests.isolation import EgressGuard, install

OUTSIDE = "http://192.0.2.1/"  # TEST-NET-1 (RFC 5737): لا مضيف له، ولا تصله حزمة من هنا


def _settings() -> None:
    from app.shared import config

    changed, original = json.loads(os.environ["MANSATI_TEST_SETTINGS"]), config.load_defaults

    def load_defaults(path: Path = config.DEFAULTS_PATH) -> dict[str, config.Setting]:
        found = original(path)
        shorter = {k: dataclasses.replace(found[k], value=v) for k, v in changed.items()}
        return found | shorter

    config.load_defaults = load_defaults  # قبل استيراد أي وحدة تأخذ نسختها منه


def main(role: str) -> int:
    allowed = [(host, port) for host, port in json.loads(os.environ["MANSATI_TEST_ALLOWED"])]
    install(EgressGuard(allowed, Path(os.environ["MANSATI_TEST_EGRESS_LOG"])))
    if role == "probe":
        import urllib.request

        try:
            urllib.request.urlopen(OUTSIDE, timeout=5)  # noqa: S310 - يُمنع قبل الشبكة
        except OSError:
            return 0  # ابتلعه الكود؛ السجل وحده يشهد
        return 1
    _settings()
    if not os.environ.get("MANSATI_OPA_URL"):
        from app.policy.authorize import configure_engine
        from tests.policy_reference import ReferenceEngine

        configure_engine(ReferenceEngine())
    from app.model_gateway import gateway

    load, routing = gateway.load_routing, Path(os.environ["MANSATI_TEST_ROUTING"])
    gateway.load_routing = lambda environment, path: load(environment, routing)
    if role == "worker":
        from app import worker

        return worker.main([])
    import uvicorn

    uvicorn.run("app.main:create_app", factory=True, host="127.0.0.1",
                port=int(os.environ["MANSATI_TEST_API_PORT"]), server_header=False,
                log_level="warning")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

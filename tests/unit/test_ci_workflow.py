"""T-003: الـ workflow المقترح يحتفظ بخطوات ci.yml الحالية ويضيف كل فحوص المهمة."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CURRENT = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
PROPOSED_TEXT = (ROOT / "ci/ci.proposed.yml").read_text(encoding="utf-8")
PROPOSED = yaml.safe_load(PROPOSED_TEXT)


def _triggers(workflow):
    # PyYAML يقرأ المفتاح on كقيمة منطقية True.
    return workflow.get("on", workflow.get(True))


def _all_runs(workflow):
    return "\n".join(
        step.get("run", "") for job in workflow["jobs"].values() for step in job["steps"]
    )


# التغيير المقصود الوحيد على أسماء خطوات ci.yml الحالي (مراجعة T-003: حذف الادعاء المطلق).
RENAMED_STEPS = {
    "تغطية المواصفات العميقة 100% وربط السجل": (  # claims-check: allow
        "فحص تغطية المواصفات العميقة وربط السجل (build.py --check)"
    ),
}
# خطوات تغيّر أمرها (run) تغييراً معتمداً؛ تُقارن بلا run، وأمرها الجديد يُختبر وحده.
# إصلاح التوقيع: البصمة من مستودع GHCR لا من أول RepoDigests
# (المعماري، بعد فشل التشغيلات #5–#9).
CHANGED_RUN_STEPS = {"دفع الصور الممسوحة نفسها، وتوقيعها، وإرفاق SBOM"}
PINNED_USES = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")


def _normalized(step):
    """الخطوة دون بصمة الإجراء، وباسمها بعد إعادة التسمية المعتمدة."""
    step = dict(step)
    if "uses" in step:
        step["uses"] = step["uses"].split("@", 1)[0]
    if "name" in step:
        step["name"] = RENAMED_STEPS.get(step["name"], step["name"])
        if step["name"] in CHANGED_RUN_STEPS:
            step.pop("run", None)
    return step


# إضافات معتمدة على مهام ci.yml الحالي: خدمة PostgreSQL لاختبارات التكامل (T-005).
ADDED_JOB_KEYS = {"python": {"services", "env"}}
# خطوات مضافة معتمدة على مهام ci.yml الحالي، تُستبعد من المقارنة ويُختبر موضعها وحده.
# wheels: كان سيكشف duckdb بلا عجلة musl قبل فشل بناء صورة Alpine (Q-281).
WHEELS_STEP = "قفل التشغيل كله بعجلات musl أو نقية (صورة Alpine، Q-281)"
ADDED_STEPS = {"python": {WHEELS_STEP}}


def test_existing_jobs_are_kept_with_only_approved_changes():
    for name, job in CURRENT["jobs"].items():
        proposed = PROPOSED["jobs"][name]
        skip = {"steps"} | ADDED_JOB_KEYS.get(name, set())
        assert {k: v for k, v in proposed.items() if k not in skip} == {
            k: v for k, v in job.items() if k not in skip
        }, name
        added = ADDED_STEPS.get(name, set())
        kept = [s for s in proposed["steps"] if s.get("name") not in added]
        assert [_normalized(s) for s in kept] == [_normalized(s) for s in job["steps"]], name


def test_wheels_check_runs_right_after_lock_drift_in_the_python_job():
    steps = PROPOSED["jobs"]["python"]["steps"]
    runs = [s.get("run", "") for s in steps]
    drift = runs.index("python scripts/ci/lockfile.py drift")
    assert steps[drift + 1] == {
        "name": WHEELS_STEP,
        "run": "python scripts/ci/lockfile.py wheels",
    }


def test_every_action_is_pinned_to_a_full_commit_sha():
    uses = [
        step["uses"] for job in PROPOSED["jobs"].values() for step in job["steps"] if "uses" in step
    ]
    assert uses
    for ref in uses:
        assert PINNED_USES.match(ref), ref


def test_pinned_actions_carry_their_version_tag_as_a_comment():
    for line in PROPOSED_TEXT.splitlines():
        if "uses:" in line:
            assert re.search(r"@[0-9a-f]{40} # v\d+\.\d+\.\d+$", line), line


def test_triggers_and_default_permissions_are_kept():
    assert _triggers(PROPOSED) == _triggers(CURRENT)
    assert PROPOSED["permissions"] == {"contents": "read"}


def test_every_t003_check_is_present():
    runs = _all_runs(PROPOSED)
    for command in (
        "build.py --check",
        "ruff check .",
        "ruff format --check .",
        "mypy",
        "pytest",
        "pip-audit -r requirements.lock --require-hashes",
        "pip-audit -r requirements-dev.lock --require-hashes",
        "--severity HIGH,CRITICAL --exit-code 1",
        "--format cyclonedx",
        "cosign sign",
        "cosign attest",
        "cosign verify",
        "scripts/ci/check_claims.py",
        "scripts/ci/lockfile.py verify",
        "scripts/ci/lockfile.py drift",
        "scripts/ci/lockfile.py wheels",
        "pip install --require-hashes -r requirements-dev.lock",
    ):
        assert command in runs, command


def test_image_scan_does_not_skip_unfixed_vulnerabilities():
    assert "--ignore-unfixed" not in PROPOSED_TEXT


def test_signing_privileges_only_on_main_push_job():
    for name, job in PROPOSED["jobs"].items():
        permissions = job.get("permissions", {})
        if name == "sign":
            assert permissions.get("id-token") == "write"
            assert "refs/heads/main" in job["if"]
        else:
            assert "id-token" not in permissions, name
            assert "packages" not in permissions, name


def test_tools_are_pinned_and_cosign_checksum_verified():
    env = PROPOSED["env"]
    assert "@sha256:" in env["TRIVY_IMAGE"]
    assert len(env["COSIGN_SHA256"]) == 64
    assert "sha256sum -c" in _all_runs(PROPOSED)


def test_no_secret_other_than_builtin_github_token():
    secrets = {part.split("}}")[0].strip() for part in PROPOSED_TEXT.split("secrets.")[1:]}
    assert secrets == {"GITHUB_TOKEN"}


def test_every_built_image_has_a_dockerfile():
    for name in PROPOSED["env"]["BUILT_IMAGES"].split():
        assert (ROOT / "docker" / f"{name}.Dockerfile").is_file(), name


def test_python_job_runs_integration_tests_on_a_pinned_postgres_16():
    job = PROPOSED["jobs"]["python"]
    service = job["services"]["postgres"]
    image = service["image"]
    assert re.fullmatch(r"postgres:16\.[\w.-]+@sha256:[0-9a-f]{64}", image)
    base = (ROOT / "docker/postgres.Dockerfile").read_text(encoding="utf-8")
    assert f"FROM {image}" in base
    assert all(str(port).startswith("127.0.0.1:") for port in service["ports"])
    assert "trust" not in service["env"]["POSTGRES_INITDB_ARGS"]
    env = job["env"]
    assert env["MANSATI_TEST_DB_HOST"] == "127.0.0.1"
    assert env["MANSATI_TEST_DB_ADMIN_PASSWORD"] == service["env"]["POSTGRES_PASSWORD"]
    assert env["MANSATI_TEST_DB_ADMIN_PASSWORD"].startswith("change-me")


def test_sign_step_takes_the_ghcr_digest_not_the_first_repo_digest():
    sign = next(s for s in PROPOSED["jobs"]["sign"]["steps"] if s.get("name") in CHANGED_RUN_STEPS)
    assert "index .RepoDigests 0" not in sign["run"]
    assert 'grep -F "$repo@sha256:"' in sign["run"]

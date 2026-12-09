"""T-003: الـ workflow المقترح يحتفظ بخطوات ci.yml الحالية ويضيف كل فحوص المهمة."""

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


def test_existing_jobs_are_kept_verbatim():
    for name, job in CURRENT["jobs"].items():
        assert PROPOSED["jobs"][name] == job, name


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

"""T-002: بنية compose.yaml و .env.example، تُفحص بلا Docker."""

import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

from app.shared.context import discover_contexts
from app.shared.db_schemas import render_schema_sql

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
SERVICES = COMPOSE["services"]
ENV_EXAMPLE = (ROOT / ".env.example").read_text(encoding="utf-8")

EXPECTED_SERVICES = {"api", "worker", "web", "postgres", "opa"}
# مهام لمرة واحدة (تخرج بعد التنفيذ): بلا فحص صحة وبلا إعادة تشغيل.
ONE_SHOT_SERVICES = {"migrate", "bootstrap"}
# خدمات اختيارية بملف تعريف لا تنطلق مع up (Q-86، T-410).
OPTIONAL_SERVICES = {"model-local", "source-worker"}
PINNED_IMAGE = re.compile(r"^[\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}$")
VAR_REF = re.compile(r"\$\{([A-Z0-9_]+)(?::?[?-][^}]*)?\}")
SECRET_NAME = re.compile(r"PASSWORD|SECRET|TOKEN|KEY", re.IGNORECASE)


def _env_example() -> dict[str, tuple[str, str]]:
    """يعيد {المتغير: (القيمة، التعليق السابق)}."""
    result, comment = {}, ""
    for line in ENV_EXAMPLE.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            comment = stripped
        elif "=" in stripped:
            name, value = stripped.split("=", 1)
            result[name] = (value, comment)
            comment = ""
        elif not stripped:
            comment = ""
    return result


def test_exactly_the_five_services_plus_the_one_shot_tasks():
    assert set(SERVICES) == EXPECTED_SERVICES | ONE_SHOT_SERVICES | OPTIONAL_SERVICES


def test_registry_images_are_pinned_by_version_and_digest():
    for name, service in SERVICES.items():
        if "build" in service or name in {"worker", "source-worker"} | ONE_SHOT_SERVICES:
            continue
        assert PINNED_IMAGE.match(service["image"]), name


def test_dockerfile_base_images_are_pinned():
    for dockerfile in (ROOT / "docker").glob("*.Dockerfile"):
        bases = re.findall(r"^FROM\s+(\S+)", dockerfile.read_text(encoding="utf-8"), re.M)
        assert bases, dockerfile.name
        for base in bases:
            assert PINNED_IMAGE.match(base), f"{dockerfile.name}: {base}"


def test_dockerfiles_drop_root_before_runtime():
    for dockerfile in (ROOT / "docker").glob("*.Dockerfile"):
        users = re.findall(r"^USER\s+(\S+)", dockerfile.read_text(encoding="utf-8"), re.M)
        assert users, dockerfile.name
        assert users[-1] not in {"root", "0"}, dockerfile.name


def test_postgres_runs_without_gosu_and_ships_schema_init():
    dockerfile = (ROOT / "docker/postgres.Dockerfile").read_text(encoding="utf-8")
    assert "rm -f /usr/local/bin/gosu" in dockerfile
    assert "COPY docker/postgres/initdb /docker-entrypoint-initdb.d" in dockerfile


def test_worker_and_migrate_reuse_the_built_api_image():
    for name in ("worker", "source-worker", *ONE_SHOT_SERVICES):
        assert SERVICES[name]["image"] == SERVICES["api"]["image"], name
        assert "build" not in SERVICES[name], name


def test_every_service_has_a_healthcheck():
    for name in EXPECTED_SERVICES:
        assert SERVICES[name].get("healthcheck", {}).get("test"), name


def test_migrate_runs_once_before_api_and_worker():
    migrate = SERVICES["migrate"]
    assert migrate["restart"] == "no"
    assert migrate["command"] == ["python", "-m", "app.shared.migrate"]
    assert migrate["depends_on"]["postgres"]["condition"] == "service_healthy"
    for name in ("api", "worker"):
        assert SERVICES[name]["depends_on"]["migrate"]["condition"] == (
            "service_completed_successfully"
        ), name


def test_only_migrate_holds_owner_credentials():
    """api و worker يتصلان بدور التطبيق غير المالك؛ بيانات المالك في migrate وحدها (T-005)."""
    for name, service in SERVICES.items():
        env = service.get("environment") or {}
        owner_keys = {k for k in env if k.startswith("MANSATI_DB_OWNER_")}
        assert bool(owner_keys) == (name == "migrate"), name
    for name in ("api", "worker", *ONE_SHOT_SERVICES):
        env = SERVICES[name]["environment"]
        assert env["MANSATI_DB_APP_USER"] == "${APP_DB_USER:?}", name
        assert env["MANSATI_DB_HOST"] == "postgres", name
    assert SERVICES["migrate"]["environment"]["MANSATI_DB_OWNER_USER"] == "${POSTGRES_USER:?}"


def test_python_image_ships_the_migrations():
    dockerfile = (ROOT / "docker/python.Dockerfile").read_text(encoding="utf-8")
    assert "COPY migrations ./migrations" in dockerfile
    assert "COPY skills ./skills" in dockerfile  # كتالوج المهارات عند الإقلاع (T-114)
    ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "migrations" not in ignore


def test_only_web_is_published_and_only_on_loopback():
    for name, service in SERVICES.items():
        if name == "web":
            assert all(str(p).startswith("127.0.0.1:") for p in service["ports"])
        else:
            assert "ports" not in service, name


def test_backend_network_has_no_egress():
    assert COMPOSE["networks"]["backend"]["internal"] is True
    for name in ("api", "worker", "model-local", *ONE_SHOT_SERVICES):
        assert SERVICES[name]["networks"] == ["backend"], name
    for name in ("postgres", "opa"):
        assert SERVICES[name]["networks"] == ["backend", "extraction"], name


def test_services_are_hardened():
    for name, service in SERVICES.items():
        assert "no-new-privileges:true" in service["security_opt"], name
        if name != "postgres":
            assert service.get("cap_drop") == ["ALL"], name


def test_opa_never_checks_for_updates():
    assert "--skip-version-check" in SERVICES["opa"]["command"]


def test_api_and_worker_decide_through_the_internal_opa():  # T-018a
    for name in ("api", "worker"):
        assert SERVICES[name]["environment"]["MANSATI_OPA_URL"] == "http://opa:${OPA_PORT:?}", name
    assert SERVICES["api"]["depends_on"]["opa"]["condition"] == "service_healthy"


def test_postgres_does_not_trust_local_connections():
    args = SERVICES["postgres"]["environment"]["POSTGRES_INITDB_ARGS"]
    assert "--auth-local=scram-sha-256" in args
    assert "trust" not in args


def test_no_literal_secrets_in_compose():
    for name, service in SERVICES.items():
        for key, value in (service.get("environment") or {}).items():
            if SECRET_NAME.search(key):
                mounted = [f"/run/secrets/{secret}" for secret in service.get("secrets", [])]
                assert VAR_REF.fullmatch(str(value)) or value in mounted, f"{name}.{key}"


def test_every_compose_variable_is_documented_in_env_example():
    text = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    used = set(VAR_REF.findall(text))
    documented = _env_example()
    assert used <= set(documented), sorted(used - set(documented))
    for name, (_value, comment) in documented.items():
        assert comment, f"{name} بلا تعليق يوثقه"


def test_env_example_holds_only_placeholder_secrets():
    for name, (value, _comment) in _env_example().items():
        if SECRET_NAME.search(name):
            # مفتاح عام، وقيمته الوهمية توقف أول تشغيل قبل إصدار الرخصة: يبقى فارغاً.
            empty = name == "LICENSE_DEV_PUBLIC_KEY" and not value
            assert empty or value.startswith("change-me"), name


def test_env_file_is_never_committed():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored
    assert ".env" in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()


def test_initdb_script_creates_one_schema_per_context():
    sql = (ROOT / "docker/postgres/initdb/01-context-schemas.sql").read_text(encoding="utf-8")
    assert sql == render_schema_sql(discover_contexts())
    assert sql.count("CREATE SCHEMA") == len(discover_contexts())


@pytest.mark.parametrize("service", sorted(EXPECTED_SERVICES))
def test_healthcheck_ports_come_from_variables(service):
    """لا منفذ رقمي ثابت في أوامر الفحص؛ كلها من متغيرات موثقة."""
    command = " ".join(str(part) for part in SERVICES[service]["healthcheck"]["test"])
    assert not re.search(r"127\.0\.0\.1:\d", command), command


def test_api_image_ships_the_data_contracts():
    """app/shared/contracts.py يحمّل العقود من ملفات المستودع داخل الصورة (T-004)."""
    dockerfile = (ROOT / "docker/python.Dockerfile").read_text(encoding="utf-8")
    assert (
        "COPY docs/architecture/03-data-contracts ./docs/architecture/03-data-contracts"
        in dockerfile
    )
    ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "!docs/architecture/03-data-contracts/*.schema.json" in ignore


def test_bootstrap_runs_only_on_demand_after_migrate_without_admin_password():
    """Q-14: لمرة واحدة، صراحة (profile)، بدور التطبيق، ولا كلمة مرور للمدير في البيئة."""
    bootstrap = SERVICES["bootstrap"]
    assert bootstrap["profiles"] == ["bootstrap"]
    assert bootstrap["restart"] == "no"
    assert bootstrap["entrypoint"] == ["python", "-m", "app.identity.bootstrap"]
    assert bootstrap["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
    # مخزن الملفات (Q-239) ومفتاح توقيع التصدير (T-118) لـ api وحده.
    assert set(bootstrap["environment"]) == set(SERVICES["api"]["environment"]) - {
        "MANSATI_FILES_DIR", "MANSATI_AUDIT_EXPORT_KEY_FILE",
        "MANSATI_SOURCE_ROOTS_FILE"}  # fmt: skip


def test_audit_export_key_is_a_secret_of_api_alone_and_optional():
    """T-118 (O-13، Q-201): بلا مفتاح يشير السر إلى ملف قائم ليس مفتاحاً، فتقلع الخدمات ويرد
    التصدير 503."""
    from app.audit.export import KEY_FILE_ENV, ExportKeyMissing, ExportSigner

    for name, service in SERVICES.items():
        assert ("audit_export_key" in service.get("secrets", [])) == (name == "api"), name
        assert (KEY_FILE_ENV in (service.get("environment") or {})) == (name == "api"), name
    assert SERVICES["api"]["environment"][KEY_FILE_ENV] == "/run/secrets/audit_export_key"
    source = COMPOSE["secrets"]["audit_export_key"]["file"]
    default = re.fullmatch(r"\$\{AUDIT_EXPORT_SIGNER_FILE:-(.+)\}", source)
    assert default and _env_example()["AUDIT_EXPORT_SIGNER_FILE"][0] == default[1]
    placeholder = ROOT / default[1]
    assert placeholder.is_file() and "PRIVATE KEY" not in placeholder.read_text(encoding="utf-8")
    with pytest.raises(ExportKeyMissing):
        ExportSigner.from_env({KEY_FILE_ENV: str(placeholder)})


def test_the_header_gives_the_first_start_order():
    """T-118: up قبل الرخصة يترك api يعيد الإقلاع؛ الترتيب والإحالة في رأس الملف."""
    text = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    header = text[: text.index("\nname: ")]
    steps = ["docker compose build", "run --rm bootstrap", "licensing info", "licensing install"]
    places = [header.index(step) for step in steps]
    places.append(header.index("# 5. docker compose up -d"))
    assert places == sorted(places)
    assert "app/commercial/licensing/README.md" in header


def test_backend_subnet_matches_the_trusted_proxies():
    """Q-18: الوكيل الموثوق الوحيد شبكة backend الثابتة."""
    subnet = COMPOSE["networks"]["backend"]["ipam"]["config"][0]["subnet"]
    assert subnet == "${BACKEND_SUBNET:?}"
    trusted = tomllib.loads((ROOT / "config/trusted_proxies.toml").read_text(encoding="utf-8"))
    assert trusted["value"] == [_env_example()["BACKEND_SUBNET"][0]]
    nginx = (ROOT / "docker/web/default.conf.template").read_text(encoding="utf-8")
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in nginx


def test_web_proxy_accepts_the_largest_evidence_file_and_its_fields():
    """nginx لا يرفض ما يقبله الخادم: الملف حتى الحد، والحقول حتى سقف ترويستها."""
    nginx = (ROOT / "docker/web/default.conf.template").read_text(encoding="utf-8")
    body = re.search(r"client_max_body_size (\d+)m;", nginx)
    header = re.search(r"large_client_header_buffers \d+ (\d+)k;", nginx)
    defaults = tomllib.loads((ROOT / "config/defaults.toml").read_text(encoding="utf-8"))
    imports = defaults["connectors"]["file_import"]["max_file_bytes"]["value"]
    largest = max(defaults["evidence"]["file"]["max_bytes"]["value"], imports)
    assert body and int(body[1]) * 1024 * 1024 >= largest
    assert header and int(header[1]) * 1024 > 16384


def test_local_model_is_optional_offline_and_matches_the_routing_placeholder():
    """Q-86: ملف تعريف local-model، صورة مثبتة بالبصمة، بلا خروج ولا تنزيل، ويطابق المحول local."""
    from urllib.parse import urlsplit

    from app.model_gateway.routing import load_routing

    service = SERVICES["model-local"]
    assert service["profiles"] == ["local-model"]
    assert PINNED_IMAGE.match(service["image"])
    assert service["image"].startswith("vllm/vllm-openai:")
    assert service["networks"] == ["backend"]
    assert "ports" not in service
    assert service["volumes"] == ["${LOCAL_MODEL_DIR:?}:/models:ro"]
    env = service["environment"]
    assert env["HF_HUB_OFFLINE"] == env["VLLM_NO_USAGE_STATS"] == "1"
    routing = load_routing("production")
    local = routing.adapters["local"]
    endpoint = urlsplit(local.endpoint)
    assert (endpoint.hostname, endpoint.path) == ("model-local", "/v1")
    assert str(endpoint.port) == _env_example()["LOCAL_MODEL_PORT"][0]
    assert "${LOCAL_MODEL_PORT:?}" in service["command"]
    served = service["command"][service["command"].index("--served-model-name") + 1]
    assert served in local.models
    assert "model-local" not in {
        name for name, svc in SERVICES.items() if "local-model" not in svc.get("profiles", [])
    }


DOCKER = shutil.which("docker")


def _compose_config(output: str, *profiles: str, **env: str) -> str:
    """``docker compose config`` بمتغيرات .env.example وحدها ومعها ``env``."""
    flags = [arg for profile in profiles for arg in ("--profile", profile)]
    clean = {k: v for k, v in os.environ.items() if k not in _env_example()}
    result = subprocess.run(  # noqa: S603 - أمر ثابت بمسار docker الكامل
        [DOCKER, "compose", "--env-file", ".env.example", *flags, "config", *output.split()],
        cwd=ROOT, env=clean | env, capture_output=True, text=True, encoding="utf-8",
        check=False)  # fmt: skip
    assert result.returncode == 0, result.stderr
    return result.stdout


def _compose_services(*profiles: str) -> list[str]:
    return _compose_config("--services", *profiles).split()


@pytest.mark.skipif(DOCKER is None, reason="docker غير مثبت")
def test_compose_config_validates_with_the_local_model_profile():
    """``docker compose --profile local-model config`` بمتغيرات .env.example، بلا سحب صور."""
    assert "model-local" in _compose_services("local-model")
    assert "model-local" not in _compose_services()  # لا ينطلق افتراضياً


def test_web_image_builds_the_bundle_from_the_lockfile_and_serves_it_with_csp():
    """T-011: مرحلة node مثبتة تبني الحزمة بـ npm ci من القفل، و nginx يخدمها بـ CSP و try_files."""
    dockerfile = (ROOT / "docker/web.Dockerfile").read_text(encoding="utf-8")
    stages = re.findall(r"^FROM\s+(\S+)", dockerfile, re.M)
    assert stages[0].startswith("node:") and stages[-1].startswith("nginxinc/nginx-unprivileged:")
    assert "RUN npm ci" in dockerfile and "npm install" not in dockerfile
    assert "COPY --from=build /web/dist /usr/share/nginx/html" in dockerfile
    assert (ROOT / "web/package-lock.json").is_file()
    assert "ignore-scripts=true" in (ROOT / "web/.npmrc").read_text(encoding="utf-8").splitlines()
    nginx = (ROOT / "docker/web/default.conf.template").read_text(encoding="utf-8")
    assert "try_files $uri /index.html;" in nginx
    assert "proxy_pass http://api:${API_PORT}/;" in nginx
    csp = re.search(r'add_header Content-Security-Policy "([^"]+)" always;', nginx)
    assert csp is not None
    assert "script-src 'self';" in csp.group(1) and "unsafe" not in csp.group(1)
    assert "frame-ancestors 'none'" in csp.group(1)
    ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert {"web/node_modules", "web/dist"} <= set(ignore)


def test_web_shell_is_a_checked_setting_of_the_container():
    """T-430: الهيكل من WEB_SHELL بلا بناء: classic افتراضاً، وما عدا القيمتين يوقف الإقلاع."""
    dockerfile = (ROOT / "docker/web.Dockerfile").read_text(encoding="utf-8")
    nginx = (ROOT / "docker/web/default.conf.template").read_text(encoding="utf-8")
    check = (ROOT / "docker/web/05-web-shell.sh").read_text(encoding="utf-8")
    env = SERVICES["web"]["environment"]
    assert (
        env["WEB_SHELL"] == "${WEB_SHELL:-classic}" and "WEB_SHELL" in env["NGINX_ENVSUBST_FILTER"]
    )
    assert _env_example()["WEB_SHELL"][0] == "classic" and "ENV WEB_SHELL=classic" in dockerfile
    # يسبق 20-envsubst-on-templates.sh في الصورة، وبإذن تشغيل، وإلا تجاهله nginx بصمت
    assert "COPY --chmod=0555 docker/web/05-web-shell.sh /docker-entrypoint.d/" in dockerfile
    assert "    classic | diwan) ;;" in check and "exit 1" in check
    # ما يبحث عنه nginx هو سطر الصفحة نفسه
    line = re.search(r"sub_filter '([^']+)' '([^']+)';", nginx)
    assert line is not None
    page = (ROOT / "web/index.html").read_text(encoding="utf-8")
    assert page.count(line.group(1)) == 1
    assert line.group(2) == line.group(1).replace("classic", "${WEB_SHELL}")


def test_runtime_image_drops_the_installers_after_install():
    """Q-114 (T-026a): لا pip ولا setuptools ولا wheel في صورة api و worker، ولا عجلات ensurepip."""
    dockerfile = (ROOT / "docker/python.Dockerfile").read_text(encoding="utf-8")
    run = dockerfile[dockerfile.index("RUN pip install") : dockerfile.index("COPY app")]
    assert "pip uninstall -y pip setuptools wheel" in run
    assert "ensurepip/_bundled" in run
    assert run.index("pip install") < run.index("pip uninstall")
    after = dockerfile[dockerfile.index("COPY app") :]
    assert "pip" not in after  # لا تثبيت بعد الإزالة


def test_api_mounts_the_imported_files_store_for_org():
    """Q-239 (T-101-cont): /org يعمل في النشر لأن مخزن الملفات مجلد مسمّى مركّب في مسار
    MANSATI_FILES_DIR، والصورة تهيئ المسار بملكية مستخدم التشغيل."""
    api = SERVICES["api"]
    path = api["environment"]["MANSATI_FILES_DIR"]
    assert path == "/srv/files"
    assert api["volumes"][0] == f"files:{path}"
    assert api["read_only"] is True  # الجذر للقراءة فقط، والكتابة في المجلد المركّب وحده
    assert "files" in COMPOSE["volumes"]
    dockerfile = (ROOT / "docker/python.Dockerfile").read_text(encoding="utf-8")
    prepare = dockerfile.index(f"mkdir -p {path} && chown 10001 {path}")
    assert prepare < dockerfile.rindex("USER 10001")
    assert "MANSATI_FILES_DIR" not in str(SERVICES["worker"].get("environment"))


# --- عامل المصادر (T-410، الشريحة 3): على ما يحسبه Compose نفسه لا على نص الملف ---


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    if DOCKER is None:
        pytest.skip("docker غير مثبت")
    folder = tmp_path_factory.mktemp("source")
    found = json.loads(_compose_config("--format json", "sources", "local-model",
                                       SOURCE_DIR=str(folder)))  # fmt: skip
    return found["services"], found["networks"], folder


def _mounts(service):
    """{الهدف: (المصدر، للقراءة فقط)}."""
    return {v["target"]: (v["source"], v.get("read_only", False))
            for v in service.get("volumes") or []}  # fmt: skip


def test_the_source_worker_is_confined(rendered):
    services, _, _ = rendered
    worker = services["source-worker"]
    assert worker["user"] == "10001"
    assert worker["read_only"] is True
    assert worker["cap_drop"] == ["ALL"] and not worker.get("cap_add")
    assert worker["security_opt"] == ["no-new-privileges:true"]
    assert not {"privileged", "devices", "ports", "pid", "ipc", "network_mode"} & set(worker)
    assert 0 < int(worker["mem_limit"]) == int(worker["memswap_limit"]) <= 2 * 1024**3
    assert 0 < float(worker["cpus"]) <= 2 and 0 < worker["pids_limit"] <= 128
    [scratch] = worker["tmpfs"]
    target, options = scratch.split(":")
    assert target == "/tmp"  # noqa: S108 - داخل الحاوية
    assert {"noexec", "nosuid", "nodev"} < set(options.split(",")) and "size=" in options
    assert worker["healthcheck"]["test"] == ["CMD", "python", "-m", "app.source_worker", "--check"]


def test_the_source_worker_reads_the_folder_and_writes_the_store_only(rendered):
    services, _, folder = rendered
    mounts = _mounts(services["source-worker"])
    assert set(mounts) == {"/srv/files", "/srv/source-roots.toml", "/srv/sources"}
    assert mounts["/srv/files"] == ("files", False)
    assert mounts["/srv/source-roots.toml"][1] is True
    assert Path(mounts["/srv/sources"][0]) == folder and mounts["/srv/sources"][1] is True


def test_the_source_worker_shares_no_network_with_a_model(rendered):
    services, networks, _ = rendered
    [network] = services["source-worker"]["networks"]
    assert networks[network]["internal"] is True
    neighbours = {n for n, s in services.items() if network in (s.get("networks") or {})}
    assert neighbours == {"source-worker", "postgres", "opa"}
    env = services["source-worker"]["environment"]
    assert not [k for k in env if re.search("MODEL|LLM|ENDPOINT|AWS|OPENAI|ANTHROPIC", k)]
    assert "model" not in json.dumps(list(env.values())).lower()
    assert not [k for k in env if "OWNER" in k or "AUDIT_EXPORT" in k]
    assert [s["source"] for s in services["source-worker"]["secrets"]] == ["local_master"]


def test_who_else_gets_the_roots_file_the_files_or_the_folder(rendered):
    """api: ملف الجذور للقراءة، لا مجلد المصدر. والعامل الذي يستدعي النموذج: لا شيء منها."""
    services, _, folder = rendered
    api = _mounts(services["api"])
    assert set(api) == {"/srv/files", "/srv/source-roots.toml"}
    assert api["/srv/source-roots.toml"][1] is True
    assert services["api"]["environment"]["MANSATI_SOURCE_ROOTS_FILE"] == "/srv/source-roots.toml"
    assert not _mounts(services["worker"]) and not services["worker"].get("configs")
    assert not {"MANSATI_FILES_DIR", "MANSATI_SOURCE_ROOTS_FILE"} & set(
        services["worker"]["environment"])  # fmt: skip
    for name, service in services.items():
        if name != "source-worker":
            assert str(folder) not in json.dumps(service, ensure_ascii=False), name
            assert "/srv/sources" not in _mounts(service), name


@pytest.mark.skipif(DOCKER is None, reason="docker غير مثبت")
def test_without_a_source_folder_the_stack_is_as_before_and_the_worker_cannot_start():
    assert set(_compose_services()) == EXPECTED_SERVICES | {"migrate"}
    assert "source-worker" in _compose_services("sources")
    services = json.loads(_compose_config("--format json", "sources"))["services"]
    [folder] = [v for v in services["source-worker"]["volumes"] if v["target"] == "/srv/sources"]
    # لا مجلد افتراضياً: المسار تحت ملف عادي، فلا ينشئه Docker Desktop ولا غيره.
    assert Path(folder["source"]).parent.is_file()
    assert folder["bind"]["create_host_path"] is False


def test_the_placeholder_roots_file_allows_nothing_and_the_example_allows_the_mount():
    from app.integration.sources.roots import ROOTS_FILE_ENV

    default = _env_example()["SOURCE_ROOTS_FILE"][0]
    assert f"${{SOURCE_ROOTS_FILE:-{default}}}" in (ROOT / "compose.yaml").read_text("utf-8")
    assert _env_example()["SOURCE_DIR"][0] == ""

    def table(path):
        return tomllib.loads((ROOT / path).read_text(encoding="utf-8"))["roots"]

    assert table(default) == {}
    assert table("docker/source-roots.example.toml") == {"documents": {"path": "/srv/sources"}}
    assert SERVICES["api"]["environment"][ROOTS_FILE_ENV] == "/srv/source-roots.toml"

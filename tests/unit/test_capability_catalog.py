"""T-014a: كتالوج الباقات بيانات موقعة (C15، M51، DS-12.R014): التحليل الصارم، والتوقيع بنموذج ثقة
الرخصة (التلاعب، والمفتاح الخاطئ، والتطوير في الإنتاج)، وأداة التوقيع للتطوير."""

from __future__ import annotations

from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.commercial.api import sign
from app.policy.capability import devtool
from app.policy.capability.catalog import (
    CATALOG_TYPE,
    SIGNATURE_FILE_ENV,
    SIGNATURE_NAME,
    TIERS_DIR,
    CatalogInvalid,
    load_catalog,
    parse_catalog,
    read_files,
)
from tests.capability_helpers import CATALOG_KEY, copy_tiers, dev_env, sign_dir
from tests.licensing_helpers import write_production_key

NO_PROD = Path("/nonexistent/prod.pem")


@pytest.fixture
def tiers(tmp_path) -> Path:
    return copy_tiers(tmp_path / "tiers")


def _load(directory: Path, env=None, prod: Path = NO_PROD):
    return load_catalog(env or dev_env(), directory, production_key_path=prod)


def test_shipped_catalog_parses_with_m51_defaults():
    catalog = parse_catalog(read_files(TIERS_DIR))
    assert [t.tier for t in catalog.ordered()] == ["pilot", "core", "gov", "sovereign"]
    agents = {t: catalog.tiers[t].max_active_agents for t in ("core", "gov", "sovereign")}
    assert agents == {"core": 15, "gov": 50, "sovereign": None}
    assert catalog.version.startswith("sha256:") and len(catalog.version) == 71
    assert catalog.packs() == {"excellence", "iso", "bpr"}


def test_version_changes_with_any_edit(tiers):
    before = parse_catalog(read_files(tiers)).version
    path = tiers / "core.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("15", "16"), encoding="utf-8")
    after = parse_catalog(read_files(tiers))
    assert after.version != before and after.tiers["core"].max_active_agents == 16


@pytest.mark.parametrize(
    ("old", "new", "code"),
    [
        ("max_active_agents: 15", "max_active_agents: '15'", "invalid_tier"),
        ("max_active_agents: 15", "max_active_agents: true", "invalid_tier"),
        ("max_active_agents: 15", "max_active_agents: 0", "invalid_tier"),
        ("rank: 1", "rank: 1\nsurprise: 1", "invalid_tier"),
        ("tier: core", "tier: platinum", "invalid_tier"),
        ("tier: core", "tier: gov", "invalid_tier"),  # اسم الملف لا يطابق
        ("rank: 1", "rank: 2", "invalid_tier"),  # ترتيب مكرر مع gov
        ("rank: 1", "rank: 1\nrank: 1", "duplicate_key"),
        ("deployment: [shared_cloud]", "deployment: [moon]", "invalid_tier"),
        ("activations: [lean, on_demand]", "activations: [lean, lean]", "invalid_tier"),
        ("activations: [lean, on_demand]", "activations: [always, lean]", "invalid_tier"),  # مرادف
        ("activations: [lean, on_demand]", "activations: [sometimes]", "invalid_tier"),
        ("tier: core", "tier: [core", "malformed"),
        ("  - name: iso.draft", "  - name: excellence.draft", "invalid_tier"),
    ],
)
def test_invalid_tier_data_fails_closed(tiers, old, new, code):
    path = tiers / "core.yaml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(CatalogInvalid) as exc:
        parse_catalog(read_files(tiers))
    assert exc.value.code == code


def test_deprecated_always_reads_as_lean(tiers):
    """Q-129: ``always`` اسم مهجور يُقرأ ``lean``؛ الكتالوج لا يحمل ``always`` بعد القراءة."""
    path = tiers / "core.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("[lean, on_demand]", "[always, on_demand]"), encoding="utf-8")
    catalog = parse_catalog(read_files(tiers))
    activations = {a for f in catalog.tiers["core"].features for a in f.activations}
    assert "lean" in activations and "always" not in activations


def test_empty_catalog_is_refused():
    with pytest.raises(CatalogInvalid) as exc:
        parse_catalog({})
    assert exc.value.code == "empty"


# --- التوقيع ---


def test_signed_catalog_loads(tiers):
    sign_dir(tiers)
    assert _load(tiers).tiers["gov"].max_active_agents == 50


@pytest.mark.parametrize("change", ["edit", "extra", "missing"])
def test_tampering_is_detected(tiers, change):
    sign_dir(tiers)
    if change == "edit":
        path = tiers / "core.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace("15", "150"), encoding="utf-8")
    elif change == "extra":
        (tiers / "pilot.yaml").rename(tiers / "pilot2.yaml")
    else:
        (tiers / "sovereign.yaml").unlink()
    with pytest.raises(CatalogInvalid) as exc:
        _load(tiers)
    assert exc.value.code == "tampered"


def test_wrong_key_is_refused(tiers):
    sign_dir(tiers, Ed25519PrivateKey.generate())
    with pytest.raises(CatalogInvalid) as exc:
        _load(tiers)
    assert exc.value.code == "unknown_key"


def test_forged_signature_is_refused(tiers):
    path = sign_dir(tiers)
    head, body, sig = path.read_text(encoding="utf-8").split(".")
    path.write_text(f"{head}.{body}.{sig[:-4]}AAAA", encoding="utf-8")
    with pytest.raises(CatalogInvalid) as exc:
        _load(tiers)
    assert exc.value.code in {"bad_signature", "malformed"}


def test_a_license_token_is_not_a_catalog_signature(tiers):
    (tiers / SIGNATURE_NAME).write_text(sign(CATALOG_KEY, {"catalog": "tiers"}), encoding="utf-8")
    with pytest.raises(CatalogInvalid) as exc:
        _load(tiers)
    assert exc.value.code == "malformed"


def test_unexpected_payload_is_refused(tiers):
    token = sign(CATALOG_KEY, {"catalog": "other", "environment": "x", "files": {}}, CATALOG_TYPE)
    (tiers / SIGNATURE_NAME).write_text(token, encoding="utf-8")
    with pytest.raises(CatalogInvalid) as exc:
        _load(tiers)
    assert exc.value.code == "malformed"


def test_missing_signature_is_refused(tiers):
    with pytest.raises(CatalogInvalid) as exc:
        _load(tiers)
    assert exc.value.code == "missing"


def test_dev_key_is_refused_in_production(tiers):
    sign_dir(tiers)
    with pytest.raises(CatalogInvalid) as exc:
        _load(tiers, dev_env(environment="production"))
    assert exc.value.code == "key_config"


def test_production_needs_the_shipped_key(tiers):
    sign_dir(tiers)
    with pytest.raises(CatalogInvalid) as exc:
        _load(tiers, {"MANSATI_ENVIRONMENT": "production"})
    assert exc.value.code == "key_config"


def test_development_signed_catalog_is_refused_in_production(tiers, tmp_path):
    prod = write_production_key(CATALOG_KEY, tmp_path / "prod.pem")
    sign_dir(tiers, CATALOG_KEY, "development")
    with pytest.raises(CatalogInvalid) as exc:
        _load(tiers, {"MANSATI_ENVIRONMENT": "production"}, prod)
    assert exc.value.code == "development_catalog"


def test_production_signed_catalog_loads_in_production(tiers, tmp_path):
    prod = write_production_key(CATALOG_KEY, tmp_path / "prod.pem")
    sign_dir(tiers, CATALOG_KEY, "production")
    assert _load(tiers, {"MANSATI_ENVIRONMENT": "production"}, prod).tiers["core"]


def test_signature_file_override(tiers, tmp_path):
    elsewhere = tmp_path / "elsewhere.sig"
    sign_dir(tiers).rename(elsewhere)
    assert _load(tiers, dev_env() | {SIGNATURE_FILE_ENV: str(elsewhere)}).version
    prod = write_production_key(CATALOG_KEY, tmp_path / "prod.pem")
    env = {"MANSATI_ENVIRONMENT": "production", SIGNATURE_FILE_ENV: str(elsewhere)}
    with pytest.raises(CatalogInvalid) as exc:
        _load(tiers, env, prod)
    assert exc.value.code == "key_config"


# --- أداة التطوير ---


def test_devtool_signs_in_development(tiers, capsys):
    env = {"MANSATI_ENVIRONMENT": "development"}
    assert devtool.main(["--tiers", str(tiers)], env) == 0
    out = capsys.readouterr().out
    public = out.strip().splitlines()[-1].split("=", 1)[1]
    loaded = load_catalog(
        {"MANSATI_ENVIRONMENT": "development", "MANSATI_TIER_CATALOG_DEV_PUBLIC_KEY": public},
        tiers,
        production_key_path=NO_PROD,
    )
    assert loaded.tiers["sovereign"].max_active_agents is None


def test_devtool_refuses_outside_development(tiers, capsys):
    assert devtool.main(["--tiers", str(tiers)], {"MANSATI_ENVIRONMENT": "production"}) == 1
    assert not (tiers / SIGNATURE_NAME).exists()


def test_devtool_refuses_an_invalid_catalog(tiers, tmp_path, capsys):
    (tiers / "core.yaml").write_text("tier: core\n", encoding="utf-8")
    out = tmp_path / "x.sig"
    assert (
        devtool.main(["--tiers", str(tiers), "--out", str(out)], {"MANSATI_ENVIRONMENT": "test"})
        == 1
    )
    assert not out.exists() and "لم يُوقَّع" in capsys.readouterr().err

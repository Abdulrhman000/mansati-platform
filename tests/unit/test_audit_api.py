"""T-020 بلا قاعدة: مصفوفة صلاحيات واجهات التدقيق (الدور × حالة الرخصة)، والحجب من العقد، والتصدير
الموقع والتحقق منه دون اتصال (التلاعب، والنوع الخاطئ، والمفتاح غير الموثوق)، والإعدادات."""

from __future__ import annotations

import hashlib
import itertools
import json
import uuid
from datetime import UTC, datetime

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.audit import export as ex
from app.audit import query, routes
from app.audit.chain import GENESIS_HASH, canonical_json, event_hash
from app.audit.settings import AuditApiSettings
from app.commercial.api import LicenseState, sign
from app.identity import web
from app.main import create_app
from app.policy.api import Grant, Resource, Role, Scope, ScopeKind, Subject, authorize
from app.shared.config import load_defaults

TENANT = uuid.uuid4()
NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
AUDIT_ACTIONS = ("audit.read", "audit.personal.read", "audit.verify", "audit.export")
ALLOWED_ROLES = {
    "audit.read": {Role.SYSTEM_ADMIN, Role.REVIEWER},
    "audit.personal.read": {Role.SYSTEM_ADMIN},
    "audit.verify": {Role.SYSTEM_ADMIN},
    "audit.export": {Role.SYSTEM_ADMIN},
}
OPEN_STATES = {LicenseState.ACTIVE, LicenseState.GRACE, LicenseState.EXPIRED,
               LicenseState.CLOCK_ROLLBACK}  # fmt: skip


def _subject(role: Role | None, state: LicenseState | None, scope: Scope | None = None) -> Subject:
    grants = (
        frozenset() if role is None else frozenset({Grant(role, scope or Scope(ScopeKind.TENANT))})
    )
    return Subject(uuid.uuid4(), TENANT, grants, state)


# --- المصفوفة: الدور × حالة الرخصة × الإجراء ---


@pytest.mark.parametrize(
    ("role", "state", "action"),
    list(itertools.product([*Role, None], [*LicenseState, None], AUDIT_ACTIONS)),
)
def test_audit_permission_matrix(role, state, action):
    decision = authorize(_subject(role, state), action, Resource("audit_log", TENANT, str(TENANT)))
    assert decision.allowed is (role in ALLOWED_ROLES[action] and state in OPEN_STATES)


def test_criterion_scoped_reviewer_and_other_tenant_are_denied():
    resource = Resource("audit_log", TENANT, str(TENANT))
    scoped = _subject(Role.REVIEWER, LicenseState.ACTIVE, Scope(ScopeKind.CRITERION, "1.2"))
    assert not authorize(scoped, "audit.read", resource).allowed
    admin = _subject(Role.SYSTEM_ADMIN, LicenseState.ACTIVE)
    other = Resource("audit_log", uuid.uuid4(), "x")
    assert not any(authorize(admin, a, other).allowed for a in AUDIT_ACTIONS)


class States:
    def __init__(self, state):
        self.state = state

    def state_for(self, tenant_id):
        return self.state


class NoConn:
    """اتصال لا يُستعمل: الرفض يسبق أي قراءة."""


def _http(subject: Subject, state) -> TestClient:
    app = create_app()
    app.state.licensing = States(state)
    app.dependency_overrides[web.current_subject] = lambda: subject
    app.dependency_overrides[web.connection] = lambda: iter([NoConn()])
    return TestClient(app, base_url="https://testserver")


CALLS = {
    "audit.read": ("GET", "/audit"),
    "audit.verify": ("POST", "/audit/verify"),
    "audit.export": ("GET", "/audit/export"),
}


@pytest.mark.parametrize(
    ("role", "state", "action"),
    [(r, s, a) for r, s, a in itertools.product([*Role, None], list(LicenseState), CALLS)
     if not (r in ALLOWED_ROLES[a] and s in OPEN_STATES)],
)  # fmt: skip
def test_routes_deny_before_touching_the_database(role, state, action):
    method, url = CALLS[action]
    response = _http(_subject(role, None), state).request(method, url)
    assert response.status_code == 403
    if role in ALLOWED_ROLES[action]:
        assert response.json()["detail"]["code"] == f"license_{state.value}"
    else:
        assert response.json()["detail"] == "غير مصرح"


def test_export_without_a_signing_key_is_503_not_a_silent_fallback(monkeypatch):
    monkeypatch.delenv(ex.KEY_FILE_ENV, raising=False)
    response = _http(_subject(Role.SYSTEM_ADMIN, None), LicenseState.ACTIVE).get("/audit/export")
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "export_key_missing"


# --- الحجب من العقد ---


def test_masked_paths_come_from_contract_sensitivity():
    assert set(query.masked_paths()) == {("actor", "id"), ("actor", "ip"), ("actor", "agent_id")}


def test_mask_event_hides_personal_fields_and_keeps_the_rest():
    event = {"seq": 1, "actor": {"type": "user", "id": "u-1", "ip": "10.0.0.1"}, "details": {}}
    masked = query.mask_event(event)
    assert masked["actor"] == {"type": "user", "id": query.MASK, "ip": query.MASK}
    assert event["actor"]["id"] == "u-1"  # لا يمس الأصل
    assert query.mask_event({"seq": 2, "actor": {"type": "system", "id": "x", "ip": None}})[
        "actor"]["ip"] is None  # fmt: skip


# --- التصدير الموقع ---

KEY = Ed25519PrivateKey.generate()
SIGNER = ex.ExportSigner(KEY)


def _events(count: int, tenant=TENANT) -> list[dict]:
    prev, out = GENESIS_HASH, []
    for seq in range(1, count + 1):
        event = {"seq": seq, "id": str(uuid.UUID(int=seq)), "tenant_id": str(tenant),
                 "occurred_at": "2026-12-10T09:00:00.000000Z",
                 "actor": {"type": "user", "id": "u-1"}, "action": "user.created",
                 "resource": {"type": "user", "id": None}, "outcome": "success",
                 "details": {"n": seq, "ملاحظة": "نص"}, "prev_hash": prev}  # fmt: skip
        event["hash"] = prev = event_hash(event)
        out.append(event)
    return out


def _export(events, *, from_seq=1, to_seq=None, prev=GENESIS_HASH, head=None, signer=SIGNER):
    to_seq = to_seq or events[-1]["seq"]
    head = head or (events[-1]["seq"], events[-1]["hash"])
    return b"".join(
        ex.stream(
            events,
            signer=signer,
            tenant_id=TENANT,
            from_seq=from_seq,
            to_seq=to_seq,
            prev_hash=prev,
            head=head,
            exported_at=NOW,
        )
    )


def test_export_round_trip_verifies_offline_and_is_deterministic():
    events = _events(4)
    data = _export(events)
    report = ex.verify_export(data, [KEY.public_key()])
    assert report.count == 4 and report.kid == SIGNER.kid
    m = report.manifest
    assert (m["from_seq"], m["to_seq"], m["first_hash"], m["last_hash"]) == (
        1, 4, events[0]["hash"], events[-1]["hash"])  # fmt: skip
    assert m["head"] == {"seq": 4, "hash": events[-1]["hash"]}
    assert m["exported_at"] == "2026-12-10T09:00:00.000000Z"
    assert data.split(b"\n")[:4] == [canonical_json(e) for e in events]
    assert _export(events).split(b"\n")[:4] == data.split(b"\n")[:4]


def test_a_later_segment_links_to_the_previous_one_by_prev_hash():
    events = _events(5)
    data = _export(events[2:], from_seq=3, prev=events[1]["hash"])
    assert ex.verify_export(data, [KEY.public_key()]).count == 3
    with pytest.raises(ex.ExportInvalid) as info:
        ex.verify_export(_export(events[2:], from_seq=3, prev=GENESIS_HASH), [KEY.public_key()])
    assert info.value.code == "prev_hash"


def test_on_complete_runs_before_the_manifest_and_failure_withholds_it():
    seen = []
    data = b"".join(ex.stream(_events(1), signer=SIGNER, tenant_id=TENANT, from_seq=1, to_seq=1,
                              prev_hash=GENESIS_HASH, head=None, exported_at=NOW,
                              on_complete=seen.append))  # fmt: skip
    assert seen[0]["count"] == 1 and b"manifest" in data

    def boom(_):
        raise RuntimeError("audit down")

    gen = ex.stream(
        _events(1),
        signer=SIGNER,
        tenant_id=TENANT,
        from_seq=1,
        to_seq=1,
        prev_hash=GENESIS_HASH,
        head=None,
        exported_at=NOW,
        on_complete=boom,
    )
    assert next(gen)
    with pytest.raises(RuntimeError):
        next(gen)


def _tamper_line(data: bytes, index: int, change) -> bytes:
    lines = data.split(b"\n")
    event = json.loads(lines[index])
    change(event)
    lines[index] = canonical_json(event)
    return b"\n".join(lines)


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (lambda d: _tamper_line(d, 1, lambda e: e["details"].update(n=99)), "hash"),
        (lambda d: _tamper_line(d, 1, lambda e: e.update(prev_hash="a" * 64)), "prev_hash"),
        (lambda d: b"\n".join(d.split(b"\n")[:1] + d.split(b"\n")[2:]), "gap"),
        (lambda d: d.replace(b'"n":1', b'"n": 1', 1), "not_canonical"),
        (lambda d: d.split(b"\n", 1)[1], "gap"),
        (lambda d: d[:-1], "malformed"),
        (lambda d: d.rsplit(b"\n", 2)[0] + b'\n{"x":1}\n', "malformed"),
        (lambda d: b"not json\n" + d, "malformed"),
    ],
)
def test_tampered_exports_fail_with_the_exact_reason(mutate, code):
    with pytest.raises(ex.ExportInvalid) as info:
        ex.verify_export(mutate(_export(_events(3))), [KEY.public_key()])
    assert info.value.code == code


def test_recomputed_chain_still_fails_on_the_signed_digest():
    events = _events(3)
    forged = _events(3)
    forged[1]["details"]["n"] = 42
    prev = forged[0]["hash"]
    for e in forged[1:]:
        e["prev_hash"] = prev
        e["hash"] = prev = event_hash({k: v for k, v in e.items() if k != "hash"})
    lines = _export(events).split(b"\n")
    tampered = b"\n".join([canonical_json(e) for e in forged] + lines[3:])
    with pytest.raises(ex.ExportInvalid) as info:
        ex.verify_export(tampered, [KEY.public_key()])
    assert info.value.code == "manifest_mismatch"


def _manifest_line(payload: dict, typ: str = ex.EXPORT_TYPE, key=KEY) -> bytes:
    return canonical_json({"manifest": sign(key, payload, typ)}) + b"\n"


def test_wrong_typ_unknown_key_and_bad_manifest_fields_are_refused():
    data = _export(_events(2))
    body = b"".join(line + b"\n" for line in data.split(b"\n")[:2])
    manifest = ex.verify_export(data, [KEY.public_key()]).manifest
    cases = {
        "signature_malformed": _manifest_line(manifest, "mansati-license+jwt"),
        "signature_unknown_key": _manifest_line(manifest, key=Ed25519PrivateKey.generate()),
        "format": _manifest_line(manifest | {"format_version": 2}),
        "manifest_mismatch": _manifest_line(manifest | {"to_seq": 9}),
        "head": _manifest_line(manifest | {"head": {"seq": 2, "hash": "b" * 64}}),
    }
    for code, trailer in cases.items():
        with pytest.raises(ex.ExportInvalid) as info:
            ex.verify_export(body + trailer, [KEY.public_key()])
        assert info.value.code == code, code
    shifted = manifest | {"from_seq": 1, "prev_hash": "c" * 64}
    with pytest.raises(ex.ExportInvalid) as info:
        ex.verify_export(body + _manifest_line(shifted), [KEY.public_key()])
    assert info.value.code == "prev_hash"


def test_licence_token_cannot_pass_as_an_export_manifest():
    licence = sign(KEY, {"tenant_id": str(TENANT)})
    with pytest.raises(ex.ExportInvalid) as info:
        ex.verify_export(canonical_json({"manifest": licence}) + b"\n", [KEY.public_key()])
    assert info.value.code == "signature_malformed"


def test_empty_range_manifest_verifies():
    data = b"".join(ex.stream([], signer=SIGNER, tenant_id=TENANT, from_seq=1, to_seq=0,
                              prev_hash=GENESIS_HASH, head=None, exported_at=NOW))  # fmt: skip
    report = ex.verify_export(data, [KEY.public_key()])
    assert report.count == 0
    assert report.manifest["events_sha256"] == hashlib.sha256(b"").hexdigest()


def test_signer_from_env(tmp_path):
    with pytest.raises(ex.ExportKeyMissing):
        ex.ExportSigner.from_env({})
    with pytest.raises(ex.ExportKeyMissing):
        ex.ExportSigner.from_env({ex.KEY_FILE_ENV: str(tmp_path / "missing.pem")})
    garbage = tmp_path / "x.pem"
    garbage.write_bytes(b"not a pem key")
    with pytest.raises(ex.ExportKeyMissing):
        ex.ExportSigner.from_env({ex.KEY_FILE_ENV: str(garbage)})
    good = tmp_path / "k.pem"
    good.write_bytes(
        KEY.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    assert ex.ExportSigner.from_env({ex.KEY_FILE_ENV: str(good)}).kid == SIGNER.kid


def test_offline_cli(tmp_path, capsys):
    data = tmp_path / "audit.jsonl"
    data.write_bytes(_export(_events(2)))
    pub = tmp_path / "pub.pem"
    pub.write_bytes(
        KEY.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    assert ex.main([str(data), str(pub)]) == 0
    assert "ثبت التصدير" in capsys.readouterr().out
    data.write_bytes(_export(_events(2)).replace(b'"n":1', b'"n":7'))
    assert ex.main([str(data), str(pub)]) == 1
    assert ex.main([]) == 2


# --- الإعدادات ---


def test_settings_load_from_defaults_and_validate():
    settings = AuditApiSettings.from_defaults(load_defaults())
    assert settings.page_default <= settings.page_max
    with pytest.raises(ValueError):
        AuditApiSettings(0, 1, 1, 1, 1)
    with pytest.raises(ValueError):
        AuditApiSettings(1, 1, 1, 0, 1)
    with pytest.raises(ValueError):
        AuditApiSettings(5, 1, 1, 1, 1)


def test_export_action_falls_back_until_the_contract_lists_audit_exported():
    expected = "audit.exported" if routes.audit_wired("audit.exported") else "export.generated"
    assert routes.export_action() == expected
    assert routes.audit_wired("audit.verified")


def test_non_ed25519_keys_are_refused(tmp_path):
    other = ec.generate_private_key(ec.SECP256R1())
    private = tmp_path / "ec.pem"
    private.write_bytes(
        other.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    with pytest.raises(ex.ExportKeyMissing):
        ex.ExportSigner.from_env({ex.KEY_FILE_ENV: str(private)})
    public = tmp_path / "ec.pub"
    public.write_bytes(
        other.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    with pytest.raises(ValueError):
        ex.load_public_key(public)


# --- Q-198 (T-026a): القراءة غير المقنّعة تُدقَّق؛ الكاتب مُستبدل دائماً في الوحدة ---


def _personal_read(monkeypatch, wired, items, flt=None):
    written = []
    monkeypatch.setattr(routes, "audit_wired", lambda action: wired)
    monkeypatch.setattr(routes, "append", lambda conn, **kw: written.append(kw))
    subject = Subject(uuid.uuid4(), TENANT, frozenset({Grant(Role.SYSTEM_ADMIN)}),
                      LicenseState.ACTIVE)  # fmt: skip
    done = routes.record_personal_read(object(), subject, "203.0.113.9", items,
                                       flt or routes.AuditFilter())  # fmt: skip
    return done, written, subject


def test_unmasked_read_is_audited_with_range_and_filter_names_only(monkeypatch):
    flt = routes.AuditFilter(actor_id="secret-user", action="auth.login_failed")
    done, written, subject = _personal_read(monkeypatch, True, [{"seq": 7}, {"seq": 4}], flt)
    assert done and len(written) == 1
    entry = written[0]
    assert (entry["action"], entry["resource_type"], entry["resource_id"]) == (
        "audit.personal_read", "audit_log", str(TENANT))  # fmt: skip
    assert entry["actor"].id == str(subject.user_id) and entry["actor"].ip == "203.0.113.9"
    assert entry["details"] == {"count": 2, "first_seq": 4, "last_seq": 7,
                                "filters": ["action", "actor_id"]}  # fmt: skip
    assert "secret-user" not in repr(entry["details"])


def test_empty_page_or_unwired_action_writes_nothing(monkeypatch):
    assert _personal_read(monkeypatch, True, [])[:2] == (False, [])
    assert _personal_read(monkeypatch, False, [{"seq": 1}])[:2] == (False, [])
    assert routes.audit_wired(routes.PERSONAL_READ_ACTION) is False  # المقترح خارج العقد 1.14.0

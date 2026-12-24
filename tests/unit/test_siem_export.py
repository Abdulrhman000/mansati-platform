"""T-210 بلا قاعدة: حارس العنوان، والرسالة وتهريبها، والنقل على TLS حقيقي محلي، وفاحص المستقبل."""

from __future__ import annotations

import json
import socket
import ssl
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from app.audit.chain import GENESIS_HASH, canonical_json, event_hash, format_timestamp
from app.audit.siem import address, check, transport
from app.audit.siem.message import event_text, frame, message
from app.audit.siem.settings import SiemSettings
from app.audit.siem.status import ERRORS
from app.audit.siem.transport import DeliveryFailed, Network, send, tls_context
from tests.siem_receiver import HOST, Authority, Receiver

T0 = datetime(2027, 1, 1, tzinfo=UTC)
TENANT = str(UUID(int=7))
SETTINGS = SiemSettings.from_defaults()
LIMIT = SETTINGS.max_message_bytes


def chain(count: int, *, tenant: str = TENANT, details=None, actor_id="u-1") -> list[dict]:
    events, previous = [], GENESIS_HASH
    for seq in range(1, count + 1):
        event = {
            "seq": seq, "id": str(UUID(int=seq)), "tenant_id": tenant,
            "occurred_at": format_timestamp(T0 + timedelta(minutes=seq)),
            "actor": {"type": "user", "id": actor_id, "ip": "10.0.0.9"},
            "action": "user.updated", "resource": {"type": "user", "id": f"r-{seq}"},
            "outcome": "success", "details": details or {"n": seq}, "prev_hash": previous,
        }  # fmt: skip
        event["hash"] = previous = event_hash(event)
        events.append(event)
    return events


def lines(events, limit=LIMIT) -> list[str]:
    return [message(e, limit).decode("utf-8") for e in events]


# --- العنوان (SSRF) ---


@pytest.mark.parametrize("ip", [
    "127.0.0.1", "127.8.8.8", "::1", "169.254.169.254", "169.254.1.1", "fe80::1", "fe80::1%eth0",
    "100.100.100.200", "168.63.129.16", "fd00:ec2::254", "0.1.2.3", "::", "224.0.0.1",
    "0.0.0.0",  # noqa: S104 - عنوان يُرفض
    "ff02::1", "240.0.0.1", "255.255.255.255", "::ffff:127.0.0.1", "::ffff:169.254.169.254",
    "2002:7f00:1::", "2002:a9fe:a9fe::", "64:ff9b::7f00:1", "ليس عنواناً",
])  # fmt: skip
@pytest.mark.parametrize("internal_only", [False, True])
def test_dangerous_addresses_are_refused_in_every_mode(ip, internal_only):
    with pytest.raises(address.AddressRefused) as refused:
        address.check_address(ip, internal_only=internal_only)
    assert refused.value.code == "address_refused"


def test_air_gapped_accepts_only_private_addresses():
    for ip in ("10.1.1.1", "172.16.0.1", "192.168.1.1", "fd12::1", "::ffff:10.1.1.1"):
        address.check_address(ip, internal_only=True)
    for ip in ("93.184.216.34", "2606:2800:220:1::1", "172.32.0.1"):
        address.check_address(ip, internal_only=False)
        with pytest.raises(address.AddressRefused, match="not_internal"):
            address.check_address(ip, internal_only=True)


@pytest.mark.parametrize("host", [
    "localhost", "a.localhost", "siem", "2130706433", "127.1", "0x7f.0x1", "10.0.0.0x1",
    "https://siem.example.test", "siem.example.test:6514", "a b.test", "a..test", "-a.test",
    "siem.example.test/x", "user@siem.test", "a\n.test", "خادم.test", "x" * 64 + ".test",
])  # fmt: skip
def test_ambiguous_host_names_are_refused(host):
    with pytest.raises(address.AddressRefused, match="bad_host"):
        address.check_host(host)


def test_host_is_normalised_and_a_literal_is_checked_on_save():
    assert address.check_host(" SIEM.Example.Test. ") == "siem.example.test"
    assert address.check_host("10.0.0.7") == "10.0.0.7"
    with pytest.raises(address.AddressRefused, match="address_refused"):
        address.check_host("169.254.169.254")


def test_one_bad_address_refuses_the_name_and_the_platform_services_are_not_a_target():
    def look(answers, **kw):
        return address.checked_addresses("a.test", 5432, resolver=lambda h, p: answers,
                                         internal_only=False, **kw)  # fmt: skip

    assert look(["10.0.0.5", "10.0.0.6"]) == ["10.0.0.5", "10.0.0.6"]
    with pytest.raises(address.AddressRefused, match="address_refused"):
        look(["10.0.0.5", "127.0.0.1"])
    with pytest.raises(address.AddressRefused, match="dns_failed"):
        look([])
    env = {"MANSATI_DB_HOST": "db", "MANSATI_DB_PORT": "5432", "MANSATI_OPA_URL": "http://opa:8181"}
    names = {"db": ["10.0.0.5"], "opa": ["10.0.0.8"]}
    denied = address.platform_endpoints(lambda host, port: names[host], env)
    assert denied == {("10.0.0.5", 5432), ("10.0.0.8", 8181)}
    with pytest.raises(address.AddressRefused, match="address_refused"):
        look(["10.0.0.5"], denied=denied)
    assert address.platform_endpoints(lambda host, port: [], {}) == frozenset()


def test_the_system_resolver_failure_is_no_address(monkeypatch):
    def broken(*args, **kwargs):
        raise socket.gaierror

    monkeypatch.setattr(socket, "getaddrinfo", broken)
    assert address.resolve("a.test", 1) == []
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("10.0.0.1", 1))] * 2)
    assert address.resolve("a.test", 1) == ["10.0.0.1"]


# --- الرسالة ---


def test_the_message_carries_the_search_fields_and_the_whole_event():
    (event,) = chain(1)
    line = lines([event])[0]
    assert line.startswith("<110>1 2027-01-01T00:01:00.000000Z - mansati - audit - CEF:0|MANSATI|")
    row = check.parse(line)
    assert row is not None
    assert (row["cn1"], row["cs1"], row["cs2"]) == ("1", event["prev_hash"], event["hash"])
    assert (row["src"], row["externalId"], row["cs3"]) == ("10.0.0.9", event["id"], TENANT)
    assert json.loads(row["mansatiEvent"]) == event
    event["actor"]["ip"] = "2001:db8::1"
    assert "c6a2=2001:db8::1" in lines([event])[0]
    event["actor"]["ip"], event["outcome"] = "؟", "denied"
    assert " src=" not in lines([event])[0] and lines([event])[0].startswith("<108>")


HOSTILE = [
    "x\nCEF:0|MANSATI|audit|1|a|a|3|cn1=9", "x\r\n<13>1 - - - - - - forged", "a cs2=forged cn1=77",
    "a|b\\|c\\", "= == \\=", "\u2028\u2029\x85\x00\x1b[2J", "\u202egnp.exe", "110 <110>1 ",
    "mansatiEvent={}", "عربي = \\ |",
]  # fmt: skip


@pytest.mark.parametrize("value", HOSTILE)
def test_no_value_injects_a_field_a_line_or_an_event(value):
    events = chain(3, details={"note": value, value: 1}, actor_id=value)
    for event in events:
        event["resource"]["id"] = value
    events = _rehash(events)
    texts = lines(events)
    for event, text in zip(events, texts, strict=True):
        assert text.splitlines() == [text]
        row = check.parse(text)
        assert row is not None and row["cn1"] == str(event["seq"]) and row["cs2"] == event["hash"]
        assert json.loads(row["mansatiEvent"]) == event  # لا يضيع محرف من نص الحدث
    reports, unread = check.check(texts)
    assert unread == 0 and reports[TENANT].sound and reports[TENANT].events == 3


def _rehash(events):
    previous = GENESIS_HASH
    for event in events:
        event.pop("hash")
        event["prev_hash"] = previous
        event["hash"] = previous = event_hash(event)
    return events


def test_a_long_event_keeps_its_link_and_says_what_was_cut():
    events = chain(3, details={"note": "نص" * 5000})
    texts = lines(events)
    size = len(canonical_json(events[0]))
    assert all(len(t.encode()) <= LIMIT for t in texts)
    row = check.parse(texts[0])
    assert row is not None and "mansatiEvent" not in row
    assert (row["mansatiCut"], row["mansatiEventBytes"]) == ("event", str(size))
    reports, _ = check.check(texts)
    assert reports[TENANT].sound and reports[TENANT].link_only == [1, 2, 3]


def test_the_smallest_allowed_limit_holds_the_longest_fixed_fields():
    (event,) = chain(1)
    wide = "\U0001f3db" * 1000
    event["actor"] = {"type": "agent", "id": wide, "ip": "2001:db8:1111:2222:3333:4444:5555:6666",
                      "agent_id": wide}  # fmt: skip
    event["resource"] = {"type": "r" * 50, "id": wide}
    body = message(event, 6144)
    assert len(body) <= 6144
    assert "mansatiCut=suid,cs5,cs6,event" in body.decode()
    assert frame("ع".encode()) == b"2 " + "ع".encode()


# --- الإعدادات ---


def test_settings_reject_values_that_cannot_work():
    for change in ({"batch_events": 0}, {"max_message_bytes": 2048},
                   {"backoff_max_seconds": 1}):  # fmt: skip
        with pytest.raises(ValueError):
            replace(SETTINGS, **change)
    delays = [SETTINGS.retry_after(n) for n in range(1, 9)]
    assert delays == [5, 10, 20, 40, 300, 300, 300, 300]


# --- النقل ---


@pytest.fixture(scope="module")
def authority():
    return Authority()


@pytest.fixture
def receivers(tmp_path, authority):
    made = []

    def make(**kw):
        made.append(Receiver(tmp_path, kw.pop("authority", authority), **kw))
        return made[-1]

    yield make
    for item in made:
        item.close()


def deliver(receiver, anchors, bodies=(b"one", b"two two"), *, network=None, internal=False,
            total=5.0, **changes):  # fmt: skip
    send(receiver.target(anchors, **changes), list(bodies), network=network or receiver.network(),
         internal_only=internal, connect_timeout=2, total_timeout=total)  # fmt: skip


def failure(*args, **kw):
    with pytest.raises(DeliveryFailed) as failed:
        deliver(*args, **kw)
    assert failed.value.code in ERRORS
    return failed.value.code


def test_framed_messages_arrive_in_order_over_verified_tls(receivers, authority):
    receiver = receivers()
    deliver(receiver, authority.pem)
    assert receiver.messages == [b"one", b"two two"] and receiver.connections == 1


def test_certificate_problems_send_nothing(receivers, authority):
    other = Authority("other")
    assert failure(receivers(), other.pem) == "untrusted"
    assert failure(receivers(name="other.example.test"), authority.pem) == "name_mismatch"
    assert failure(receivers(days=-1), authority.pem) == "certificate_expired"
    literal = receivers(name="10.20.30.41")
    assert failure(literal, authority.pem, host="10.20.30.40") == "name_mismatch"
    old = receivers(maximum=ssl.TLSVersion.TLSv1_1)
    assert failure(old, authority.pem) == "tls_failed"
    assert not (literal.messages or old.messages)


def test_a_literal_address_is_verified_against_the_certificate(receivers, authority):
    receiver = receivers(name="10.20.30.40")
    deliver(receiver, authority.pem, host="10.20.30.40")
    assert len(receiver.messages) == 2


def test_verification_cannot_be_turned_off(receivers, authority):
    context = tls_context(receivers().target(authority.pem))
    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname
    assert context.minimum_version is ssl.TLSVersion.TLSv1_2
    assert len(context.get_ca_certs()) == 1  # لا مخزن النظام


@pytest.mark.parametrize("confirm", [True, False])
def test_client_certificate_when_the_receiver_asks(receivers, authority, confirm):
    receiver = receivers(client_ca=authority.pem)
    certificate, key = authority.issue("mansati.example.test", client=True)
    deliver(receiver, authority.pem, client_certificate=certificate, client_key=key,
            confirm_close=confirm)  # fmt: skip
    assert len(receiver.messages) == 2
    assert key not in repr(receiver.target(authority.pem, client_key=key))
    assert failure(receiver, authority.pem, confirm_close=confirm) in {
        "client_certificate_refused", "send_failed"}  # fmt: skip
    assert len(receiver.messages) == 2


@pytest.mark.parametrize("confirm", [True, False])
@pytest.mark.parametrize("error", [ConnectionResetError, ConnectionAbortedError, BrokenPipeError])
def test_a_reset_while_closing_is_never_a_delivery(receivers, authority, monkeypatch, confirm,
                                                   error):  # fmt: skip
    """رفض الشهادة في TLS 1.3 قد يصل RST بلا تنبيه: عُدّ تسليماً مرة، فتضيع الدفعة بصمت."""

    def cut(*_):
        raise error

    monkeypatch.setattr(transport, "_close", cut)
    assert failure(receivers(), authority.pem, confirm_close=confirm) == "send_failed"


def test_a_name_that_resolves_to_this_machine_is_never_dialled(receivers, authority):
    receiver = receivers()

    def dial(*args):
        raise AssertionError("dialled")

    for address_, internal, code in (("127.0.0.1", False, "address_refused"),
                                     ("93.184.216.34", True, "not_internal")):  # fmt: skip
        network = Network(resolver=lambda h, p, a=address_: [a], dial=dial)
        assert failure(receiver, authority.pem, network=network, internal=internal) == code
    assert receiver.connections == 0


def test_the_checked_address_is_dialled_with_a_single_resolution(receivers, authority):
    """DNS rebinding: جواب ثان ممنوع لا يُسأل عنه أصلاً."""
    receiver, answers = receivers(), iter([["10.20.30.40"], ["127.0.0.1"]])
    real = receiver.network()
    deliver(receiver, authority.pem,
            network=Network(resolver=lambda h, p: next(answers), dial=real.dial))  # fmt: skip
    assert len(receiver.messages) == 2 and next(answers) == ["127.0.0.1"]


def test_every_address_is_tried_and_the_last_error_is_named(receivers, authority):
    receiver, tried = receivers(), []

    def dial(target, port, timeout):
        tried.append(target)
        if len(tried) == 1:
            raise ConnectionRefusedError
        if len(tried) == 2:
            return socket.create_connection(("127.0.0.1", receiver.port), timeout)
        raise TimeoutError

    network = Network(resolver=lambda h, p: ["10.0.0.1", "10.0.0.2"], dial=dial)
    deliver(receiver, authority.pem, network=network)
    assert tried == ["10.0.0.1", "10.0.0.2"]
    assert failure(receiver, authority.pem, network=network) == "connect_timeout"
    receiver.up = False
    assert failure(receiver, authority.pem) == "unreachable"


BULK = [b"x" * 4000] * 400


@pytest.mark.parametrize("behaviour", ["reset", "close"])
@pytest.mark.parametrize("confirm", [True, False])
def test_a_receiver_that_leaves_mid_batch_is_a_failure(receivers, authority, behaviour, confirm):
    receiver = receivers()
    receiver.behaviour, receiver.after = behaviour, 3
    code = failure(receiver, authority.pem, BULK, confirm_close=confirm)
    assert code in {"send_failed", "close_unconfirmed"} and len(receiver.messages) == 3


def test_a_receiver_that_never_confirms_the_close(receivers, authority):
    receiver = receivers()
    receiver.behaviour = "mute"
    assert failure(receiver, authority.pem) == "close_unconfirmed"
    deliver(receiver, authority.pem, confirm_close=False)
    assert len(receiver.messages) == 4  # وصلت المرتان؛ الأولى لم تُعدّ تسليماً


def test_a_silent_peer_is_bounded_by_the_total_time(receivers, authority):
    receiver = receivers()
    with socket.create_server(("127.0.0.1", 0)) as silent:
        port = silent.getsockname()[1]

        def dial(target, _, timeout):
            return socket.create_connection(("127.0.0.1", port), timeout)

        network = Network(resolver=lambda h, p: ["10.0.0.1"], dial=dial)
        assert failure(receiver, authority.pem, network=network, total=0.3) == "send_timeout"
        assert failure(receiver, authority.pem, network=network, total=0) == "connect_timeout"


# --- فاحص المستقبل ---


def test_the_checker_reports_gaps_duplicates_and_altered_events(tmp_path, capsys):
    events = chain(6)
    good = lines(events)
    reports, unread = check.check([*good, good[2], "", "سطر من نظام آخر"])
    assert (reports[TENANT].duplicates, reports[TENANT].sound, unread) == ([3], True, 1)

    reports, _ = check.check([good[0], good[3], good[5], good[4]])  # والترتيب لا يهم
    assert reports[TENANT].gaps == [(2, 3)] and not reports[TENANT].altered

    def altered(at, old, new):
        texts = list(good)
        assert old in texts[at]
        texts[at] = texts[at].replace(old, new)
        return check.check(texts)[0][TENANT].altered

    assert altered(1, '"n":2', '"n":3') == [(2, "hash")]
    assert altered(1, "act=user.updated", "act=user.created") == [(2, "fields")]
    assert altered(1, "act=user.updated", "mansatiCut=act act=user.created") == [(2, "fields")]
    assert altered(1, '{"action"', '{"action') == [(2, "unreadable")]
    assert altered(1, f"rt={_millis(events[1])}", "rt=1") == [(2, "fields")]
    # تزوير متسق في حدث واحد يكسر رابط ما بعده
    forged = dict(events[1], details={"n": 99})
    forged.pop("hash")
    forged["hash"] = event_hash(forged)
    texts = [good[0], *lines([forged]), *good[2:]]
    assert check.check(texts)[0][TENANT].altered == [(3, "link")]
    assert (2, "conflict") in check.check([*good, *lines([forged])])[0][TENANT].altered
    orphan = dict(events[0], prev_hash="a" * 64)
    orphan.pop("hash")
    orphan["hash"] = event_hash(orphan)
    assert check.check(lines([orphan]))[0][TENANT].altered == [(1, "link")]


def _millis(event):
    return int(datetime.fromisoformat(event["occurred_at"]).timestamp() * 1000)


def test_the_checker_says_what_it_cannot_see_unless_told():
    events = chain(5)
    good = lines(events)
    assert check.check(good[1:4])[0][TENANT].sound  # بداية ونهاية مجهولتان
    report = check.check(good[1:4], 1, (5, events[4]["hash"]))[0][TENANT]
    assert report.gaps == [(1, 1), (5, 5)]
    assert check.check(good, 1, (5, "b" * 64))[0][TENANT].altered == [(5, "head")]
    assert check.check(good, 1, (5, events[4]["hash"]))[0][TENANT].sound
    # كل السلسلة أُعيدت كتابتها: لا يكشفها الفاحص، والتصدير الموقّع يكشفها
    assert check.check(lines(_rehash(chain(5, details={"n": 0}))))[0][TENANT].sound


def test_tenants_are_checked_apart():
    other = str(UUID(int=8))
    mixed = [t for pair in zip(lines(chain(3)), lines(chain(3, tenant=other)), strict=True)
             for t in pair]  # fmt: skip
    reports, _ = check.check(mixed)
    assert set(reports) == {TENANT, other} and all(r.sound for r in reports.values())


def test_the_checker_runs_alone_with_the_standard_library(tmp_path):
    copy = tmp_path / "check.py"
    copy.write_bytes(Path(check.__file__).read_bytes())
    events, target = chain(3), tmp_path / "siem.log"

    def run(texts, *args):
        target.write_text("\n".join(texts), encoding="utf-8")
        done = subprocess.run([sys.executable, "-I", "-S", str(copy), str(target), *args],  # noqa: S603
                              capture_output=True, encoding="utf-8", cwd=tmp_path)  # fmt: skip
        return done.returncode, done.stdout

    code, out = run([f"Jan  1 00:00:00 siem {t}" for t in lines(events)], "--from", "1",
                    "--head", f"3:{events[2]['hash']}")  # fmt: skip
    assert code == 0 and "3 حدثاً من 1 إلى 3" in out and "التصدير الموقّع" in out
    code, out = run(lines(events)[::2])
    assert code == 1 and "ناقص: 2 إلى 2" in out
    assert run(["لا شيء"])[0] == 1
    assert run([lines(events)[0].replace('"n":1', '"n":2')])[0] == 1
    assert run(lines(events), "--head", "x")[0] == 2


def test_the_checker_command_output(tmp_path, capsys):
    target = tmp_path / "siem.log"
    big = chain(2, details={"t": "x" * 9000})
    both = [*lines(big), *lines(chain(1, tenant=str(UUID(int=9)))), "غير مقروء"]
    target.write_text("\n".join(both), encoding="utf-8")
    assert check.main([str(target)]) == 1
    out = capsys.readouterr().out
    assert "فُحص الرابط وحده لا المحتوى: 2" in out and "أسطر لم تُقرأ: 1" in out
    assert check.main([str(target), "--from", "1"]) == 1
    assert "أكثر من جهة" in capsys.readouterr().out
    target.write_text(lines(chain(1))[0].replace('"n":1', '"n":2'), encoding="utf-8")
    assert check.main([str(target)]) == 1 and "خلل عند 1" in capsys.readouterr().out
    target.write_text("", encoding="utf-8")
    assert check.main([str(target)]) == 1


def test_parse_ignores_what_is_not_ours():
    for text in ("", "CEF:0|MANSATI|audit|1|a", "CEF:0|Other|x|1|a|a|3|cn1=1",
                 "CEF:0|MANSATI|audit|1|a|a|3|cn1=x externalId=1 cs1=1 cs2=1 cs3=1"):  # fmt: skip
        assert check.parse(text) is None
    assert event_text({"a": "\x7f"}) == '{"a":"\\u007f"}'


def test_host_constant_is_a_valid_destination():
    assert address.check_host(HOST) == HOST

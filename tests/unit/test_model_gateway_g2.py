"""T-010: أداة G2، أمر ``run`` بنقل مزيف بلا شبكة (DS-05.R007، P-09؛ mvp-acceptance A4)."""

from __future__ import annotations

import csv
import json
import re
from argparse import Namespace

import pytest

from app.commercial.api import LicenseState
from app.model_gateway.g2 import __main__ as cli
from app.model_gateway.g2.run import (
    COLUMNS,
    G2_ACTOR,
    NOTES,
    PARAGRAPHS_PATH,
    REGISTERS,
    RUBRIC,
    TASK_TYPE,
    G2InputError,
    NotPublic,
    load_paragraphs,
    run_matrix,
    select_candidates,
    select_registers,
)
from app.model_gateway.routing import ChainEntry, parse_routing
from app.model_gateway.transport import AdapterError
from tests.unit.test_model_gateway import OTHER_TENANT, TENANT, Harness, Scripted
from tests.unit.test_model_gateway_adapters import ok_body
from tests.unit.test_model_gateway_routing import document

DIGITS = re.compile(r"[0-9٠-٩۰-۹]")


def g2_routing():
    doc = document()
    doc["task_types"]["g2_evaluation"] = {
        "timeout_seconds": 30,
        "reasoning_effort": "medium",
        "arabic_drafting": True,
        "fallback_chain": [{"adapter": "local", "model": "m1"}],
    }
    return parse_routing(doc, "development")


def args(tmp_path, **overrides):
    values = {
        "paragraphs": PARAGRAPHS_PATH,
        "registers": None,
        "candidates": None,
        "tenant_id": TENANT,
        "out": tmp_path / "run.csv",
    }
    values.update(overrides)
    return Namespace(command="run", **values)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_paragraphs(tmp_path, items):
    path = tmp_path / "paragraphs.json"
    path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return path


# --- الفقرات المشحونة ---


def test_three_synthetic_public_paragraphs_ship_with_the_tool():
    paragraphs = load_paragraphs(PARAGRAPHS_PATH)
    assert [p.id for p in paragraphs] == ["p01", "p02", "p03"]
    raw = json.loads(PARAGRAPHS_PATH.read_text(encoding="utf-8"))
    assert {item["classification"] for item in raw} == {"public"}
    for paragraph in paragraphs:
        assert re.search(r"[؀-ۿ]", paragraph.text)
        assert not DIGITS.search(paragraph.text)  # لا أرقام بلا دليل (CLAUDE.md §3.1)
        assert "@" not in paragraph.text


# --- التشغيل ---


def test_run_writes_one_row_per_candidate_register_and_paragraph(tmp_path):
    h = Harness(g2_routing())
    code = cli.run_command(h.gateway, args(tmp_path, candidates=["local/m1", "mock/echo"]), 200)
    assert code == 0
    rows = read_csv(tmp_path / "run.csv")
    assert list(rows[0]) == list(COLUMNS)
    assert len(rows) == 2 * len(REGISTERS) * 3
    local = [r for r in rows if r["adapter"] == "local"]
    assert {r["register"] for r in local} == set(REGISTERS)
    first = local[0]
    assert (first["paragraph_id"], first["model"], first["status"]) == ("p01", "m1", "generated")
    assert first["output"] == "من local"
    assert (first["input_tokens"], first["output_tokens"]) == ("7", "3")
    assert first["latency_ms"].isdigit()
    assert first["source_text"] == load_paragraphs(PARAGRAPHS_PATH)[0].text
    for row in rows:
        assert all(row[column] == "" for column in (*RUBRIC, NOTES))
    # كل استدعاء probe بنوع g2_evaluation ونص public، ومسجل
    assert {(r.task_type, r.data_classification) for r in h.log.records} == {(TASK_TYPE, "public")}
    assert len(h.log.records) == len(rows)


def test_latency_is_measured_around_each_probe():
    h = Harness(g2_routing())
    ticks = iter([1.0, 1.25, 2.0, 2.5])
    rows = run_matrix(
        h.gateway,
        load_paragraphs(PARAGRAPHS_PATH)[:2],
        ["customer"],
        [ChainEntry("local", "m1")],
        tenant_id=TENANT,
        max_tokens=50,
        monotonic=lambda: next(ticks),
    )
    assert [r.latency_ms for r in rows] == [250, 500]
    assert h.log.actors == [G2_ACTOR, G2_ACTOR]


def test_prompt_carries_the_register_and_only_the_paragraph(tmp_path):
    h = Harness(g2_routing())
    cli.run_command(h.gateway, args(tmp_path, candidates=["local/m1"], registers=["customer"]), 50)
    first = h.transports["local"].calls[0]["body"]
    system, user = first["messages"]
    assert REGISTERS["customer"] in system["content"]
    assert user == {"role": "user", "content": load_paragraphs(PARAGRAPHS_PATH)[0].text}
    assert first["max_tokens"] == 50


def test_uncertified_models_are_measured(tmp_path):
    """probe يتجاوز g2_certified وحده: هو ما يُقاس (s1 و echo غير معتمدين)."""
    h = Harness(g2_routing())
    cli.run_command(h.gateway, args(tmp_path, candidates=["sov/s1", "mock/echo"]), 50)
    assert {r["status"] for r in read_csv(tmp_path / "run.csv")} == {"generated"}


def test_refusals_and_failures_become_rows_without_text(tmp_path):
    h = Harness(g2_routing(), local=Scripted(AdapterError("http_500")))
    run = args(tmp_path, candidates=["sov/s1", "local/m1"], tenant_id=OTHER_TENANT)
    assert cli.run_command(h.gateway, run, 50) == 0
    rows = read_csv(tmp_path / "run.csv")
    by_adapter = {r["adapter"]: r for r in rows}
    assert by_adapter["sov"]["status"] == "no_eligible_adapter"  # اعتماد سيادي لمستأجر آخر
    assert by_adapter["local"]["status"] == "drafting_pending"
    assert {r["output"] for r in rows} == {""}
    assert h.calls("sov") == 0


def test_model_output_cannot_become_a_spreadsheet_formula(tmp_path):
    h = Harness(g2_routing(), local=Scripted(ok_body("=HYPERLINK(1)")))
    cli.run_command(h.gateway, args(tmp_path, candidates=["local/m1"], registers=["customer"]), 50)
    assert read_csv(tmp_path / "run.csv")[0]["output"] == "'=HYPERLINK(1)"


def test_license_refusal_stops_the_run_without_a_file(tmp_path, capsys):
    h = Harness(g2_routing(), license_state=LicenseState.EXPIRED)
    assert cli.run_command(h.gateway, args(tmp_path), 50) == 1
    assert not (tmp_path / "run.csv").exists()
    assert "الرخصة" in capsys.readouterr().err


# --- رفض المدخلات قبل أي استدعاء ---


@pytest.mark.parametrize("classification", ["internal", "confidential", "secret", None])
def test_non_public_paragraphs_are_refused_before_any_call(tmp_path, classification, capsys):
    items = [{"id": "p1", "classification": "public", "text": "نص"}, {"id": "p2", "text": "نص"}]
    if classification is not None:
        items[1]["classification"] = classification
    h = Harness(g2_routing())
    code = cli.run_command(
        h.gateway, args(tmp_path, paragraphs=write_paragraphs(tmp_path, items)), 50
    )
    assert code == 2
    assert h.log.records == [] and h.license.calls == []
    assert sum(h.calls(name) for name in ("local", "sov", "pub")) == 0
    assert not (tmp_path / "run.csv").exists()
    assert "public" in capsys.readouterr().err
    with pytest.raises(NotPublic):
        load_paragraphs(tmp_path / "paragraphs.json")


@pytest.mark.parametrize(
    "items",
    [
        [],
        {"id": "p1"},
        ["نص"],
        [{"id": "bad id", "classification": "public", "text": "نص"}],
        [{"id": "p1", "classification": "public", "text": "  "}],
        [{"id": "p1", "classification": "public", "text": "أ"}] * 2,
    ],
)
def test_malformed_paragraph_files_are_refused(tmp_path, items):
    with pytest.raises(G2InputError):
        load_paragraphs(write_paragraphs(tmp_path, items))


def test_unreadable_paragraph_file_is_refused(tmp_path):
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    with pytest.raises(G2InputError):
        load_paragraphs(tmp_path / "bad.json")


def test_registers_and_candidates_are_validated():
    assert select_registers(None) == list(REGISTERS)
    assert select_registers(["customer", "customer"]) == ["customer"]
    for bad in (["unknown"], []):
        with pytest.raises(G2InputError):
            select_registers(bad)
    routing = g2_routing()
    assert select_candidates(routing, None) == routing.candidates()
    assert select_candidates(routing, ["mock/echo"]) == [ChainEntry("mock", "echo")]
    for bad in (["mock/nope"], ["mock"], []):
        with pytest.raises(G2InputError):
            select_candidates(routing, bad)


def test_routing_without_the_g2_task_type_is_refused(tmp_path):
    h = Harness()  # توجيه بلا g2_evaluation
    assert cli.run_command(h.gateway, args(tmp_path), 50) == 2
    assert h.log.records == []


def test_shipped_routing_defines_the_g2_task_type():
    from app.model_gateway.routing import load_routing

    route = load_routing("production").route(TASK_TYPE)
    assert route.arabic_drafting  # generate بهذا النوع لا يتجاوز G2


# --- سطر الأوامر ---


def test_parse_args_splits_lists(tmp_path):
    parsed = cli.parse_args(
        [
            "run",
            "--tenant-id",
            str(TENANT),
            "--out",
            "x.csv",
            "--registers",
            "customer, top_leadership",
        ]
    )
    assert parsed.registers == ["customer", "top_leadership"]
    assert parsed.candidates is None and parsed.paragraphs == PARAGRAPHS_PATH


def test_main_fails_closed_on_missing_configuration(capsys):
    code = cli.main(["run", "--tenant-id", str(TENANT), "--out", "x.csv"], env={})
    assert code == 1
    assert "إعداد غير صالح" in capsys.readouterr().err


def test_main_builds_the_gateway_from_the_environment(tmp_path, monkeypatch):
    built = {}

    def fake_from_env(license_gate, budgets, env):
        built["env"], built["budgets"] = env, budgets
        return Harness(g2_routing()).gateway

    monkeypatch.setattr(cli.LicenseService, "from_env", staticmethod(lambda env: object()))
    monkeypatch.setattr(cli.CapabilityService, "from_env", staticmethod(lambda lic, env: "caps"))
    monkeypatch.setattr(cli.ModelGateway, "from_env", staticmethod(fake_from_env))
    out = tmp_path / "run.csv"
    argv = ["run", "--tenant-id", str(TENANT), "--out", str(out), "--candidates", "mock/echo"]
    assert cli.main(argv, env={"X": "1"}) == 0
    assert built["env"] == {"X": "1"} and built["budgets"] == "caps"
    assert len(read_csv(out)) == len(REGISTERS) * 3

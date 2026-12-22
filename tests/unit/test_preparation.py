"""تقدير الإعداد لنظام النجوم (T-105-cont3، Q-311): حصص حتمية بأساسها، معلَّمة، ولا تصير وزناً."""

from __future__ import annotations

import json
import shutil
from decimal import Decimal

import pytest

from app.framework import preparation as prep
from app.framework.packs import PACKS_DIR, PackError, check, drafts, load, load_all
from app.framework.packs import Ontology as Closed
from app.framework.service import FrameworkSettings

DEPTH = FrameworkSettings.from_defaults().max_depth
PACK_ID = "global-star-rating-2022"
PACKS = load_all(DEPTH)
STAR = PACKS[PACK_ID].preparation()
[(CODE, TYPE, DRAFT)] = drafts(PACKS[PACK_ID])
NODES = [(n.code, n.parent_code) for n in DRAFT.nodes]


@pytest.mark.parametrize("channel", prep.CHANNEL_TYPES)
def test_shares_are_counts_over_the_channel_total(channel):
    found = STAR.estimate(channel)
    assert found == STAR.estimate(channel)
    assert found["label_ar"] == "تقدير للإعداد، ليس وزناً رسمياً"
    assert found["channel_type"] == {"id": channel, "title_ar": prep.CHANNEL_TYPES[channel]}
    basis, axes = found["basis"], found["axes"]
    subs = [s for a in axes for s in a["sub_axes"]]
    assert (len(axes), len(subs), basis["questions_total"]) == (8, 35, 315)
    whole = basis["questions_applicable"]
    assert whole == sum(a["questions_applicable"] for a in axes) == sum(
        len(s["questions"]) for s in subs)  # fmt: skip
    for row in (*axes, *subs):
        exact = Decimal(row["questions_applicable"]) * 100 / whole
        assert abs(Decimal(row["estimated_share_percent"]) - exact) <= Decimal("0.005")
    for sub in subs:
        assert sub["questions_applicable"] == len(sub["questions"]) and sub["pages"]
    assert abs(sum(Decimal(a["estimated_share_percent"]) for a in axes) - 100) <= Decimal("0.04")


def test_a_known_estimate():
    """الموقع الإلكتروني: 195 سؤالاً، منها 38 في المحور 4 ← 19.49."""
    found = STAR.estimate("website")
    assert found["basis"]["questions_applicable"] == 195
    assert [a["estimated_share_percent"] for a in found["axes"]] == [
        "9.23", "9.23", "14.36", "19.49", "7.18", "14.87", "10.26", "15.38"]  # fmt: skip
    assert (found["basis"]["legend_page"], found["basis"]["formula_page"]) == (11, 8)
    assert prep.share(1, 8) == "12.50" and prep.share(1, 3) == "33.33"
    with pytest.raises(KeyError):
        STAR.estimate("kiosk")


def test_nothing_in_the_estimate_reads_as_a_weight_a_score_or_stars():
    def keys(value):
        if isinstance(value, dict):
            return set(value).union(*map(keys, value.values()))
        return set().union(*map(keys, value)) if isinstance(value, list) else set()

    found = keys(STAR.estimate("website"))
    assert not [k for k in found if any(w in k for w in ("weight", "score", "star"))]
    assert all(n.weight is None and n.weight_source is None for n in DRAFT.nodes)


def test_only_the_guide_framework_with_its_own_axes_fits():
    assert STAR.owns("GSR-2022", "star_rating") and (CODE, TYPE) == ("GSR-2022", "star_rating")
    assert not STAR.owns("TPL-STAR-RATING", "star_rating") and not STAR.owns("GSR-2022", "award")
    assert [p for p in PACKS if PACKS[p].preparation() is not None] == [PACK_ID]
    assert STAR.fits(NODES)
    assert STAR.fits([*NODES, ("1.1.1", "1.1")])  # تفصيل المستأجر تحت محور فرعي
    assert not STAR.fits(NODES[:-1])
    assert not STAR.fits([*NODES, ("9", None)]) and not STAR.fits([*NODES, ("1.3", "1")])
    moved = [(c, "2" if c == "1.1" else p) for c, p in NODES]
    assert not STAR.fits(moved)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(source_sha256="0" * 64), "بصمة"),
        (lambda d: d["axes"][0].update(title_ar="غيره"), "عناوينها"),
        (lambda d: d["axes"][0]["sub_axes"][0]["questions"].pop(1), "متصلة"),
        (lambda d: d["axes"][0]["sub_axes"][0]["questions"][0].update(channels=["kiosk"]), "قناة"),
        (lambda d: d["axes"][0]["sub_axes"][0]["questions"][0].update(channels=[]), "قناة"),
        (lambda d: d["axes"][0].pop("sub_axes"), "الصيغة"),
    ],
)
def test_a_damaged_source_file_disqualifies_the_pack(tmp_path, change, message):
    folder = tmp_path / PACK_ID
    shutil.copytree(PACKS_DIR / PACK_ID, folder)
    path = folder / prep.QUESTIONS_FILE
    doc = json.loads(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    pack = load(folder, DEPTH)
    assert pack.sha256 != PACKS[PACK_ID].sha256
    issues = check(pack, Closed.of(PACKS["domain-ontology"]))
    assert issues and {i.code for i in issues} == {"preparation_source"}
    assert any(message in i.message for i in issues)
    path.write_text("{", encoding="utf-8")
    with pytest.raises(PackError, match=prep.QUESTIONS_FILE):
        load(folder, DEPTH)

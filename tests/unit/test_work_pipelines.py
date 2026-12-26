"""T-421: منفذ المسارات: ما يُسجل، وبأي إصدار يبدأ التشغيل، وما تصفه البصمة."""

import pytest

from app.work import levels
from app.work.api import PersonNeeded, Pipeline, Pipelines, Step, StepFailed, StepResult, digest


def nothing(ctx):
    return StepResult()


def step(name="read", **changes):
    return Step(name, "deterministic", nothing, **{"needs": "L0"} | changes)


def written(prompt="اكتب", needs="L1"):
    return Step("write", "model", nothing, needs=needs, prompt=prompt,
                task_type="draft_subcriterion")  # fmt: skip


def pipeline(version="1.0.0", steps=None):
    return Pipeline("sample", version, steps or (step(),))


def test_the_latest_version_is_by_number_and_the_old_one_stays():
    known = Pipelines()
    for version in ("1.9.0", "1.10.0", "1.2.0"):
        known.register(pipeline(version))
    latest = known.latest("sample")
    assert latest is not None and latest.version == "1.10.0"
    assert known.get("sample", "1.2.0") == pipeline("1.2.0")
    assert known.latest("other") is None and known.get("sample", "2.0.0") is None
    with pytest.raises(ValueError):
        known.register(pipeline("1.2.0"))


def test_the_fingerprint_covers_steps_prompts_and_models():
    model = written("اكتب")
    other = written("لخص")
    found = {pipeline(steps=s).sha256 for s in ((step(),), (step(), model), (step(), other))}
    assert len(found) == 3 and pipeline().sha256 == pipeline().sha256
    assert pipeline(steps=(step(), model)).task_types == ("draft_subcriterion",)
    assert digest({"ب": 1, "أ": 2}) == digest({"أ": 2, "ب": 1})


@pytest.mark.parametrize("wrong", [
    lambda: step("Read"), lambda: step(prompt="اكتب"),
    lambda: Step("write", "model", nothing, needs="L1"),
    lambda: Pipeline("sample", "1.0", (step(),)), lambda: Pipeline("Sample", "1.0.0", (step(),)),
    lambda: Pipeline("sample", "1.0.0", ()), lambda: pipeline(steps=(step(), step())),
    lambda: StepFailed("نص حر"), lambda: StepFailed("رمز: detail")])  # fmt: skip
def test_a_wrong_definition_is_not_registered(wrong):
    with pytest.raises(ValueError):
        wrong()


@pytest.mark.parametrize("wrong", [
    lambda: Step("read", "deterministic", nothing), lambda: step(needs="L3"),
    lambda: step(needs="facts"), lambda: written(needs="L0"),
    lambda: pipeline(steps=(written(), step()))])  # fmt: skip
def test_a_step_declares_the_level_it_needs(wrong):
    """بلا إعلان لا تسجيل، ولا نموذج في العرض وحده، ولا خطوة عرض بعد اقتراح."""
    with pytest.raises(ValueError):
        wrong()


def test_the_level_of_a_step_is_part_of_the_fingerprint():
    assert pipeline(steps=(step(needs="L0"),)).sha256 != pipeline(steps=(step(needs="L1"),)).sha256


@pytest.mark.parametrize(("level", "allowed"), [
    ("L0", ["L0"]), ("L1", ["L0", "L1"]), ("L2", ["L0", "L1", "L2"]), ("L3", []), (None, []),
    ("", [])])  # fmt: skip
def test_what_is_missing_or_unknown_allows_nothing(level, allowed):
    assert [n for n in ("L0", "L1", "L2", "L3", None, "") if levels.allows(level, n)] == allowed
    assert levels.known(level) == (level in ("L0", "L1", "L2", "L3"))


def test_the_meaning_of_l2_says_nothing_is_sent():
    assert set(levels.MEANING) == set(levels.LEVELS)
    assert "ولا ترسل المنصة شيئاً إلى خارجها" in levels.MEANING["L2"]


def test_a_finished_context_has_a_quiet_heartbeat():
    from app.work.api import StepContext

    assert StepContext.__dataclass_fields__["heartbeat"].default() is None


@pytest.mark.parametrize(
    ("key", "question"),
    [("Bad key", "أي مصدر؟"), ("source", ""), ("source", "  "), ("source", "س" * 100_000)],
)
def test_a_step_asks_under_a_short_name_with_a_bounded_text(key, question):
    with pytest.raises(ValueError):
        PersonNeeded(key, question)


def test_the_question_text_stays_out_of_the_exception_message():
    asked = PersonNeeded("source", "أي مصدر نعتمد؟")
    assert str(asked) == "source" and asked.question == "أي مصدر نعتمد؟"

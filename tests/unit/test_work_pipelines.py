"""T-421: منفذ المسارات: ما يُسجل، وبأي إصدار يبدأ التشغيل، وما تصفه البصمة."""

import pytest

from app.work.api import PersonNeeded, Pipeline, Pipelines, Step, StepFailed, StepResult, digest


def nothing(ctx):
    return StepResult()


def step(name="read", **changes):
    return Step(name, "deterministic", nothing, **changes)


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
    model = Step("write", "model", nothing, prompt="اكتب", task_type="draft_subcriterion")
    other = Step("write", "model", nothing, prompt="لخص", task_type="draft_subcriterion")
    found = {pipeline(steps=s).sha256 for s in ((step(),), (step(), model), (step(), other))}
    assert len(found) == 3 and pipeline().sha256 == pipeline().sha256
    assert pipeline(steps=(step(), model)).task_types == ("draft_subcriterion",)
    assert digest({"ب": 1, "أ": 2}) == digest({"أ": 2, "ب": 1})


@pytest.mark.parametrize("wrong", [
    lambda: step("Read"), lambda: step(prompt="اكتب"), lambda: Step("write", "model", nothing),
    lambda: Pipeline("sample", "1.0", (step(),)), lambda: Pipeline("Sample", "1.0.0", (step(),)),
    lambda: Pipeline("sample", "1.0.0", ()), lambda: pipeline(steps=(step(), step())),
    lambda: StepFailed("نص حر"), lambda: StepFailed("رمز: detail")])  # fmt: skip
def test_a_wrong_definition_is_not_registered(wrong):
    with pytest.raises(ValueError):
        wrong()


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

"""الواجهة العامة لسياق work (C39): تسجيل المسارات من خارجه، ومصدر الوكيل،
وتهيئة العامل (T-421)، وكتابة المخرج (T-426)."""

from app.work.artifacts import Block, restore_artifact, write_artifact
from app.work.pipelines import (
    PIPELINES,
    PersonNeeded,
    Pipeline,
    Pipelines,
    Reference,
    Step,
    StepContext,
    StepFailed,
    StepResult,
    digest,
)
from app.work.runs import RunPorts
from app.work.snapshots import AgentRefused, AgentSource, Capture
from app.work.steps import StepPorts, configure

__all__ = [
    "PIPELINES",
    "AgentRefused",
    "AgentSource",
    "Block",
    "Capture",
    "PersonNeeded",
    "Pipeline",
    "Pipelines",
    "Reference",
    "RunPorts",
    "Step",
    "StepContext",
    "StepFailed",
    "StepPorts",
    "StepResult",
    "configure",
    "digest",
    "restore_artifact",
    "write_artifact",
]

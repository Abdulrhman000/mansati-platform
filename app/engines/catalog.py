"""محركات V1.0 الحتمية المسجلة في المركز (C17، T-107؛ DS-10.R028، DS-01.R009، DS-10.R004).

كل محرك هنا خلف المنفذ S4 نفسه (``Engine``): مدخلات بنموذج، وبصمتان، وسجل قرار، وإعادة إنتاج (A2).
الجدول في 02 C17؛ ما لم يُبنَ بعد له مهمته (``schedule.cpsat`` و ``fsm.sla`` و ``risk.*`` و
``text.bidi_sanitize`` و ``provenance.numeric_match``). ``trial.weighted_sum`` للاختبار وحده ولا يُسجَّل
هنا.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from app.engines.analytics import AnalyticsQuery
from app.engines.benchmark import BenchmarkGap
from app.engines.coverage import CoverageWeighted
from app.engines.graph import GraphCascade, GraphDependency
from app.engines.graph_chain import GraphCapabilityGap, GraphValueChain
from app.engines.hub import EngineHub
from app.engines.maturity import MaturityScore
from app.engines.mcda import TriageMcda
from app.engines.net_impact import NetInstitutional
from app.engines.port import Engine, EngineSettings
from app.engines.rnd import DriftDetect, FrameworkChange, GraphBottleneck, PeerCompare
from app.engines.roi import (
    CostAvoidance,
    DirectSaving,
    HoursSaved,
    NetPriced,
    NetSaving,
    NetWithoutModel,
)
from app.engines.rubric import MaturityRubric
from app.engines.shapley import AttributionShapley
from app.engines.triage import TriageLadder

V1_ENGINES: tuple[type[Engine[Any, Any]], ...] = (
    CoverageWeighted,
    MaturityRubric,
    BenchmarkGap,
    GraphDependency,
    GraphCascade,
    GraphValueChain,
    GraphCapabilityGap,
    AnalyticsQuery,
    TriageLadder,
    TriageMcda,
    DirectSaving,
    CostAvoidance,
    HoursSaved,
    NetSaving,
    NetWithoutModel,
    NetPriced,
    AttributionShapley,
    MaturityScore,
    DriftDetect,
    FrameworkChange,
    GraphBottleneck,
    PeerCompare,
    NetInstitutional,
)


def register_v1(hub: EngineHub) -> EngineHub:
    for engine in V1_ENGINES:
        hub.register(engine())
    return hub


def v1_hub(
    settings: EngineSettings | None = None, *, clock: Callable[[], datetime] | None = None
) -> EngineHub:
    """مركز بمحركات V1.0 وحدود ``config/defaults.toml``."""
    return register_v1(EngineHub(settings or EngineSettings.from_defaults(), clock=clock))

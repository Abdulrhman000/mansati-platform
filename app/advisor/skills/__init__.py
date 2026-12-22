"""كتالوج المهارات المخضرمة الخمس (C23، T-115؛ DS-03.R013، DS-03.R017، DS-03.R023).

**تنشيط متدرج:** الكتالوج يعرض ملف Manifest المهارة وحده، ووحدة خطواتها لا تُستورد حتى تُطلب
(``activate``)، وجداول العدسة لا تُقرأ حتى تطلبها خطوة.
"""

from __future__ import annotations

from importlib import import_module

from app.advisor.steps import Runner

SKILLS: dict[str, str] = {
    "excellence.value_chain": "value_chain",
    "excellence.benchmarking": "benchmarking",
    "excellence.proactive_scenarios": "proactive_scenarios",
    "excellence.core_issue_sensing": "core_issue_sensing",
    "excellence.institutional_innovation": "institutional_innovation",
}
NAMES_AR: dict[str, str] = {
    "excellence.value_chain": "سلسلة القيمة",
    "excellence.benchmarking": "المقارنات المعيارية",
    "excellence.proactive_scenarios": "السيناريوهات الاستباقية",
    "excellence.core_issue_sensing": "استشعار القضايا الجوهرية",
    "excellence.institutional_innovation": "الابتكار المؤسسي",
}


def activate(skill_id: str) -> Runner:
    """خطوات المهارة؛ ``KeyError`` لغير الخمس."""
    runner: Runner = import_module(f"{__name__}.{SKILLS[skill_id]}").run
    return runner

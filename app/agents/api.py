"""الواجهة العامة لسياق agents (C16، S2، S9): ما يستورده غيره من السياقات (المصنع T-114، والمنسق،
وبوابة النضج T-208)."""

from app.agents.autonomy import autonomy_display, autonomy_names
from app.agents.loader import LIBRARY_TOOL, LoaderSettings, Team, check_team
from app.agents.manifest import LoadRejected, SkillCatalog, SkillManifest
from app.agents.record import AgentDefinition, AgentNotFound, list_agents, update_level
from app.agents.record import load as load_agent
from app.agents.registry import (
    AgentRegistry,
    AgentRejected,
    audit_wired,
    suspend_proposed,
    suspend_supervised,
)

__all__ = [
    "LIBRARY_TOOL",
    "AgentDefinition",
    "AgentNotFound",
    "AgentRegistry",
    "AgentRejected",
    "LoadRejected",
    "LoaderSettings",
    "SkillCatalog",
    "SkillManifest",
    "Team",
    "audit_wired",
    "autonomy_display",
    "autonomy_names",
    "check_team",
    "list_agents",
    "load_agent",
    "suspend_proposed",
    "suspend_supervised",
    "update_level",
]

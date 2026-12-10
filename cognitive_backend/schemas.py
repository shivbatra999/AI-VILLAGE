from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ActionName(StrEnum):
    GATHER_FOOD = "GATHER_FOOD"
    GATHER_WOOD = "GATHER_WOOD"
    BUILD_SHELTER = "BUILD_SHELTER"
    CRAFT_TOOLS = "CRAFT_TOOLS"
    TRADE = "TRADE"
    STEAL = "STEAL"
    PROPOSE_LAW = "PROPOSE_LAW"
    SOCIALIZE = "SOCIALIZE"


class Needs(BaseModel):
    hunger: float = Field(ge=0, le=100, default=0)
    energy: float = Field(ge=0, le=100, default=100)
    health: float = Field(ge=0, le=100, default=100)


class AgentSummary(BaseModel):
    id: str
    name: str
    dist: float = Field(ge=0)
    trust: float = Field(ge=-1, le=1, default=0)
    skills: dict[str, float] = Field(default_factory=dict)


class Perception(BaseModel):
    nearby_agents: list[AgentSummary] = Field(default_factory=list)
    nearby_nodes: list[str] = Field(default_factory=list)
    town_stockpile: dict[str, int] = Field(default_factory=dict)
    active_laws: list[str] = Field(default_factory=list)


class ActionOutcome(BaseModel):
    action: ActionName
    reward: float
    success: bool


class WorldState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=80)
    sim_time: str = Field(default="Unknown")
    lod_tier: str = Field(default="ACTIVE_CAMERA")
    trigger: str | None = Field(default=None, max_length=80)
    needs: Needs = Field(default_factory=Needs)
    skills: dict[str, float] = Field(default_factory=dict)
    last_action_outcome: ActionOutcome | None = None
    perception: Perception = Field(default_factory=Perception)


class VillagerAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(min_length=1, max_length=80)
    thought: str = Field(default="", max_length=500)
    action: ActionName = ActionName.SOCIALIZE
    target: str | None = Field(default=None, max_length=120)
    dialogue: str = Field(default="", max_length=240)
    updated_q_weights: dict[str, float] = Field(default_factory=dict)
    updated_skills: dict[str, float] = Field(default_factory=dict)
    memories: list[str] = Field(default_factory=list)
    trusts: dict[str, float] = Field(default_factory=dict)
    beliefs: list[str] = Field(default_factory=list)
    proposed_law: str | None = Field(default=None, max_length=500)
    proposed_law_id: int | None = None


class SocialEvent(BaseModel):
    event_type: str
    observer_id: str
    target_id: str
    day: int = Field(ge=0)
    delta: float | None = Field(default=None, ge=-1, le=1)
    gossip_from: str | None = Field(default=None, min_length=1, max_length=80)
    event_id: str | None = Field(default=None, max_length=120)
    details: str = Field(default="", max_length=500)


class GossipRequest(BaseModel):
    observer_id: str = Field(min_length=1, max_length=80)
    source_id: str = Field(min_length=1, max_length=80)
    day: int = Field(ge=0)


class MentorshipRequest(BaseModel):
    mentor_id: str = Field(min_length=1, max_length=80)
    student_id: str = Field(min_length=1, max_length=80)
    skill: str = Field(min_length=1, max_length=40)
    distance: float = Field(ge=0)


class LawProposal(BaseModel):
    proposed_by: str = Field(min_length=1, max_length=80)
    rule_text: str = Field(min_length=1, max_length=500)


class TownCrisis(BaseModel):
    event_type: str
    day: int = Field(ge=0)
    event_id: str | None = Field(default=None, max_length=120)


class ReflectionResult(BaseModel):
    beliefs: dict[str, list[str]] = Field(default_factory=dict)
    proposed_laws: list[str] = Field(default_factory=list)
    votes: dict[str, dict[str, bool]] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: str
    ollama_configured: bool
    active_model: str
    max_context_tokens: int


class ErrorResponse(BaseModel):
    detail: str
    context: dict[str, Any] = Field(default_factory=dict)

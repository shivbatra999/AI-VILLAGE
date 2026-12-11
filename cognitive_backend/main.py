import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from . import config
from .database import Database
from .inference import InferenceBusyError, router
from .learning import discretize_state, select_action
from .schemas import (
    ActionName,
    GossipRequest,
    HealthResponse,
    LawProposal,
    MentorshipRequest,
    ReflectionResult,
    SocialEvent,
    TownCrisis,
    VillagerAction,
    WorldState,
)
from .telemetry import telemetry

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
database = Database(config.DATABASE_PATH, database_url=config.DATABASE_URL)


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield


app = FastAPI(
    title="AI Civilization Cognitive Backend",
    version="0.1.0",
    description="Event-driven decision, learning, and memory API for the Luanti sandbox.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(config.CORS_ORIGINS),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def fallback(
    state: WorldState,
    values: dict[ActionName, float],
    *,
    explore: bool = False,
) -> VillagerAction:
    action = select_action(values, explore=explore)
    if state.needs.hunger >= 70 and ActionName.GATHER_FOOD in values:
        action = max(
            (ActionName.GATHER_FOOD, select_action(values)),
            key=lambda candidate: values[candidate],
        )
    return VillagerAction(
        agent_id=state.agent_id,
        thought="Choosing the highest-value learned action while the language model is unavailable.",
        action=action,
        target=state.perception.nearby_nodes[0] if state.perception.nearby_nodes else None,
        updated_q_weights={key.value: value for key, value in values.items()},
        proposed_law=(
            "Protect shared resources and ration food during scarcity."
            if action == ActionName.PROPOSE_LAW
            else None
        ),
    )


@app.get("/health", response_model=HealthResponse)
async def health():
    try:
        async with httpx.AsyncClient(timeout=1) as client:
            response = await client.get(f"{config.OLLAMA_URL}/api/tags")
            response.raise_for_status()
        ollama_configured = True
    except httpx.HTTPError:
        ollama_configured = False
    return HealthResponse(
        status="ok",
        ollama_configured=ollama_configured,
        active_model=router.active_model,
        max_context_tokens=config.MAX_CONTEXT_TOKENS,
    )


@app.post("/agent/decide", response_model=VillagerAction)
@app.post("/agent/tick", response_model=VillagerAction, include_in_schema=False)
async def decide(state: WorldState):
    database.ensure_agent(state.agent_id, state.name)
    if not state.perception.active_laws:
        state.perception.active_laws = [
            law["rule_text"] for law in database.active_laws()
        ]
    for nearby_agent in state.perception.nearby_agents:
        database.ensure_agent(nearby_agent.id, nearby_agent.name)
        nearby_agent.trust = database.get_trust(state.agent_id, nearby_agent.id)
        if nearby_agent.dist <= 4:
            for skill, proficiency in nearby_agent.skills.items():
                if proficiency > 2.2 and proficiency > state.skills.get(skill, 1.0):
                    mentorship = database.mentor(
                        nearby_agent.id,
                        state.agent_id,
                        skill,
                        nearby_agent.dist,
                    )
                    if mentorship["transferred"]:
                        telemetry.record_event(
                            "mentorship",
                            {
                                "mentor_id": nearby_agent.id,
                                "student_id": state.agent_id,
                                "skill": skill,
                                "priors_copied": mentorship["priors_copied"],
                            },
                        )
    state_hash = discretize_state(state)
    if state.last_action_outcome:
        database.update_previous_outcome(
            state.agent_id,
            state.last_action_outcome.reward,
            state.last_action_outcome.success,
            state.sim_time,
            state_hash,
        )
        database.add_memory(
            state.agent_id,
            f"{state.last_action_outcome.action.value}: "
            f"{'success' if state.last_action_outcome.success else 'failure'} "
            f"(reward {state.last_action_outcome.reward:g})",
            importance=min(1.0, abs(state.last_action_outcome.reward) / 35),
        )
        telemetry.record_learning_metric(
            state.agent_id,
            state.last_action_outcome.action.value,
            state.last_action_outcome.reward,
            state.last_action_outcome.success,
        )
    values = database.get_q_values(state.agent_id, state_hash)
    if state.lod_tier != "ACTIVE_CAMERA":
        action = fallback(state, values, explore=True)
    else:
        try:
            action = await router.decide(
                state,
                {key.value: value for key, value in values.items()},
                database.relevant_memories(state.agent_id, state.model_dump_json()),
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError, InferenceBusyError) as exc:
            logger.warning("Ollama decision failed for %s; using learned fallback: %s", state.agent_id, exc)
            action = fallback(state, values)
    action.updated_q_weights = {key.value: value for key, value in values.items()}
    action.updated_skills = {
        skill: float(record["proficiency"])
        for skill, record in database.get_skills(state.agent_id).items()
    }
    action.memories = [
        item["event_text"]
        for item in database.relevant_memories(state.agent_id, state.model_dump_json())
    ]
    action.beliefs = database.get_beliefs(state.agent_id)
    action.trusts = {
        item["id"]: item["trust"]
        for item in state.perception.nearby_agents
    }
    database.record_decision(state.agent_id, state_hash, action.action)
    action.proposed_law_id = None
    if action.action == ActionName.PROPOSE_LAW and action.proposed_law:
        action.proposed_law_id = database.propose_law(action.proposed_law, state.agent_id)
        telemetry.record_event(
            "law_proposed",
            {
                "law_id": action.proposed_law_id,
                "proposed_by": state.agent_id,
                "rule_text": action.proposed_law,
            },
        )
    telemetry.record_event(
        "agent_decision",
        {
            "agent_id": state.agent_id,
            "action": action.action.value,
            "lod_tier": state.lod_tier,
            "trigger": state.trigger,
        },
    )
    return action


@app.post("/agent/event")
async def record_event(event: SocialEvent):
    delta_by_type = {
        "fair_trade": 0.15,
        "gift_during_famine": 0.35,
        "witnessed_theft": -0.5,
        "broken_promise": -0.7,
        "assault": -0.7,
        "granary_empty": 0.0,
    }
    if event.event_type == "gossip":
        if not event.gossip_from:
            raise HTTPException(status_code=422, detail="gossip_from is required for gossip events.")
        source_trust = database.get_trust(event.gossip_from, event.target_id)
        observer_trust = database.get_trust(event.observer_id, event.target_id)
        delta = 0.5 * (source_trust - observer_trust)
    else:
        delta = event.delta if event.delta is not None else delta_by_type.get(event.event_type)
    if delta is None:
        raise HTTPException(status_code=422, detail="Unknown event_type requires an explicit delta.")
    database.update_trust(event.observer_id, event.target_id, delta, event.day)
    database.add_memory(
        event.observer_id,
        event.details or f"{event.event_type}: {event.target_id}",
        importance=min(1.0, abs(delta)),
        sim_day=event.day,
    )
    if event.event_type == "witnessed_theft":
        database.record_norm_event(event.event_type, event.day, event.event_id)
    elif event.event_type == "granary_empty":
        database.record_norm_event(event.event_type, event.day, event.event_id)
    telemetry.record_event(
        "social_event",
        {
            "event_type": event.event_type,
            "observer_id": event.observer_id,
            "target_id": event.target_id,
            "trust": database.get_trust(event.observer_id, event.target_id),
        },
    )
    return {
        "observer_id": event.observer_id,
        "target_id": event.target_id,
        "trust": database.get_trust(event.observer_id, event.target_id),
    }


@app.post("/agent/gossip")
async def share_gossip(request: GossipRequest):
    updates = database.share_gossip(
        request.observer_id,
        request.source_id,
        request.day,
    )
    telemetry.record_event(
        "gossip",
        {
            "observer_id": request.observer_id,
            "source_id": request.source_id,
            "updates": updates,
        },
    )
    return {"observer_id": request.observer_id, "updates": updates}


@app.post("/agent/mentor")
async def transfer_mentorship(request: MentorshipRequest):
    result = database.mentor(
        request.mentor_id,
        request.student_id,
        request.skill,
        request.distance,
    )
    if not result["transferred"] and result["reason"] == "Student agent was not found.":
        raise HTTPException(status_code=404, detail=result["reason"])
    if result["transferred"]:
        telemetry.record_event(
            "mentorship",
            {
                "mentor_id": request.mentor_id,
                "student_id": request.student_id,
                "skill": request.skill,
                "priors_copied": result["priors_copied"],
            },
        )
    return result


@app.get("/agent/{agent_id}")
async def inspect_agent(agent_id: str):
    agents = {agent["id"]: agent for agent in database.agents()}
    if agent_id not in agents:
        raise HTTPException(status_code=404, detail="Agent not found.")
    return {
        **agents[agent_id],
        "skills": database.get_skills(agent_id),
        "beliefs": database.get_beliefs(agent_id),
        "memories": database.top_memories(agent_id),
        "trust": database.top_trust(agent_id),
        "q_values": database.top_q_values(agent_id),
        "laws": database.active_laws(),
    }


@app.get("/town/charter")
async def get_charter():
    laws = database.charter()
    return {
        "laws": laws,
        "active": [law for law in laws if law["active"]],
        "pending": [law for law in laws if not law["active"]],
    }


@app.post("/town/charter", status_code=201)
async def propose_law(proposal: LawProposal):
    rule_text = proposal.rule_text.strip()
    if not rule_text:
        raise HTTPException(status_code=422, detail="rule_text must not be blank.")
    law_id = database.propose_law(rule_text, proposal.proposed_by)
    telemetry.record_event(
        "law_proposed",
        {"law_id": law_id, "proposed_by": proposal.proposed_by, "rule_text": rule_text},
    )
    return {"law_id": law_id, "active": False}


@app.post("/town/crisis")
async def record_town_crisis(crisis: TownCrisis):
    if crisis.event_type not in {"granary_empty"}:
        raise HTTPException(status_code=422, detail="Unsupported town crisis event.")
    database.record_norm_event(crisis.event_type, crisis.day, crisis.event_id)
    telemetry.record_event(
        "town_crisis",
        {"event_type": crisis.event_type, "day": crisis.day},
    )
    return {"recorded": True, "event_type": crisis.event_type}


@app.post("/town/charter/{law_id}/vote")
async def vote_on_law(law_id: int, voter_id: str, approve: bool):
    result = database.cast_vote(law_id, voter_id, approve)
    if result is None:
        raise HTTPException(status_code=404, detail="Law proposal not found.")
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    telemetry.record_event(
        "charter_vote",
        {"law_id": law_id, "voter_id": voter_id, "approve": approve, **result},
    )
    return {"law_id": law_id, **result}


@app.post("/reflection/nightly", response_model=ReflectionResult)
async def nightly_reflection():
    try:
        charter = database.charter()
        agents = {agent["id"] for agent in database.agents()}
        result = await router.run_nightly(
            database.reflection_context(),
            [law for law in charter if law["active"]],
            [law for law in charter if not law["active"]],
        )
        for agent_id, beliefs in result.beliefs.items():
            if agent_id in agents:
                database.save_beliefs(agent_id, beliefs[:3])
        for rule in result.proposed_laws:
            if rule.strip():
                database.propose_law(rule[:500], "nightly_reflection")
        pending_law_ids = {
            str(law["law_id"]) for law in charter if not law["active"]
        }
        for law_id, voter_ballot in result.votes.items():
            if law_id not in pending_law_ids:
                logger.warning("Ignoring reflection vote for unknown pending law %s.", law_id)
                continue
            for voter_id, approve in voter_ballot.items():
                if voter_id not in agents:
                    logger.warning("Ignoring reflection vote from unknown agent %s.", voter_id)
                    continue
                database.cast_vote(int(law_id), voter_id, approve)
                telemetry.record_event(
                    "charter_vote",
                    {
                        "law_id": int(law_id),
                        "voter_id": voter_id,
                        "approve": approve,
                        "source": "nightly_reflection",
                    },
                )
        return result
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        logger.exception("Nightly reflection failed.")
        raise HTTPException(status_code=503, detail="Nightly reflection failed; check Ollama and its model tags.") from exc


@app.get("/")
async def root():
    return {
        "name": app.title,
        "docs": "/docs",
        "health": "/health",
        "api": ["/agent/decide", "/agent/event", "/town/charter"],
    }


@app.get("/demo", include_in_schema=False)
async def local_demo():
    return FileResponse(
        config.ROOT / "cognitive_backend" / "demo.html",
        media_type="text/html",
    )

import json

from . import config
from .schemas import WorldState


MAX_PROMPT_CHARS = config.MAX_CONTEXT_TOKENS * 3


def build_decision_prompt(
    state: WorldState,
    instincts: dict[str, float],
    memories: list[dict],
) -> str:
    snapshot = state.model_dump(mode="json")
    snapshot["sim_time"] = snapshot["sim_time"][:120]
    snapshot["skills"] = {
        skill[:40]: value for skill, value in list(snapshot["skills"].items())[:12]
    }
    snapshot["perception"]["nearby_agents"] = [
        {**agent, "id": agent["id"][:80], "name": agent["name"][:80]}
        for agent in snapshot["perception"]["nearby_agents"][:8]
    ]
    snapshot["perception"]["nearby_nodes"] = [
        node[:80] for node in snapshot["perception"]["nearby_nodes"][:16]
    ]
    snapshot["perception"]["town_stockpile"] = {
        resource[:40]: amount
        for resource, amount in list(snapshot["perception"]["town_stockpile"].items())[:12]
    }
    snapshot["perception"]["active_laws"] = [
        law[:160] for law in snapshot["perception"]["active_laws"][:8]
    ]
    relevant_memories = [
        {
            "event_text": item["event_text"][:240],
            "importance": item["importance"],
            "sim_day": item["sim_day"],
        }
        for item in memories[:5]
    ]
    while True:
        sections = {
            "world_state": snapshot,
            "learned_action_values": instincts,
            "relevant_memories": relevant_memories,
        }
        prompt = json.dumps(sections, separators=(",", ":"), ensure_ascii=True)
        if len(prompt) <= MAX_PROMPT_CHARS:
            return prompt[:MAX_PROMPT_CHARS]
        if relevant_memories:
            relevant_memories.pop()
        elif snapshot["perception"]["active_laws"]:
            snapshot["perception"]["active_laws"].pop()
        elif snapshot["perception"]["nearby_nodes"]:
            snapshot["perception"]["nearby_nodes"].pop()
        elif snapshot["perception"]["nearby_agents"]:
            snapshot["perception"]["nearby_agents"].pop()
        elif snapshot["perception"]["town_stockpile"]:
            snapshot["perception"]["town_stockpile"].popitem()
        elif snapshot["skills"]:
            snapshot["skills"].popitem()
        else:
            return json.dumps(
                {"agent_id": state.agent_id, "needs": state.needs.model_dump(mode="json")},
                separators=(",", ":"),
            )


def build_reflection_prompt(
    context: dict,
    active_laws: list[dict],
    pending_laws: list[dict] | None = None,
) -> str:
    bounded_context = {}
    for agent_id, details in list(context.items())[:12]:
        bounded_context[agent_id] = {
            "name": details["name"][:80],
            "beliefs": [belief[:180] for belief in details.get("beliefs", [])[:3]],
            "memories": [memory[:240] for memory in details["memories"][:5]],
            "trust": details.get("trust", [])[:3],
        }
    bounded_laws = [
        {"title": law["title"][:100], "rule_text": law["rule_text"][:240]}
        for law in active_laws[:12]
    ]
    bounded_pending = [
        {
            "law_id": law["law_id"],
            "title": law["title"][:100],
            "rule_text": law["rule_text"][:240],
        }
        for law in (pending_laws or [])[:12]
    ]
    while True:
        prompt = json.dumps(
            {
                "daily_memories": bounded_context,
                "active_laws": bounded_laws,
                "pending_laws": bounded_pending,
            },
            separators=(",", ":"),
            ensure_ascii=True,
        )
        if len(prompt) <= MAX_PROMPT_CHARS:
            return prompt
        agent = next(
            (details for details in reversed(list(bounded_context.values())) if details["memories"]),
            None,
        )
        if agent:
            agent["memories"].pop()
        elif bounded_context:
            bounded_context.pop(next(reversed(bounded_context)))
        elif bounded_laws:
            bounded_laws.pop()
        elif bounded_pending:
            bounded_pending.pop()
        else:
            return "{}"

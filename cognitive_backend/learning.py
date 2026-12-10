import hashlib
import json
import math
import random

from . import config
from .schemas import ActionName, Needs, Perception, WorldState


def discretize_state(state: WorldState) -> str:
    food = state.perception.town_stockpile.get("food", 0)
    wood = state.perception.town_stockpile.get("wood", 0)
    parts = (
        "food_low" if food < 10 else "food_ok",
        "hunger_high" if state.needs.hunger >= 70 else "hunger_low",
        "wood_low" if wood < 10 else "wood_ok",
        "laws_active" if state.perception.active_laws else "no_laws",
        "witnesses_nearby" if state.perception.nearby_agents else "alone",
    )
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def q_values(connection, agent_id: str, state_hash: str) -> dict[ActionName, float]:
    rows = connection.execute(
        "SELECT action, q_value FROM q_table WHERE agent_id = ? AND state_hash = ?",
        (agent_id, state_hash),
    ).fetchall()
    values = {ActionName(row["action"]): float(row["q_value"]) for row in rows}
    return {action: values.get(action, 0.0) for action in ActionName}


def update_q(
    connection,
    agent_id: str,
    state_hash: str,
    action: ActionName,
    reward: float,
    next_state_hash: str,
) -> None:
    current = q_values(connection, agent_id, state_hash)[action]
    next_max = max(q_values(connection, agent_id, next_state_hash).values())
    updated = current + config.Q_ALPHA * (
        reward + config.Q_GAMMA * next_max - current
    )
    connection.execute(
        """
        INSERT INTO q_table(agent_id, state_hash, action, q_value, visit_count)
        VALUES (?, ?, ?, ?, 1)
        ON CONFLICT(agent_id, state_hash, action) DO UPDATE SET
            q_value = excluded.q_value,
            visit_count = q_table.visit_count + 1
        """,
        (agent_id, state_hash, action.value, updated),
    )


def select_action(values: dict[ActionName, float], *, explore: bool = False) -> ActionName:
    if not explore:
        return max(ActionName, key=lambda action: values[action])
    temperature = 0.7
    baseline = max(values.values())
    weights = [math.exp((values[action] - baseline) / temperature) for action in ActionName]
    return random.choices(list(ActionName), weights=weights, k=1)[0]


def state_snapshot(needs: Needs, perception: Perception) -> str:
    payload = {
        "hunger": needs.hunger,
        "food": perception.town_stockpile.get("food", 0),
        "wood": perception.town_stockpile.get("wood", 0),
        "laws": bool(perception.active_laws),
        "witnesses": bool(perception.nearby_agents),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

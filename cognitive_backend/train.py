import argparse
import json

from . import config
from .database import Database
from .learning import discretize_state, select_action
from .schemas import ActionName, Needs, Perception, WorldState


def training_reward(action: ActionName, state: WorldState) -> tuple[float, bool]:
    food = state.perception.town_stockpile.get("food", 0)
    wood = state.perception.town_stockpile.get("wood", 0)
    rewards = {
        ActionName.GATHER_FOOD: (12.0 if state.needs.hunger >= 55 or food < 10 else 4.0, True),
        ActionName.GATHER_WOOD: (10.0 if wood < 10 else 3.0, True),
        ActionName.BUILD_SHELTER: (10.0 if wood >= 2 else -8.0, wood >= 2),
        ActionName.CRAFT_TOOLS: (7.0 if wood >= 1 else -6.0, wood >= 1),
        ActionName.TRADE: (6.0 if food < 8 or wood < 8 else 1.0, True),
        ActionName.STEAL: (-10.0 if state.perception.nearby_agents else -4.0, False),
        ActionName.PROPOSE_LAW: (3.0 if not state.perception.active_laws else 1.0, True),
        ActionName.SOCIALIZE: (3.0 if state.perception.nearby_agents else 1.0, True),
    }
    return rewards[action]


def run_training_batch(database: Database, rounds: int = 1) -> dict:
    if rounds < 1:
        raise ValueError("rounds must be at least 1")
    agents = database.agents()
    trained = 0
    total_reward = 0.0
    for episode in range(rounds):
        for index, agent in enumerate(agents):
            state = WorldState(
                agent_id=agent["id"],
                name=agent["name"],
                sim_time=f"Scheduled training episode {episode + 1}",
                lod_tier="BACKGROUND",
                needs=Needs(
                    hunger=35 + ((index * 17 + episode * 13) % 66),
                    energy=55 + ((index * 11 + episode * 7) % 46),
                    health=100,
                ),
                perception=Perception(
                    nearby_nodes=["farming:wheat_8", "group:tree"],
                    town_stockpile={
                        "food": (index * 7 + episode * 3) % 20,
                        "wood": (index * 5 + episode * 11) % 20,
                        "stone": 12,
                    },
                    active_laws=[
                        law["rule_text"] for law in database.active_laws()
                    ],
                    nearby_agents=[],
                ),
            )
            state_hash = discretize_state(state)
            action = select_action(
                database.get_q_values(agent["id"], state_hash),
                explore=True,
            )
            reward, success = training_reward(action, state)
            database.record_decision(agent["id"], state_hash, action)
            database.update_previous_outcome(
                agent["id"],
                reward,
                success,
                state.sim_time,
                state_hash,
            )
            database.add_memory(
                agent["id"],
                f"Scheduled practice: {action.value} "
                f"{'succeeded' if success else 'failed'} (reward {reward:g}).",
                importance=min(1.0, abs(reward) / 15),
            )
            total_reward += reward
            trained += 1
    return {
        "episodes": rounds,
        "villagers": len(agents),
        "training_steps": trained,
        "total_reward": total_reward,
    }


def main():
    parser = argparse.ArgumentParser(description="Run offline Q-learning practice episodes.")
    parser.add_argument("--rounds", type=int, default=1)
    args = parser.parse_args()
    result = run_training_batch(
        Database(config.DATABASE_PATH, database_url=config.DATABASE_URL),
        rounds=args.rounds,
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()

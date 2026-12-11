import asyncio
import csv
import json
import sqlite3
from pathlib import Path

import httpx
import pytest

from cognitive_backend.main import app
from cognitive_backend import config, inference
from cognitive_backend.database import Database, DatabaseConnection
from cognitive_backend.inference import InferenceBusyError, OllamaRouter
from cognitive_backend.learning import discretize_state, q_values, update_q
from cognitive_backend.memory import retrieve_memories
from cognitive_backend.prompt_builder import MAX_PROMPT_CHARS, build_decision_prompt
from cognitive_backend.schemas import ActionName, ReflectionResult, WorldState
from cognitive_backend.train import run_training_batch
from cognitive_backend.telemetry import Telemetry


def api_call(method: str, path: str, *, json_body=None, params=None, headers=None):
    async def send():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            return await client.request(
                method,
                path,
                json=json_body,
                params=params,
                headers=headers,
            )

    return asyncio.run(send())


def test_q_update_persists_bellman_value(tmp_path: Path):
    database = Database(tmp_path / "test.db")
    state = WorldState(agent_id="a1", name="Maren")
    state_hash = discretize_state(state)
    with database.connection() as connection:
        update_q(connection, "villager_01", state_hash, ActionName.GATHER_FOOD, 10, state_hash)
        values = q_values(connection, "villager_01", state_hash)
    assert values[ActionName.GATHER_FOOD] == 1.5


def test_last_outcome_updates_q_table_and_skill(tmp_path: Path):
    database = Database(tmp_path / "outcome.db")
    state_hash = "last-outcome-state"
    database.record_decision("villager_01", state_hash, ActionName.GATHER_FOOD)
    database.update_previous_outcome(
        "villager_01",
        reward=15,
        success=True,
        sim_time="Day 1, 12:00",
        next_state=state_hash,
    )
    assert database.get_q_values("villager_01", state_hash)[ActionName.GATHER_FOOD] == 2.25
    assert database.get_skills("villager_01")["farming"]["proficiency"] == 1.01


def test_database_adds_norm_event_key_to_older_schema(tmp_path: Path):
    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE norm_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, event_type TEXT NOT NULL,
        sim_day INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    connection.commit()
    connection.close()

    Database(path)
    with sqlite3.connect(path) as migrated:
        columns = {row[1] for row in migrated.execute("PRAGMA table_info(norm_events)")}
    assert "event_key" in columns


def test_postgres_adapter_translates_sqlite_queries():
    adapter = DatabaseConnection(object(), postgres=True)
    assert adapter._prepare(
        "INSERT OR IGNORE INTO skills(agent_id, skill) VALUES (?, ?)"
    ) == "INSERT INTO skills(agent_id, skill) VALUES (%s, %s) ON CONFLICT DO NOTHING"
    assert adapter._prepare(
        "SELECT MIN(3.0, MAX(-1.0, trust_score + ?)) FROM social_graph"
    ) == "SELECT LEAST(3.0, GREATEST(-1.0, trust_score + %s)) FROM social_graph"


def test_scheduled_training_batch_updates_persistent_learning(tmp_path: Path):
    database = Database(tmp_path / "training.db")
    result = run_training_batch(database, rounds=2)

    assert result["training_steps"] == 16
    assert result["villagers"] == 8
    with database.connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM action_events").fetchone()[0] == 16
        assert connection.execute("SELECT SUM(visit_count) FROM q_table").fetchone()[0] == 16
        assert connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 16


def test_telemetry_writes_append_only_jsonl_and_csv(tmp_path: Path):
    telemetry = Telemetry(tmp_path)
    telemetry.record_event("agent_decision", {"action": "GATHER_FOOD"})
    telemetry.record_learning_metric("villager_01", "GATHER_FOOD", 15, True)
    telemetry.record_learning_metric("villager_01", "GATHER_FOOD", -10, False)

    events = (tmp_path / "chronicle.jsonl").read_text(encoding="utf-8").splitlines()
    with (tmp_path / "learning_metrics.csv").open(encoding="utf-8", newline="") as file:
        metrics = list(csv.reader(file))
    assert json.loads(events[0])["event_type"] == "agent_decision"
    assert metrics[0] == ["timestamp", "agent_id", "action", "reward", "success"]
    assert len(metrics) == 3


def test_local_demo_page_is_served():
    response = api_call("GET", "/demo")
    assert response.status_code == 200
    assert "AI Civilization" in response.text
    assert "Decision lab" in response.text


def test_github_pages_origin_can_preflight_api_requests():
    response = api_call(
        "OPTIONS",
        "/agent/decide",
        headers={
            "Origin": "https://shivbatra999.github.io",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://shivbatra999.github.io"


def test_social_event_clamps_trust_and_records_memory(tmp_path: Path, monkeypatch):
    import cognitive_backend.main as main

    monkeypatch.setattr(main, "database", Database(tmp_path / "api.db"))
    response = api_call(
        "POST",
        "/agent/event",
        json_body={
            "event_type": "witnessed_theft",
            "observer_id": "villager_01",
            "target_id": "villager_02",
            "day": 1,
            "details": "Took grain from the common store.",
        },
    )
    assert response.status_code == 200
    assert response.json()["trust"] == -0.5
    details = api_call("GET", "/agent/villager_01")
    assert details.status_code == 200
    assert details.json()["memories"][0]["event_text"] == "Took grain from the common store."


def test_background_lod_decides_without_ollama(tmp_path: Path, monkeypatch):
    import cognitive_backend.main as main

    monkeypatch.setattr(main, "database", Database(tmp_path / "lod.db"))
    response = api_call(
        "POST",
        "/agent/decide",
        json_body={
            "agent_id": "villager_01",
            "name": "Maren",
            "lod_tier": "BACKGROUND",
            "needs": {"hunger": 82, "energy": 40, "health": 100},
            "perception": {
                "nearby_nodes": ["wheat_ripe"],
                "town_stockpile": {"food": 2, "wood": 12},
            },
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["agent_id"] == "villager_01"
    assert result["action"] == ActionName.GATHER_FOOD.value


def test_three_thefts_trigger_a_voteable_law(tmp_path: Path, monkeypatch):
    import cognitive_backend.main as main

    monkeypatch.setattr(main, "database", Database(tmp_path / "norms.db"))
    for day in (1, 1, 2):
        response = api_call(
            "POST",
            "/agent/event",
            json_body={
                "event_type": "witnessed_theft",
                "observer_id": "villager_01",
                "target_id": "villager_02",
                "day": day,
            },
        )
        assert response.status_code == 200
    proposals = main.database
    with proposals.connection() as connection:
        law = connection.execute(
            "SELECT law_id FROM town_charter WHERE proposed_by='norm_emergence'"
        ).fetchone()
    assert law is not None
    for voter_id in ("villager_01", "villager_02", "villager_03", "villager_04", "villager_05"):
        result = api_call(
            "POST",
            f"/town/charter/{law['law_id']}/vote",
            params={"voter_id": voter_id, "approve": "true"},
        )
        assert result.status_code == 200
    active = [law["law_id"] for law in main.database.active_laws()]
    assert law["law_id"] in active
    with main.database.connection() as connection:
        votes = connection.execute(
            "SELECT votes_for FROM town_charter WHERE law_id=?",
            (law["law_id"],),
        ).fetchone()
    assert votes["votes_for"] == 5


def test_memory_retrieval_prefers_semantically_relevant_event():
    memories = [
        {"event_text": "Kael took wheat from the granary.", "importance": 0.4, "sim_day": 1},
        {"event_text": "Maren harvested wheat beside the river.", "importance": 1.0, "sim_day": 2},
    ]
    results = retrieve_memories(memories, "theft from granary", limit=1)
    assert results[0]["event_text"] == "Kael took wheat from the granary."


def test_mentorship_transfers_skill_and_q_priors(tmp_path: Path):
    database = Database(tmp_path / "mentor.db")
    state_hash = "mastered-state"
    with database.connection() as connection:
        database._award_skill(connection, "villager_01", "farming", 130)
        update_q(connection, "villager_01", state_hash, ActionName.GATHER_FOOD, 8, state_hash)
    result = database.mentor("villager_01", "villager_02", "farming", 3.5)
    assert result == {"transferred": True, "priors_copied": 1}
    assert database.get_q_values("villager_02", state_hash)[ActionName.GATHER_FOOD] == 1.2
    assert database.get_skills("villager_02")["farming"]["proficiency"] > 1


def test_gossip_propagates_once_per_day(tmp_path: Path):
    database = Database(tmp_path / "gossip.db")
    database.update_trust("villager_02", "villager_03", -0.8, 1)
    first = database.share_gossip("villager_01", "villager_02", 2)
    repeated = database.share_gossip("villager_01", "villager_02", 2)
    assert first == [{"target_id": "villager_03", "trust": -0.4}]
    assert repeated == []


def test_duplicate_witness_reports_count_as_one_theft(tmp_path: Path):
    database = Database(tmp_path / "norm-dedup.db")
    for _ in range(3):
        database.record_norm_event("witnessed_theft", 1, "thief-theft-1")
    with database.connection() as connection:
        proposal = connection.execute(
            "SELECT 1 FROM town_charter WHERE proposed_by='norm_emergence'"
        ).fetchone()
    assert proposal is None
    database.record_norm_event("witnessed_theft", 1, "thief-theft-2")
    database.record_norm_event("witnessed_theft", 2, "thief-theft-3")
    with database.connection() as connection:
        proposal = connection.execute(
            "SELECT 1 FROM town_charter WHERE proposed_by='norm_emergence'"
        ).fetchone()
    assert proposal is not None


def test_decision_prompt_is_bounded_and_valid_json():
    state = WorldState(
        agent_id="a1",
        name="Maren",
        perception={
            "nearby_nodes": ["wheat_" + ("x" * 100)] * 400,
            "active_laws": ["rule " + ("y" * 200)] * 100,
            "town_stockpile": {"resource_" + str(index): index for index in range(400)},
        },
    )
    prompt = build_decision_prompt(state, {action.value: 0 for action in ActionName}, [])
    assert len(prompt) <= MAX_PROMPT_CHARS
    assert isinstance(json.loads(prompt), dict)


def test_inference_busy_falls_back_instead_of_queueing():
    router = OllamaRouter()
    state = WorldState(agent_id="a1", name="Maren")

    async def hold_lock_and_decide():
        await router._lifecycle_lock.acquire()
        try:
            with pytest.raises(InferenceBusyError):
                await router.decide(state, {}, [])
        finally:
            router._lifecycle_lock.release()

    asyncio.run(hold_lock_and_decide())


def test_nightly_reflection_swaps_models_and_restores_day_model(monkeypatch):
    calls = []

    class FakeClient:
        def __init__(self, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def post(self, url, json):
            calls.append((url, json))
            content = __import__("json").dumps(
                {
                    "beliefs": {"villager_01": ["Protect the granary."]},
                    "proposed_laws": ["Share food during famine."],
                }
            )
            response_json = (
                {"message": {"content": content}}
                if url.endswith("/api/chat")
                else {}
            )
            return httpx.Response(
                200,
                json=response_json,
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(inference.httpx, "AsyncClient", FakeClient)
    router = OllamaRouter()
    result = asyncio.run(router.run_nightly({}, []))

    assert result.beliefs == {"villager_01": ["Protect the granary."]}
    assert router.active_model == config.DAY_MODEL
    generate_models = [
        payload["model"]
        for url, payload in calls
        if url.endswith("/api/generate")
    ]
    assert generate_models == [
        config.DAY_MODEL,
        config.NIGHT_MODEL,
        config.NIGHT_MODEL,
        config.DAY_MODEL,
    ]


def test_nightly_reflection_persists_beliefs_and_agent_votes(tmp_path: Path, monkeypatch):
    import cognitive_backend.main as main

    database = Database(tmp_path / "nightly-api.db")
    law_id = database.propose_law("Share food during famine.")

    class FakeRouter:
        async def run_nightly(self, context, active_laws, pending_laws):
            assert pending_laws[0]["law_id"] == law_id
            return ReflectionResult(
                beliefs={"villager_01": ["Protect the granary."]},
                votes={
                    str(law_id): {
                        voter_id: True
                        for voter_id in (
                            "villager_01",
                            "villager_02",
                            "villager_03",
                            "villager_04",
                            "villager_05",
                        )
                    }
                },
            )

    monkeypatch.setattr(main, "database", database)
    monkeypatch.setattr(main, "router", FakeRouter())
    response = api_call("POST", "/reflection/nightly")

    assert response.status_code == 200
    assert database.get_beliefs("villager_01") == ["Protect the granary."]
    assert database.charter()[0]["active"] == 1

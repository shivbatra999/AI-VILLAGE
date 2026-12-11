import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config
from .schemas import ActionName


SEED_AGENTS = (
    ("villager_01", "Maren", "farmer"),
    ("villager_02", "Kael", "gatherer"),
    ("villager_03", "Sera", "builder"),
    ("villager_04", "Oren", "trader"),
    ("villager_05", "Lio", "farmer"),
    ("villager_06", "Tamsin", "craftsperson"),
    ("villager_07", "Niko", "gatherer"),
    ("villager_08", "Veya", "builder"),
)
DEFAULT_SKILLS = (
    "farming",
    "woodcutting",
    "building",
    "crafting",
    "trading",
    "stealth",
    "persuasion",
)


class DatabaseConnection:
    def __init__(self, connection, *, postgres: bool):
        self._connection = connection
        self._postgres = postgres

    def _prepare(self, sql: str) -> str:
        if not self._postgres:
            return sql
        ignore_conflicts = "INSERT OR IGNORE" in sql
        sql = sql.replace("INSERT OR IGNORE INTO", "INSERT INTO")
        sql = sql.replace("MIN(", "LEAST(").replace("MAX(", "GREATEST(")
        sql = re.sub(r"(?<!\?)\?(?!\?)", "%s", sql)
        if ignore_conflicts:
            sql = sql.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
        return sql

    def execute(self, sql: str, parameters=()):
        return self._connection.execute(self._prepare(sql), parameters)

    def executemany(self, sql: str, parameters):
        return self._connection.executemany(self._prepare(sql), parameters)


class Database:
    def __init__(self, path: Path, database_url: str | None = None):
        self.path = path
        self.database_url = database_url
        if not database_url:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connection(self):
        if self.database_url:
            import psycopg
            from psycopg.rows import dict_row

            raw_connection = psycopg.connect(self.database_url, row_factory=dict_row)
        else:
            raw_connection = sqlite3.connect(self.path, timeout=5)
            raw_connection.row_factory = sqlite3.Row
        connection = DatabaseConnection(
            raw_connection,
            postgres=bool(self.database_url),
        )
        try:
            yield connection
            raw_connection.commit()
        except Exception:
            raw_connection.rollback()
            raise
        finally:
            raw_connection.close()

    def initialize(self):
        with self.connection() as connection:
            schema = """
                CREATE TABLE IF NOT EXISTS agents(
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
                    skills_json TEXT NOT NULL DEFAULT '{}',
                    core_beliefs_json TEXT NOT NULL DEFAULT '[]'
                );
                CREATE TABLE IF NOT EXISTS q_table(
                    agent_id TEXT NOT NULL, state_hash TEXT NOT NULL, action TEXT NOT NULL,
                    q_value REAL NOT NULL, visit_count INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY(agent_id, state_hash, action),
                    FOREIGN KEY(agent_id) REFERENCES agents(id)
                );
                CREATE TABLE IF NOT EXISTS memories(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT NOT NULL,
                    sim_day INTEGER NOT NULL DEFAULT 0, event_text TEXT NOT NULL,
                    importance REAL NOT NULL DEFAULT 0.5, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS social_graph(
                    observer_id TEXT NOT NULL, target_id TEXT NOT NULL, trust_score REAL NOT NULL,
                    last_interaction_day INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY(observer_id, target_id)
                );
                CREATE TABLE IF NOT EXISTS town_charter(
                    law_id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                    rule_text TEXT NOT NULL, proposed_by TEXT NOT NULL DEFAULT 'reflection',
                    votes_for INTEGER NOT NULL DEFAULT 0, votes_against INTEGER NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS agent_decisions(
                    agent_id TEXT PRIMARY KEY, state_hash TEXT NOT NULL, action TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS skills(
                    agent_id TEXT NOT NULL, skill TEXT NOT NULL, proficiency REAL NOT NULL DEFAULT 1.0,
                    xp REAL NOT NULL DEFAULT 0, PRIMARY KEY(agent_id, skill)
                );
                CREATE TABLE IF NOT EXISTS action_events(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT NOT NULL,
                    action TEXT NOT NULL, reward REAL NOT NULL, success INTEGER NOT NULL,
                    sim_time TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS norm_events(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, event_type TEXT NOT NULL,
                    sim_day INTEGER NOT NULL, event_key TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS charter_votes(
                    law_id INTEGER NOT NULL, voter_id TEXT NOT NULL, approve INTEGER NOT NULL,
                    PRIMARY KEY(law_id, voter_id)
                );
                CREATE TABLE IF NOT EXISTS gossip_seen(
                    observer_id TEXT NOT NULL, source_id TEXT NOT NULL, target_id TEXT NOT NULL,
                    sim_day INTEGER NOT NULL,
                    PRIMARY KEY(observer_id, source_id, target_id, sim_day)
                );
                CREATE TABLE IF NOT EXISTS mentorships(
                    mentor_id TEXT NOT NULL, student_id TEXT NOT NULL, skill TEXT NOT NULL,
                    PRIMARY KEY(mentor_id, student_id, skill)
                );
                """
            if self.database_url:
                for statement in schema.split(";"):
                    statement = statement.strip()
                    if statement:
                        statement = statement.replace(
                            "INTEGER PRIMARY KEY AUTOINCREMENT",
                            "BIGSERIAL PRIMARY KEY",
                        )
                        connection.execute(statement)
                norm_columns = {
                    row["column_name"]
                    for row in connection.execute(
                        """SELECT column_name FROM information_schema.columns
                        WHERE table_schema = current_schema() AND table_name = 'norm_events'"""
                    )
                }
            else:
                connection.execute("PRAGMA journal_mode=WAL")
                raw_connection = connection._connection
                raw_connection.executescript(schema)
                norm_columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(norm_events)")
                }
            if "event_key" not in norm_columns:
                connection.execute(
                    "ALTER TABLE norm_events ADD COLUMN event_key TEXT NOT NULL DEFAULT ''"
                )
            for agent_id, name, role in SEED_AGENTS:
                connection.execute(
                    """INSERT OR IGNORE INTO agents(id, name, role, skills_json)
                    VALUES (?, ?, ?, ?)""",
                    (agent_id, name, role, json.dumps({})),
                )
                connection.executemany(
                    "INSERT OR IGNORE INTO skills(agent_id, skill) VALUES (?, ?)",
                    [(agent_id, skill) for skill in DEFAULT_SKILLS],
                )

    def ensure_agent(self, agent_id: str, name: str):
        with self.connection() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO agents(id, name, role) VALUES (?, ?, 'villager')",
                (agent_id, name),
            )
            connection.executemany(
                "INSERT OR IGNORE INTO skills(agent_id, skill) VALUES (?, ?)",
                [(agent_id, skill) for skill in DEFAULT_SKILLS],
            )

    def record_decision(self, agent_id: str, state_hash: str, action: ActionName):
        with self.connection() as connection:
            connection.execute(
                """INSERT INTO agent_decisions(agent_id, state_hash, action) VALUES (?, ?, ?)
                ON CONFLICT(agent_id) DO UPDATE SET state_hash=excluded.state_hash,
                    action=excluded.action""",
                (agent_id, state_hash, action.value),
            )

    def update_previous_outcome(self, agent_id: str, reward: float, success: bool, sim_time: str, next_state: str):
        with self.connection() as connection:
            previous = connection.execute(
                "SELECT state_hash, action FROM agent_decisions WHERE agent_id = ?",
                (agent_id,),
            ).fetchone()
            connection.execute(
                "INSERT INTO action_events(agent_id, action, reward, success, sim_time) VALUES (?, ?, ?, ?, ?)",
                (agent_id, previous["action"] if previous else "UNKNOWN", reward, int(success), sim_time),
            )
            if previous:
                from .learning import update_q

                update_q(
                    connection,
                    agent_id,
                    previous["state_hash"],
                    ActionName(previous["action"]),
                    reward,
                    next_state,
                )
                skill = {
                    ActionName.GATHER_FOOD: "farming",
                    ActionName.GATHER_WOOD: "woodcutting",
                    ActionName.BUILD_SHELTER: "building",
                    ActionName.CRAFT_TOOLS: "crafting",
                    ActionName.TRADE: "trading",
                    ActionName.STEAL: "stealth",
                    ActionName.SOCIALIZE: "persuasion",
                    ActionName.PROPOSE_LAW: "persuasion",
                }.get(ActionName(previous["action"]))
                if skill:
                    self._award_skill(connection, agent_id, skill, 1.0 if success else 0.25)

    def get_q_values(self, agent_id: str, state_hash: str):
        from .learning import q_values

        with self.connection() as connection:
            return q_values(connection, agent_id, state_hash)

    def top_q_values(self, agent_id: str, limit: int = 5):
        with self.connection() as connection:
            rows = connection.execute(
                """SELECT action, q_value, visit_count FROM q_table WHERE agent_id=?
                ORDER BY q_value DESC, visit_count DESC LIMIT ?""",
                (agent_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def add_memory(self, agent_id: str, event_text: str, importance: float = 0.5, sim_day: int = 0):
        with self.connection() as connection:
            connection.execute(
                "INSERT INTO memories(agent_id, sim_day, event_text, importance) VALUES (?, ?, ?, ?)",
                (agent_id, sim_day, event_text, min(1.0, max(0.0, importance))),
            )

    def top_memories(self, agent_id: str, limit: int = 5):
        with self.connection() as connection:
            rows = connection.execute(
                """SELECT event_text, importance, sim_day FROM memories WHERE agent_id = ?
                ORDER BY importance DESC, id DESC LIMIT ?""",
                (agent_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def relevant_memories(self, agent_id: str, query: str, limit: int = 5):
        from .memory import retrieve_memories

        with self.connection() as connection:
            rows = connection.execute(
                """SELECT event_text, importance, sim_day FROM memories
                WHERE agent_id=? ORDER BY id DESC LIMIT 500""",
                (agent_id,),
            ).fetchall()
        return retrieve_memories([dict(row) for row in rows], query, limit)

    def agents(self):
        with self.connection() as connection:
            return [dict(row) for row in connection.execute("SELECT * FROM agents ORDER BY id")]

    def _award_skill(self, connection, agent_id: str, skill: str, xp: float):
        connection.execute(
            """INSERT INTO skills(agent_id, skill, proficiency, xp)
            VALUES (?, ?, MIN(3.0, 1.0 + ? / 100.0), ?)
            ON CONFLICT(agent_id, skill) DO UPDATE SET
                xp = skills.xp + excluded.xp,
                proficiency = MIN(3.0, 1.0 + (skills.xp + excluded.xp) / 100.0)""",
            (agent_id, skill, xp, xp),
        )

    def get_skills(self, agent_id: str):
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT skill, proficiency, xp FROM skills WHERE agent_id=? ORDER BY skill",
                (agent_id,),
            ).fetchall()
            return {row["skill"]: {"proficiency": row["proficiency"], "xp": row["xp"]} for row in rows}

    def mentor(self, mentor_id: str, student_id: str, skill: str, distance: float):
        if mentor_id == student_id:
            return {"transferred": False, "reason": "An agent cannot mentor itself."}
        if distance > 4:
            return {"transferred": False, "reason": "Mentors must be within four nodes."}
        with self.connection() as connection:
            previous = connection.execute(
                "SELECT 1 FROM mentorships WHERE mentor_id=? AND student_id=? AND skill=?",
                (mentor_id, student_id, skill),
            ).fetchone()
            if previous:
                return {"transferred": False, "reason": "This mentorship was already recorded."}
            mentor_skill = connection.execute(
                "SELECT proficiency FROM skills WHERE agent_id=? AND skill=?",
                (mentor_id, skill),
            ).fetchone()
            if not mentor_skill or mentor_skill["proficiency"] <= 2.2:
                return {"transferred": False, "reason": "Mentor skill must exceed 2.2."}
            exists = connection.execute(
                "SELECT 1 FROM agents WHERE id=?", (student_id,)
            ).fetchone()
            if not exists:
                return {"transferred": False, "reason": "Student agent was not found."}
            priors = connection.execute(
                "SELECT state_hash, action, q_value, visit_count FROM q_table WHERE agent_id=?",
                (mentor_id,),
            ).fetchall()
            connection.executemany(
                """INSERT OR IGNORE INTO q_table(agent_id, state_hash, action, q_value, visit_count)
                VALUES (?, ?, ?, ?, ?)""",
                [
                    (student_id, row["state_hash"], row["action"], row["q_value"], row["visit_count"])
                    for row in priors
                ],
            )
            self._award_skill(connection, student_id, skill, 2.5)
            connection.execute(
                "INSERT INTO mentorships(mentor_id, student_id, skill) VALUES (?, ?, ?)",
                (mentor_id, student_id, skill),
            )
            return {"transferred": True, "priors_copied": len(priors)}

    def record_norm_event(self, event_type: str, day: int, event_key: str | None = None):
        with self.connection() as connection:
            if event_key:
                previous = connection.execute(
                    "SELECT 1 FROM norm_events WHERE event_type=? AND event_key=?",
                    (event_type, event_key),
                ).fetchone()
                if previous:
                    return
            connection.execute(
                "INSERT INTO norm_events(event_type, sim_day, event_key) VALUES (?, ?, ?)",
                (event_type, day, event_key or ""),
            )
            triggers = {
                "witnessed_theft": (
                    3,
                    "Shared-store protection",
                    "Theft from shared stores requires a community vote.",
                ),
                "granary_empty": (
                    2,
                    "Famine rationing",
                    "During famine, food from the shared granary is rationed equally.",
                ),
            }
            trigger = triggers.get(event_type)
            if trigger:
                threshold, title, rule = trigger
                count = connection.execute(
                    """SELECT COUNT(DISTINCT CASE WHEN event_key='' THEN CAST(id AS TEXT)
                        ELSE event_key END) AS count FROM norm_events
                    WHERE event_type=? AND sim_day BETWEEN ? AND ?""",
                    (event_type, max(0, day - 1), day),
                ).fetchone()["count"]
                existing = connection.execute(
                    "SELECT 1 FROM town_charter WHERE rule_text=? LIMIT 1",
                    (rule,),
                ).fetchone()
                if count >= threshold and not existing:
                    connection.execute(
                        """INSERT INTO town_charter(title, rule_text, proposed_by)
                        VALUES (?, ?, 'norm_emergence')""",
                        (title, rule),
                    )

    def cast_vote(self, law_id: int, voter_id: str, approve: bool):
        with self.connection() as connection:
            voter_exists = connection.execute(
                "SELECT 1 FROM agents WHERE id=?", (voter_id,)
            ).fetchone()
            if not voter_exists:
                return {"error": "Voter agent was not found."}
            exists = connection.execute(
                "SELECT 1 FROM town_charter WHERE law_id=?", (law_id,)
            ).fetchone()
            if not exists:
                return None
            connection.execute(
                """INSERT INTO charter_votes(law_id, voter_id, approve) VALUES (?, ?, ?)
                ON CONFLICT(law_id, voter_id) DO UPDATE SET approve=excluded.approve""",
                (law_id, voter_id, int(approve)),
            )
            votes = connection.execute(
                """SELECT SUM(approve) AS yes,
                    SUM(CASE WHEN approve=0 THEN 1 ELSE 0 END) AS no,
                    COUNT(*) AS total
                FROM charter_votes WHERE law_id=?""",
                (law_id,),
            ).fetchone()
            electorate = connection.execute(
                "SELECT COUNT(*) AS count FROM agents"
            ).fetchone()["count"]
            votes_for = votes["yes"] or 0
            votes_against = votes["no"] or 0
            connection.execute(
                "UPDATE town_charter SET votes_for=?, votes_against=? WHERE law_id=?",
                (votes_for, votes_against, law_id),
            )
            if votes_for > electorate // 2:
                connection.execute("UPDATE town_charter SET active=1 WHERE law_id=?", (law_id,))
            return {
                "votes_for": votes_for,
                "votes_against": votes_against,
                "votes_total": votes["total"],
            }

    def save_beliefs(self, agent_id: str, beliefs: list[str]):
        with self.connection() as connection:
            connection.execute(
                "UPDATE agents SET core_beliefs_json=? WHERE id=?",
                (json.dumps(beliefs), agent_id),
            )

    def get_beliefs(self, agent_id: str):
        with self.connection() as connection:
            row = connection.execute(
                "SELECT core_beliefs_json FROM agents WHERE id=?",
                (agent_id,),
            ).fetchone()
            return json.loads(row["core_beliefs_json"]) if row else []

    def reflection_context(self):
        with self.connection() as connection:
            agents = connection.execute(
                "SELECT id, name, core_beliefs_json FROM agents ORDER BY id"
            ).fetchall()
            context = {}
            for agent in agents:
                memories = connection.execute(
                    """SELECT event_text FROM memories WHERE agent_id=?
                    ORDER BY importance DESC, id DESC LIMIT 5""",
                    (agent["id"],),
                ).fetchall()
                trust = connection.execute(
                    """SELECT target_id, trust_score FROM social_graph
                    WHERE observer_id=? ORDER BY ABS(trust_score) DESC LIMIT 3""",
                    (agent["id"],),
                ).fetchall()
                context[agent["id"]] = {
                    "name": agent["name"],
                    "beliefs": json.loads(agent["core_beliefs_json"]),
                    "memories": [row["event_text"] for row in memories],
                    "trust": [dict(row) for row in trust],
                }
            return context

    def update_trust(self, observer_id: str, target_id: str, delta: float, day: int):
        with self.connection() as connection:
            connection.execute(
                """INSERT INTO social_graph(observer_id, target_id, trust_score, last_interaction_day)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(observer_id, target_id) DO UPDATE SET
                    trust_score = MIN(1.0, MAX(-1.0, social_graph.trust_score + excluded.trust_score)),
                    last_interaction_day = excluded.last_interaction_day""",
                (observer_id, target_id, delta, day),
            )

    def get_trust(self, observer_id: str, target_id: str) -> float:
        with self.connection() as connection:
            row = connection.execute(
                "SELECT trust_score FROM social_graph WHERE observer_id=? AND target_id=?",
                (observer_id, target_id),
            ).fetchone()
            return float(row["trust_score"]) if row else 0.0

    def top_trust(self, observer_id: str, limit: int = 3):
        with self.connection() as connection:
            rows = connection.execute(
                """SELECT target_id, trust_score FROM social_graph
                WHERE observer_id=? AND trust_score != 0
                ORDER BY ABS(trust_score) DESC LIMIT ?""",
                (observer_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def share_gossip(self, observer_id: str, source_id: str, day: int):
        updates = []
        for item in self.top_trust(source_id):
            target_id = item["target_id"]
            if target_id == observer_id:
                continue
            with self.connection() as connection:
                inserted = connection.execute(
                    """INSERT OR IGNORE INTO gossip_seen(observer_id, source_id, target_id, sim_day)
                    VALUES (?, ?, ?, ?)""",
                    (observer_id, source_id, target_id, day),
                ).rowcount
                if not inserted:
                    continue
                current = connection.execute(
                    "SELECT trust_score FROM social_graph WHERE observer_id=? AND target_id=?",
                    (observer_id, target_id),
                ).fetchone()
                current_trust = float(current["trust_score"]) if current else 0.0
                delta = 0.5 * (float(item["trust_score"]) - current_trust)
                connection.execute(
                    """INSERT INTO social_graph(observer_id, target_id, trust_score, last_interaction_day)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(observer_id, target_id) DO UPDATE SET
                        trust_score=MIN(1.0, MAX(-1.0, social_graph.trust_score + excluded.trust_score)),
                        last_interaction_day=excluded.last_interaction_day""",
                    (observer_id, target_id, delta, day),
                )
                if delta:
                    connection.execute(
                        """INSERT INTO memories(agent_id, sim_day, event_text, importance)
                        VALUES (?, ?, ?, ?)""",
                        (
                            observer_id,
                            day,
                            f"Gossip from {source_id} changed trust in {target_id}.",
                            min(1.0, abs(delta)),
                        ),
                    )
                updated = connection.execute(
                    "SELECT trust_score FROM social_graph WHERE observer_id=? AND target_id=?",
                    (observer_id, target_id),
                ).fetchone()
                updates.append(
                    {
                        "target_id": target_id,
                        "trust": float(updated["trust_score"]),
                    }
                )
        return updates

    def active_laws(self):
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT law_id, title, rule_text FROM town_charter WHERE active=1 ORDER BY law_id"
            ).fetchall()
            return [dict(row) for row in rows]

    def charter(self):
        with self.connection() as connection:
            rows = connection.execute(
                """SELECT law_id, title, rule_text, proposed_by, votes_for, votes_against, active
                FROM town_charter ORDER BY law_id DESC"""
            ).fetchall()
            return [dict(row) for row in rows]

    def propose_law(self, rule_text: str, proposed_by: str = "reflection"):
        with self.connection() as connection:
            existing = connection.execute(
                "SELECT law_id FROM town_charter WHERE rule_text=?",
                (rule_text,),
            ).fetchone()
            if existing:
                return existing["law_id"]
            connection.execute(
                "INSERT INTO town_charter(title, rule_text, proposed_by) VALUES (?, ?, ?)",
                ("Community proposal", rule_text, proposed_by),
            )
            return connection.execute(
                "SELECT law_id FROM town_charter WHERE rule_text=?",
                (rule_text,),
            ).fetchone()["law_id"]

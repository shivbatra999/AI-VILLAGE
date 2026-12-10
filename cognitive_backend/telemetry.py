import csv
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from .config import TELEMETRY_DIR


class Telemetry:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or TELEMETRY_DIR
        self.directory.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record_event(self, event_type: str, payload: dict):
        row = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_type": event_type,
            "payload": payload,
        }
        with self._lock, (self.directory / "chronicle.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, separators=(",", ":"), ensure_ascii=True) + "\n")

    def record_learning_metric(self, agent_id: str, action: str, reward: float, success: bool):
        path = self.directory / "learning_metrics.csv"
        with self._lock, path.open("a", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            if file.tell() == 0:
                writer.writerow(("timestamp", "agent_id", "action", "reward", "success"))
            writer.writerow(
                (
                    datetime.now(timezone.utc).isoformat(),
                    agent_id,
                    action,
                    reward,
                    int(success),
                )
            )


telemetry = Telemetry()

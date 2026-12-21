# Persistence: JSON document store, snapshots, append-only audit log.
import json
import os
import threading
import time

from .utils import json_dumps


class JsonStore:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()

    def save(self, data):
        directory = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(directory, exist_ok=True)
        tmp = self.path + ".tmp"
        with self._lock:
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(json_dumps(data, indent=2))
                fh.write("\n")
            os.replace(tmp, self.path)
        return self.path

    def load(self, default=None):
        if not os.path.exists(self.path):
            return default
        with open(self.path, "r", encoding="utf-8") as fh:
            return json.load(fh)

    def exists(self):
        return os.path.exists(self.path)

    def delete(self):
        if os.path.exists(self.path):
            os.remove(self.path)
            return True
        return False


class AuditLog:
    def __init__(self, path=None):
        self.path = path
        self.records = []
        self._lock = threading.Lock()

    def append(self, event, details=None):
        record = {"ts": time.time(), "event": event, "details": details or {}}
        with self._lock:
            self.records.append(record)
            if self.path:
                directory = os.path.dirname(os.path.abspath(self.path))
                os.makedirs(directory, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as fh:
                    fh.write(json_dumps(record) + "\n")
        return record

    def read_all(self):
        if self.path and os.path.exists(self.path):
            rows = []
            with open(self.path, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line:
                        rows.append(json.loads(line))
            return rows
        return list(self.records)

    def by_event(self, event):
        return [r for r in self.read_all() if r.get("event") == event]


def save_snapshot(path, config, metrics_summary, health):
    store = JsonStore(path)
    snapshot = {"saved_at": time.time(), "config": config.to_dict(),
                "metrics": metrics_summary, "health": health}
    store.save(snapshot)
    return snapshot


def load_snapshot(path):
    return JsonStore(path).load(default=None)

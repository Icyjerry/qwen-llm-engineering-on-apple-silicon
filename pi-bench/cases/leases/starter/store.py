import json
from pathlib import Path


class JobStore:
    def __init__(self, path):
        self.path = Path(path)

    def _read(self):
        return json.loads(self.path.read_text()) if self.path.exists() else []

    def enqueue(self, id, payload):
        jobs = self._read()
        if any(job["id"] == id for job in jobs):
            raise ValueError("duplicate job")
        jobs.append({"id": id, "payload": payload})
        self.path.write_text(json.dumps(jobs))

    def pending(self):
        """All jobs not yet permanently completed, in insertion order."""
        return [job["id"] for job in self._read()]

"""Step provenance and checkpointing for the multi-step pipeline.

Every stage records its input, rule, output and status; checkpoints let a later
run resume from the last completed stage instead of starting over (direction
"失败后无法定位或恢复" is addressed directly).
"""

import json
import os
import time


class StepLog:
    def __init__(self, path):
        self.path = path
        self.steps = []

    def record(self, step, status, **fields):
        entry = {"step": step, "status": status,
                 "ts": time.time(), **fields}
        self.steps.append(entry)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
        return entry

    def failures(self):
        return [s for s in self.steps if s.get("status") == "failed"]


class Checkpoint:
    """JSON checkpoint for one stage; a completed stage can be skipped."""
    def __init__(self, work_dir):
        self.work_dir = work_dir
        os.makedirs(work_dir, exist_ok=True)

    def path(self, stage):
        return os.path.join(self.work_dir, "checkpoint-%s.json" % stage)

    def done(self, stage):
        return os.path.isfile(self.path(stage))

    def save(self, stage, payload):
        with open(self.path(stage), "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, default=str)

    def load(self, stage):
        with open(self.path(stage), encoding="utf-8") as fh:
            return json.load(fh)

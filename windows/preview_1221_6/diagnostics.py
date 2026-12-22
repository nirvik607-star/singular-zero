"""Latest local stage codes only. Never pass text, identifiers or exception details."""
from collections import deque
import json
from pathlib import Path
import time
from uuid import uuid4

BUILD = "1221.6"
PATH = Path(__file__).resolve().parent/".runtime"/"stages.json"


class Stages:
    def __init__(self, enabled, trial=None):
        self.enabled = enabled
        self.trial = trial
        self.rows = deque(maxlen=48)
        self.begin("bar")

    def begin(self, stage):
        self.turn = uuid4().hex[:10]
        self.start = time.monotonic()
        self.mark(stage)

    def mark(self, stage, reason="", turn=None):
        origin = turn or (self.turn,self.start)
        if self.trial:
            self.trial.add(origin[0],stage,code=reason,turn_ms=round((time.monotonic()-origin[1])*1000))
        if not self.enabled:
            return
        self.expire(save=False)
        self.rows.append([round(time.time()),origin[0],
                          round((time.monotonic()-origin[1])*1000),stage,reason])
        self.save()

    def expire(self, save=True):
        changed = False
        while self.rows and self.rows[0][0]<time.time()-600:
            self.rows.popleft()
            changed = True
        if changed and save:
            self.save()

    def save(self):
        try:
            PATH.parent.mkdir(exist_ok=True)
            tmp = PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(build=BUILD,events=list(self.rows))),encoding="ascii")
            tmp.replace(PATH)
        except OSError:
            pass

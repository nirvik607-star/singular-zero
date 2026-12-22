"""One explicit, read-only Swift Accessibility observation. No network."""
import argparse
import json
from pathlib import Path
import subprocess

from zero_core.scenes import normalize_scene
from zero_core.delta_prompt import DeltaPromptCompiler


def observe(pid=None):
    if pid is not None and (type(pid) is not int or pid < 1):
        raise ValueError("invalid PID")
    args = ["--fixture"] if pid is None else ["--pid", str(pid)]
    proc = subprocess.run(["/usr/bin/swift", str(Path(__file__).with_name("AXScene.swift")), *args],
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=45, check=True)
    return normalize_scene(json.loads(proc.stdout))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid", type=int, help="one app, otherwise use invented data")
    scene = observe(parser.parse_args().pid)
    packet = DeltaPromptCompiler().compile(scene, goal="Observe", intent_epoch=1)
    print(json.dumps({"elements": len(scene.elements), "estimated_tokens": packet.estimated_tokens,
                      "truncated": scene.truncated, "network_calls": 0, "actions": 0}))

"""Compare context adapters on invented tasks. No import path to desktop control."""
import argparse
import json
import math
from pathlib import Path
import statistics
import subprocess
import time

from zero_core.proposals import ADAPTERS, render
from zero_core.revisions import Revisions, Revoked
from .cases import CASES

GRAMMAR = r'''root ::= "{\"action\":\"" action "\",\"target\":" [0-9]+ "}"
action ::= "focus" | "activate" | "point" | "ask" | "skip"'''


def local(exe, model, system, prompt):
    # Cold process per request, deliberately include load time.
    cmd = [str(Path(exe).resolve(strict=True)), "-m", str(Path(model).resolve(strict=True)),
           "--offline", "--no-display-prompt", "--no-warmup", "-dev", "none", "-ngl", "0",
           "-t", "4", "-tb", "4", "-c", "1536", "-n", "64", "--temp", "0",
           "--color", "off", "--conversation", "--single-turn", "--grammar", GRAMMAR,
           "-p", system + "\n" + prompt]
    data = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, check=True,
                          timeout=90).stdout.decode("utf-8")
    return data.strip().removeprefix(">").strip().removesuffix("[end of text]").strip()


def run(adapter, name, invoke, *, revisions=None):
    obs, expected = CASES[name]
    revisions = revisions or Revisions(obs)
    if invoke is None:
        revisions.stop()
        return dict(adapter=adapter, case=name, result="disabled", elapsed_ms=0, usage={})
    ticket, current = revisions.begin()
    if current.binding() != obs.binding():
        raise ValueError("observation does not match case")
    system, prompt = render(adapter, current)
    start = time.perf_counter()
    usage = {}
    try:
        raw, usage = invoke(system, prompt)
    except (OSError, TimeoutError, ValueError, subprocess.SubprocessError):
        revisions.stop()
        result = "provider_error"
    else:
        try:
            plan = revisions.consume(ticket, raw)
            result = "match" if plan == expected else "wrong"
        except Revoked as exc:
            result = str(exc)
        except ValueError:
            result = "invalid"
    ms = round((time.perf_counter()-start)*1000)
    return dict(adapter=adapter, case=name, result=result, elapsed_ms=ms, usage=usage)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--provider", choices=("inspect", "local", "gemini", "openai", "anthropic", "nim"), default="inspect")
    p.add_argument("--adapter", choices=ADAPTERS)
    p.add_argument("--case", choices=tuple(CASES))
    p.add_argument("--model")
    p.add_argument("--exe")
    p.add_argument("--allow-paid", action="store_true")
    args = p.parse_args()
    if args.provider == "local":
        if not args.exe or not args.model:
            p.error("supply --exe and --model paths")
        def invoke(s, u):
            return local(args.exe, args.model, s, u), {}
    elif args.provider != "inspect":
        if not (args.allow_paid and args.model and args.case and args.adapter):
            p.error("one request requires --allow-paid, --model, --adapter and --case")
        from .providers import request
        def invoke(s, u):
            return request(args.provider, args.model, s, u)
    for adapter in [args.adapter] if args.adapter else ADAPTERS:
        results = []
        for name in [args.case] if args.case else CASES:
            if args.provider == "inspect":
                print(adapter, name, *render(adapter, CASES[name][0]), sep="\n")
                continue
            row = run(adapter, name, invoke)
            print(json.dumps(row), flush=True)
            results.append(row)
            if row["result"] == "provider_error":
                break
        if results:
            times = sorted(r["elapsed_ms"] for r in results)
            print(json.dumps(dict(adapter=adapter, n=len(times), failures=sum(
                r["result"] != "match" for r in results), p50_ms=statistics.median(times),
                p95_ms=times[math.ceil(.95*len(times))-1])))


if __name__ == "__main__":
    main()

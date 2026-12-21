"""Bounded, opt-in provider comparison on public invented scenes. No actuator."""
import argparse
from datetime import datetime, timezone
from getpass import getpass
import json
import math
import statistics
import sys
import time

from zero_core.proposals import ADAPTERS
from .compare import run
from .loop_trial import run_trial
from .providers import ProviderError, request

NAMES = ("workspace", "browser", "studio", "ambiguous", "correction", "cancel", "reordered")
LIMIT = 18


class Meter:
    def __init__(self, provider, model, key, spacing):
        self.provider = provider
        self.model = model
        self.key = key
        self.spacing = spacing
        self.last = None
        self.calls = 0
        self.error = None
        self.usage = {}
        self.ms = []

    def invoke(self, system, prompt):
        if self.calls >= LIMIT or self.error or len(system) + len(prompt) > 4096:
            self.error = self.error or "limit"
            raise ProviderError(self.error)
        if self.last is not None:
            time.sleep(max(0, self.last + self.spacing - time.perf_counter()))
        self.calls += 1
        self.last = time.perf_counter()
        try:
            answer, usage = request(self.provider, self.model, system, prompt, key=self.key)
            if not {"input_tokens", "output_tokens"} <= usage.keys():
                raise ProviderError("missing_usage")
        except ProviderError as exc:
            self.error = str(exc)
            raise
        except (OSError, ValueError) as exc:
            self.error = "transport" if isinstance(exc, OSError) else "invalid_response"
            raise
        finally:
            self.ms.append(round((time.perf_counter() - self.last) * 1000))
        for name, number in usage.items():
            self.usage[name] = self.usage.get(name, 0) + number
        return answer, usage


def pair(provider, model, *, key=None, spacing=13, emit=print):
    if provider not in ("gemini", "openai"):
        raise ValueError("unsupported provider")
    meter = Meter(provider, model, key, spacing)
    results = []
    for index, name in enumerate((*NAMES, "two_turns")):
        # Alternate which adapter goes first. Do not re-run a failed request.
        for adapter in ADAPTERS[::1 if index % 2 == 0 else -1]:
            start = len(meter.ms)
            if name == "two_turns":
                report = run_trial(adapter, name, lambda s, u: meter.invoke(s, u)[0])
                result = report.outcome
            else:
                result = run(adapter, name, meter.invoke)["result"]
            row = dict(adapter=adapter, case=name, result=meter.error or result,
                       request_ms=meter.ms[start:])
            results.append(row)
            emit(row)
            if meter.error:
                break
        if meter.error:
            break
    for adapter in ADAPTERS:
        subset = [r for r in results if r["adapter"] == adapter and r["case"] in NAMES]
        if subset:
            times = sorted(sum(r["request_ms"]) for r in subset)
            emit(dict(adapter=adapter, one_step=len(subset),
                      failures=sum(r["result"] != "match" for r in subset),
                      p50_ms=statistics.median(times), p95_ms=times[math.ceil(.95 * len(times))-1]))
    emit(dict(utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
              provider=provider, model=model, calls=meter.calls, usage=meter.usage,
              error=meter.error, complete=len(results) == 16 and not meter.error))
    return 2 if meter.error else int(any(r["result"] not in ("match", "observed") for r in results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("gemini", "openai"), required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--ask-key", action="store_true")
    args = parser.parse_args()
    if not args.allow_paid:
        parser.error("up to 18 potentially billable calls require --allow-paid")
    if args.ask_key and not sys.stdin.isatty():
        parser.error("key prompt requires an interactive terminal")
    key = getpass("Temporary provider key: ") if args.ask_key else None
    return pair(args.provider, args.model, key=key,
                emit=lambda row: print(json.dumps(row), flush=True))


if __name__ == "__main__":
    raise SystemExit(main())

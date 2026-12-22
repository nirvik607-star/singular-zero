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
from zero_core.spend import MODEL_PRICING, BudgetExceeded, SpendLedger, estimate_cost
from .compare import run
from .loop_trial import run_trial
from .providers import ProviderError, request

NAMES = ("workspace", "browser", "studio", "ambiguous", "correction", "cancel", "reordered")
LIMIT = 18


class Meter:
    def __init__(self, provider, model, key, spacing, *, thinking_level="LOW",
                 cache_write_opt_out=False, ledger=None):
        self.provider = provider
        self.model = model
        self.key = key
        self.spacing = spacing
        self.thinking_level = thinking_level
        self.cache_write_opt_out = cache_write_opt_out
        self.ledger = ledger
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
        kwargs = {"key": self.key}
        if self.thinking_level != "LOW":
            kwargs["thinking_level"] = self.thinking_level
        if self.cache_write_opt_out:
            kwargs["cache_write_opt_out"] = True
        if self.ledger is not None:
            kwargs["ledger"] = self.ledger
        try:
            answer, usage = request(self.provider, self.model, system, prompt, **kwargs)
            if not {"input_tokens", "output_tokens"} <= usage.keys():
                raise ProviderError("missing_usage")
        except BudgetExceeded as exc:
            self.error = "budget_exceeded"
            raise ProviderError(self.error) from exc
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


def pair(provider, model, *, key=None, spacing=13, emit=print,
         thinking_level="LOW", budget_usd=None, cache_write_opt_out=False):
    if provider not in ("gemini", "openai"):
        raise ValueError("unsupported provider")
    ledger = SpendLedger(cap_usd=budget_usd) if budget_usd is not None else None
    meter = Meter(provider, model, key, spacing, thinking_level=thinking_level,
                  cache_write_opt_out=cache_write_opt_out, ledger=ledger)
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
    cached_tokens = meter.usage.get("cached_tokens", 0)
    if ledger is not None:
        estimated_cost_usd = round(ledger.spent_usd, 6)
    elif model in MODEL_PRICING:
        estimated_cost_usd = round(estimate_cost(
            model,
            input_tokens=meter.usage.get("input_tokens", 0),
            output_tokens=meter.usage.get("output_tokens", 0),
            cached_tokens=cached_tokens,
            cache_write_opt_out=cache_write_opt_out,
        ), 6)
    else:
        estimated_cost_usd = None
    emit(dict(utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
              provider=provider, model=model, calls=meter.calls, usage=meter.usage,
              cached_tokens=cached_tokens, estimated_cost_usd=estimated_cost_usd,
              error=meter.error, complete=len(results) == 16 and not meter.error))
    return 2 if meter.error else int(any(r["result"] not in ("match", "observed") for r in results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("gemini", "openai"), required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--thinking", choices=("MINIMAL", "LOW", "MEDIUM", "HIGH"), default="LOW")
    parser.add_argument("--budget-usd", type=float, default=None)
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--ask-key", action="store_true")
    args = parser.parse_args()
    if not args.allow_paid:
        parser.error("up to 18 potentially billable calls require --allow-paid")
    if args.ask_key and not sys.stdin.isatty():
        parser.error("key prompt requires an interactive terminal")
    key = getpass("Temporary provider key: ") if args.ask_key else None
    return pair(args.provider, args.model, key=key, thinking_level=args.thinking,
                budget_usd=args.budget_usd,
                emit=lambda row: print(json.dumps(row), flush=True))


if __name__ == "__main__":
    raise SystemExit(main())


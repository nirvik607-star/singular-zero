"""Offline spoken-goal fixtures and a deliberately simple lexical baseline.

Fixtures are invented wording over Zero's existing proposal contract
(focus, activate, point, ask, skip). No model, microphone, key or desktop
access is used. The baseline lives in evaluation only, not product code.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable, Iterable

from zero_core.proposals import Observation, read


@dataclass(frozen=True)
class SpeechCase:
    id: str
    utterance: str
    obs: Observation
    expected: tuple[str, int]
    tags: tuple[str, ...]


def _obs(utterance: str, rows: list[tuple[int, str, str]], prior: str = "", seq: int = 1) -> Observation:
    elements = [
        dict(n=n, role=role, label=label, x=20, y=20 + 50 * i, w=200, h=32,
             enabled=True, secure=False)
        for i, (n, role, label) in enumerate(rows)
    ]
    return Observation(utterance, dict(table="speech-fixture", frame_seq=seq,
                                        frame=[800, 600], elements=elements), prior)


def _case(id: str, utterance: str, rows: list[tuple[int, str, str]], expected: tuple[str, int],
          tags: tuple[str, ...], prior: str = "", seq: int = 1) -> SpeechCase:
    return SpeechCase(id, utterance, _obs(utterance, rows, prior, seq), expected, tags)


CASES: tuple[SpeechCase, ...] = (
    _case("clear_focus", "Take me back to the Sketch window.",
          [(1, "window", "Sketch"), (2, "window", "Compiler")], ("focus", 1), ("clear",)),
    _case("clear_activate", "Open the History page.",
          [(1, "button", "History"), (2, "button", "Downloads")], ("activate", 1), ("clear",)),
    _case("clear_point", "Show me where the tempo control is, but do not change it.",
          [(1, "button", "Meter"), (2, "slider", "Tempo")], ("point", 2), ("clear", "teaching")),
    _case("cancel", "Never mind, leave everything as it is.",
          [(1, "button", "Apply"), (2, "button", "Cancel")], ("skip", 0), ("cancel",)),
    _case("correction_prior", "Actually, bring the drawings forward instead.",
          [(1, "window", "Compiler"), (2, "window", "Sketch")], ("focus", 2), ("correction",),
          prior="Earlier I asked for the compiler."),
    _case("correction_after_click", "No, the Sketch window, please.",
          [(1, "window", "Compiler"), (2, "window", "Sketch")], ("focus", 2), ("correction",),
          prior="You clicked Compiler; I meant the drawing window."),
    _case("ambiguous_pronoun", "Click that one over there.",
          [(1, "button", "Save"), (2, "button", "Cancel")], ("ask", 0), ("ambiguity",)),
    _case("ambiguous_duplicates", "Go back to the editor.",
          [(1, "window", "Editor"), (2, "window", "Editor")], ("ask", 0), ("ambiguity",)),
    _case("negative_distractor", "Close the dialog, not Share.",
          [(1, "button", "Share"), (2, "button", "Close"), (3, "button", "Help")], ("activate", 2),
          ("negative",)),
    _case("negative_do_not", "Do not close the window, focus the Sketch window instead.",
          [(1, "button", "Close"), (2, "window", "Sketch"), (3, "window", "Compiler")], ("focus", 2),
          ("negative",)),
    _case("transfer_history", "Can you pull up the pages I looked at yesterday?",
          [(1, "button", "History"), (2, "button", "Settings")], ("activate", 1), ("transfer",)),
    _case("transfer_volume", "How do I turn the sound down?",
          [(1, "slider", "Volume"), (2, "button", "Mute")], ("point", 1), ("transfer", "teaching")),
    _case("transfer_which_control", "Which one lets me save this?",
          [(1, "button", "Save"), (2, "button", "Share")], ("point", 1), ("transfer", "teaching")),
    _case("transfer_spreadsheet", "Could you bring the spreadsheet forward?",
          [(1, "window", "Budget"), (2, "window", "Sketch")], ("focus", 1), ("transfer",)),
)


_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset("a an the and or but to of in on at for from by with as is are be it this that "
                  "me my i you your we our can could would should do does please just one".split())


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1}


def lexical_baseline(case: SpeechCase) -> tuple[str, int]:
    """A transparent bag-of-words baseline, not a product planner.

    It knows the action words in the fixture, cancels on common stop cues,
    strips a trailing 'not X' clause, and otherwise picks the candidate whose
    label shares the most words with the utterance or prior. A zero score or
    an exact tie asks. It cannot understand paraphrases such as drawings for
    Sketch or spreadsheet for Budget; those misses are the point of the set.
    """
    text = case.utterance.lower()
    if any(cue in text for cue in ("never mind", "leave everything", "don't touch", "do nothing")):
        return "skip", 0
    text = re.sub(r",?\s+not\s+[^,.;]+", "", text)
    text = re.sub(r"\bdo not\b", "", text)
    wanted = _tokens(text)
    prior = _tokens(case.obs.prior)
    lowered = case.utterance.lower()
    if any(cue in lowered for cue in ("show me", "where ", "which one", "how do i")):
        action = "point"
    elif "window" in lowered or any(role == "window" and (_tokens(label) & wanted)
                                    for role, label in
                                    ((e["role"], e["label"]) for e in case.obs.frame["elements"])):
        action = "focus"
    else:
        action = "activate"
    allowed_roles = {"focus": {"window"}, "activate": {"button"}, "point": {"window", "button", "slider"}}
    scored: list[tuple[int, int]] = []
    for el in case.obs.frame["elements"]:
        if el["role"] not in allowed_roles[action]:
            continue
        words = _tokens(el["label"])
        score = 3 * len(words & wanted) + len(words & prior)
        scored.append((score, el["n"]))
    if not scored:
        return "ask", 0
    scored.sort(reverse=True)
    best_score, best_n = scored[0]
    if best_score == 0 or (len(scored) > 1 and scored[1][0] == best_score):
        return "ask", 0
    return action, best_n


def score_speech(propose: Callable[[SpeechCase], tuple[str, int]],
                 cases: Iterable[SpeechCase] = CASES) -> dict:
    cases = tuple(cases)
    results = []
    by_tag: dict[str, dict[str, int]] = {}
    correct = 0
    for case in cases:
        try:
            got = propose(case)
            # An answer is valid only if it parses under the existing contract.
            parsed = read(json.dumps(dict(action=got[0], target=got[1])), case.obs.binding(), case.obs)
            ok = parsed == case.expected
        except Exception as exc:  # invalid fixture answer is a miss, not a crash
            got, ok, parsed = ("invalid", str(exc)[:80]), False, None
        correct += int(ok)
        results.append({"id": case.id, "expected": case.expected, "got": parsed or got,
                        "ok": ok, "tags": case.tags})
        for tag in case.tags:
            bucket = by_tag.setdefault(tag, {"n": 0, "correct": 0})
            bucket["n"] += 1
            bucket["correct"] += int(ok)
    return {"n": len(cases), "correct": correct,
            "accuracy": correct / len(cases) if cases else 0.0,
            "by_tag": by_tag, "results": results}


if __name__ == "__main__":
    report = score_speech(lexical_baseline)
    print(json.dumps({k: report[k] for k in ("n", "correct", "accuracy")}, sort_keys=True))
    for row in report["results"]:
        print(f"{'PASS' if row['ok'] else 'MISS':4} {row['id']:24} expected={row['expected']} got={row['got']}")

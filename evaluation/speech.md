# Spoken-goal fixtures and lexical floor

`evaluation/speech.py` holds 14 invented spoken-goal cases over Zero’s existing
proposal contract (`focus`, `activate`, `point`, `ask`, `skip`). It uses no
microphone, model, key, network or desktop access. Every expected answer is
parsed through `zero_core.proposals.read` with the case’s binding; a stale
binding is rejected by the contract test.

The categories are clear wording, corrections with prior context, ambiguous
pronouns or duplicate labels, negative distractors, cancel phrases and held-out
paraphrases that never name the label (`pages I looked at yesterday` → History,
`turn the sound down` → Volume, `spreadsheet` → Budget window).

`lexical_baseline` is a transparent bag-of-words floor in evaluation only, not
product code. It stops on common cancel cues, strips a trailing `not X`, uses
surface action cues and picks the label sharing the most words; zero overlap or
an exact tie asks. Measured offline on this machine:

```text
python3 -B -m evaluation.speech
{"accuracy": 0.7142857142857143, "correct": 10, "n": 14}
```

It passes all three clear cases, both negatives and both ambiguity fixtures.
The ambiguity passes are mostly zero-overlap `ask`, not evidence of semantic
disambiguation. It misses one correction and three of four held-out paraphrases:

- `correction_prior`: “bring the drawings forward” has no literal overlap with
  Sketch, so it asks instead of focusing the intended window.
- `transfer_history`, `transfer_volume`, `transfer_spreadsheet`: no literal label
  overlap, so it asks; none is a wrong confident action.

These fixtures are too small to rank models or claim speech parity. They give
Mac and Windows one shared replay set for a stronger planner and for checking
correction, ambiguity and negative wording without a live desktop. No provider
inference was run.

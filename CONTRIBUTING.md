# Working across two operating systems

## Update etiquette

Every contributor and agent starts by reading [UPDATES.md](UPDATES.md) and checking `git status --short --branch`. Keep one UTC entry per focused edit group. Commit all related files together when authorized. Git timestamps each commit and connects every changed line to its history. Individual editor saves are outside this log. Avoid timestamp comments throughout source files.

1. Describe what changed, evidence and the next unresolved question in one row of at most 300 characters. Name the platform. Label mocked, simulated, real-model and user-confirmed results accurately. No secrets, transcripts, personal data or raw model output.
2. From the repository root run the command below, replacing the four arguments. It uses the UTC clock, retains eight rows and makes no network calls. Stage the reviewed files and UPDATES.md together. Check the staged row before committing. Without commit permission, leave the note beside the changes and say what remains local.

```sh
python -B tools/update.py add "Mac" "Translated AX roles" "Offline fixture passed" "Test stale focus"
git add -- UPDATES.md
python -B tools/update.py check
```

3. For multi-commit PRs CI validates the whole range against the base branch using `python -B tools/update.py check --base <sha>`. It verifies all rows parse cleanly (`<= 8` rows, `<= 300` chars/row), timestamps are non-increasing, at least one fresh row is added, and non-evicted base rows stay intact in order.
4. For older context use `git log -8 --format="%cI %h %s"` or `git log -1 --format="%cI %h %s" -- path/to/file`. Use `git blame --date=iso-strict -- path/to/file` for a particular line. Detailed evidence belongs in evaluation/ or the relevant guide. Change HANDOFF.md only when the next decision changes.
5. For parallel Windows and Mac branches: if `main` advances first, preserve the other platform's rows, rebase your topic branch onto `upstream/main`, and regenerate your newest row on top with `python -B tools/update.py add`. Never rewrite shared history to resolve a log conflict. Confirm the pushed commit before reporting it public.

## Parallel development

Use one upstream repository. The Windows owner tests from main. A Mac developer can fork it on GitHub without write access, clone their fork, then add the upstream once. Use a new branch per change.

```sh
git remote add upstream https://github.com/nirvik607-star/singular-zero.git
git fetch upstream
git switch -c codex/mac-observation upstream/main
python3 -B -m unittest discover -s tests
swift macos/Observe.swift --fixture | python3 -B -m evaluation.check_inventory --fixture
```

Push the topic branch to your fork and open a draft pull request to upstream main. Keep credentials in your own account. Never share an API key in code, a chat or a PR.

| If the improvement is… | Put it here | How Windows receives it |
| --- | --- | --- |
| Context selection, planner comparison, uncertainty handling, validation | zero_core/ and evaluation/ | Import the same implementation and replay on both OSes. |
| AppKit, Accessibility, overlay placement, gesture mechanics | macos/ | Add a platform-neutral fixture describing the intent and expected state. Link a Windows counterpart with UIA or native equivalent. |
| A desktop-specific defect | windows/ or macos/ | Add a redacted regression and a near miss. Mark the other OS untested until verified. |

Include the mechanism, evidence, dependency origin, data leaving the device, rollback, missing platform work and any user-visible changes. Active CI in [.github/workflows/check.yml](.github/workflows/check.yml) runs shared contract tests, `tools/check_repo.py`, PR update-etiquette verification, offscreen Windows tests and the macOS Swift fixture automatically. Real device or speech results are separate. Avoid long-lived platform branches and copying directories across forks.

For a fresh Windows checkout use [Windows setup](windows/README.md). Keep personal model files outside tracked paths and compare the exact commit on both machines. Only contribute material you have permission to share.

# Working across two operating systems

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

Include the mechanism, evidence, dependency origin, data leaving the device, rollback, missing platform work and any user-visible changes. Run the shared checks on both platforms. A maintainer with workflow permission can review and move [the CI template](ci/check.yml) to `.github/workflows/check.yml` to run those checks and the Swift fixture automatically. Automation is currently inactive. Real device or speech results are separate. Avoid long-lived platform branches and copying directories across forks.

For a fresh Windows checkout use [Windows setup](windows/README.md). Keep personal model files outside tracked paths and compare the exact commit on both machines. Only contribute material you have permission to share.

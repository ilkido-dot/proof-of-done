# Development notes: what went wrong while building this

This setup was built by having two Claudes check each other's work: one designed it in the chat interface, and Claude Code checked and fixed it in a real environment. Four lessons came out of the first day. They're written below in the `lessons.md` format, which also makes them a format example.

They are not included in the `lessons.md` you install. A lesson file should hold only mistakes you have made yourself. Someone else's lessons just make Claude read a pile of irrelevant entries every time it starts work.

## L01: the test environment didn't match the real one

```
[L01] Mistake: the integration test ran in a folder with git init, so it passed; but the projects actually in use had no git, so the gate couldn't see files changed from the shell / Cause: didn't check the user's real working environment before designing the test, and used a convenient test setup instead; the limitation was written in the README but never compared against the actual projects / Fix: before designing acceptance steps, check the real environment; when the test setup differs from reality, spell out how
Applies when: designing tests or acceptance steps for the user / Last triggered: 2026-12-02
```

What changed: the gate now scans files when there's no git, and the README's live test runs in a folder without git.

## L02: two rules both wanted the end of the reply

```
[L02] Mistake: didn't notice that the Learning output style and the verification report both required being last in the reply / Cause: inference: signs of the output style (such as the ✶ Insight blocks) had been in the conversation all along, but were treated as ordinary content; the design looked only at the rule being added, not at the rules already in effect / Fix: before adding a rule about reply format or endings, list every other source that also controls the format (output styles, plugins, system instructions) and make sure they don't conflict
Applies when: adding or changing a rule about reply format / Last triggered: 2026-12-02
```

What changed: `CLAUDE.md` says the verification report goes before Learn by Doing, and the gate's block message says so too.

## L03: setting a limit from too small a sample

```
[L03] Mistake: measured the scan time on a project with only 20 files and multiplied by 2–3 to get a limit of about 6 ms, which nearly any project would exceed / Cause: didn't check whether the calibration sample was representative before choosing how to set the limit, and didn't separate "a public default" from "tuning for one project" / Fix: set a limit from what it protects (here, an acceptable wait); use measurements only to confirm the limit is enough, not to derive it
Applies when: setting limits, thresholds or timeouts in code / Last triggered: 2026-12-02
```

What changed: the limit became a fixed 0.5 seconds and 10,000 files, adjustable through environment variables.

## L04: the pre-release check missed git history

```
[L04] Mistake: the privacy check before release searched only the current files, not the git history or commit author info / Cause: thought of "what gets published" as "the current files", without realizing a push publishes the history and author emails too / Fix: checks before publishing anything must cover every commit's content and author info
Applies when: preparing to publish a repo, or sharing a folder that includes git history / Last triggered: 2026-12-02
```

What changed: the pre-release check now covers git history and commit author info.

## Observation

None of the four was caught by self-checking. Claude Code found L01–L03 while checking the chat side's design in a real environment, and the chat side found L04 while checking Claude Code's output. Four entries is too small a sample to draw conclusions from, but "have the other side verify" looks worth making a standard step.

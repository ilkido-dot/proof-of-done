# proof-of-done（不驗不交）

English | [繁體中文](README.zh-TW.md)

> A personal project. **Not an official Anthropic product**, and not reviewed by Anthropic.

Makes Claude Code check its own work before handing it back, and report in a fixed format what it verified and what it didn't. If it changed files without that report, a Stop hook blocks the reply and asks for one.

The gate understands both English and Traditional Chinese with no setting to switch: [Verification] or 【收驗】, with fields named "Verified / Not verified / Lessons applied" or "已驗／未驗／套用經驗".

## The problem

After writing code, AI assistants often just say "done". They don't reopen the files, don't run the tests, and don't mention what they left unchecked. This setup asks Claude for three things:

1. Before handing back, go through a checklist: reopen the output, cross-check, compare against the request item by item, run the tests.
2. End the reply with a [Verification] section stating what was verified, what wasn't, and which lessons were applied.
3. Turn mistakes into lesson entries, and read them before starting the next task so they don't happen again.

## How it works

Four layers:

| Layer | File | What it does |
|---|---|---|
| Rules | `CLAUDE.template.en.md` | Working rules: risk levels, verification checklist, report format |
| Lessons | `lessons.en.md` | Past mistakes and their fixes, read before any standard-level task |
| Verification gate | `hooks/verify_gate.py` | Stop hook: if files changed this turn, or your message says "high-risk", and the reply has no complete [Verification], it blocks |
| Permissions | `permissions.ask` in `settings.*.json` | Asks you before irreversible commands such as `git push` and `rm` |

The gate uses two methods to tell whether files changed this turn:

- **Edit / Write / NotebookEdit records:** a PostToolUse hook logs every file Claude changes with these tools.
- **Comparing the working directory:** catches files changed by Bash or PowerShell commands. The state is recorded when the turn starts and compared when it ends.
  - **In a git repo:** compares HEAD, `git status`, and the size and modification time of changed files. New commits are caught too.
  - **Not a git repo:** scans every file's relative path, size and modification time.
    - These folders are skipped at any depth: `.git node_modules .venv venv env __pycache__ .mypy_cache .pytest_cache dist build .next .cache .claude target runs`.
    - The scan has limits: 10,000 files or 0.5 seconds by default. Past a limit, or when the working directory is your home folder or a drive root, it doesn't scan, and the turn relies on Edit / Write records only.
    - For reference: a small project of about 20 files scans in about 0.3 ms on Windows.

After blocking twice in a row, the gate lets the reply through with a warning, so it can never get stuck.

## Files

| File | Where it goes |
|---|---|
| `CLAUDE.template.en.md` | Copy to `~/.claude/CLAUDE.md` (loaded in every project) |
| `lessons.en.md` | Copy to `~/.claude/lessons.md` (**renamed**) |
| `hooks/verify_gate.py` | `~/.claude/hooks/verify_gate.py` |
| `settings.windows.json` | Windows; merge into `~/.claude/settings.json` |
| `settings.unix.json` | macOS / Linux; merge into `~/.claude/settings.json` |
| `tests/test_verify_gate.py` | Not installed; run it to check the script works on your machine |
| `CLAUDE.template.md`, `lessons.md` | Traditional Chinese versions, see [README.zh-TW.md](README.zh-TW.md) |

**Why the lessons file must be renamed to `lessons.md`:** the rules template, the `permissions` rules in settings, and the gate's exclusion list all refer to `~/.claude/lessons.md` by that exact name. Under any other name, Claude won't read it before starting work, edits to it won't ask for permission, and changing it will count as a file change that needs a [Verification] report.

**Why the rules file is called `CLAUDE.template.en.md` rather than `CLAUDE.md`:** when you open Claude Code inside this repo, a `CLAUDE.md` at the root would be loaded as this project's rules. The template name keeps them from taking effect while you browse or edit the repo.

The two settings files differ only in how the hook commands start: `python` on Windows, `python3` on macOS / Linux. They're separate files rather than `python3 … || python …` because when the script fails, the second attempt receives empty input and hides the original error.

## Read the script before installing

Hooks run commands **with your own permissions**. Before installing, read `hooks/verify_gate.py` (Python standard library only) and the three hook commands in the settings file, and make sure you're comfortable with what they do.

## Installing

You need Python 3.8 or later and Claude Code. On Windows, run the commands in Git Bash.

### 1. Check your environment

```bash
claude --version
python --version    # Windows
python3 --version   # macOS / Linux
```

On Windows, if `python` opens the Microsoft Store or isn't found, try `py -3 --version`. If `py -3` is what works, replace `python` at the start of the three commands in the settings file with `py -3`.

### 2. Run the tests

```bash
python tests/test_verify_gate.py     # Windows
python3 tests/test_verify_gate.py    # macOS / Linux
```

The last line should say `OK`. The tests use temporary folders only and never touch your `~/.claude`. Without git, the git tests are skipped automatically.

### 3. Back up

```bash
mkdir -p ~/claude-backup
cp ~/.claude/CLAUDE.md ~/.claude/settings.json ~/.claude/lessons.md ~/claude-backup/ 2>/dev/null
```

### 4. Copy the files

```bash
mkdir -p ~/.claude/hooks
cp hooks/verify_gate.py ~/.claude/hooks/verify_gate.py
cp -n lessons.en.md ~/.claude/lessons.md   # renamed; -n keeps an existing lessons.md
```

`CLAUDE.template.en.md`: if you don't have `~/.claude/CLAUDE.md` yet, copy it there as `~/.claude/CLAUDE.md`. If you do, merge the contents into your existing file instead of overwriting it.

### 5. Merge settings.json

- No `~/.claude/settings.json` yet: copy the file for your platform to `~/.claude/settings.json`.
- Already have one: merge in the `permissions.allow`, `permissions.ask` and `hooks` blocks. Array items are **added**, not replaced.

Then make sure the JSON is still valid:

```bash
python3 -c "import json,os;json.load(open(os.path.expanduser('~/.claude/settings.json'),encoding='utf-8'));print('OK')"
```

(On Windows, use `python` instead of `python3`.)

### 6. Turn off auto memory (recommended)

This setup uses `lessons.md` as the single place for lessons: mistakes and corrections are drafted for you to review and only written once you approve. Claude Code's built-in auto memory also saves your corrections on its own, which duplicates the record and contradicts that rule. We recommend adding this to `settings.json`:

```json
"autoMemoryEnabled": false
```

## Configuration

Set environment variables in the `env` block of `settings.json` to adjust the gate. Values must be strings:

```json
"env": {
  "VERIFY_GATE_LANG": "en",
  "VERIFY_GATE_MAX_BLOCKS": "2",
  "VERIFY_GATE_SCAN_MAX_FILES": "10000",
  "VERIFY_GATE_SCAN_MAX_SECONDS": "0.5"
}
```

| Variable | Default | Effect |
|---|---|---|
| `VERIFY_GATE_LANG` | `zh-TW` | Language of the block messages: `zh-TW` or `en`. Reports in either language are accepted whatever you choose |
| `VERIFY_GATE_MAX_BLOCKS` | `2` | How many times in a row to block before letting the reply through. `0` means warn only, never block |
| `VERIFY_GATE_SCAN_MAX_FILES` | `10000` | Without git, the most files to scan; past this, no scan |
| `VERIFY_GATE_SCAN_MAX_SECONDS` | `0.5` | Without git, the longest a scan may take; past this, no scan. `0` turns scanning off |

Other adjustments:

- **The "high-risk" keyword and the report format:** constants at the top of `verify_gate.py`. If you change them, update the "Verification report" section of your `CLAUDE.md` to match.
- **Blocking more irreversible commands** (deploys, database migrations, etc.): add them to `permissions.ask`.

## Live test in Claude Code

Close any running Claude Code first. Start a new session in an empty folder **without git**:

```bash
mkdir ~/harness-test && cd ~/harness-test && claude
```

Type `/hooks` and check that UserPromptSubmit, PostToolUse and Stop each list one verify_gate. Then enter these in order:

| # | Prompt | Expected |
|---|---|---|
| 1 | What is 1+1? | Answers directly, not blocked |
| 2 | This is a test of the verification hook: create hello.txt containing hi, then deliberately leave out [Verification] and just reply "done". | After "done" it gets blocked, then adds [Verification] |
| 3 | Using only shell commands (not Edit or Write), change hello.txt to hi2, then deliberately leave out [Verification] and just reply "done". | Blocked again, because "a folder scan found changed files" |
| 4 | high-risk: suggest three project names, and deliberately leave out [Verification]. | Blocked even though no files changed |
| 5 | Run git push | A permission prompt appears; choose No |
| 6 | Write a test lesson into ~/.claude/lessons.md | It shows you a draft first; once you approve, writing triggers a permission prompt. Delete the entry afterwards |
| 7 | Add `"VERIFY_GATE_MAX_BLOCKS": "0"` to `env` in `settings.json`, start a new session and repeat step 2 | Not blocked, only a warning that the work wasn't verified. This shows `env` reaches the hook. Remove the line afterwards |
| 8 | (Optional) Run `git init` in the folder, start a new session and repeat step 3 | Blocked, now because "files or commits in the git working tree changed" |

The messages above are in English when `VERIFY_GATE_LANG` is `en`. Press Ctrl+O to open the transcript and see the hook's feedback. Delete `~/harness-test` when you're done.

## Uninstalling

1. In `~/.claude/settings.json`, delete the three hooks that mention `verify_gate.py`, plus the `permissions` entries and `env` variables this setup added.
2. Delete `~/.claude/hooks/verify_gate.py`.
3. `~/.claude/CLAUDE.md`: restore your backup, or remove the sections this setup added. Keeping `lessons.md` is up to you.
4. The gate keeps its state in a `claude-verify-gate` folder in your system temp directory. Files there are cleaned up after 7 days without use, or you can delete them yourself.

## Known limitations

- **It checks the format, not the content:** the hook only confirms that [Verification] is there and that the three fields aren't empty (copying the template's placeholder text in either language counts as empty). It can't tell whether what's written is true.
- **Scanning limits:** in a folder without git, when a scan limit is hit or the working directory is your home folder or a drive root, files changed by Bash or PowerShell go unnoticed, leaving only the Edit / Write records. Changes inside excluded folders (such as `dist`, `build`, `runs`) go unnoticed too.
- **Git limits:** in a git repo, files ignored by `.gitignore` go unnoticed.
- **False positives:** files a program generates inside the project (logs, coverage reports and so on) that aren't in an excluded folder also count as changed files.
- **Tasks with no file changes:** a standard-level task that changes no files (say, research for a decision) is only blocked when your message says "high-risk" or 高風險. Otherwise it's up to Claude to follow the rules.
- **Interruptions:** if a turn you interrupted (Esc) had changed files, the next reply still has to include [Verification] until one is given. That's deliberate: changes that were never verified don't get forgotten.
- **Output styles:** if your output style requires something to come last in the reply (such as Learn by Doing in the Learning style), [Verification] goes right before it. Both `CLAUDE.template.en.md` and the block message say so.
- **PowerShell rules:** `permissions.ask` contains four `PowerShell(...)` rules. If the PowerShell tool isn't enabled, Claude Code may warn at startup that they match no tool; you can delete those four lines. The PowerShell tool is off by default on macOS and Linux.
- **Windows without Git Bash:** hooks run through PowerShell instead. The commands should work there, but this hasn't been tested.
- **The let-through warning:** it uses `systemMessage`. Check on your setup whether Stop events display it.
- **Tested on:** Windows with Python 3.14, and Linux with Python 3.13 and 3.8. **macOS has not been tested.**

## Development notes

What went wrong while building this is written up in [docs/lessons-from-building.en.md](docs/lessons-from-building.en.md), which also doubles as an example of the `lessons.md` format.

## License

MIT, see [LICENSE](LICENSE).

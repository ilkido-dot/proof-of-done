#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""收驗閘門（verify gate）：給 Claude Code 用的 hook 腳本。

由 ~/.claude/settings.json 的 hooks 呼叫，Claude Code 會從 stdin 傳入 JSON：

  verify_gate.py turn-start   UserPromptSubmit：記下這一輪開始時工作目錄的狀態
  verify_gate.py mark         PostToolUse（Edit|Write|NotebookEdit）：記錄改了哪個檔
  verify_gate.py stop         Stop：有改檔或「高風險」卻沒附完整【收驗】，就擋下來

Verification gate for Claude Code (proof-of-done). Accepts reports in English
([Verification] / Verified / Not verified / Lessons applied) or Traditional
Chinese; VERIFY_GATE_LANG=en|zh-TW picks the language of block messages.

行為摘要：
- 「有改檔」的判斷有兩個來源：Edit/Write/NotebookEdit 的紀錄，以及工作目錄在這一輪
  前後的差異（抓得到 Bash/PowerShell 改的檔）。有 git 時比對 git 狀態（也抓得到新的
  commit）；沒有 git 時掃描檔案的大小與修改時間，超過上限或工作目錄是家目錄、
  磁碟根目錄時不掃描。
- 改了檔還沒交出【收驗】之前，這些改動會一直算數，中途插話或中斷也一樣。
- 連續擋 MAX_BLOCKS 次仍沒附，就放行並顯示警告，避免卡死。
- 只用 Python 標準函式庫（3.8 以上）。內部錯誤一律 exit 1，Claude Code 會當成
  非阻擋錯誤，不會卡住 Claude。
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time

# 中英文都接受，不用切換；VERIFY_GATE_LANG 只決定擋下訊息用哪種語言。
MARK_RE = re.compile(r"【收驗】|\[(?i:verification)\]")
FIELDS = ("verified", "not_verified", "lessons")
HIGH_RISK_RE = re.compile(r"高風險|(?i:high[-\s]risk)")
GIT_TIMEOUT_SECONDS = 15
MAX_STAT_ENTRIES = 5000
STATE_TTL_SECONDS = 7 * 24 * 3600

# 沒有 git 的資料夾改用掃描。這些資料夾不論在哪一層都跳過：
# 套件、虛擬環境、快取、建置產出，以及 Claude Code 自己的設定。
SCAN_EXCLUDED_DIRS = frozenset((
    ".git", "node_modules", ".venv", "venv", "env", "__pycache__",
    ".mypy_cache", ".pytest_cache", "dist", "build", ".next", ".cache",
    ".claude", "target", "runs",
))
SCAN_MAX_FILES_DEFAULT = 10000
SCAN_MAX_SECONDS_DEFAULT = 0.5

# 欄位標籤。中文「已驗證／未驗證」也算；英文不分大小寫。用 (?i:…) 只讓那一段
# 不分大小寫：Python 3.11 起，(?i) 放在 pattern 中間會直接報錯。
_LABEL = (
    r"(?:(?P<zh>已驗|未驗|套用經驗)證?"
    r"|(?P<en>(?i:verified|not[ \t]+verified|lessons[ \t]+applied)))"
)
_LABEL_TAIL = r"[ \t　]*\**[ \t　]*[:：]"
# 允許前面有空白、清單符號、引用符號或粗體，冒號全形半形都可以。
LABEL_RE = re.compile(r"^[ \t　>*\-]*\**[ \t　]*" + _LABEL + _LABEL_TAIL, re.M)
# 一行寫法「已驗：…｜未驗：…｜套用經驗：…」：只認後面緊接欄位標籤的 ｜ 或 |。
INLINE_SEPARATOR_RE = re.compile(
    r"[ \t　]*[|｜](?=[ \t　]*\**[ \t　]*" + _LABEL + _LABEL_TAIL + ")"
)
STRIP_CHARS = " \t\r\n\u3000*-"


def label_field(match):
    zh = match.group("zh")
    if zh:
        return {"已驗": "verified", "未驗": "not_verified", "套用經驗": "lessons"}[zh]
    word = match.group("en").lower()
    if word.startswith("not"):
        return "not_verified"
    if word.startswith("lessons"):
        return "lessons"
    return "verified"


MESSAGES = {
    "zh-TW": {
        "fields": {"verified": "已驗", "not_verified": "未驗", "lessons": "套用經驗"},
        "template": (
            "【收驗】\n"
            "已驗：做了哪些檢查、怎麼驗的\n"
            "未驗：哪些沒驗、為什麼（沒有就寫「無」）\n"
            "套用經驗：用到的 lessons.md 條目編號（沒有就寫「無」）"
        ),
        "reason_edit": "這一輪用 Edit/Write 改了檔",
        "reason_high_risk": "你的訊息含「高風險」",
        "reason_git": "git 工作目錄的檔案或 commit 有變動",
        "reason_scan": "資料夾掃描發現檔案有變動",
        "join": "、",
        "head": "收驗閘門：{reasons}，交回前要在回覆最後附上完整的【收驗】段落。",
        "no_mark": "目前的回覆裡沒有【收驗】段落。",
        "missing": "【收驗】段落缺少或空白的欄位：{fields}。",
        "files": "改過的檔案：{files}{more}。",
        "more": "等",
        "instruction": "請先實際做完收驗（重開產出、交叉核對、比對需求、有測試就跑），再用這個格式回報：",
        "learn_by_doing": ("回覆結尾如果有規定要放在最後的段落（例如 Learning 輸出風格的 Learn by Doing），"
                           "【收驗】放在它前面。"),
        "no_message_field": ("收驗閘門：這個 Claude Code 版本沒有提供 last_assistant_message，"
                             "這次沒有檢查【收驗】。請執行 claude update。"),
        "gave_up": "收驗閘門：已經提醒 {n} 次，回覆仍沒有完整的【收驗】，這次先放行。這一輪的產出沒有經過收驗。",
        "scan_limit": "verify_gate：掃描超過上限，這一輪只靠 Edit/Write 紀錄判斷有沒有改檔。",
    },
    "en": {
        "fields": {"verified": "Verified", "not_verified": "Not verified", "lessons": "Lessons applied"},
        "template": (
            "[Verification]\n"
            "Verified: what you checked and how\n"
            "Not verified: what you didn't check and why (write \"none\" if nothing)\n"
            "Lessons applied: lessons.md entry IDs you used (write \"none\" if none)"
        ),
        "reason_edit": "files were changed with Edit/Write this turn",
        "reason_high_risk": "your message says high-risk",
        "reason_git": "files or commits in the git working tree changed",
        "reason_scan": "a folder scan found changed files",
        "join": ", ",
        "head": "Verification gate: {reasons}. End your reply with a complete [Verification] section before handing back.",
        "no_mark": "This reply has no [Verification] section.",
        "missing": "Missing or empty fields in [Verification]: {fields}.",
        "files": "Changed files: {files}{more}.",
        "more": " and more",
        "instruction": ("Actually do the checks first (reopen the output, cross-check, compare against the request, "
                        "run the tests if there are any), then report in this format:"),
        "learn_by_doing": ("If something else must come last in the reply (for example the Learn by Doing request "
                           "of the Learning output style), put [Verification] right before it."),
        "no_message_field": ("Verification gate: this Claude Code version doesn't send last_assistant_message, "
                             "so [Verification] wasn't checked. Run claude update."),
        "gave_up": ("Verification gate: reminded {n} times and the reply still has no complete [Verification], "
                    "so this one is let through. The work in this turn was not verified."),
        "scan_limit": "verify_gate: the folder scan hit its limit; this turn relies on Edit/Write records only.",
    },
}

# 原封不動照抄任一份範本的說明文字，視同沒填。
PLACEHOLDERS = set()
for _lang in MESSAGES.values():
    for _line in _lang["template"].splitlines()[1:]:
        PLACEHOLDERS.add(re.split("[:：]", _line, maxsplit=1)[1].strip())


def lang():
    value = os.environ.get("VERIFY_GATE_LANG", "zh-TW").strip().lower()
    return "en" if value == "en" else "zh-TW"


def msg(key):
    return MESSAGES[lang()][key]


def max_blocks():
    try:
        value = int(os.environ.get("VERIFY_GATE_MAX_BLOCKS", "2"))
    except ValueError:
        value = 2
    return max(value, 0)


def env_number(name, default, kind):
    try:
        value = kind(os.environ.get(name, default))
    except ValueError:
        value = default
    return max(value, 0)


def scan_max_files():
    return env_number("VERIFY_GATE_SCAN_MAX_FILES", SCAN_MAX_FILES_DEFAULT, int)


def scan_max_seconds():
    return env_number("VERIFY_GATE_SCAN_MAX_SECONDS", SCAN_MAX_SECONDS_DEFAULT, float)


def log(text):
    try:
        sys.stderr.buffer.write((text + "\n").encode("utf-8"))
        sys.stderr.flush()
    except Exception:
        pass


# ---------- 輸入輸出 ----------

def read_input():
    raw = sys.stdin.buffer.read()
    if not raw.strip():
        return {}
    data = json.loads(raw.decode("utf-8-sig"))
    return data if isinstance(data, dict) else {}


def emit(obj):
    # ensure_ascii 讓輸出只有 ASCII，Windows 主控台編碼不會弄壞中文。
    sys.stdout.write(json.dumps(obj, ensure_ascii=True))
    sys.stdout.flush()


# ---------- 狀態檔 ----------

def state_dir():
    path = os.environ.get("VERIFY_GATE_STATE_DIR") or os.path.join(
        tempfile.gettempdir(), "claude-verify-gate"
    )
    os.makedirs(path, exist_ok=True)
    return path


def safe_id(session_id):
    text = str(session_id or "unknown")
    return re.sub(r"[^A-Za-z0-9_.-]", "_", text)[:120] or "unknown"


def state_path(directory, sid):
    return os.path.join(directory, sid + ".json")


def flag_path(directory, sid):
    return os.path.join(directory, sid + ".edited")


def load_state(directory, sid):
    try:
        with open(state_path(directory, sid), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(directory, sid, state):
    target = state_path(directory, sid)
    tmp = "%s.%d.tmp" % (target, os.getpid())
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False)
    for _ in range(10):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            # Windows 上目標檔被其他行程開著時會失敗，稍等再試。
            time.sleep(0.05)
    os.replace(tmp, target)


def remove_file(path):
    try:
        os.remove(path)
    except OSError:
        pass


def read_flag(directory, sid):
    """回傳 (是否有改檔紀錄, 改過的檔案清單)。"""
    try:
        with open(flag_path(directory, sid), "r", encoding="utf-8") as handle:
            lines = [line.strip() for line in handle if line.strip()]
    except OSError:
        return False, []
    seen = []
    for line in lines:
        if line not in seen:
            seen.append(line)
    return True, seen


def cleanup_old(directory):
    now = time.time()
    try:
        names = os.listdir(directory)
    except OSError:
        return
    for name in names:
        path = os.path.join(directory, name)
        try:
            if now - os.path.getmtime(path) > STATE_TTL_SECONDS:
                os.remove(path)
        except OSError:
            pass


# ---------- 路徑 ----------

def norm(path):
    if not path:
        return ""
    text = os.path.expanduser(str(path)).replace("\\", "/")
    text = os.path.normpath(text).replace("\\", "/")
    if os.name == "nt" or re.match(r"^[A-Za-z]:/", text):
        text = text.lower()
    return text.rstrip("/")


def config_dir():
    return norm(
        os.environ.get("CLAUDE_CONFIG_DIR")
        or os.path.join(os.path.expanduser("~"), ".claude")
    )


def is_excluded(path, scratchpad):
    """Claude 自己的記帳檔不算產出：lessons.md、plan 檔、auto memory、scratchpad。"""
    target = norm(path)
    if not target:
        return False
    cfg = config_dir()
    if target == cfg + "/lessons.md":
        return True
    if target.startswith(cfg + "/plans/"):
        return True
    projects = cfg + "/projects/"
    if target.startswith(projects) and "/memory/" in target[len(projects):]:
        return True
    if scratchpad:
        pad = norm(scratchpad)
        if pad and (target == pad or target.startswith(pad + "/")):
            return True
    return False


# ---------- git 指紋 ----------

def run_git(args, cwd):
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    try:
        result = subprocess.run(
            ["git"] + list(args),
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=GIT_TIMEOUT_SECONDS,
            **kwargs
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def repo_top(cwd):
    if not cwd or not os.path.isdir(cwd):
        return None
    out = run_git(["rev-parse", "--show-toplevel"], cwd)
    if not out:
        return None
    top = out.decode("utf-8", "replace").strip()
    return top or None


def fingerprint(top):
    """工作目錄狀態的雜湊：HEAD、git status、每個有變動檔案的大小與修改時間。"""
    if not top or not os.path.isdir(top):
        return None
    status = run_git(
        ["--no-optional-locks", "status", "--porcelain=v1", "-z",
         "--untracked-files=all"],
        top,
    )
    if status is None:
        return None
    head = run_git(["rev-parse", "--verify", "-q", "HEAD"], top)
    entries = status.split(b"\0")
    kept = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        code, rel = entry[:2], entry[3:]
        if b"R" in code or b"C" in code:
            index += 1  # -z 格式下，改名紀錄後面多一個原始路徑
        if rel.startswith(b".claude/"):
            continue  # Claude Code 自己寫的設定，例如核准指令時存的 settings.local.json
        kept.append((code, rel))
    digest = hashlib.sha256()
    digest.update(head.strip() if head else b"NOHEAD")
    digest.update(b"\n")
    for code, rel in kept:
        digest.update(code + b" " + rel + b"\n")
    if len(kept) <= MAX_STAT_ENTRIES:
        for _, rel in kept:
            full = os.path.join(top, os.fsdecode(rel))
            try:
                info = os.stat(full)
                digest.update(b"%s|%d|%d\n" % (rel, info.st_size, info.st_mtime_ns))
            except OSError:
                digest.update(rel + b"|missing\n")
    return digest.hexdigest()


# ---------- 掃描指紋（沒有 git 時） ----------

class ScanLimit(Exception):
    pass


def is_home_or_root(path):
    """家目錄和磁碟根目錄太大，不掃描。"""
    absolute = os.path.abspath(path)
    if os.path.dirname(absolute) == absolute:
        return True
    return norm(absolute) == norm(os.path.expanduser("~"))


def scan_fingerprint(root):
    """沒有 git 時的指紋：每個檔案的相對路徑、大小、修改時間。

    用 os.scandir 遞迴：DirEntry.stat() 在 Windows 直接用列目錄時拿到的資料，
    不用每個檔案再做一次系統呼叫。超過檔案數或時間上限就回傳 None，
    這一輪改為只靠 Edit/Write 紀錄。
    """
    if not root or not os.path.isdir(root) or is_home_or_root(root):
        return None
    max_files = scan_max_files()
    deadline = time.perf_counter() + scan_max_seconds()
    digest = hashlib.sha256()
    count = [0]

    def walk(folder, prefix):
        try:
            with os.scandir(folder) as iterator:
                entries = sorted(iterator, key=lambda entry: entry.name)
        except OSError:
            return
        for entry in entries:
            if time.perf_counter() > deadline:
                raise ScanLimit("時間")
            try:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name not in SCAN_EXCLUDED_DIRS:
                        walk(entry.path, prefix + entry.name + "/")
                    continue
                info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            count[0] += 1
            if count[0] > max_files:
                raise ScanLimit("檔案數")
            digest.update(("%s%s|%d|%d\n" % (
                prefix, entry.name, info.st_size, info.st_mtime_ns)).encode("utf-8", "surrogateescape"))

    try:
        walk(root, "")
    except ScanLimit as limit:
        log(msg("scan_limit"))
        return None
    return "scan:" + digest.hexdigest()


def detect(cwd):
    """回傳 (method, top)：有 git 用 git，沒有就掃描工作目錄。"""
    top = repo_top(cwd)
    if top:
        return "git", top
    if cwd and os.path.isdir(cwd):
        return "scan", cwd
    return None, None


def take_fingerprint(method, top):
    if not top:
        return None
    if method == "scan":
        return scan_fingerprint(top)
    return fingerprint(top)  # 沒記方法的舊狀態檔一律當 git


# ---------- 收驗段落檢查 ----------

def check_report(message):
    """回傳缺少的欄位代號；沒有【收驗】/[Verification] 回傳 None，完整就回傳空清單。"""
    found = list(MARK_RE.finditer(message))
    if not found:
        return None
    # 只看最後出現的那個標記；前面補一個換行，讓標記後面直接接欄位也能對到。
    block = "\n" + message[found[-1].end():]
    block = INLINE_SEPARATOR_RE.sub("\n", block)
    matches = list(LABEL_RE.finditer(block))
    filled = set()
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(block)
        content = block[match.end():end].strip(STRIP_CHARS)
        first_line = content.splitlines()[0].strip(STRIP_CHARS) if content else ""
        if content and first_line not in PLACEHOLDERS:
            filled.add(label_field(match))
    return [field for field in FIELDS if field not in filled]


def build_reason(reasons, missing, files):
    join = msg("join")
    lines = [msg("head").format(reasons=join.join(reasons))]
    if missing is None:
        lines.append(msg("no_mark"))
    else:
        names = msg("fields")
        lines.append(msg("missing").format(fields=join.join(names[f] for f in missing)))
    if files:
        shown = join.join(os.path.basename(f) or f for f in files[:5])
        lines.append(msg("files").format(files=shown, more=msg("more") if len(files) > 5 else ""))
    lines.append(msg("instruction"))
    lines.append(msg("template"))
    lines.append(msg("learn_by_doing"))
    return "\n".join(lines)


# ---------- 三個指令 ----------

def cmd_turn_start(data):
    directory = state_dir()
    cleanup_old(directory)
    sid = safe_id(data.get("session_id"))
    high_risk = bool(HIGH_RISK_RE.search(str(data.get("prompt") or "")))
    previous = load_state(directory, sid)
    if previous and previous.get("closed") is False:
        # 上一輪沒有正常結束（中途插話或被中斷）：沿用原本的起點，改過的檔繼續算數。
        previous["high_risk"] = bool(previous.get("high_risk")) or high_risk
        previous["blocks"] = 0
        save_state(directory, sid, previous)
        return 0
    cwd = data.get("cwd") or os.getcwd()
    method, top = detect(cwd)
    state = {
        "method": method,
        "top": top,
        "fp": take_fingerprint(method, top),
        "high_risk": high_risk,
        "blocks": 0,
        "closed": False,
        "started": time.time(),
    }
    save_state(directory, sid, state)
    remove_file(flag_path(directory, sid))
    # 注意：UserPromptSubmit 的 stdout 會被加進 Claude 的 context，所以這裡不輸出任何東西。
    return 0


def cmd_mark(data):
    tool_input = data.get("tool_input") or {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if path and not os.path.isabs(path) and not re.match(r"^[A-Za-z]:[\\/]", path):
        path = os.path.join(data.get("cwd") or os.getcwd(), path)
    if is_excluded(path, data.get("scratchpad_dir")):
        return 0
    directory = state_dir()
    sid = safe_id(data.get("session_id"))
    with open(flag_path(directory, sid), "a", encoding="utf-8") as handle:
        handle.write((path or "(未知檔案)") + "\n")
    return 0


def close_turn(directory, sid, state):
    state["closed"] = True
    state["blocks"] = 0
    state["high_risk"] = False
    if state.get("top"):
        state["fp"] = take_fingerprint(state.get("method"), state["top"])
    remove_file(flag_path(directory, sid))
    save_state(directory, sid, state)


def cmd_stop(data):
    directory = state_dir()
    sid = safe_id(data.get("session_id"))
    state = load_state(directory, sid)
    edited, files = read_flag(directory, sid)

    reasons = []
    if edited:
        reasons.append(msg("reason_edit"))
    if state.get("high_risk"):
        reasons.append(msg("reason_high_risk"))
    baseline = state.get("fp")
    if state.get("top") and baseline:
        current = take_fingerprint(state.get("method"), state["top"])
        if current and current != baseline:
            if state.get("method") == "scan":
                reasons.append(msg("reason_scan"))
            else:
                reasons.append(msg("reason_git"))

    if not reasons:
        if state:
            state["closed"] = True
            state["blocks"] = 0
            save_state(directory, sid, state)
        return 0

    if "last_assistant_message" not in data:
        close_turn(directory, sid, state)
        emit({"systemMessage": msg("no_message_field")})
        return 0

    missing = check_report(str(data.get("last_assistant_message") or ""))
    if missing == []:
        close_turn(directory, sid, state)
        return 0

    blocks = int(state.get("blocks") or 0)
    if blocks >= max_blocks():
        close_turn(directory, sid, state)
        emit({"systemMessage": msg("gave_up").format(n=blocks)})
        return 0

    state["blocks"] = blocks + 1
    state["closed"] = False
    try:
        save_state(directory, sid, state)
    except OSError:
        # 狀態寫不進去就沒辦法計次；已經在續跑時直接放行，避免無限擋。
        if data.get("stop_hook_active"):
            return 0
    emit({"decision": "block", "reason": build_reason(reasons, missing, files)})
    return 0


COMMANDS = {"turn-start": cmd_turn_start, "mark": cmd_mark, "stop": cmd_stop}


def main(argv):
    if len(argv) < 2 or argv[1] not in COMMANDS:
        sys.stderr.write("usage: verify_gate.py turn-start|mark|stop\n")
        return 1
    try:
        return COMMANDS[argv[1]](read_input())
    except Exception as error:  # 任何錯誤都不能卡住 Claude
        try:
            sys.stderr.buffer.write(("verify_gate 內部錯誤：%r\n" % (error,)).encode("utf-8"))
            sys.stderr.flush()
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

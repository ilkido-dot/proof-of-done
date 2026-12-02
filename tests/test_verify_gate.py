#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_gate.py 的測試：用模擬的 hook 輸入跑腳本，檢查擋與放的判斷。

執行：python tests/test_verify_gate.py
不會碰到你真正的 ~/.claude，所有狀態都寫在暫存資料夾。
需要 git 的測試，沒有 git 時會自動跳過。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.normpath(os.path.join(HERE, "..", "hooks", "verify_gate.py"))

REPORT = (
    "做完了。\n\n"
    "【收驗】\n"
    "已驗：重開 hello.txt 確認內容是 hi\n"
    "未驗：無\n"
    "套用經驗：無\n"
)


def has_git():
    try:
        result = subprocess.run(["git", "--version"], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        return result.returncode == 0
    except OSError:
        return False


class GateTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="vg-test-")
        self.state = os.path.join(self.tmp, "state")
        self.config = os.path.join(self.tmp, "home", ".claude")
        self.work = os.path.join(self.tmp, "work")
        os.makedirs(self.config)
        os.makedirs(self.work)
        self.env = dict(os.environ)
        self.env["VERIFY_GATE_STATE_DIR"] = self.state
        self.env["CLAUDE_CONFIG_DIR"] = self.config
        self.env.pop("VERIFY_GATE_MAX_BLOCKS", None)
        self.sid = "test-session"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 呼叫腳本 ----
    def run_hook(self, mode, payload=None, raw=None, env=None):
        if raw is None:
            raw = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
        result = subprocess.run(
            [sys.executable, SCRIPT, mode], input=raw,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env or self.env, timeout=60,
        )
        # stdout 必須是純 ASCII（中文要被轉成 \\u 跳脫），否則這裡會丟例外。
        return (result.returncode, result.stdout.decode("ascii"),
                result.stderr.decode("utf-8", "replace"))

    def turn_start(self, prompt="hi", cwd=None, env=None):
        code, out, err = self.run_hook("turn-start", {
            "session_id": self.sid, "cwd": cwd or self.work, "prompt": prompt,
            "hook_event_name": "UserPromptSubmit"}, env=env)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "", "UserPromptSubmit 的 stdout 會進 Claude 的 context，必須是空的")

    def mark(self, path, tool="Write", key="file_path", extra=None, env=None):
        payload = {"session_id": self.sid, "cwd": self.work, "tool_name": tool,
                   "tool_input": {key: path}, "hook_event_name": "PostToolUse"}
        if extra:
            payload.update(extra)
        code, out, err = self.run_hook("mark", payload, env=env)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "")

    def stop(self, message, active=False, include_message=True, env=None, cwd=None):
        payload = {"session_id": self.sid, "cwd": cwd or self.work,
                   "stop_hook_active": active, "hook_event_name": "Stop"}
        if include_message:
            payload["last_assistant_message"] = message
        code, out, err = self.run_hook("stop", payload, env=env)
        self.assertEqual(code, 0, err)
        return json.loads(out) if out.strip() else None

    def assertBlocked(self, result, *needles):
        self.assertIsNotNone(result, "應該被擋，結果放行了")
        self.assertEqual(result.get("decision"), "block", result)
        for needle in needles:
            self.assertIn(needle, result["reason"])

    def assertAllowed(self, result):
        self.assertTrue(result is None or "decision" not in result, result)

    def write(self, name, text):
        path = os.path.join(self.work, name)
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path


class BasicGateTests(GateTestCase):
    def test_qa_without_edits_is_allowed(self):
        self.turn_start("1+1 等於多少？")
        self.assertAllowed(self.stop("等於 2。"))

    def test_edit_without_report_is_blocked(self):
        self.turn_start()
        self.mark(self.write("hello.txt", "hi"))
        self.assertBlocked(self.stop("好了"), "【收驗】", "hello.txt", "已驗：")

    def test_edit_with_full_report_is_allowed_and_closes_turn(self):
        self.turn_start()
        self.mark(self.write("hello.txt", "hi"))
        self.assertAllowed(self.stop(REPORT))
        # 已經交出收驗，同一輪再停一次不應該又被擋。
        self.assertAllowed(self.stop("還有其他問題嗎？"))

    def test_missing_field_is_blocked(self):
        self.turn_start()
        self.mark(self.write("a.py", "x = 1"))
        result = self.stop("【收驗】\n已驗：跑了測試\n未驗：無\n")
        self.assertBlocked(result, "套用經驗")

    def test_empty_field_is_blocked(self):
        self.turn_start()
        self.mark(self.write("a.py", "x = 1"))
        result = self.stop("【收驗】\n已驗：跑了測試\n未驗：\n套用經驗：無\n")
        self.assertBlocked(result, "未驗")

    def test_report_format_variants_are_accepted(self):
        variants = [
            "【收驗】\n已驗: 跑了測試\n未驗: 無\n套用經驗: 無",
            "【收驗】\n**已驗**：跑了測試\n**未驗**：無\n**套用經驗**：L01",
            "【收驗】\n- 已驗：跑了測試\n- 未驗：無\n- 套用經驗：無",
            "【收驗】\n已驗：\n- 跑了 pytest\n- 重開檔案\n未驗：無\n套用經驗：L02",
            "【收驗】\n已驗證：重開檔案\n未驗證：無\n套用經驗：無",
            "【收驗】已驗：重開檔案\n未驗：無\n套用經驗：無",
            "前文\n\n【收驗】\n> 已驗：重開檔案\n> 未驗：無\n> 套用經驗：無\n",
        ]
        for i, message in enumerate(variants):
            self.sid = "variant-%d" % i
            self.turn_start()
            self.mark(self.write("v%d.txt" % i, "x"))
            self.assertAllowed(self.stop(message))

    def test_one_line_report_is_accepted(self):
        variants = [
            "【收驗】\n已驗：重開 a.txt｜未驗：無｜套用經驗：無",
            "【收驗】已驗：跑了 `ls | wc -l` | 未驗：無 | 套用經驗：L01",
        ]
        for i, message in enumerate(variants):
            self.sid = "one-line-%d" % i
            self.turn_start()
            self.mark(self.write("o%d.txt" % i, "x"))
            self.assertAllowed(self.stop(message))

    def test_one_line_missing_field_is_blocked(self):
        self.turn_start()
        self.mark(self.write("a.txt", "x"))
        result = self.stop("【收驗】已驗：重開 a.txt｜未驗：無")
        self.assertBlocked(result, "套用經驗")

    def test_block_reason_mentions_learn_by_doing(self):
        self.turn_start()
        self.mark(self.write("a.txt", "x"))
        self.assertBlocked(self.stop("好了"), "Learn by Doing")

    def test_english_report_is_accepted(self):
        variants = [
            "Done.\n\n[Verification]\nVerified: reopened a.txt\nNot verified: none\nLessons applied: none",
            "[verification]\n**verified**: ran the tests\n- NOT VERIFIED: none\nLessons Applied: L01",
            "[Verification] Verified: reopened a.txt | Not verified: none ｜ Lessons applied: none",
            # 兩種標記都出現時，只看最後一個。
            "【收驗】\n已驗：…\n\n[Verification]\nVerified: ran the tests\nNot verified: none\nLessons applied: none",
        ]
        for i, message in enumerate(variants):
            self.sid = "english-%d" % i
            self.turn_start()
            self.mark(self.write("e%d.txt" % i, "x"))
            self.assertAllowed(self.stop(message))

    def test_english_missing_field_is_blocked(self):
        self.turn_start()
        self.mark(self.write("a.txt", "x"))
        result = self.stop("[Verification]\nVerified: ran the tests\nLessons applied: none")
        self.assertBlocked(result, "缺少或空白的欄位：未驗。")

    def test_english_high_risk_requires_report(self):
        for i, prompt in enumerate(["high-risk: pick three names", "This is High Risk, be careful"]):
            self.sid = "risk-%d" % i
            self.turn_start(prompt)
            # 預設語言是 zh-TW，所以擋下的原因用中文寫「高風險」。
            self.assertBlocked(self.stop("A, B, C"), "高風險")

    def test_english_template_placeholder_is_rejected(self):
        self.turn_start()
        self.mark(self.write("a.txt", "x"))
        template = ("[Verification]\nVerified: what you checked and how\n"
                    "Not verified: what you didn't check and why (write \"none\" if nothing)\n"
                    "Lessons applied: lessons.md entry IDs you used (write \"none\" if none)")
        self.assertBlocked(self.stop(template), "缺少或空白的欄位：已驗、未驗、套用經驗。")

    def test_lang_en_gives_english_block_message(self):
        env = dict(self.env)
        env["VERIFY_GATE_LANG"] = "en"
        self.turn_start(env=env)
        self.mark(self.write("a.txt", "x"), env=env)
        result = self.stop("done", env=env)
        self.assertBlocked(result, "[Verification]", "Verified:", "Learn by Doing", "a.txt")
        self.assertNotIn("收驗閘門", result["reason"])
        result = self.stop("[Verification]\nVerified: ran the tests\n", active=True, env=env)
        self.assertBlocked(result, "Not verified", "Lessons applied")

    def test_template_placeholder_is_rejected(self):
        self.turn_start()
        self.mark(self.write("a.txt", "x"))
        template = ("【收驗】\n已驗：做了哪些檢查、怎麼驗的\n"
                    "未驗：哪些沒驗、為什麼（沒有就寫「無」）\n"
                    "套用經驗：用到的 lessons.md 條目編號（沒有就寫「無」）")
        self.assertBlocked(self.stop(template), "已驗", "未驗", "套用經驗")
        # 範本後面再接一段結語，也一樣算沒填。
        self.assertBlocked(self.stop(template + "\n\n有問題再跟我說。"), "套用經驗")

    def test_only_last_report_counts(self):
        self.turn_start()
        self.mark(self.write("a.txt", "x"))
        message = REPORT + "\n補充：格式是【收驗】\n已驗：…\n"
        self.assertBlocked(self.stop(message), "未驗", "套用經驗")

    def test_block_limit_then_warning(self):
        self.turn_start()
        self.mark(self.write("a.txt", "x"))
        self.assertBlocked(self.stop("好了"))
        self.assertBlocked(self.stop("好了", active=True))
        result = self.stop("好了", active=True)
        self.assertAllowed(result)
        self.assertIn("systemMessage", result)
        self.assertIn("沒有經過收驗", result["systemMessage"])
        # 放行後這一輪就結束，不會一直擋下去。
        self.assertAllowed(self.stop("好了"))

    def test_max_blocks_zero_only_warns(self):
        env = dict(self.env)
        env["VERIFY_GATE_MAX_BLOCKS"] = "0"
        self.turn_start(env=env)
        self.mark(self.write("a.txt", "x"), env=env)
        result = self.stop("好了", env=env)
        self.assertAllowed(result)
        self.assertIn("systemMessage", result)

    def test_excluded_paths_are_not_marked(self):
        self.turn_start()
        self.mark(os.path.join(self.config, "lessons.md"))
        self.mark(os.path.join(self.config, "plans", "plan-1.md"))
        self.mark(os.path.join(self.config, "projects", "c--work", "memory", "MEMORY.md"))
        pad = os.path.join(self.tmp, "pad")
        self.mark(os.path.join(pad, "scratch.txt"), extra={"scratchpad_dir": pad})
        self.assertAllowed(self.stop("好了"))

    def test_windows_style_paths(self):
        env = dict(self.env)
        env["CLAUDE_CONFIG_DIR"] = "C:\\Users\\Someone\\.claude"
        self.turn_start(env=env)
        self.mark("c:\\users\\someone\\.claude\\lessons.md", env=env)
        self.mark("C:/Users/SOMEONE/.claude/projects/C--proj/memory/feedback.md", env=env)
        self.assertAllowed(self.stop("好了", env=env))
        self.mark("C:\\proj\\src\\index.ts", tool="Edit", env=env)
        self.assertBlocked(self.stop("好了", env=env), "index.ts")

    def test_notebook_edit_is_marked(self):
        self.turn_start()
        self.mark(os.path.join(self.work, "nb.ipynb"), tool="NotebookEdit", key="notebook_path")
        self.assertBlocked(self.stop("好了"), "nb.ipynb")

    def test_high_risk_prompt_requires_report(self):
        self.turn_start("高風險：幫我想三個專案名稱")
        self.assertBlocked(self.stop("A、B、C"), "高風險")
        self.assertAllowed(self.stop("A、B、C\n\n" + REPORT))
        # 下一輪沒說高風險，就不再要求。
        self.turn_start("謝謝")
        self.assertAllowed(self.stop("不客氣"))

    def test_interrupted_turn_carries_over(self):
        self.turn_start()
        self.mark(self.write("a.txt", "x"))
        # 沒有 Stop（被中斷），使用者又送出新訊息。
        self.turn_start("1+1 等於多少？")
        self.assertBlocked(self.stop("等於 2。"), "a.txt")

    def test_old_version_without_message_field(self):
        self.turn_start()
        self.mark(self.write("a.txt", "x"))
        result = self.stop(None, include_message=False)
        self.assertAllowed(result)
        self.assertIn("last_assistant_message", result["systemMessage"])

    def test_bad_json_is_nonblocking(self):
        code, out, err = self.run_hook("stop", raw=b"not json")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("verify_gate", err)

    def test_unknown_mode(self):
        code, out, _ = self.run_hook("oops", {})
        self.assertEqual(code, 1)
        self.assertEqual(out, "")

    def test_empty_stdin_is_allowed(self):
        code, out, err = self.run_hook("stop", raw=b"")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "")


@unittest.skipUnless(has_git(), "沒有 git，跳過 git 偵測的測試")
class GitDetectionTests(GateTestCase):
    def setUp(self):
        super(GitDetectionTests, self).setUp()
        self.git("init", "-q")
        self.write("a.txt", "one\n")
        self.git("add", "a.txt")
        self.commit("init")

    def git(self, *args):
        subprocess.run(["git"] + list(args), cwd=self.work, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def commit(self, message):
        self.git("-c", "user.name=test", "-c", "user.email=test@example.com",
                 "commit", "-q", "-m", message)

    def test_no_change_is_allowed(self):
        self.turn_start()
        self.assertAllowed(self.stop("好了"))

    def test_shell_modification_is_detected(self):
        self.turn_start()
        self.write("a.txt", "two\n")  # 模擬 Bash/PowerShell 改檔，不經過 mark
        self.assertBlocked(self.stop("好了"), "git")

    def test_new_untracked_file_is_detected(self):
        self.turn_start()
        self.write("src/new.py", "print(1)\n")
        self.assertBlocked(self.stop("好了"), "git")

    def test_dirty_file_changed_again_is_detected(self):
        self.write("a.txt", "two\n")  # 開工前就已經是修改過的狀態
        self.turn_start()
        path = self.write("a.txt", "six\n")  # 同樣長度
        info = os.stat(path)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 5 * 10 ** 9))
        self.assertBlocked(self.stop("好了"), "git")

    def test_commit_is_detected(self):
        self.turn_start()
        self.write("a.txt", "two\n")
        self.git("add", "a.txt")
        self.commit("change")  # commit 之後工作目錄是乾淨的，只剩 HEAD 變了
        self.assertBlocked(self.stop("好了"), "git")

    def test_changes_between_turns_are_not_counted(self):
        self.turn_start()
        self.assertAllowed(self.stop("好了"))
        self.write("a.txt", "user edit\n")  # 使用者自己在兩輪之間改檔
        self.turn_start("這樣可以嗎？")
        self.assertAllowed(self.stop("可以。"))

    def test_claude_dir_changes_are_ignored(self):
        self.turn_start()
        self.write(os.path.join(".claude", "settings.local.json"), "{}")
        self.assertAllowed(self.stop("好了"))

    def test_report_resets_baseline(self):
        self.turn_start()
        self.write("a.txt", "two\n")
        self.assertAllowed(self.stop(REPORT))
        self.assertAllowed(self.stop("還有別的嗎？"))

    def test_subdirectory_cwd(self):
        sub = os.path.join(self.work, "pkg")
        os.makedirs(sub)
        self.turn_start(cwd=sub)
        self.write("a.txt", "two\n")
        self.assertBlocked(self.stop("好了", cwd=sub), "git")


class ScanDetectionTests(GateTestCase):
    """沒有 git 的資料夾：用掃描檔案偵測 Bash/PowerShell 改的檔。"""

    def setUp(self):
        super(ScanDetectionTests, self).setUp()
        self.write("a.txt", "one\n")

    def scan_env(self, **values):
        env = dict(self.env)
        for key, value in values.items():
            env[key] = str(value)
        return env

    def test_no_change_is_allowed(self):
        self.turn_start()
        self.assertAllowed(self.stop("好了"))

    def test_shell_modification_is_detected(self):
        self.turn_start()
        path = self.write("a.txt", "two\n")  # 模擬 Bash/PowerShell 改檔，不經過 mark
        info = os.stat(path)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 5 * 10 ** 9))
        self.assertBlocked(self.stop("好了"), "掃描")

    def test_new_file_is_detected(self):
        self.turn_start()
        self.write("src/new.py", "print(1)\n")
        self.assertBlocked(self.stop("好了"), "掃描")

    def test_excluded_dirs_are_ignored(self):
        self.turn_start()
        self.write("node_modules/pkg/index.js", "x")
        self.write("sub/__pycache__/m.pyc", "x")
        self.write(".claude/settings.local.json", "{}")
        self.assertAllowed(self.stop("好了"))

    def test_report_resets_baseline(self):
        self.turn_start()
        self.write("b.txt", "x")
        self.assertAllowed(self.stop(REPORT))
        self.assertAllowed(self.stop("還有別的嗎？"))

    def assert_falls_back(self, env):
        # 超過上限：不報錯、exit 0，shell 改檔抓不到，但 Edit/Write 的紀錄照樣擋。
        code, out, err = self.run_hook("turn-start", {
            "session_id": self.sid, "cwd": self.work, "prompt": "hi"}, env=env)
        self.assertEqual((code, out), (0, ""), err)
        self.assertIn("上限", err)
        self.write("b.txt", "x")
        self.assertAllowed(self.stop("好了", env=env))
        self.turn_start(env=env)
        self.mark(self.write("c.txt", "x"), env=env)
        self.assertBlocked(self.stop("好了", env=env), "Edit/Write", "c.txt")

    def test_file_limit_falls_back_to_edit_records(self):
        self.write("b0.txt", "x")
        self.assert_falls_back(self.scan_env(VERIFY_GATE_SCAN_MAX_FILES=1))

    def test_zero_seconds_falls_back_to_edit_records(self):
        self.assert_falls_back(self.scan_env(VERIFY_GATE_SCAN_MAX_SECONDS=0))

    def test_home_directory_is_not_scanned(self):
        # 家目錄的寫法跟 cwd 不同（大小寫、斜線），正規化後仍要認得出來。
        home = self.work.replace("\\", "/")
        if os.name == "nt":
            home = home.upper()
        env = self.scan_env(HOME=home, USERPROFILE=home)
        self.turn_start(env=env)
        self.write("a.txt", "changed by shell\n")
        self.assertAllowed(self.stop("好了", env=env))


if __name__ == "__main__":
    unittest.main(verbosity=2)

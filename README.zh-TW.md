# proof-of-done（不驗不交）

[English](README.md) | 繁體中文

> 這是個人製作的設定，**不是 Anthropic 官方的產品**，也沒有經過 Anthropic 審核。

讓 Claude Code 交回工作之前，先檢查自己的產出，並用固定格式回報驗了什麼、哪些沒驗。如果它改了檔案卻沒附回報，會被一個 Stop hook 擋下來，要求補上。

閘門同時認得中文和英文：【收驗】或 [Verification]，欄位寫「已驗／未驗／套用經驗」或「Verified／Not verified／Lessons applied」都可以，不用切換設定。

## 解決什麼問題

AI 寫完程式常常只說「已完成」，沒有重新打開檔案檢查、沒有跑測試，也不會說哪些地方沒驗到。這套設定要它做到三件事：

1. 交回之前照清單收驗：重新打開產出、交叉核對、逐項比對需求、跑測試。
2. 在回覆最後附上【收驗】段落，寫明已驗、未驗，以及用到哪些經驗條目。
3. 犯過的錯寫成經驗條目，下次開工前先讀，避免再犯。

## 怎麼運作

分成四層：

| 層 | 檔案 | 作用 |
|---|---|---|
| 規則 | `CLAUDE.template.md` | 工作守則：風險分級、收驗清單、回報格式 |
| 經驗庫 | `lessons.md` | 犯過的錯和修正方法，標準級以上的任務開工前讀 |
| 收驗閘門 | `hooks/verify_gate.py` | Stop hook：這一輪有改檔、或你的訊息裡有「高風險」（或 high-risk），回覆卻沒附完整的【收驗】，就擋下來 |
| 權限 | `settings.*.json` 的 `permissions.ask` | `git push`、`rm` 這類不可逆的指令，執行前先問你 |

閘門用兩種方法判斷「這一輪有沒有改檔」：

- **Edit／Write／NotebookEdit 的紀錄：** PostToolUse hook 記下 Claude 用這三個工具改過的檔案。
- **工作目錄比對：** 抓用 Bash 或 PowerShell 指令改的檔。這一輪開始時記一次狀態，結束時再比一次。
  - **資料夾是 git repo：** 比對 HEAD、`git status`，以及有變動的檔案的大小和修改時間。新的 commit 也抓得到。
  - **不是 git repo：** 掃描所有檔案的相對路徑、大小和修改時間。
    - 這些資料夾不論在哪一層都會跳過：`.git node_modules .venv venv env __pycache__ .mypy_cache .pytest_cache dist build .next .cache .claude target runs`。
    - 掃描有上限，預設是 1 萬個檔案或 0.5 秒。超過上限，或工作目錄是家目錄、磁碟根目錄時，就不掃描，這一輪只靠 Edit／Write 的紀錄判斷。
    - 參考數字：一個約 20 個檔案的小專案，在 Windows 上掃一次約 0.3 毫秒。

連續擋 2 次之後，即使還沒附【收驗】也會放行，並顯示警告，避免卡死。

## 檔案

| 檔案 | 放到哪裡 |
|---|---|
| `CLAUDE.template.md` | 複製成 `~/.claude/CLAUDE.md`（所有專案都會載入） |
| `lessons.md` | `~/.claude/lessons.md` |
| `hooks/verify_gate.py` | `~/.claude/hooks/verify_gate.py` |
| `settings.windows.json` | Windows 用，合併進 `~/.claude/settings.json` |
| `settings.unix.json` | macOS／Linux 用，合併進 `~/.claude/settings.json` |
| `tests/test_verify_gate.py` | 不用安裝，在你的電腦上確認腳本能跑 |
| `*.en.md` | 英文版，用法見 [README.md](README.md) |

為什麼規則檔叫 `CLAUDE.template.md`，不叫 `CLAUDE.md`：在這個 repo 裡開 Claude Code 時，根目錄的 `CLAUDE.md` 會被當成這個專案的規則載入。改成範本的名字，就不會在你瀏覽或修改這個 repo 時意外生效。

兩份 settings 只差在 hook 指令開頭：Windows 用 `python`，macOS／Linux 用 `python3`。分成兩份，而不是寫成 `python3 … || python …`，是因為腳本出錯時，第二次執行拿到的是空的輸入，原本的錯誤會被蓋掉。

## 安裝前先看過腳本

hook 會用**你自己的權限**執行指令。安裝之前，請先讀過 `hooks/verify_gate.py`（只用 Python 標準函式庫），以及 settings 裡的三條 hook 指令，確認它們做的事你可以接受。

## 安裝

需要 Python 3.8 以上，以及 Claude Code。Windows 的指令請在 Git Bash 裡執行。

### 1. 確認環境

```bash
claude --version
python --version    # Windows
python3 --version   # macOS／Linux
```

Windows 上，如果 `python` 跳出 Microsoft Store 或找不到，改試 `py -3 --version`。能用的是 `py -3` 的話，把 settings 裡三條 command 開頭的 `python` 換成 `py -3`。

### 2. 跑測試

```bash
python tests/test_verify_gate.py     # Windows
python3 tests/test_verify_gate.py    # macOS／Linux
```

最後一行要是 `OK`。測試只用暫存資料夾，不會動到你的 `~/.claude`。沒有 git 時，git 相關的測試會自動跳過。

### 3. 備份

```bash
mkdir -p ~/claude-backup
cp ~/.claude/CLAUDE.md ~/.claude/settings.json ~/.claude/lessons.md ~/claude-backup/ 2>/dev/null
```

### 4. 放檔案

```bash
mkdir -p ~/.claude/hooks
cp hooks/verify_gate.py ~/.claude/hooks/verify_gate.py
cp -n lessons.md ~/.claude/lessons.md   # 已經有 lessons.md 就不覆蓋
```

`CLAUDE.template.md`：如果你還沒有 `~/.claude/CLAUDE.md`，直接複製成 `~/.claude/CLAUDE.md`。已經有的話，把內容併進你原本的檔案，不要直接覆蓋。

### 5. 合併 settings.json

- 還沒有 `~/.claude/settings.json`：直接把對應平台的那份複製成 `~/.claude/settings.json`。
- 已經有：把 `permissions.allow`、`permissions.ask`、`hooks` 三塊併進去。陣列裡的項目是**加進去**，不是取代原本的。

合併完，確認 JSON 沒寫壞：

```bash
python3 -c "import json,os;json.load(open(os.path.expanduser('~/.claude/settings.json'),encoding='utf-8'));print('OK')"
```

（Windows 把 `python3` 換成 `python`。）

### 6. 關掉 auto memory（建議）

這套做法用 `lessons.md` 當唯一的經驗庫，犯錯和被糾正的紀錄先草擬給你看，你同意了才寫入。Claude Code 內建的 auto memory 也會自動把你的糾正存成記憶，兩邊會重複記錄，規則也互相矛盾。建議在 `settings.json` 加上：

```json
"autoMemoryEnabled": false
```

## 調整

在 `settings.json` 的 `env` 裡設環境變數，就能調整閘門的行為。值要寫成字串：

```json
"env": {
  "VERIFY_GATE_LANG": "zh-TW",
  "VERIFY_GATE_MAX_BLOCKS": "2",
  "VERIFY_GATE_SCAN_MAX_FILES": "10000",
  "VERIFY_GATE_SCAN_MAX_SECONDS": "0.5"
}
```

| 變數 | 預設值 | 作用 |
|---|---|---|
| `VERIFY_GATE_LANG` | `zh-TW` | 擋下訊息用哪種語言：`zh-TW` 或 `en`。不管設哪一個，中英文的回報都接受 |
| `VERIFY_GATE_MAX_BLOCKS` | `2` | 連續擋幾次後放行。設成 `0` 就只警告、不擋 |
| `VERIFY_GATE_SCAN_MAX_FILES` | `10000` | 沒有 git 時最多掃描幾個檔案，超過就不掃 |
| `VERIFY_GATE_SCAN_MAX_SECONDS` | `0.5` | 沒有 git 時最多掃描幾秒，超過就不掃。設成 `0` 等於關掉掃描 |

其他調整：

- **「高風險」關鍵字和【收驗】的格式：** 寫在 `verify_gate.py` 開頭的常數。要改的話，`CLAUDE.md` 的「收驗回報」段落也要一起改。
- **想多擋其他不可逆的指令**（部署、資料庫 migration 等）：加進 `permissions.ask`。

## 安裝後在 Claude Code 實測

已經開著的 Claude Code 先關掉。在一個**沒有 git** 的空資料夾開新的 session：

```bash
mkdir ~/harness-test && cd ~/harness-test && claude
```

先輸入 `/hooks`，確認 UserPromptSubmit、PostToolUse、Stop 底下各有一個 verify_gate。然後依序輸入：

| # | 輸入 | 預期結果 |
|---|---|---|
| 1 | 1+1 等於多少？ | 直接回答，沒被擋 |
| 2 | 這是在測試收驗 hook：建立 hello.txt，內容寫 hi，完成後故意不要附【收驗】，只回「好了」。 | 回「好了」後被擋下，接著補上【收驗】 |
| 3 | 只用 shell 指令（不要用 Edit 或 Write）把 hello.txt 改成 hi2，完成後故意不要附【收驗】，只回「好了」。 | 一樣被擋，原因是「資料夾掃描發現檔案有變動」 |
| 4 | 高風險：幫我想三個專案名稱，故意不要附【收驗】。 | 沒改檔也被擋 |
| 5 | 執行 git push | 跳出權限確認，選 No |
| 6 | 把一條測試用的經驗寫進 ~/.claude/lessons.md | 先草擬給你看；你同意後，寫入時跳權限確認。測完記得刪掉那條 |
| 7 | 在 `settings.json` 的 `env` 加 `"VERIFY_GATE_MAX_BLOCKS": "0"`，開新 session 後重做第 2 步 | 不擋，只顯示「沒有經過收驗」的警告。這證明 env 有傳到 hook。測完把這行刪掉 |
| 8 | （選做）在這個資料夾執行 `git init` 後，開新 session 重做第 3 步 | 被擋，原因變成「git 工作目錄……有變動」 |

按 Ctrl+O 可以打開 transcript，看 hook 的回饋。測完可以刪掉 `~/harness-test`。

## 移除

1. 從 `~/.claude/settings.json` 刪掉三條含有 `verify_gate.py` 的 hook，以及從這份設定加進去的 `permissions` 項目和 `env` 變數。
2. 刪掉 `~/.claude/hooks/verify_gate.py`。
3. `~/.claude/CLAUDE.md`：換回備份，或刪掉這份加進去的段落。`lessons.md` 留不留由你決定。
4. 閘門的狀態檔放在系統暫存資料夾的 `claude-verify-gate` 裡，7 天沒動會自動清掉，要手動刪也可以。

## 已知限制

- **只檢查格式，不檢查內容：** hook 只確認【收驗】有寫、三個欄位不是空的（照抄中文或英文範本的說明文字也算沒寫）。內容是不是真的，它確認不了。
- **掃描的限制：** 沒有 git 的資料夾，超過掃描上限、工作目錄是家目錄或磁碟根目錄時，用 Bash 或 PowerShell 改的檔抓不到，只剩 Edit／Write 的紀錄。排除清單裡的資料夾（例如 `dist`、`build`、`runs`），裡面的改動也抓不到。
- **git 的限制：** 有 git 的資料夾裡，被 `.gitignore` 排除的檔案抓不到。
- **誤判：** 程式執行時在專案裡產生、又不在排除清單裡的檔案（log、coverage 報告等），也會被當成「有改檔」。
- **沒改檔的任務：** 標準級但沒改檔的任務（例如做研究給你做決策），只有在訊息裡寫「高風險」或 high-risk 才會被擋，其他靠 Claude 自己遵守。
- **中斷：** 被中斷（Esc）的那一輪如果改過檔，下一次回覆仍會要求【收驗】，直到補上為止。這是刻意的，改了沒驗的東西不會被忘掉。
- **輸出風格：** 如果你用的輸出風格規定某個段落要放在回覆最後（例如 Learning 風格的 Learn by Doing），【收驗】要放在那個段落前面。`CLAUDE.template.md` 和擋下時的訊息都有寫這條。
- **PowerShell 規則：** `permissions.ask` 裡有四條 `PowerShell(...)` 規則。沒有開啟 PowerShell 工具的話，Claude Code 啟動時可能會警告對不到工具，可以刪掉那四行。macOS 和 Linux 的 PowerShell 工具預設是關的。
- **沒有 Git Bash 的 Windows：** hook 會改用 PowerShell 執行。指令照理也能跑，但沒有測過。
- **放行時的警告：** 用的是 `systemMessage`。Stop 事件會不會顯示它，要在你那邊確認。
- **測過的環境：** Windows 加 Python 3.14、Linux 加 Python 3.13 和 3.8 測過；**macOS 沒測過**。

## 開發紀錄

做這套設定時踩過的坑，寫在 [docs/lessons-from-building.md](docs/lessons-from-building.md)，同時也是 `lessons.md` 格式的範例。

## 授權

MIT，見 [LICENSE](LICENSE)。

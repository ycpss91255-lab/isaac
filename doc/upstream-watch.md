# upstream-watch：追蹤官方 issue 後續

本機制定期檢查「本地 issue 對應的 NVIDIA 官方 issue」，有變化時在本地 issue 留一則 zh-TW 摘要。
適用 isaac_physics_test 與 isaac 兩個 repo（皆為公開 repo），兩邊使用同一份腳本與 workflow；isaac 依本 repo 的命名與路徑慣例調整。

- 腳本：`script/ci/upstream_watch.py`（Python 3.12 標準函式庫 + `gh`）
- 排程：`.github/workflows/bot-upstream-watch.yaml`（每天 UTC 00:00，即台灣 08:00，另可手動觸發）
- 離線測試：`test/unit/pytest/test_upstream_watch.py`、`test/unit/pytest/test_bot_upstream_watch_workflow.py`

## 如何標記 issue

1. 本地 issue 內文加一行（可多行，對應多個官方 issue）：

   ```
   Upstream: isaac-sim/IsaacSim#977
   ```

2. 加上 `upstream` 標籤。只有「開啟中且帶此標籤」的 issue 會被掃描。
   有標籤但沒有 `Upstream:` 行的 issue，報告會列出警告。

## 負責 repo 規則

每個官方 issue 只由一個 repo 的本地 issue 負責追蹤（只有該 issue 寫 `Upstream:` 行並加標籤）。
另一個 repo 若相關，只在內文互相連結，不寫 `Upstream:` 行，避免重複通知。

## 偵測與輸出

與上次留言中的隱藏標記 `<!-- upstream-watch {...} -->` 比較。標記記錄每個官方 issue 的
最後留言 id、狀態與原因、標籤、已看過的 PR／commit 連結。沒有標記代表第一次執行，只記錄基準並摘要一次。

觸發條件：

- 非本帳號（`ycpss91255`，整個團隊共用）、非 bot 的新留言
- 狀態或 state_reason 改變（含 completed、not_planned）
- 標籤新增或移除
- timeline 出現新的 PR 或 commit 連結
- 新留言含 patch／diff、版本或 release、要求補資料或測試的字句

判斷「誰該動」：要求補資料、附 patch、已關閉、連到 PR 為「輪到我們」，其餘為「官方進度」。
沒有變化時不留言。腳本不會回覆官方、不會關閉或編輯任何 issue，正常結束碼為 0，只有錯誤才非 0。

## 手動執行

```
gh workflow run bot-upstream-watch.yaml -f dry_run=true
GH_TOKEN=$(gh auth token) python3 script/ci/upstream_watch.py --repo OWNER/NAME --dry-run
```

`--dry-run` 只印報告、不留言。其他參數：`--label`（預設 `upstream`）、`--self-login`（預設 `ycpss91255`）。

## 關閉條件

符合其一才關閉本地 issue，並在關閉時註明原因：

- 官方已修復，且在我們使用的版本驗證過
- 官方拒絕（not_planned）
- 改走其他路線（superseded）

## 回覆官方

回覆 NVIDIA 一律用英文，由人審稿並做隱私檢查（不含機器名稱、本機路徑、IP、帳號等）後才送出，
腳本不會自動回覆。

## 排程停用注意

GitHub 在 repo 連續 60 天沒有活動時會自動停用 `schedule` 觸發的 workflow。
若每日摘要突然停了：到 Actions 頁籤選 `Bot: Upstream Watch`，按「Enable workflow」重新啟用；
或手動執行一次 `gh workflow run bot-upstream-watch.yaml`、推一個 commit 也可恢復計時。

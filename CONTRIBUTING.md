# 貢獻指南

## 程式碼不加註解

撰寫或修改程式碼時不加註解。以下兩處保留上游原有的註解：

- `test/fixtures/official-camera-6.2.0.1/` 保留官方相機測試的原文。
- `script/ci/patches/*.patch` 保留套用補丁所需的原文脈絡。

[`prepare_camera_tests.sh`](script/ci/patches/prepare_camera_tests.sh) 會先用 `sha256sum --check --strict` 核對官方原檔的 SHA-256，再複製檔案並套用補丁。改寫原檔中的註解也會改變雜湊值。

## GUI 變更的驗收

凡 PR 涉及 `gui` stage、`[gui]` 設定，或需要桌面視窗的場景或工具，合併前都必須附上人工驗證的截圖或錄影。畫面須顯示 Isaac Sim 視窗已開啟且場景已載入。請附上實際執行的指令、GPU 型號與驅動程式版本。

在具備 GPU 的環境中，從 repo 根目錄執行 `./script/ci/gui_runtime.sh` 即可重跑 `gui-runtime`。它在容器內以支援 GLX 的 Xvfb 啟動完整 GUI，等候選單、Stage 與 Viewport 就緒，再觸發 `Create/Shape/Cube`，確認 USD stage 出現新的 Cube。執行條件與預期結果見 [GUI runtime 測試說明](doc/test/TEST.md#gui-runtime-428)。

## 維護 CI

### 新增 recipe 時更新 CI 覆蓋表

自行新增 recipe 或升級上游帶入新 recipe 時，必須在同一個 PR 補上實際執行該 recipe 的 CI 步驟，並在 `doc/test/commands.toml` 登錄指令、提供者與觸發的功能。接著從儲存庫根目錄執行 `python3 script/ci/commands_table.py --write`，確認新指令列出實跑的 CI job，再一併提交更新後的[使用者指令與 CI 覆蓋表](doc/test/COMMANDS.md)。

### Isaac Sim 版本 bot

在儲存庫的 Settings → Actions → General → Workflow permissions 啟用 **Allow GitHub Actions to create and approve pull requests**。若設定受組織政策管理，須先在組織層級允許。版本 bot 使用內建 token 推送更新分支、建立 PR，並在官方測試清單變動時建立 issue。建立 PR 後，它會對該分支執行 `main.yaml` 的 `workflow_dispatch`，選取所有測試群組。可在 Actions 的 **Bot: Isaac Sim Version** 手動選擇 `dry_run` 預覽更新。

### GPU workflow 與 runner

Dependabot 每週檢查根目錄的 GitHub Actions 依賴。升級 GPU 共用 workflow 時，請同步所有呼叫作業的 `uses` 與 `test/unit/pytest/gpu_pin.py` 的 `GPU_REUSABLE_TAG`。`GPU_REUSABLE_MIN_TAG` 是支援的版本下限。base subtree 的版本另由 Base Version Monitor 追蹤。

每個 GPU 作業透過 `runner-labels` 指定一個 VRAM 級距。調整時請在 PR 附上峰值、量測條件及選值理由，申請 `vram-gb-all` 時請說明為何需要整張 GPU。各作業的 sizing 依據見 [GPU 作業量測](https://github.com/ycpss91255-lab/isaac/issues/625) 與 [core GPU 作業拆分](https://github.com/ycpss91255-lab/isaac/issues/626)。

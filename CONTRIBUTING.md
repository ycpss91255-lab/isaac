# 貢獻指南

## GUI 變更的驗收

凡 PR 涉及 `gui` stage、`[gui]` 設定，或需要桌面視窗的場景或工具，合併前都必須附上人工驗證的截圖或錄影。畫面須顯示 Isaac Sim 視窗已開啟且場景已載入。請附上實際執行的指令、GPU 型號與驅動程式版本。

在具備 GPU 的環境中，從 repo 根目錄執行 `./script/ci/gui_runtime.sh` 即可重跑 `gui-runtime`。它在容器內以支援 GLX 的 Xvfb 啟動完整 GUI，等候選單、Stage 與 Viewport 就緒，再觸發 `Create/Shape/Cube`，確認 USD stage 出現新的 Cube。執行條件與預期結果見 [GUI runtime 測試說明](doc/test/TEST.md#gui-runtime-428)。

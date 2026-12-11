# isaac#818 GPU job VRAM 峰值量測證據

量測對象：isaac main a9ae3d43，RTX 5090（32607 MiB），十個 GPU job 各照 workflow 實際執行的腳本跑一次。

方法：
- `sampler.sh` 每秒執行 `nvidia-smi --query-compute-apps=pid,used_memory`，用 `/proc/<pid>/cgroup` 對應到容器，再以容器的 `com.docker.compose.project` 標籤歸屬到 job（每個 job 的 `GITHUB_RUN_ID` 為 `cc818<job>`）。
- `run_job.sh` 為每個 job 新 clone 一份 repo，設定 `GITHUB_WORKSPACE`、`GITHUB_RUN_ID`、`GITHUB_RUN_ATTEMPT` 後執行對應腳本。
- `analyze.py` 取每個 job 容器的峰值，算 x1.25 與標籤級距。
- 同一時段並行跑多個 job，每個 job 用量依容器分開統計；全卡用量見 `gpu-total-all-samples.csv`。

檔案：
- `<job>.csv`：該 job 容器的逐秒取樣（`ts,pid,used_mib,container,project`）。`headless-smoke.csv` 只有標頭，代表整段沒有任何 CUDA 程序。
- `compute-all-samples.csv`、`gpu-total-all-samples.csv`：全部原始取樣與整卡 `memory.used`。
- `summary.csv`：每個 job 的峰值、x1.25、ceil GiB、runner 可接受的級距。
- `job-times.txt`：各 job 起訖時間（epoch 與本地時間）。
- `vram-peaks.png`：峰值長條圖。

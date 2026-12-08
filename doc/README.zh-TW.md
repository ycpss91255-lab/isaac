# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

[Base 契約](../src/doc/adr/0017-isaac-base-repo-convergence-contract.md) 列出 driver、USD 輸入與 Python I/O 介面。[架構決策紀錄](../src/doc/adr/) 可回溯舊設計，並找到現行實作與維護端。

## 前置需求

- NVIDIA Linux x86_64 驅動程式 `595.58.03` 或更新版本。 [官方需求](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（或同等級），VRAM `>= 16 GB`
- 約 50 GB 可用磁碟空間

主機需安裝 Git、curl、Docker Engine、Compose v2 或更新版 CLI，以及 NVIDIA Container Toolkit。執行者需能使用 Docker，並能從 NGC 與 GHCR 拉取映像。

## 啟動 NVIDIA Isaac Sim

請在名稱以 `_ws` 結尾的目錄之外 clone，讓容器將此 checkout 掛載於 `~/work`。

```bash
cd "$HOME"
git clone https://github.com/ycpss91255-lab/isaac.git isaac
cd isaac
```

執行 `just --version`。若尚未安裝或版本低於 `1.33.0`，請在主機安裝此 checkout 建議的版本。

```bash
pin="$(./.base/dist/script/base/just-version.sh)"
mkdir -p "$HOME/.local/bin"
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$pin"
export PATH="$HOME/.local/bin:$PATH"
```

```bash
just --version
docker compose version
nvidia-smi
```

若接受 NVIDIA Isaac Sim EULA（`ACCEPT_EULA=Y`），請為此 checkout 設定獨立的映像與 Compose 專案。

```bash
slug="isaac-$(pwd -P | sha256sum | cut -c1-12)"
just docker setup set --local image.rule_1 "string:$slug"
just docker setup set --local project.name "$slug"
just docker setup apply
```

在此 checkout 執行指令，以 `nvcr.io/nvidia/isaac-sim:6.2.0.1` 和主機的 UID/GID 建置所需模式（`gui`、`headless` 或 `stream`）。

### 開發用 shell

```bash
just docker build
just docker run -d
just docker exec bash
```

進入容器後，`pwd` 會顯示掛載的工作區。輸入 `exit` 回到主機。

### 無頭模擬

```bash
just docker build -t headless
just docker run -t headless -d
just docker exec -t headless /isaac-sim/python.sh -c 'from isaacsim import SimulationApp; app = SimulationApp({"headless": True}); app.update(); print("KIT_OK", flush=True); app.close()'
```

看到 `KIT_OK` 且指令結束後，執行 `just --list --list-submodules`，確認 `run` 下列出 `scene usd *args`，再啟動內附場景。

```bash
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

終端機依序顯示 `Simulation App Startup Complete` 和 `app ready` 後，在 `isaac-sim/kit/logs/` 下本次執行的 Kit 日誌確認 `cube_cylinder.usda opened successfully`。按 Ctrl+C 即使回到主機提示字元，容器內的 `run_scene.py` 仍可能執行。要停止播放並關閉容器，請在另一個主機終端機進入同一個 checkout 後執行下列指令。

```bash
just docker stop
```

## 連接 WebRTC livestream

<a id="stream-viewer"></a>

同機觀看可使用預設值。若要從區域網路觀看，將 `config/host.yaml.example` 複製為 `config/host.yaml`，把 `network.public_ip` 設為用戶端可連線的伺服器位址。使用這個檔案時，請以 `ISAAC_STREAM_CONTAINER` 指定 Compose 容器名稱，供啟動 hook 複製設定。

```bash
export ISAAC_STREAM_CONTAINER="$(sed -n 's/^PROJECT_NAME=//p' .env.generated)-stream-1"
just docker build -t stream
just docker run -t stream -d
```

一次執行一個 Kit 工作。啟動內附場景後，等終端機印出 `[SBF] scene ready`，再到瀏覽器確認灰色地板上有紅色方塊。

```bash
just docker exec -t stream bash -c 'exec /usr/local/bin/runheadless-host-config.sh --/app/window/hideUi=false --exec "$HOME/work/script/ci/visual_e2e/scene/min_scene.py"'
```

Kit 執行期間，用 Chrome 或 Chromium 觀看。同機開啟 `http://localhost:5173`，區域網路的另一台裝置開啟 `http://<server-address>:5173`。若有設定 `livestream.ports.serve`，請換成該 HTTP 連接埠。

若要開啟空白的互動工作階段，可單獨執行啟動器。

```bash
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

若使用預設串流連接埠，可在閒置的串流容器執行 30 秒測試。確認 viewer 顯示受光的立方體，終端機最後印出 `[smoke] DONE`。

```bash
just docker exec -t stream /isaac-sim/python.sh src/script/standalone_livestream_smoke.py
```

若要替換預設 viewer 映像 `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0`，請在啟動串流容器前設定 `OWV_IMAGE`。區域網路觀看須放行 viewer 的 HTTP、信令 TCP 和媒體 UDP 流量。

### 停止此 checkout

在主機的另一個終端機進入同一個 checkout，停止此專案及其 viewer。

```bash
just docker stop
```

## 掛載本機 USD 模型

用 `just docker build -t headless` 建置 headless 映像。若此 checkout 的容器正在執行，先用 `just docker stop` 停止。將 `/path/to/models` 換成存放 [USD 資產](https://github.com/ycpss91255-lab/sim_asset) 的絕對路徑（不可含空白）。掛載只需新增一次。`my robot.usd` 請換成該目錄下的檔名。

```bash
just docker setup add --local volumes.mount "/path/to/models:/models:ro"
just docker setup set --local environment.env_10 "MODEL_PATH=/models"
just docker setup apply
just docker run -t headless -d
just run scene "/models/my robot.usd"
```

## 匯入模型並看到輸出

依上一節掛載來自 `asset_converter` 或 `sim_asset` 的 USD 並啟動 headless。將播放指令換成下列指令，替換檔名並保留要看的輸出種類。

```bash
just run scene "/models/my robot.usd" --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

每個來源每秒印一行 JSON，包含種類、prim 路徑、模擬時間戳、形狀與數值或範圍。比對相鄰兩行關節資料的 `names` 和 `positions` 即可觀察關節運動。模型缺少指定來源時會印出「無此輸出」。在另一個終端執行 `just docker stop` 結束播放。

## 測試

在 checkout 根目錄執行 `./script/test --changed`。

要在測試映像內單跑一組 Bats，可執行 `bats --filter-tags core /smoke_test/`，將 `core` 換成要執行的組別。

執行 hosted core 測試前，可用 `export FORBIDDEN_NAMES` 傳入以逗號分隔的名稱清單，掃描 Git 追蹤的檔案。未設定時，掃描程式會顯示 `SKIPPED`，測試繼續執行。

[維運與 driver 參考](operations.zh-TW.md)

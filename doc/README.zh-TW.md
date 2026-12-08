# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

可重用的 NVIDIA Isaac Sim 6.2.0 基礎 repo，提供以 [`ycpss91255-lab/base`](https://github.com/ycpss91255-lab/base) 建置的 Docker 開發環境。

下游專案將本 repo 固定為 Git submodule，從 [framework/isaac_devkit/](../framework/isaac_devkit/) 匯入共用 Python 框架。請用 `from isaac_devkit.driver import IsaacDriver` 匯入驅動類別。[src/](../src/README.md) 提供驅動腳本，位於下游框架契約之外。

場景透過 Isaac Sim Core Experimental 建立。下游 ROS 應用可透過 driver 插件連接。[ROS I/O](https://github.com/ycpss91255-lab/isaac_ros_io)

[Base 契約](../src/doc/adr/0017-isaac-base-repo-convergence-contract.md) 列出 driver、USD 輸入與 Python I/O 介面。[架構決策紀錄](../src/doc/adr/) 可回溯舊設計，並找到現行實作與維護端。

## 前置需求

- NVIDIA Linux x86_64 驅動程式 `595.58.03`（NVIDIA 驗證 Isaac Sim 6.2.0 的版本）。[官方需求](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（或同等級），VRAM `>= 16 GB`
- 約 50 GB 空閒空間。執行映像約 21 GB，包含 20.7 GB 的 NGC 基底。各 stage 共用映像層。請預留 BuildKit 空間，以及首次啟動後的 5–10 GB 快取。

主機需安裝 Git、curl、Docker Engine、Compose v2 或更新版 CLI，以及 NVIDIA Container Toolkit。執行者需能使用 Docker，並能從 NGC 與 GHCR 拉取映像。

## 與 NVIDIA 官方映像的差異

基礎映像為 NVIDIA 的 `nvcr.io/nvidia/isaac-sim:6.2.0.1`。本 repo 對齊主機 UID/GID、提供可寫入的 Kit 快取、掛載 driver framework，並提供 `gui`、`headless` 與 `stream` 啟動模式。

## 首次啟動

請在名稱以 `_ws` 結尾的目錄之外獨立 clone。這樣 checkout 會掛載到容器的 `~/work`，Python 也能找到場景啟動器。

```bash
cd "$HOME"
git clone https://github.com/ycpss91255-lab/isaac.git isaac
cd isaac
```

若尚未安裝 just 或版本與此 checkout 的 pin 不同，在主機執行下列指令。

```bash
pin="$(./.base/dist/script/base/just-version.sh)"
mkdir -p "$HOME/.local/bin"
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$pin"
export PATH="$HOME/.local/bin:$PATH"
just --version
docker compose version
nvidia-smi
```

在 clone 根目錄執行下列指令，為此 checkout 設定獨立的映像與 Compose project。首次啟動會建立屬於執行者的快取，並設定 `ACCEPT_EULA=Y`。請先確認接受 NVIDIA Isaac Sim EULA。若要同時執行多個 checkout，請參考 [multi_run](https://github.com/ycpss91255-lab/multi_run)。

```bash
slug="isaac-$(pwd -P | sha256sum | cut -c1-12)"
just docker setup set --local image.rule_1 "string:$slug"
just docker setup set --local project.name "$slug"
just docker setup apply
```

依用途選擇下列一種模式。指令均從主機上的同一個 checkout 執行。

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

Python 指令會在容器內啟動 Kit、更新一次、印出 `KIT_OK` 並結束。接著可執行下列指令播放映像內附的 `cube_cylinder.usda`。按 Ctrl+C 結束播放。

```bash
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

在專案根目錄執行 `just --list --list-submodules`，即可查看 `run scene` 的參數與說明。

## 連接 WebRTC livestream

<a id="stream-viewer"></a>

### 瀏覽器 viewer 與 standalone driver

同機觀看可使用預設值。若要從區域網路觀看，將 `config/host.yaml.example` 複製為 `config/host.yaml`，把 `network.public_ip` 設為用戶端可連線的伺服器位址。使用這個檔案時，請以 `ISAAC_STREAM_CONTAINER` 指定 Compose 容器名稱，供啟動 hook 複製設定。

```bash
export ISAAC_STREAM_CONTAINER="$(sed -n 's/^PROJECT_NAME=//p' .env.generated)-stream-1"
just docker build -t stream
just docker run -t stream -d
```

`stream` 容器啟動後會待命，post-run hook 會用 `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0` 啟動瀏覽器 viewer。一次執行一個 Kit 工作負載。要驗證畫面，先啟動隨附的場景，再開啟瀏覽器 viewer，確認灰色地板上有紅色方塊。首次編譯 shader 可能需要幾分鐘。

```bash
just docker exec -t stream bash -c 'exec /usr/local/bin/runheadless-host-config.sh --/app/window/hideUi=false --exec "$HOME/work/script/ci/visual_e2e/scene/min_scene.py"'
```

Kit 執行期間，用 Chrome 或 Chromium 觀看。同機開啟 `http://localhost:5173`，區域網路的另一台裝置開啟 `http://<server-address>:5173`。若有設定 `livestream.ports.serve`，請換成該 HTTP 連接埠。

若要開啟空白的互動工作階段，可單獨執行啟動器。

```bash
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

若要做 30 秒的 smoke 測試，在待命容器執行 standalone driver。 standalone driver 使用 Kit 預設的信令與媒體埠。自訂這些埠時，請用上面的啟動器。

```bash
just docker exec -t stream /isaac-sim/python.sh src/script/standalone_livestream_smoke.py
```

執行 smoke 時應看到地面上有受光的立方體，終端最後印出 `[smoke] DONE`。要跑自己的 driver，可在同一條指令換成容器內的腳本路徑。

若要指定 viewer 映像，請在啟動串流容器時設定環境變數 `OWV_IMAGE`。區域網路觀看需要用戶端與伺服器之間放行 viewer 的 HTTP 連接埠、WebRTC 信令（TCP）與協商的媒體連接埠（UDP）。

### 停止此 checkout

互動模式可在執行 Kit 的終端機按 Ctrl+C 結束。用完任一模式後，在主機執行下列指令。串流時，在同一 checkout 另開終端執行，也會一併移除 viewer。

```bash
just docker stop
```

## 掛載本機 USD 模型

將 `setup.isaac_sample.toml` 的掛載與 `MODEL_PATH` 設定合併到現有的 `setup.local.toml`，保留映像與 project 設定。本機 `[[volumes]]` 會取代整份清單，請帶上原有的每個掛載。模型來源填已存在的目錄，容器內保留唯讀目標 `~/models/sim_asset`。額外模型目錄以冒號分隔加入 `MODEL_PATH`。[USD 資產](https://github.com/ycpss91255-lab/sim_asset)

依上方步驟重新啟動 headless，套用新的掛載。下列檔名請換成自己的 USD。若要使用自訂 driver，在指令末尾加入 `--driver drivers/my_driver.py`。

```bash
just run scene "../models/sim_asset/my robot.usd"
```

## 測試與發版驗證

可在主機執行 `./script/test --changed` 驗證變更。快取與權限設定、多實例、driver 插件和 Python 輸出 API 請見下列參考。

要在測試映像內單跑一組 Bats，可執行 `bats --filter-tags core /smoke_test/`，將 `core` 換成要執行的組別。

執行 hosted core 測試前，可用 `export FORBIDDEN_NAMES` 傳入以逗號分隔的名稱清單，掃描 Git 追蹤的檔案。未設定時，掃描程式會顯示 `SKIPPED`，測試繼續執行。

[維運與 driver 參考](operations.zh-TW.md) · [測試數與基準變更紀錄](test/TEST.md#tests-by-group-isaac434)

版本 bot 所需權限與 GPU workflow 的升版步驟見[貢獻指南](../CONTRIBUTING.md#維護-ci)。

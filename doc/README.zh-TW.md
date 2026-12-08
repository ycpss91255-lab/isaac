# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

可重用的 NVIDIA Isaac Sim 6.2.0 基礎 repo，提供以 [`ycpss91255-lab/base`](https://github.com/ycpss91255-lab/base) 建置的 Docker 開發環境。

下游專案將本 repo 固定為 Git submodule，從 [framework/isaac_devkit/](../framework/isaac_devkit/) 匯入共用 Python 框架。請用 `from isaac_devkit.driver import IsaacDriver` 匯入驅動類別。[src/](../src/README.md) 提供驅動腳本，位於下游框架契約之外。

場景生成與 articulation drive 預設值使用 Isaac Sim Core Experimental（`isaacsim.core.experimental`）。資產物理參數在 sim_asset 設定，由 asset_converter 寫入 USD。`IsaacDriver` 透過 `isaacsim.SimulationApp` 啟動 Kit。下游 application node（CoreSAM、AGV bring-up）以及對接 Noetic 的 ROS 1 / ROS 2 bridge 放在相鄰的 docker folder。

## 前置需求

- NVIDIA Linux x86_64 驅動程式 `595.58.03`（NVIDIA 驗證 Isaac Sim 6.2.0 的版本）。[官方需求](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（或同等級），VRAM `>= 16 GB`
- Docker + nvidia-container-toolkit
- 約 50 GB 空閒空間。執行映像約 21 GB，包含 20.7 GB 的 NGC 基底。各 stage 共用映像層。請預留 BuildKit 空間，以及首次啟動後的 5–10 GB 快取。

NGC image（`nvcr.io/nvidia/isaac-sim:6.2.0.1`，即 6.2.0 GA build；為何不用 `:6.2.0` 見 `Dockerfile` `BASE_IMAGE` 註解）公開可拉，不需 `docker login nvcr.io`。

## 與 NVIDIA 官方映像的差異

預設的 `BASE_IMAGE` 是 `nvcr.io/nvidia/isaac-sim:6.2.0.1`。Isaac Sim 的 Python 執行環境、Newton 元件與 ROS 2 bridge 擴充套件皆由 NVIDIA 提供。需要 Isaac Lab 的工作使用獨立的 `isaac_lab` 專案。此處的執行映像沿用內建 NumPy，沒有額外安裝 Isaac Lab 或 Torch。

| 項目 | 本專案的調整 |
|---|---|
| 身分與儲存（`sys`、`devel`） | 官方映像使用 UID/GID 1234，家目錄為 `/isaac-sim`。建置時對齊主機的 UID/GID，讓掛載目錄中的檔案保有相同擁有者。使用者有可寫入的家目錄、`~/.cache` 與 `~/.nv`，也能寫入 Kit 資料、快取與測試輸出目錄。 |
| Kit 啟動（`devel`） | 在 `/isaac-sim` 下預建 `extsUser`、`kit/exts` 和 `kit/extsPhysics`，讓 Kit 能找到擴充套件目錄，避免掃描工作目錄。 |
| 執行模式 | 官方入口執行 `runheadless.sh`。`gui`、`headless` 和 `stream` 三個階段啟動後待命，使用者以 `just docker exec` 啟動 driver。只有 `gui` 掛載 X11。串流 driver 使用官方的 `isaacsim.exp.full.streaming.kit`，可從 `config/host.yaml` 讀取提供給用戶端的連線位址。 |
| Driver 對接點 | `ISAAC_KIT_EXTRA_ARGS` 傳入額外的 Kit 參數。`ISAAC_IO_PLUGIN` 在模擬時間軸開始前載入應用程式的外掛。 |
| 開發與測試 | `sys` 使用 `setup.toml` 中 `APT_MIRROR_UBUNTU` 指定的 Ubuntu 套件鏡像站，並設定語系與時區。`devel-base` 加入 Git、Vim、tmux 等工具。Compose 的 `test` 服務建置 `devel-test`，提供 pytest、Bats、ShellCheck 和 Hadolint。 |

在 `devel` 與其衍生階段，`/usr/local/lib/base/entrypoint.sh` 先啟用日誌，再在同一個 shell 載入 `script/entrypoint.sh`（映像內為 `/entrypoint.sh`）。下游可在這個 hook 匯出 watchdog 與工作命令需要的環境變數。hook 結束後將控制權交回 base 入口，由它啟用 watchdog 並執行指定命令。

`devel` 停用官方透過 Kit 日誌判定健康狀態的檢查，因為容器等候 driver 時，Kit 尚未啟動也屬正常。

實作見 [Dockerfile](../Dockerfile)、[各階段設定](../setup.toml)與 [driver](../framework/isaac_devkit/driver.py)。

## Quick Start

從剛 clone 下來的 repo 開始，先在 repo root 跑這兩個首次步驟：

```bash
./script/checkout_identity.sh isolate   # 首次必跑，讓這個 checkout 有自己的 image tag 與 compose project
./script/init_isaac_dirs.sh             # 首次必跑，會執行 ./script/setup.sh apply，並建好 10 個 host-owned cache 目錄
```

> cache 目錄必須在 container mount 之**前**就存在，且 owner 是你。否則 docker daemon 會以 **root** 身份建立它們，Kit 就無法寫入自己的 cache。`init_isaac_dirs.sh` 會建立這些目錄，pre-run hook 也會在每次 `just docker run` 之前再跑一次。如果目錄已經是 root 所有，腳本會停下並印出 `chown` 修正指令。
>
> `just docker run -t <stage>` 會合併 `setup.toml` 與 `setup.local.toml`，檢查頂層及所選 stage 的綁定掛載。若缺少來源，指令會列出路徑並在啟動容器前中止。若來源是 `./models` 這類目錄，請在專案根目錄執行 `mkdir -p ./models`。若掛載的是檔案，請將檔案放到來源路徑。

接著**只選一條**路徑。各 stage 互相獨立：只 build 你要跑的那個 stage。走 headless 路徑之前**不需要**先 build devel。

| 你想要 | Build | Run |
|---|---|---|
| 執行無介面場景 | `just docker build -t headless` | `just docker run -t headless -d`，接著看下方「Headless：啟動 Isaac 並跑一個場景」 |
| 一個用來開發的互動 shell | `just docker build`（devel） | `just docker run` |
| 透過 WebRTC 看模擬畫面 | `just docker build -t stream` | `just docker run -t stream -d`，接著看「連接 WebRTC livestream」 |

首次建置會下載 20.7 GB 的 NGC 基底映像，所需時間取決於網路速度。後續建置可跨 stage 重用快取層。

Production stage（兩個 stage 啟動後都 idle — driver 腳本用 exec 送進執行中的 container）：

```bash
just docker run -t headless -d                             # pure sim, no streaming (ISAAC_LIVESTREAM=0)
just docker run -t stream -d                               # sim + WebRTC streaming (ISAAC_LIVESTREAM=2)
just docker exec -t stream /isaac-sim/python.sh <script>   # run a driver script
```

> Stage 樹：`devel-base` -> `devel`（共用層：isaac 程式與共用設定）-> `gui` / `stream` / `headless`。只有 `gui` service 掛 X11（`setup.toml` 的 `["stage:gui"] "gui.mode" = "force"`；頂層 `[gui]` 設為 `mode = "off"`，所以 `devel` 與其他 stage 都不掛）：`just docker run -t gui`。兩個 stage 透過 [base #215](https://github.com/ycpss91255-lab/base/issues/215) auto-emit 為 profile-gated compose service：`headless`（pure sim，`ISAAC_LIVESTREAM=0`）與 `stream`（sim + WebRTC，`ISAAC_LIVESTREAM=2`）。兩者啟動後都 `CMD ["sleep","infinity"]` idle（沒有 `runheadless.sh -v` ENTRYPOINT）— container 持續存活，由你用 `just docker exec -t <stage> <cmd>` 把 driver 腳本（`/isaac-sim/python.sh <driver.py>`，讀 `ISAAC_LIVESTREAM=2` 開 stream）或一次性 `/usr/local/bin/runheadless-host-config.sh` 送進去；streaming 起來後 web-viewer 連 `:5173`。使用 `just docker run -t <stage> -d` 啟動。

### Headless：啟動 Isaac 並跑一個場景

先啟動 headless 容器，之後就能在同一個容器中執行場景。

```bash
just docker build -t headless
just docker run -t headless -d
```

在專案根目錄執行 `just --list --list-submodules`，即可查看 `run scene` 的參數與說明。

在主機執行 `just run scene <usd>`，傳入容器內可讀取的 USD 路徑。相對路徑從專案根目錄（`~/work`）算起。預設 driver 會開啟 USD、播放時間軸，並持續更新直到結束。要自訂行為，可傳入定義一個 `IsaacDriver` 子類別的 Python 檔案。若該類別有設定 `USD`，會優先使用該路徑。

```bash
just run scene "models/my robot.usd"
just run scene "models/my robot.usd" --driver "drivers/my driver.py"
```

需要 ROS I/O 時，在容器環境設定 `ISAAC_IO_PLUGIN=module:function`。driver 會在開始播放前呼叫插件。未設定或值為空時，預設 driver 不會載入 ROS 模組。

要在 RViz 查看 D455 彩色與深度影像，請依機器人的 ROS bring-up 設定 topic 與固定座標系。 [原設定與交接紀錄](https://github.com/ycpss91255-lab/isaac_ros_io/issues/20)

若要執行獨立的 Python 範例，請從 [Isaac Sim 官方範例](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/introduction/examples.html#standalone-examples)中選擇可在 headless 模式執行的腳本。將 `path/to/your_scene.py` 換成容器內的腳本路徑。相對路徑以專案根目錄（`~/work`）為起點。

```bash
./script/exec.sh -t headless bash -c \
  'echo $$ > /tmp/isaac-driver.pid; exec /isaac-sim/python.sh path/to/your_scene.py'

just docker stop
```

Kit 會把 session log 寫到 host 端的 `isaac-sim/kit/logs/Kit/<app>/<version>/kit_<timestamp>.log`。追最新一份：

```bash
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"
```

對 container 下 `docker logs` 只會看到它 idle 的主 process（`sleep infinity`），看不到你 exec 進去的腳本。

> 帶引號 `bash -c '...'` 的指令改走 `./script/exec.sh`，不用 `just docker exec`。在 base v0.42.0 中，`just` recipe 會重新切分參數，導致帶引號的指令與其中的 `>` 在 host 上執行。base 已在 v0.43.0-rc5 修正（base PR #1298），本 repo 目前仍 pin 在 v0.42.0（#297）。

### 可以忽略的啟動警告

Kit 每次啟動都會印出幾種不影響執行的警告：

- `OmniHub: ... Hub encountered error. Trying to reconnect to Hub. retry_reason="Hub failed to launch: ..."`，前 2 秒大約 40 行。OmniHub 是 Nucleus asset 的選用本機 cache 服務。它的 helper（`/usr/local/bin/hub`）在 container 內以 `Permission denied` 結束，所以 Kit 直接載入 asset。
- `Extensions config 'extension.toml' doesn't exist '/home/<user>/work/<dir>'`，repo 每個頂層目錄一行（約 15 行）。這來自本修正之前 build 的 image：experience 檔的 `extsUser` extension 目錄不在 image 裡，container user 又無法建立它，Kit 就改去工作目錄找 extension。現在 image 會建立這個目錄。如果還看到這些警告，用 `just docker build -t <stage>` 重 build 該 stage。

### 停止 driver 腳本

在互動式 `just docker exec` 中按 Ctrl+C 會送到腳本，由它的 SIGINT handler 關閉 Kit。但如果 exec client 不是 TTY，或 client 被殺掉（關掉 terminal、`timeout`、CI），訊號就到不了腳本，**Kit 會繼續在 container 內執行**。要可靠地停止，請在啟動腳本時記下 PID，就像上面範例的 `echo $$ > /tmp/isaac-driver.pid`。然後對該 process 的子 process（也就是 `python.sh` 啟動的 Python）送 SIGINT：

```bash
./script/exec.sh -t headless bash -c 'pkill -INT -P "$(cat /tmp/isaac-driver.pid)"'
```

每個 container 都有自己的 PID namespace，因此在裡面執行的 `pkill` 只看得到該 container 裡的 process。不要直接用 `pkill -f <script>`，因為這個 pattern 仍可能比對到同一個 container 裡的其他 process。若要全部停掉，用 `just docker stop` 移除這個 checkout 的 container，裡面執行中的 Kit 也會一起停止。

### 每個 checkout 一個 image 與一個 compose project

以前同一台 host 上這個 repo 的每個 checkout 都會解析出同一個 image tag（`<hub>/isaac:<stage>`）與同一個 compose project（`<hub>-isaac`）。結果 `just docker build` 會 prune 掉別的 checkout build 的 image，`just docker stop` / `run` 會移除別的 checkout 的 container（上游：[base#1550](https://github.com/ycpss91255-lab/base/issues/1550)、[base#1551](https://github.com/ycpss91255-lab/base/issues/1551)、[base#1552](https://github.com/ycpss91255-lab/base/issues/1552)）。在 base 修好之前：

- `./script/checkout_identity.sh isolate` 會把 `[[image.rules]] rule = "string:isaac-<dir>-<hash>"`（含 `[project] name`） 寫進 gitignored 的 `setup.local.toml`。image tag、compose project 與 container 名稱都跟著它走。`./script/checkout_identity.sh show` 會印出這個 checkout 解析出的名稱。 執行 `./script/checkout_identity.sh --help` 可列出各子命令與參數。
- pre build / run / stop hook 會拒絕對共用名稱動作。`ISAAC_ALLOW_SHARED_IDENTITY=1` 可以略過；CI 的 build 步驟就是這樣用。
- `just docker run` 不會重 build 已存在的 image（base#1552）。pull 新變更後，先 `just docker build -t <stage>` 再 `just docker run -t <stage>`。
- 磁碟用量：每個會 build 的 checkout 或 worktree 都有自己的 image tag（`<hub>/isaac-<dir>-<hash>:<stage>`）。`docker images` 顯示每個 stage tag 名義上約 21 GB。因為有共用層，移除 tag 時實際回收的空間較少。刪掉 checkout 目錄後，image 仍留在 Docker daemon。
- 清理已刪除的 checkout：從 `./script/checkout_identity.sh show`（刪目錄前執行；需要 `.env.generated`）或 `docker images` 取得 `isaac-<dir>-<hash>` 名稱。自訂的 `PROJECT_NAME` 可能與 `<hub>-<slug>` 不同。請在標籤輸出中找到已刪除 checkout 的 image，複製同一行的 project 名稱。

  ```bash
  SLUG='isaac-<dir>-<hash>'   # 完整名稱，例如取自 "image: <hub>/<SLUG>:<stage>"
  docker ps -a --format '{{.Label "com.docker.compose.project"}}  {{.Image}}  {{.Names}}'
  PROJECT='<project>'
  docker ps -a --filter "label=com.docker.compose.project=${PROJECT}" --format '{{.Names}}'
  docker ps -aq --filter "label=com.docker.compose.project=${PROJECT}" | xargs -r docker rm -f  # 會強制終止執行中的容器，僅限 checkout 已不存在時使用，切勿用於仍存在的 checkout
  docker images --filter "reference=*/${SLUG}:*"
  docker images --filter "reference=*/${SLUG}:*" --format '{{.Repository}}:{{.Tag}}' | xargs -r docker rmi
  ```

  filter 精確比對 project 與 image slug。用 `docker rmi` 移除 tag 時，若其他 checkout 仍使用共用層，在移除參照這些層的最後一個 tag 前，不會釋放這些層佔用的空間。不要放寬成 `isaac*`，也不要跑 `docker image prune -a`：共用的 `test-tools:<base 版本>` image（下一條）不可被此流程移除。
- 有一個 image 仍然共用：每次 build 也會 build lint/bats 工具 image `test-tools:<base 版本>`，名稱只由 pin 住的 base 版本決定。host 上所有 pin 同一個 base 版本的 checkout 與 repo 都寫同一個 tag，所以別的 checkout 可能正在 build 時不要刪它。`just docker build --clean-tools` 會替所有人把它刪掉。它來自 base 的 `build.sh`，上游追蹤在 [base#1551](https://github.com/ycpss91255-lab/base/issues/1551)。
- isolate 之前啟動的 container 還留在共用 project 裡。用 `docker compose -p <hub>-isaac ps -a` 列出，按名稱停掉自己的。`ISAAC_ALLOW_SHARED_IDENTITY=1 just docker stop` 會停掉整個共用 project，包含別的 checkout 的 container。

若要預覽哪些 worktree 可以清理，請在 [software_factory 的 worktree-tools](https://github.com/ycpss91255-lab/software_factory/tree/agent/worktree-tools) 執行 `scripts/worktree-prune.sh <workspace> --dry-run`。原有的 `just cleanup-merged` 與合併流程由[移交議題](https://github.com/ycpss91255-lab/software_factory/issues/618)追蹤。

### 執行多個 instance

本 repo 設計上預設每個 checkout 只跑一個 instance，已移除在同一個 checkout 內管理多個 instance 的機制（[ADR-0019](../src/doc/adr/0019-remove-same-repo-multi-instance.md)）。要跑 N 個 instance，請透過 multi_run 用本 repo 的 `compose.yaml` 啟動 N 次。設計記錄見 [multi_run#15](https://github.com/ycpss91255-lab/multi_run/issues/15)。

- 用 `-p <name>` 為每個 instance 指定不同的 compose project 名稱，這樣 `just docker stop` 只會停止自己的 instance，啟動時也不會接手上次殘留的 instance。
- 每個 instance 都必須有獨立的 `isaac-sim/` 快取與資料目錄樹。共用可寫入的快取目錄會破壞執行中 instance 的 Kit 快取，而且不會出現警告。詳見 [Cache 路徑](#cache-路徑)。
- 平行執行 headless instance 不需覆寫連接埠。只有串流時才需要覆寫。

實際能跑幾個 instance 取決於可用的 GPU 記憶體。以一張 32607 MiB 的顯示卡實測，每個執行中的 Isaac instance 約用 3.9 GiB，可同時跑 6–7 個。將顯示卡可用的記憶體換算成 GiB 再除以 3.9，即可估算數量。多個 instance 會共用 GPU 運算資源，因此每個都會跑得較慢。

## 掛載本機 USD 模型

掛載存放 USD 模型的目錄，例如 [sim_asset](https://github.com/ycpss91255-lab/sim_asset) 或 `asset_converter` 的輸出目錄。場景 YAML 的模型路徑若為相對路徑，會依 `MODEL_PATH` 由左至右搜尋各個容器內目錄。
請將場景 YAML 放在自己的專案中，並將 `robot.model` 設為機器人 USD 相對於 `MODEL_PATH` 中某個目錄的路徑。

若場景 YAML 設有 `environment.ground_plane: true`，請在 `environment.ground_overrides.usd_path` 填入地面的 USD 路徑。例如，可轉換 `sim_asset` 的 `env/room/ground` 模型，再填入匯出的 USD 路徑。省略路徑會引發 `ValueError`。請移除舊的 `ground_overrides.size` 設定，改在資產中定義尺寸。

若要驗證 USD 資產，請使用 Isaac Sim 官方的 [Asset Validation](https://docs.isaacsim.omniverse.nvidia.com/latest/robot_setup/asset_validation.html) 工具。

1. 若已有 `setup.local.toml`，請合併樣板的 `environment.env_10` 與掛載項目，保留 checkout 識別及其他掛載。首次建立檔案時執行 `cp setup.isaac_sample.toml setup.local.toml`。
2. 將模型掛載的 `source` 改成模型所在的目錄。唯讀掛載的目標保持為 `/home/${USER_NAME}/models/sim_asset`，讓場景在每台機器上都能解析相同的路徑。若新增模型掛載，請將對應的容器內路徑加入 `MODEL_PATH`，並以冒號分隔。
3. 執行 `just docker run -t headless -d` 啟動容器。

Base 套用本機設定時會取代整份 `[[volumes]]` 清單。請在本機設定檔中保留 `setup.toml` 的所有掛載，並在專案新增掛載時同步更新。 `just docker run` 會在啟動容器前列出缺少的來源與目標配對，發出警告後繼續啟動。未宣告掛載清單的本機設定會繼承專案掛載。

## 連接 WebRTC livestream

Isaac Sim 6.2.0 用 NVCF（`omni.services.livestream.nvcf`）livestream 協定。可用桌面 client 或瀏覽器 viewer 連線：

1. 從 [NVIDIA 文件 — manual livestream clients](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/manual_livestream_clients.html) 下載 **Isaac Sim WebRTC Streaming Client**。請使用 NVIDIA 文件在該處列出、對應你 Isaac Sim 版本的 client 版本。
2. `stream` 跑著時，啟動 client，輸入 Server: `<server-ip>`（同機用 `localhost`，遠端用 server 的 LAN IP）。**不要加 `:8011` 或任何 port 後綴** — client 會自己挑 signaling / data port；加 port 後綴會走錯 path、看到黑畫面。
3. 按 Connect。首次 shader compile 需要 1–3 分鐘 viewport 才會出畫面。

### 瀏覽器 viewer (omniverse_web_viewer)

[`omniverse_web_viewer`](https://github.com/ycpss91255-lab/omniverse_web_viewer) repo 提供瀏覽器版 client，以 sidecar 容器形式運行。若本機沒有固定版本的映像 `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0`，post-run hook 會自動拉取。

首次設定請複製主機樣板。預設的回送位址可供同機瀏覽器連線。若要遠端觀看，請將 `network.public_ip` 設為用戶端可連到的位址。

```bash
cp config/host.yaml.example config/host.yaml

# Bring up the idle stream container + host.yaml + web-viewer.
# The post-run hook (base #440) copies host.yaml in and starts the viewer.
just docker run -t stream -d

# Launch Isaac Sim into the container -- an explicit step (run = infra,
# exec = workload). Either a driver script:
just docker exec -t stream /isaac-sim/python.sh <driver.py>
# ...or, for a no-driver quick stream, the livestream wrapper:
#   just docker exec -t stream /usr/local/bin/runheadless-host-config.sh

# Watch Isaac Sim load: Kit's session log on the host (docker logs only
# shows the container's idle main process)
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"

# Open Chrome -> http://<host-ip>:5173
# Boots straight into the live stream (stream-only auto-launch; no UI Option screen)

# Stop everything (the post-stop hook removes the web-viewer)
just docker stop
```

`config/host.yaml` 是各主機獨立的設定檔，由 Git 忽略，並掛載到兩個容器。web-viewer 的進入點使用 `network.public_ip` 設定 `SIGNALING_SERVER`。Isaac 端的 `runheadless-host-config.sh` 透過 Kit 參數 `--/exts/omni.kit.livestream.app/primaryStream/publicIp` 傳入該位址。當 `ISAAC_LIVESTREAM` 為 `1` 或 `2` 時，Python 的 `IsaacDriver` 也會設定此參數。對驅動程式而言，`PUBLIC_IP` 可覆寫檔案中的值，而在 `ISAAC_KIT_EXTRA_ARGS` 中手動指定的位址優先於兩者。

使用 `SimulationApp(config)` 的腳本可透過 `parse_livestream_env` 產生設定。`ISAAC_LIVESTREAM=1` 或 `2` 都會在無頭模式下啟用 WebRTC 擴充套件。`IsaacDriver` 在這兩種模式下均使用 NVIDIA 隨附的串流 experience。
驅動程式採用 `PUBLIC_IP` 時，若值含有 `[A-Za-z0-9.-]` 以外的字元，就會拋出 `ValueError`。

在 `config/host.yaml` 設定 `livestream.ui` 可顯示選單、面板與 Stage 樹。下例也示範如何覆寫四種連接埠，啟動串流容器前只需複製要調整的項目。

```yaml
livestream:
  ui: ui
  ports:
    signal: 49200
    media: 48000
    serve: 5174
    api: 8222
```

連接埠可設為 1 到 65535 的整數。省略對應欄位時，WebRTC 信令（`signal`）使用 49100，媒體連接埠（`media`）由 SDP 協商，瀏覽器檢視器（`serve`）使用 5173，Kit 則自行決定 HTTP API 連接埠（`api`）。

省略 `ui` 或設為 `scene` 時，只會串流場景。串流啟動腳本（`runheadless-host-config.sh`）直接啟動 Kit，在 `scene` 模式下傳入 `--/app/window/hideUi=true`，在 `ui` 模式下傳入 `--/app/window/hideUi=false`。Python 的 `SimulationApp` 驅動程式在 `scene` 模式下將 `hide_ui` 設為 `True`，在 `ui` 模式下設為 `False`。 [NVIDIA SimulationApp 設定說明](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/py/source/extensions/isaacsim.simulation_app/docs/index.html#isaacsim.simulation_app.SimulationApp.DEFAULT_LAUNCHER_CONFIG)

若要使用 Newton，請在啟動串流容器前，於 `config/host.yaml` 設定頂層的 `physics_engine`（放在 `livestream:` 底下的設定會被忽略）。

```yaml
physics_engine: newton
```

省略此設定或設為 `physx` 即使用 PhysX。選擇 `newton` 也會啟用 Kit 擴充套件 `isaacsim.physics.newton`。
使用無頭容器或直接執行腳本時會略過串流的 post-run hook，請在執行環境中將環境變數 `ISAAC_PHYSICS_ENGINE` 設為 `physx` 或 `newton`。

執行[雙引擎 GPU 測試](test/TEST.md#same-usd-on-physx-and-newton-420)，即可用同一份 NVIDIA Cartpole USD 檢查十秒模擬期間的關節運動。每個引擎的測試各輸出一筆標記為 `[REFERENCE_PHYSICS]` 的當次量測 JSON。

如需切換 viewer 版本，請在執行 `just docker run -t stream -d` 時，於環境變數或 `.env` 中設定 `OWV_IMAGE=ghcr.io/ycpss91255-lab/omniverse_web_viewer:<tag>`。

需求：Chrome 或 Chromium（Firefox 不相容）。每個正在跑的 Isaac Sim 只能同時連一個互動 client。

注意：

- streaming kit app 同時 listen 在 `8011`（NVCF signaling，FastAPI/uvicorn）、`49100`（self-host WebRTC）以及 `8211`（kit API / streaming viewer）。WebRTC Streaming Client 會自己選對的，**不要寫 port**
- **同時只能一個 client 連**（NVIDIA 限制）。第二個連線會被拒
- `setup.toml` 的 `[network]` 設為 `mode = "host"`，容器內 listen 的 port = host 的 port。Host 防火牆要放行 `8011/tcp` 跟 `49100/tcp`（`sudo ufw allow 8011/tcp && sudo ufw allow 49100/tcp`）
- `setup.toml` 的 `[deploy]` 設有 `gpu_capabilities = "all"`，其中包含 `video` — 沒有的話 nvidia-container-runtime 不 mount NVENC libs（`libnvidia-encode.so` / `libnvcuvid.so`），server 連得上但畫面 encode 不出來 → 黑畫面。
- Server 端確認 listener：`ss -tln | grep -E ':8011|:49100'` 應看到兩個 `LISTEN`

## 驅動程式設定

`IsaacDriver` 啟動時預設只啟用 `isaacsim.core.nodes`。要接入 ROS 2，將 `ISAAC_IO_PLUGIN` 設為外部插件的 `module:function`，並透過 `ISAAC_KIT_EXTRA_ARGS` 啟用插件所需的 Kit 擴充套件。在 sim_asset TOML 中定義感測器，由 asset_converter 寫入場景載入的機器人或物件 USD。

驅動程式以 `build_scene` 從 YAML 建立場景時，可在 `robot` 或 `objects` 的項目下用 `variant` 指定 USD 變體集名稱與選項的對照。以 Robotiq 2F-85 夾爪為例，`variant: {Physics: Physx_Loop}` 會在引用資產時選用 `Physx_Loop`。若 USD 未定義該變體集或選項，`build_scene` 會拋出 `ValueError`，列出 prim 路徑、YAML 鍵與可用選項。

### 額外 Kit 參數（`ISAAC_KIT_EXTRA_ARGS`）

`IsaacDriver.run` 會讀取 `ISAAC_KIT_EXTRA_ARGS`，以空白切開後接在啟動 Kit 的既有參數（內建 boot 參數）之後。未設定、空字串或只有空白時行為不變。只有 `IsaacDriver` 會讀這個變數；`src/script/` 底下的腳本不支援。

```bash
export ISAAC_KIT_EXTRA_ARGS='--/app/isaac_test/marker=1'
/isaac-sim/python.sh my_driver.py
# 或寫成同一行：
ISAAC_KIT_EXTRA_ARGS='--/app/isaac_test/marker=1' /isaac-sim/python.sh my_driver.py
```

### 供建置使用的插件原始碼安裝工具

使用 Python 3.11 以上與 Git，將 TOML 測試設定及新的或空的目的目錄傳給腳本。下例會將 `v1.0` 標籤的內容安裝至 `/opt/isaac/plugins/camera`。

```toml
[plugins]
"example/camera" = { version = "v1.0" }
```

```sh
python3 script/docker/install_plugins.py fixture.toml /opt/isaac/plugins
```

每個鍵可用 GitHub 的 `owner/repo` 簡寫、HTTPS 或本地 `file://` 儲存庫網址。各儲存庫的目錄名稱須相異，且須指定確切的 Git 標籤。`[plugins]` 缺省或為空時不安裝任何插件。缺少版本、找不到標籤或下載失敗時，腳本會指出插件並以非零結束，這批插件都不會寫入目的目錄。映像建置串接待 base#2021。

### 啟動插件（`ISAAC_IO_PLUGIN`）

`IsaacDriver.run` 會讀取 `ISAAC_IO_PLUGIN`（`module:function`）。在 stage 建好之後、timeline play 之前，import 該 module 並呼叫一次 `function(stage, robot_prim, config)`。`config` 是 opaque dict（目前含 `usd_path` 與 `robot_prim`，即 stage 的 default prim 路徑）。未設定或空字串時不呼叫、也不 import 任何 ROS 模組。格式錯誤、module 無法 import、找不到 function，各自在啟動時失敗並指出原因。只有 `IsaacDriver.run` 支援；`src/script/` 下的腳本不支援。

```bash
export ISAAC_IO_PLUGIN='my_pkg.io:setup_io'
/isaac-sim/python.sh my_driver.py
# 或寫成同一行：
ISAAC_IO_PLUGIN='my_pkg.io:setup_io' /isaac-sim/python.sh my_driver.py
```

Base 已移除 ROS 2 app 模板。原始 Python、C++ 套件與接手討論見[下游追蹤單](https://github.com/ycpss91255-lab/isaac_ros_io/issues/18)。

### Python 輸出 API（isaac#365）

`isaac_devkit.output.setup_output` 固定透過 Python callback 傳遞模擬資料，不經 ROS，也不讀取環境變數來選擇輸出方式。種類：`rgb`（uint8 `(H, W, 3)`）、`depth`（float32 `(H, W)`）、`joint_state`（`names` / `positions` / `velocities` / `efforts`）、`imu`（`lin_acc` / `ang_vel` / `orientation`，順序 `w, x, y, z`）、`lidar_3d`（C 連續的 float32 `(N, 3)` 陣列，每列是一組以公尺為單位的 XYZ 座標）、`lidar_2d`（`ranges` 為距離，單位為公尺，`angles` 為角度，單位為弧度，兩者皆為長度 N 的 float32 向量，依 USD 光達設定的固定格網按角度遞增排列。無回波格填 `-1`，同格保留最後一筆 GMO 回波）。只有已註冊 consumer 的種類才會做 GPU 到 CPU 複製。`isaac_ros_io` 透過 `ISAAC_IO_PLUGIN` 提供 ROS 輸出（ADR-0025 已被取代）。
RGB、深度、2D 與 3D 光達的 callback 各自只交付同一筆樣本一次。渲染後若只執行物理步進，這些 callback 會等到有新樣本才再次觸發。

深度值依官方 API 的回傳值原樣傳遞。沒有物體的像素值為 `+inf`（請用 `np.isfinite` 判斷有效深度，不要用 `== 0`）。

每個 callback 都帶有 `stamp`（模擬秒數，`float`）、`physics_step`（`int`）與 `stamp_estimated`（`bool`）。IMU 和關節狀態沿用感測器回報的時間與步號（`stamp_estimated=False`）。在預設的 `SimulationApp.update()` 迴圈，RGB 與深度相機從讀取時刻回推兩個物理步，RTX 光達每次讀到新掃描時回推五步。時間差依設定的物理步長換算為秒。兩者皆標為 `stamp_estimated=True`，估計誤差會隨主機與驅動迴圈而異。相機與光達會略過重複樣本，hub 分別送出各感測器的讀值。[時間量測與上游 API 需求](https://github.com/isaac-sim/IsaacSim/issues/960)。

```python
from isaac_devkit.output import CameraOutput, JointOutput, setup_output

out = setup_output(
    cameras=[CameraOutput("rgb", "/World/Robot/cam", 640, 480)],
    joint=JointOutput("/World/Robot"),
)
out.register(lambda f: print(f.kind, f.stamp, f.physics_step, f.stamp_estimated),
             kinds=["rgb", "joint_state"])
# per app.update():
out.step()
```

每步成本的量測方法與重跑步驟見 [OutputHub benchmark 交接紀錄](https://github.com/ycpss91255-lab/isaac_physics_test/issues/37)。

## Cache 路徑

所有 Isaac Sim runtime state 都持久化在 host 端的 `${WS_PATH}/isaac-sim/`。`WS_PATH` 解析為 repo root，所以就是你 checkout 裡的 `isaac-sim/`。它已列入 gitignore，並由 `.dockerignore` 排除在 docker build context 之外：

| Host | Container | 用途 |
|------|-----------|------|
| `isaac-sim/kit/cache` | `/isaac-sim/kit/cache` | Kit framework cache |
| `isaac-sim/kit/data` | `/isaac-sim/kit/data` | Kit app data（`user.config.json`、pipapi envs）|
| `isaac-sim/kit/logs` | `/isaac-sim/kit/logs` | Kit app logs |
| `isaac-sim/ov/cache` | `/home/${USER_NAME}/.cache/ov` | Omniverse cache（主要是 shader 編譯產物）|
| `isaac-sim/ov/data` | `/home/${USER_NAME}/.local/share/ov/data` | Omniverse data |
| `isaac-sim/ov/logs` | `/home/${USER_NAME}/.nvidia-omniverse/logs` | Omniverse logs |
| `isaac-sim/pip` | `/home/${USER_NAME}/.cache/pip` | pip cache |
| `isaac-sim/nvidia/glcache` | `/home/${USER_NAME}/.cache/nvidia/GLCache` | GL shader cache |
| `isaac-sim/nvidia/computecache` | `/home/${USER_NAME}/.nv/ComputeCache` | CUDA compute cache |
| `isaac-sim/documents` | `/home/${USER_NAME}/Documents` | User Documents（USD scenes 等）|

自架 GPU CI 會為每次執行掛載獨立的 Kit 與 CUDA 運算快取。Runner 將快取種子存放在 `${ISAAC_CI_CACHE_ROOT:-$HOME/isaac-ci-cache}/<key>/seed`。鍵值由 Dockerfile 的 `BASE_IMAGE` 標籤（可用 `ISAAC_CI_CACHE_KEY` 覆寫）與 NVIDIA 驅動程式版本組成，無法取得驅動版本時使用 `nodriver`。

一般作業會將種子複製到同層的 `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>`。作業成功時取得鎖並替換種子，失敗或取消時丟棄副本。發行標籤、手動勾選 **final_acceptance** 或設定 `ISAAC_CI_COLD_CACHE=1` 都會使用空快取，結束後直接丟棄。Runner 會清理超過一天的殘留執行目錄，並保留最近使用的兩組鍵值。

推送 RC 標籤（`vX.Y.Z-rcN`）或修補標籤（`vX.Y.Z`，Z > 0）會執行所有 CI 群組，並將 `ISAAC_CI_COLD_CACHE=1` 傳給 GPU 工作。`gate` 中每個工作都須成功，包括 `stream-visual-e2e`；缺少結果或略過工作都會擋下發布。

2026-05-21 以前的 layout（`cache/{kit,ov,pip,glcache,computecache}`、flat `logs/`、flat `data/`)會在升版後第一次跑 `./script/init_isaac_dirs.sh` 自動 migrate 到新的 namespaced path(issue #21 fix-A）。已累積的 shader / pip / compute cache 透過 mv 保留。

`isaac-sim/documents/Kit/shared/screenshots` 不存在時，Kit 會以 mode 000 建立它。`init_isaac_dirs.sh` 會預先以 0755 建立，並修復 mode 000 的目錄。

container 不回報 health 狀態（`HEALTHCHECK NONE`）。NGC base image 的 health check 會在 Kit log 裡 grep `App is loaded`，但這些 container 設計上就是 idle、沒有跑 Kit，所以原本每一個都會被標成 `unhealthy`。

首次 headless 啟動需 1–3 分鐘編譯 shader；之後啟動 cache hit `< 30 秒`。

## 容器 User

容器以對齊 host UID 的非 root user 跑（`USER_NAME` 從 `.env` 讀，預設 UID 1000）。該 user 以數字 gid 加進 base image 官方帳號（從其 `USER` 探測，不寫死）的 group，可讀取 `/isaac-sim/*`（mode `0750`）。該群組可寫入 MJCF 匯入器與 UI 的 `data` 目錄，以及匯入器的 `data/mjcf`，讓 UI 能在輸入 XML 旁匯出 USD。透過 `/home/${USER_NAME}/work`（mount 到 host `${WS_PATH}`）寫的檔案會保留 host 端 owner，不需 `chown`。

## 容器權限

預設設定只授予無介面模擬與即時串流所需的最低權限。若 GUI 或特殊裝置需要額外權限，請從下列範例挑選所需的設定，加入 `setup.local.toml`。若只需開放單一裝置，請將 `/dev:/dev` 改為該裝置的路徑對應，例如 `/dev/video0:/dev/video0`。

```toml
[security]
privileged = true

[[devices.bindings]]
path = "/dev:/dev"

[[security.cap_add]]
cap = "SYS_ADMIN"

[[security.cap_add]]
cap = "NET_ADMIN"

[[security.cap_add]]
cap = "MKNOD"
```

## EULA

`ACCEPT_EULA=Y` 與 `PRIVACY_CONSENT=Y` 透過 `setup.toml [environment]` 注入。注意：Isaac Sim 6.x 用 `OMNI_ENV_PRIVACY_CONSENT` 讀取 privacy consent（此名稱自 5.1 起採用，跟 5.1 之前的版本不同）；目前設的 `PRIVACY_CONSENT=Y` 無害但實際沒作用，要 telemetry opt-in 請另設正確的變數。

## Smoke Tests

執行 `./script/test --changed` 會跑本機 lint 及受變更影響的 hosted pytest 組別，每次都包含 docs。`./script/test --all` 會跑完整 hosted 套件。變更範圍以 `HEAD` 與 `origin/main` 的共同祖先比對工作樹，包含未被忽略的新增路徑。可用 `ISAAC_TEST_BASE` 指定其他基準。兩種模式都需要 Docker。

每個 clone 執行一次 `git config --local core.hooksPath .githooks` 即可啟用 pre-push。Hook 會在暫存 worktree 檢查每個要推送的分支 commit。現有分支以遠端分支尖端為基準，新分支使用 `<remote>/main`，兩者均可用 `ISAAC_TEST_BASE` 覆寫。lint 或測試失敗即停止推送。

詳見 [doc/test/TEST.md](test/TEST.md)。

手動執行 CI 時，可在 `groups` 輸入以逗號分隔的組別，例如 `gui,stream`。CI 會自動加入 `docs` 組。

每個測試只屬於一個範圍組別（`core`、`gui`、`stream`、`headless`、`docs`）：pytest 模組設 `pytestmark = pytest.mark.<組別>`（用 `pytest -m <組別>` 只跑一組），bats spec 寫 `# bats file_tags=<組別>`。沒有組別的測試會讓收集失敗。`test/pytest-baseline.txt` 每組各有一個下限。各組數量見 TEST.md 的組別表。

要在測試映像內單跑一組 Bats，可執行 `bats --filter-tags core /smoke_test/`，將 `core` 換成要執行的組別。

GUI 執行時測試在 Docker 內使用含 GLX 的 Xvfb，觸發 Cube 選單動作並確認 USD stage 新增 Cube。詳見[本機測試指令](test/TEST.md#gui-runtime-428)。

GUI 變更須附上場景已載入的截圖或錄影，並註明執行指令、GPU 型號與驅動程式版本。詳見[貢獻指南](../CONTRIBUTING.md)。

`stream-smoke` GPU 作業會連接用戶端，確認串流持續運作。`stream-visual-e2e` GPU 作業會驗證 Chromium 持續收到看得見紅色測試方塊的影格。

`core-gpu-pythontests-asset` 工作依序執行 Isaac Sim 官方 `asset` 與 `deprecated` Python 測試，並將兩份 JUnit 報告上傳至 `official-tests-pythontests-asset` 產物。

各 Python 測試分組的預設執行時限為 `asset` 900 秒、`deprecated` 300 秒、`core` 2700 秒、`sensors` 4500 秒。各 job 的分組時限合計加上建置與清理所需的 600 秒，不得超過該步驟的時限（asset 與 deprecated 共用 30 分鐘，core 為 80 分鐘，sensors 為 90 分鐘）。設定 `BUCKET_TIMEOUT_SECONDS` 可讓所有分組採用相同的秒數。分組逾時時，工作會移除該分組的容器、記錄失敗，並繼續執行其餘分組。

`core-official-nativepython` 工作依 core 變更範圍執行 NVIDIA 官方的 standalone Python 測試桶，以及 livestream 與 hello_world 範例。案例執行期間即可在 CI 日誌看到輸出。測試桶中的每個案例預設限時 1500 秒，執行步驟限時 55 分鐘，整個工作限時 60 分鐘。本機執行方式與產物請見 [TEST.md](test/TEST.md#official-isaac-sim-standalone-tests-437)。

Workflow 與 job 的命名規則見 [doc/workflow-naming.md](workflow-naming.md)，由 `script/ci/lint_workflow_names.py` 檢查。

## Python 測試工具鏈（devel-test 階段）

`devel-test` 階段內建 `pytest`、`pyyaml`、`pytest-cov`，安裝在 Isaac Sim 自帶的 Python 環境（`/isaac-sim/python.sh`）裡，讓 consumer repos 可以在容器內跑 Python unit / integration test。runtime `devel` 階段不裝這些依賴，保持精簡 — 測試工具只在 `devel-test` 才付出大小成本。

用法：

```bash
just docker build -t test                                                 # 建置 devel-test 階段 (compose service `test`)
just docker run -t test -- /isaac-sim/python.sh -m pytest test/unit/
just docker run -t test -- /isaac-sim/python.sh -m pytest --cov=<pkg> test/
```

在主機的 repo 根目錄執行 `./test/assert_pytest_baseline.sh`，即可在 Docker 內依 `framework/pyproject.toml` 的排除規則量測 `isaac_devkit` 覆蓋率。

執行 hosted core 測試前，可用 `export FORBIDDEN_NAMES` 傳入以逗號分隔的名稱清單，掃描 Git 追蹤的檔案。未設定時，掃描程式會顯示 `SKIPPED`，測試繼續執行。

系統的 `python3` 無法安裝這些套件（Isaac base image 的 PEP 668 擋 `pip`）— 一律走 `/isaac-sim/python.sh -m pytest ...`，不要用 `pytest ...`。

GPU integration test（需要 Isaac Sim 真的開機，例如 headless 相機 prim 測試，#127）走 `test` compose service；該 service 的 NVIDIA GPU reservation 來自 `setup.toml` 的 `["stage:devel-test"]` override（`"deploy.gpu_mode" = "force"`，base #493）：

```bash
just docker run -t test -- /isaac-sim/python.sh -m pytest \
    test/integration/pytest/test_camera_headless.py
```

CI 的 `core-gpu-pythontests-core` 與 `core-gpu-pythontests-sensors` 工作並行執行 Isaac Sim 官方 `core` 與 `sensors` Python 測試。觸發條件、產物與已知例外見[測試指南](test/TEST.md#official-isaac-sim-python-buckets-438-440)。

對 `test/integration/` 執行 pytest，即可一併執行 GPU 整合測試與 [無 ROS 驗證](../test/integration/no_ros/README.md)。

`./test/assert_pytest_baseline.sh --gpu` 會單獨檢查 GPU 的 JUnit 報表。收集數須達 `GPU_INTEGRATION_BASELINE`，至少一項通過，失敗與錯誤數皆須為零。

無頭相機測試會檢查 stdout 中的 `[BOOT OK]`、`[CAMERA PRIM]` 和 `[EXIT CLEAN]` 標記。Driver 成功時以結束碼 0 關閉 Kit。生命週期中若發生例外，會先印出 traceback 並寫出緩衝區中的輸出，再以結束碼 1 關閉 Kit。詳見 [doc/test/TEST.md](test/TEST.md)。

## 將候選版升為正式版

發布主要或次要版本（`vX.Y.0`）時，CI 會比對正式標籤與同版本編號最大的 `vX.Y.0-rcN`。兩者的 Git tree 相同，且該 RC 標籤與 commit 最近一次 push 的 `main.yaml` 執行成功，才會發布。正式版略過測試與映像建置。本機可先取得所有標籤，用有 Actions 讀取權限的身分登入 `gh`，再執行 `script/ci/check_release_tree.sh v1.2.0`，將版號換成要發布的版本。

升版前，請依[候選版與修補版檢查項目](test/TEST.md#rc-and-patch-release-checks-673)確認 RC 的 CI 結果。

版本 bot 所需權限與 GPU workflow 的升版步驟見[貢獻指南](../CONTRIBUTING.md#維護-ci)。

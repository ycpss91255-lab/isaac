# 維運與 driver 參考

[首次啟動](README.zh-TW.md)

## 與 NVIDIA 官方映像的差異

預設的 `BASE_IMAGE` 是 `nvcr.io/nvidia/isaac-sim:6.2.0.1`。Isaac Sim 的 Python 執行環境、Newton 元件與 ROS 2 bridge 擴充套件皆由 NVIDIA 提供。需要 Isaac Lab 的工作使用獨立的 `isaac_lab` 專案。此處的執行映像沿用內建 NumPy，沒有額外安裝 Isaac Lab 或 Torch。

| 項目 | 本專案的調整 |
|---|---|
| 身分與儲存（`sys`、`devel`） | 官方映像使用 UID/GID 1234，家目錄為 `/isaac-sim`。建置時對齊主機的 UID/GID，讓掛載目錄中的檔案保有相同擁有者。使用者有可寫入的家目錄、`~/.cache` 與 `~/.nv`，也能寫入 Kit 資料、快取與測試輸出目錄。 |
| Kit 啟動（`devel`） | 在 `/isaac-sim` 下預建 `extsUser`、`kit/exts` 和 `kit/extsPhysics`，讓 Kit 能找到擴充套件目錄，避免掃描工作目錄。 |
| 執行模式 | 官方入口執行 `runheadless.sh`。`gui`、`headless` 和 `stream` 三個階段啟動後待命，使用者以 `just docker exec` 啟動 driver。只有 `gui` 掛載 X11。串流 driver 使用官方的 `isaacsim.exp.full.streaming.kit`，可從 `config/config.toml` 讀取提供給用戶端的連線位址。 |
| Driver 對接點 | `kit.extra_args` 傳入額外的 Kit 參數。`io.plugin` 在模擬時間軸開始前載入應用程式的外掛。 |
| 開發與測試 | `sys` 使用 `setup.toml` 中 `APT_MIRROR_UBUNTU` 指定的 Ubuntu 套件鏡像站，並設定語系與時區。`devel-base` 加入 Git、Vim、tmux 等工具。Compose 的 `test` 服務建置 `devel-test`，提供 pytest、Bats、ShellCheck 和 Hadolint。 |

在 `devel` 與其衍生階段，`/usr/local/lib/base/entrypoint.sh` 先啟用日誌，再在同一個 shell 載入 `script/entrypoint.sh`（映像內為 `/entrypoint.sh`）。下游可在這個 hook 匯出 watchdog 與工作命令需要的環境變數。hook 結束後將控制權交回 base 入口，由它啟用 watchdog 並執行指定命令。

`devel` 停用官方透過 Kit 日誌判定健康狀態的檢查，因為容器等候 driver 時，Kit 尚未啟動也屬正常。

實作見 [Dockerfile](../Dockerfile)、[各階段設定](../setup.toml)與 [driver](../framework/isaac_devkit/driver.py)。

## 場景與故障排除

在主機執行 `just run scene <usd>`，傳入容器內可讀取的 USD 路徑。相對路徑從專案根目錄（`~/work`）算起。預設 driver 會開啟 USD、播放時間軸，並持續更新直到結束。要自訂行為，可傳入定義一個 `IsaacDriver` 子類別的 Python 檔案。若該類別有設定 `USD`，會優先使用該路徑。

```bash
just run scene "models/my robot.usd"
just run scene "models/my robot.usd" --driver "drivers/my driver.py"
```

需要 ROS I/O 時，在 `config/config.local.toml` 或透過 `--config`、`ISAAC_CONFIG` 選取的檔案中，將 `[io]` 下的 `plugin` 設為 `"module:function"`。driver 會在開始播放前呼叫插件。未設定或值為空時，預設 driver 不會載入 ROS 模組。

要在 RViz 查看 D455 彩色與深度影像，請依機器人的 ROS bring-up 設定 topic 與固定座標系。 [原設定與交接紀錄](https://github.com/ycpss91255-lab/isaac_ros_io/issues/20)

若要執行獨立的 Python 範例，請從 [Isaac Sim 官方範例](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/introduction/examples.html#standalone-examples)中選擇可在 headless 模式執行的腳本。將 `path/to/your_scene.py` 換成容器內的腳本路徑。相對路徑以專案根目錄（`~/work`）為起點。

```bash
just docker exec -t headless bash -c \
  'echo $$ > /tmp/isaac-driver.pid; exec /isaac-sim/python.sh path/to/your_scene.py'

```

Kit 會把 session log 寫到 host 端的 `isaac-sim/kit/logs/Kit/<app>/<version>/kit_<timestamp>.log`。追最新一份：

```bash
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"
```

對 container 下 `docker logs` 只會看到它 idle 的主 process（`sleep infinity`），看不到你 exec 進去的腳本。

### 可以忽略的啟動警告

Kit 每次啟動都會印出幾種不影響執行的警告：

- `OmniHub: ... Hub encountered error. Trying to reconnect to Hub. retry_reason="Hub failed to launch: ..."`，前 2 秒大約 40 行。OmniHub 是 Nucleus asset 的選用本機 cache 服務。它的 helper（`/usr/local/bin/hub`）在 container 內以 `Permission denied` 結束，所以 Kit 直接載入 asset。
- `Extensions config 'extension.toml' doesn't exist '~/work/<dir>'`，repo 每個頂層目錄一行（約 15 行）。這來自本修正之前 build 的 image：experience 檔的 `extsUser` extension 目錄不在 image 裡，container user 又無法建立它，Kit 就改去工作目錄找 extension。現在 image 會建立這個目錄。如果還看到這些警告，用 `just docker build -t <stage>` 重 build 該 stage。

### 停止 driver 腳本

在互動式 `just docker exec` 中按 Ctrl+C 會送到腳本，由它的 SIGINT handler 關閉 Kit。但如果 exec client 不是 TTY，或 client 被殺掉（關掉 terminal、`timeout`、CI），訊號就到不了腳本，**Kit 會繼續在 container 內執行**。要可靠地停止，請在啟動腳本時記下 PID，就像上面範例的 `echo $$ > /tmp/isaac-driver.pid`。然後對該 process 的子 process（也就是 `python.sh` 啟動的 Python）送 SIGINT：

```bash
just docker exec -t headless bash -c 'pkill -INT -P "$(cat /tmp/isaac-driver.pid)"'
```

每個 container 都有自己的 PID namespace，因此在裡面執行的 `pkill` 只看得到該 container 裡的 process。不要直接用 `pkill -f <script>`，因為這個 pattern 仍可能比對到同一個 container 裡的其他 process。若要全部停掉，用 `just docker stop` 移除這個 checkout 的 container，裡面執行中的 Kit 也會一起停止。

## 每個 checkout 一個 image 與一個 compose project

以前同一台 host 上這個 repo 的每個 checkout 都會解析出同一個 image tag（`<hub>/isaac:<stage>`）與同一個 compose project（`<hub>-isaac`）。結果 `just docker build` 會 prune 掉別的 checkout build 的 image，`just docker stop` / `run` 會移除別的 checkout 的 container（上游：[base#1550](https://github.com/ycpss91255-lab/base/issues/1550)、[base#1551](https://github.com/ycpss91255-lab/base/issues/1551)、[base#1552](https://github.com/ycpss91255-lab/base/issues/1552)）。在 base 修好之前：

- 每個 checkout 首次設定時執行 `just setup slug`。若 guard 偵測到共用名稱，也會提示執行 `just setup slug`。這個指令將映像與 Compose 專案名稱寫入 Git 忽略的 `setup.local.toml`。兩個名稱都是 `isaac-` 接上 checkout 根目錄 `pwd -P` 輸出（含結尾換行）的 SHA-256 前 12 碼。`./script/checkout_identity.sh isolate` 是這個指令的別名。用 `./script/checkout_identity.sh show` 查看解析出的名稱，用 `./script/checkout_identity.sh --help` 列出各子命令與參數。
- pre build / run / stop hook 會拒絕對共用名稱動作。`ISAAC_ALLOW_SHARED_IDENTITY=1` 可以略過；CI 的 build 步驟就是這樣用。
- `just docker run` 不會重 build 已存在的 image（base#1552）。pull 新變更後，先 `just docker build -t <stage>` 再 `just docker run -t <stage>`。
- 磁碟用量：每個會 build 的 checkout 或 worktree 都有自己的 image tag（`<hub>/<slug>:<stage>`）。`docker images` 顯示每個 stage tag 名義上至少 31.9 GB，這是 [README](README.zh-TW.md) 記錄的 `6.2.0.1` 基底映像單獨佔用的磁碟空間。因為有共用層，移除 tag 時實際回收的空間較少，另一個 checkout 只會為未共用的層額外佔用空間。刪掉 checkout 目錄後，image 仍留在 Docker daemon。
- 刪除 checkout 前，先執行 `./script/checkout_identity.sh show`（需要 `.env.generated`），清理時以輸出中 `image: <hub>/<slug>:<stage>` 的 slug 為準。若 checkout 已刪除，可用 `docker images` 查詢，不要從目錄名推測 slug 格式。自訂的 `PROJECT_NAME` 可能與 `<hub>-<slug>` 不同。請在標籤輸出中找到已刪除 checkout 的 image，複製同一行的 project 名稱。

  ```bash
  SLUG='<slug>'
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

## 每個 checkout 執行一個模擬

每個 checkout 執行一個模擬，平行執行時請使用獨立的 checkout，並在各自的目錄執行 `just setup slug`（[ADR-0019](adr/0019-remove-same-repo-multi-instance.md)）。

- 手動以 Compose 啟動的專案，請用 `docker compose -p <name> down` 停止，其中 `<name>` 須與啟動時的專案名稱相同。
- 每個 instance 都必須有獨立的 `isaac-sim/` 快取與資料目錄樹。共用可寫入的快取目錄會破壞執行中 instance 的 Kit 快取，而且不會出現警告。詳見 [Cache 路徑](#cache-路徑)。
- 平行執行 headless instance 不需覆寫連接埠。只有串流時才需要覆寫。

## 執行階段設定

Isaac 與檢視器使用 `config/config.toml` 的預設值。要覆寫設定，請將需要修改的鍵寫入 Git 忽略的 `config/config.local.toml`。六個 `stream.*` 設定用於 stream 階段，物理引擎、模型與 Kit 設定適用於 gui、headless 與 stream。 Git 和 Docker 都會忽略符合 `config/*.local.toml` 或 `config/config.*.toml` 的覆寫檔，例如 `config/lab.local.toml` 和 `config/config.lab.toml`。Git 繼續追蹤 `config/config.toml`。

單次執行可用 `just run stream --config lab.toml` 或 `just run scene robot.usd --config lab.toml`。優先順序為命令列、shell 的 `ISAAC_CONFIG=lab.toml`、`setup.local.toml`、`setup.toml`。在 setup 檔的 `[environment]` 中加入 `env_12 = "ISAAC_CONFIG=lab.toml"`，base 會將它傳入容器。指定的檔案取代 `config/config.local.toml`，可只列出要修改的鍵。相對路徑從儲存庫根目錄起算。覆寫檔若為空白或只有註解，會沿用所有預設值，檔名仍會列在 `[config] read:` 這一行。載入時會印出讀取的檔名，指定檔不存在或內容錯誤時會結束並回報錯誤。

| 設定鍵 | 預設值 | 用途 |
| --- | --- | --- |
| `physics.engine` | `"physx"` | 啟動時選擇物理引擎，可設為 `physx` 或 `newton`。 |
| `models.search_path` | `["models"]` | 載入場景 YAML 時依序搜尋這些目錄。相對路徑從儲存庫根目錄起算，絕對路徑指向容器內的目錄。 |
| `kit.extra_args` | `[]` | 每個字串會作為一個 Kit 參數傳入，字串內的空白會保留。 |
| `stream.public_ip` | `"auto"` | Kit 與檢視器使用的位址。啟動時 `auto` 會選用預設路由網卡的 IPv4，也可指定 IPv4 或主機名稱。 |
| `stream.serve_port` | `5173` | 瀏覽器檢視器的 HTTP 連接埠（TCP）。 |
| `stream.signal_port` | `49100` | WebRTC 信令連接埠（TCP）。 |
| `stream.media_port` | `47998` | WebRTC 媒體連接埠（UDP）。 |
| `stream.ui` | `"ui"` | `ui` 顯示完整介面，`scene` 只顯示場景。 |
| `stream.startup_timeout_s` | `60` | 等待檢視器開始監聽的秒數，須為正整數。 |

執行 `just stream check` 或 `just stream check --config lab.toml` 可查看區網 IP、設定、連接埠使用者與建議的可用埠，不會寫入檔案。連接埠須為 1 到 65535 的整數。若已被占用，可在占用埠的 checkout 執行 `just docker stop`，或修改目前覆寫檔中提示的鍵後重試。模型搜尋目錄不存在時 Isaac 會回報錯誤。

## 模型掛載與場景 YAML

掛載存放 USD 模型的目錄。場景 YAML 的模型路徑若為相對路徑，會依 `models.search_path` 由左至右搜尋各個容器內目錄。
請將場景 YAML 放在自己的專案中，並將 `robot.model` 設為機器人 USD 相對於 `models.search_path` 中某個目錄的路徑。

若場景 YAML 設有 `environment.ground_plane: true`，請在 `environment.ground_overrides.usd_path` 填入地面的 USD 路徑。省略路徑會引發 `ValueError`。請移除舊的 `ground_overrides.size` 設定，改在資產中定義尺寸。

若要驗證 USD 資產，請使用 Isaac Sim 官方的 [Asset Validation](https://docs.isaacsim.omniverse.nvidia.com/latest/robot_setup/asset_validation.html) 工具。

## 連接 WebRTC livestream

[連接 WebRTC livestream](README.zh-TW.md#stream-viewer)

也可使用 [NVIDIA WebRTC Streaming Client](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/manual_livestream_clients.html)，輸入伺服器位址即可，省略連接埠。一次只連一個用戶端。

請依下例將舊 `config/host.yaml` 的 `network.public_ip`、`livestream.ports.serve/signal/media` 與 `livestream.ui` 移到 `config/config.local.toml`。將最上層的 `physics_engine` 移到 `[physics]` 下的 `engine`。預設值仍為 `physx`。完成後再將舊檔移開。Kit 自行管理 HTTP 擴充套件連接埠（預設 8011）。

```toml
[stream]
public_ip = "sim.local"
serve_port = 5174
signal_port = 49200
media_port = 48000
ui = "scene"
startup_timeout_s = 60
```

stream 階段透過環境變數將位址與連接埠傳給檢視器。

所有階段預設使用 PhysX。Newton 目前無法提供 `joint_state` 資料。若要使用 Newton，請在 `config/config.local.toml` 加入下列設定。

```toml
[physics]
engine = "newton"
```

執行 [driver GPU 測試](../test/integration/pytest/test_driver_joint_motion.py)，確認實際啟用的引擎符合設定，且 Jetbot 的兩個車輪都會依指令轉動。

若要指定 viewer 映像，請在啟動串流容器時設定環境變數 `OWV_IMAGE`。區域網路觀看需要用戶端與伺服器之間放行 viewer 的 HTTP 連接埠、WebRTC 信令（TCP）與設定的媒體連接埠（UDP）。

## 驅動程式設定

driver 一節的 Python 指令在開發容器內執行。

自訂 `IsaacDriver` 時，將 `USD` 設為容器內的場景路徑，再呼叫 `run()`。需要在開始播放後初始化時可覆寫 `setup(stage)`，以 `main()` 自訂更新迴圈，並在迴圈返回後用 `shutdown()` 釋放資源。

`IsaacDriver.BOOT_EXTENSIONS` 的預設值為 `("isaacsim.core.nodes",)`。Kit 也會收到物理引擎參數與 `kit.extra_args`。預設的 PhysX 引擎不會載入額外的物理引擎擴充套件。選用 Newton 時，驅動程式會加入 `--enable isaacsim.physics.newton`。串流階段會在這些參數前加上串流參數。要接入 ROS 2，將 `io.plugin` 設為外部插件的 `module:function`，並透過 `kit.extra_args` 啟用插件所需的 Kit 擴充套件。請在場景載入的機器人或物件 USD 中定義感測器。

驅動程式以 `build_scene` 從 YAML 建立場景時，可在 `robot` 或 `objects` 的項目下用 `variant` 指定 USD 變體集名稱與選項的對照。以 Robotiq 2F-85 夾爪為例，`variant: {Physics: Physx_Loop}` 會在引用資產時選用 `Physx_Loop`。若 USD 未定義該變體集或選項，`build_scene` 會拋出 `ValueError`，列出 prim 路徑、YAML 鍵與可用選項。

### 額外 Kit 參數（`kit.extra_args`）

在 `config/config.local.toml` 中每個參數寫成一個字串，字串內的空白會保留。

```toml
[kit]
extra_args = ["--/app/isaac_test/marker=1"]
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

### 啟動插件（`io.plugin`）

`IsaacDriver.run` 會讀取 `io.plugin`（`module:function`）。在 stage 建好之後、timeline play 之前，import 該 module 並呼叫一次 `function(stage, robot_prim, config)`。`config` 是 opaque dict（目前含 `usd_path` 與 `robot_prim`，即 stage 的 default prim 路徑）。未設定或空字串時不呼叫、也不 import 任何 ROS 模組。格式錯誤、module 無法 import、找不到 function，各自在啟動時失敗並指出原因。只有 `IsaacDriver.run` 支援；`script/standalone_livestream_smoke.py` 不支援。

在 `config/config.local.toml` 或透過 `--config`、`ISAAC_CONFIG` 選取的檔案中，將 `[io]` 下的 `plugin` 設為 `"module:function"`。

```toml
[io]
plugin = "my_pkg.io:setup_io"
```

Base 已移除 ROS 2 app 模板。原始 Python、C++ 套件與接手討論見[下游追蹤單](https://github.com/ycpss91255-lab/isaac_ros_io/issues/18)。

### Python 輸出 API（isaac#365）

`isaac_devkit.output.setup_output` 固定透過 Python callback 傳遞模擬資料，不經 ROS，也不讀取環境變數來選擇輸出方式。種類：`rgb`（uint8 `(H, W, 3)`）、`depth`（float32 `(H, W)`）、`joint_state`（`names` / `positions` / `velocities` / `efforts`）、`imu`（`lin_acc` / `ang_vel` / `orientation`，順序 `w, x, y, z`）、`lidar_3d`（C 連續的 float32 `(N, 3)` 陣列，每列是一組以公尺為單位的 XYZ 座標）、`lidar_2d`（`ranges` 為距離，單位為公尺，`angles` 為角度，單位為弧度，兩者皆為長度 N 的 float32 向量，依 USD 光達設定的固定格網按角度遞增排列。無回波格填 `-1`，同格保留最後一筆 GMO 回波）。只有已註冊 consumer 的種類才會做 GPU 到 CPU 複製。`isaac_ros_io` 透過 `io.plugin` 提供 ROS 輸出。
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

## Cache 路徑

Kit 將執行狀態寫入 `${WS_PATH}/isaac-sim/`。請在 `.env.generated` 確認 `WS_PATH`。獨立 clone 會掛載 checkout；若上層有 `*_ws` 目錄，偵測到的工作區可能是該目錄。

| Host | Container | 用途 |
|------|-----------|------|
| `isaac-sim/kit/cache` | `/isaac-sim/kit/cache` | Kit framework cache |
| `isaac-sim/kit/data` | `/isaac-sim/kit/data` | Kit app data（`user.config.json`、pipapi envs）|
| `isaac-sim/kit/logs` | `/isaac-sim/kit/logs` | Kit app logs |
| `isaac-sim/ov/cache` | `~/.cache/ov` | Omniverse cache（主要是 shader 編譯產物）|
| `isaac-sim/ov/data` | `~/.local/share/ov/data` | Omniverse data |
| `isaac-sim/ov/logs` | `~/.nvidia-omniverse/logs` | Omniverse logs |
| `isaac-sim/pip` | `~/.cache/pip` | pip cache |
| `isaac-sim/nvidia/glcache` | `~/.cache/nvidia/GLCache` | GL shader cache |
| `isaac-sim/nvidia/computecache` | `~/.nv/ComputeCache` | CUDA compute cache |
| `isaac-sim/documents` | `~/Documents` | User Documents（USD scenes 等）|

自架 GPU job 在 runner 容器內執行 setup，容器的套件資料庫無法反映 Docker 主機是否安裝 NVIDIA Container Toolkit。每個 job 都會先在該 checkout 的 `setup.local.toml` 將 `deploy.gpu_mode` 設為 `force`，讓產生的 Compose 設定要求掛載 GPU 裝置。

使用共用快取腳本的 GPU 工作會為每次執行掛載獨立的 Kit 與 CUDA 運算快取。Runner 優先使用 `ISAAC_CI_CACHE_ROOT` 指定的目錄，未指定時使用 `$RUNNER_TEMP/isaac-ci-cache`，若 `RUNNER_TEMP` 也未設定，則使用 `$HOME/isaac-ci-cache`。GitHub Actions 會在作業之間清空 `RUNNER_TEMP`，因此預設快取只在單一作業內有效。

快取種子存放在快取根目錄下的 `<key>/seed`。鍵值由 Dockerfile 的 `BASE_IMAGE` 標籤（可用 `ISAAC_CI_CACHE_KEY` 覆寫）與 NVIDIA 驅動程式版本組成，無法取得驅動版本時使用 `nodriver`。

一般作業會將種子複製到同層的 `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>[-<part>]`。拆分的工作會附上分項名稱，例如 `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>-pytest`。作業成功時取得鎖並替換種子，失敗或取消時丟棄副本。RC 或修補標籤、手動勾選 **final_acceptance** 或設定 `ISAAC_CI_COLD_CACHE=1` 都會使用空快取，結束後直接丟棄。Runner 會清理超過一天的殘留執行目錄，並保留最近使用的兩組鍵值。

推送 RC 標籤（`vX.Y.Z-rcN`）或修補標籤（`vX.Y.Z`，Z > 0）會執行所有 CI 群組。除以下三項外，GPU 工作都會收到 `ISAAC_CI_COLD_CACHE=1`。`stream-readme-acceptance` 每次執行都設定獨立的 Compose 專案。`headless-readme-acceptance` 與 `headless-just-commands` 各自在暫存目錄使用全新的發布套件。`gate` 中每個工作都須成功，包括 `stream-visual-e2e`；缺少結果或略過工作都會擋下發布。

`stream-visual-e2e` 成功或失敗時都會上傳證據。發布 RC 或修補版時，發布工作會下載本次執行的產物，核對記錄的 commit SHA 與執行 ID（嘗試次數以產物記錄為準，因此只重跑失敗的發布工作也能通過），再用儲存的影格與最後一筆通過的 WebRTC 樣本重新檢查紅色方塊。

Pull request 與合併佇列不執行 GPU 工作，`gate` 會檢查 hosted 結果，並列出依政策略過的 GPU 工作。推送到 main 會執行所有群組，包含 `docs-unit` 與 GPU 工作。晉升正式版（`vX.Y.0`）時，CI 會核對已通過驗證的 RC，略過測試群組與映像建置。修改到 GPU 路徑的 PR 須附上本機 GPU 實跑結果（isaac#858）。

`isaac-sim/documents/Kit/shared/screenshots` 不存在時，Kit 會以 mode 000 建立它。`init_isaac_dirs.sh` 會預先以 0755 建立，並修復 mode 000 的目錄。

container 不回報 health 狀態（`HEALTHCHECK NONE`）。NGC base image 的 health check 會在 Kit log 裡 grep `App is loaded`，但這些 container 設計上就是 idle、沒有跑 Kit，所以原本每一個都會被標成 `unhealthy`。

首次 headless 啟動需 1–3 分鐘編譯 shader；之後啟動 cache hit `< 30 秒`。

## 容器 User

容器以對齊 host UID 的非 root user 跑（`USER_NAME` 從 `.env.generated` 讀，預設 UID 1000）。該 user 以數字 gid 加進 base image 官方帳號（從其 `USER` 探測，不寫死）的 group，可讀取 `/isaac-sim/*`（mode `0750`）。該群組可寫入 MJCF 匯入器與 UI 的 `data` 目錄，以及匯入器的 `data/mjcf`，讓 UI 能在輸入 XML 旁匯出 USD。透過 `~/work`（mount 到 host `${WS_PATH}`）寫的檔案會保留 host 端 owner，不需 `chown`。

互動式 Bash 會透過上游設定載入 `~/.bashrc.d/*.sh`。舊 ROS 工作區的 `swc` 指令已移除。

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

Setup 預設以 `ACCEPT_EULA=Y` 接受授權條款。遙測須另外同意。若要加入，請在 `setup.toml` 的 `[environment]` 加入 `env_2 = "PRIVACY_CONSENT=Y"`，執行 `just docker setup apply` 後再啟動新容器。[NVIDIA 容器環境變數](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_container.html#environment-variables)

## 將候選版升為正式版

發布主要或次要版本（`vX.Y.0`）時，CI 會比對正式標籤與同版本編號最大的 `vX.Y.0-rcN`。兩者的 Git tree 相同，且該 RC 標籤與 commit 最近一次 push 的 `main.yaml` 執行成功，才會發布。正式版略過測試與映像建置。本機可先取得所有標籤，用有 Actions 讀取權限的身分登入 `gh`，再執行 `script/ci/check_release_tree.sh v1.2.0`，將版號換成要發布的版本。

建立正式版的 GitHub Release 前，發布工作會從該 RC 的執行下載串流畫面證據，依 RC 的 commit 與執行編號重新驗證（嘗試次數以產物記錄為準，因此只重跑 RC 的發布工作也能通過）。產物遺失或過期都會擋下發布。

升版前，請依[候選版與修補版檢查項目](test/TEST.md#rc-and-patch-release-checks-673)確認 RC 的 CI 結果。

## 測試指令

要在測試映像內單跑一組 Bats，可執行 `bats --filter-tags core /smoke_test/`，將 `core` 換成要執行的組別。

[GUI 測試映像](../test/gui/Dockerfile) 以此 checkout 的 `gui` 映像為基礎，加裝 Xvfb。執行時測試以支援 GLX 的 Xvfb 觸發 Cube 選單動作，並確認 USD stage 新增 Cube。詳見[本機測試指令](test/TEST.md#gui-runtime-428)。

執行 hosted core 測試前，可用 `export FORBIDDEN_NAMES` 傳入以逗號分隔的名稱清單，掃描 Git 追蹤的檔案。未設定時，掃描程式會顯示 `SKIPPED`，測試繼續執行。

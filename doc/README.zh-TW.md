# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

[Base 契約](adr/0017-isaac-base-repo-convergence-contract.md) 列出 driver、USD 輸入與 Python I/O 介面。[架構決策紀錄](adr/) 說明這些介面的設計理由。

## 前置需求

- NVIDIA Linux x86_64 驅動程式 `595.58.03` 或更新版本。 [官方需求](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（或同等級），VRAM `>= 16 GB`
- 約 50 GB 可用磁碟空間

主機需安裝 [just](https://just.systems/man/en/installation.html) 1.33.0 以上版本、Docker Engine、Compose v2 以上版本與 NVIDIA Container Toolkit。使用者需有 Docker 執行權限，並能從 NGC 和 GHCR 拉取映像。

將[此儲存庫](https://github.com/ycpss91255-lab/isaac) 複製到名稱以 `_ws` 結尾的目錄之外，並在儲存庫根目錄開啟終端機。容器會將此目錄掛載到 `~/work`。

## 啟動 NVIDIA Isaac Sim

若接受 NVIDIA Isaac Sim EULA（`ACCEPT_EULA=Y`），請選一個此主機上尚未使用的名稱，替換下列兩處 `isaac-lab1`。

```bash
just docker setup set --local image.rule_1 string:isaac-lab1
just docker setup set --local project.name isaac-lab1
just docker setup apply
```

從下列工作階段擇一啟動。映像以 `nvcr.io/nvidia/isaac-sim:6.2.0.1` 和主機的 UID/GID 建置。

### 開發用 shell

```bash
just docker build
just docker run -d
just docker exec bash
```

### 無頭模擬

播放 Isaac Sim 內附的 USD 場景。

```bash
just docker build -t headless
just docker run -t headless -d
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

終端機顯示 `app ready` 後，可在 `isaac-sim/kit/logs/` 的本次 Kit 日誌確認 `cube_cylinder.usda opened successfully`。

`just run scene` 會在前景持續播放，可在互動終端機按 Ctrl+C 並等待命令提示字元再次出現。若只終止主機端指令（例如使用 `timeout`），場景可能仍在容器內執行。

## 連接 WebRTC livestream

<a id="stream-viewer"></a>

```bash
just docker build -t stream
just docker run -t stream -d
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

工作階段執行期間，在同一台主機以 Chrome 或 Chromium 開啟 <http://localhost:5173>。

## 停止工作階段

若要停止並移除這份 checkout 的容器，請在主機上從該目錄執行下列指令。

```bash
just docker stop
```

## 掛載本機 USD 模型

用 `just docker build -t headless` 建置 headless 映像。若此 checkout 的容器正在執行，先用 `just docker stop` 停止。將 `/path/to/models` 換成存放 [sim_asset](https://github.com/ycpss91255-lab/sim_asset) 模型的目錄絕對路徑（不可含空白）。掛載只需新增一次。`my robot.usd` 請換成該目錄下的檔名。

```bash
just docker setup add --local volumes.mount "/path/to/models:/models:ro"
just docker setup set --local environment.env_10 "MODEL_PATH=/models"
just docker setup apply
just docker run -t headless -d
just run scene "/models/my robot.usd"
```

若 USD 模型帶有 `Payload/` 子目錄，或要一次掛載多個模型，請將共同的上層目錄掛載到 `/models`，再將容器內的完整路徑傳給 `just run scene`，例如 `/models/tb3_waffle_pi_d457/turtlebot3_waffle_pi.usda`。

載入模型時，若 prim 有 `Physics` 變體集但尚未選取變體，`just run scene` 會針對該 prim 發出警告，列出可用的變體名稱。請在 USD 中選取需要的變體，再重新載入場景。

## 匯入模型並看到輸出

依上一節掛載來自 `asset_converter` 或 `sim_asset` 的 USD 並啟動 headless。將播放指令換成下列指令，替換檔名並保留要看的輸出種類。

```bash
just run scene "/models/my robot.usd" --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

空場景沒有可命中的物體，深度相機和光達就沒有有效讀值；`--ground` 會加入地面，並在機器人前方放置三個方塊。

每個來源每秒印一行 JSON，包含種類、prim 路徑、模擬時間戳、形狀與數值或範圍。比對相鄰兩行關節資料的 `names` 和 `positions` 即可觀察關節運動。模型缺少指定來源時會印出「無此輸出」。

若要停用選用的 OmniHub 快取並關閉 `Hub failed to launch` 警告，請在上述 `just docker setup apply` 步驟前執行 `just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"`。

[維運與 driver 參考](operations.zh-TW.md)

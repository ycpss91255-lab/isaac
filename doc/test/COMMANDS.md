# 使用者指令與 CI 覆蓋

指令、提供者與已知缺口記錄在 [doc/test/commands.toml](commands.toml)。修改後，在儲存庫根目錄執行 `python3 script/ci/commands_table.py --write` 重新產生此表。

CI job 欄掃描工作流程與 CI 腳本，沿呼叫關係找出執行指令的 job。連結指向 isaac 的工作流程，base 指令另列上游測試或追蹤議題。「缺」指 isaac 尚待補上的驗證；「已接線，待 GPU CI 驗證」指 CI 步驟已加入，但 GPU 作業尚未實際跑過。

| 指令 | 提供者 | 觸發的 isaac 內容 | CI job | 狀態 |
| --- | --- | --- | --- | --- |
| `curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh \| bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"` | isaac | README 安裝步驟（依專案固定的 just 版本安裝） | [docs-unit](../../.github/workflows/main.yaml) | 已實跑 |
| `wget --https-only --secure-protocol=TLSv1_2 -qO- https://just.systems/install.sh \| bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"` | isaac | README 安裝步驟（依專案固定的 just 版本安裝） | [docs-unit](../../.github/workflows/main.yaml) | 已實跑 |
| `tar -xzf docker-<version>.tar.gz` | isaac | release tar.gz 解壓後執行 setup 並驗證 Compose；完整發布另建置 headless | [release](../../.github/workflows/main.yaml) | 已實跑 |
| `unzip docker-<version>.zip` | isaac | release zip 解壓後執行 setup 並驗證 Compose；完整發布另建置 headless | [release](../../.github/workflows/main.yaml) | 已實跑 |
| `just setup slug` | isaac | script/local/setup/justfile.setup 設定 image.rule_1 與 project.name | [core-just-build](../../.github/workflows/ci-just-build-stages.yaml), [docs-readme-dev-commands](../../.github/workflows/main.yaml), [docs-unit](../../.github/workflows/main.yaml), [gui-readme-acceptance](../../.github/workflows/main.yaml), [headless-just-commands](../../.github/workflows/main.yaml), [headless-readme-acceptance](../../.github/workflows/main.yaml), [release](../../.github/workflows/main.yaml), [stream-readme-acceptance](../../.github/workflows/main.yaml) | 已實跑 |
| `just docker setup apply` | base | 依 setup.toml 產生環境檔與 compose.yaml | [core-just-build](../../.github/workflows/ci-just-build-stages.yaml), [docs-base-commands](../../.github/workflows/main.yaml), [docs-readme-dev-commands](../../.github/workflows/main.yaml), [docs-unit](../../.github/workflows/main.yaml), [gui-readme-acceptance](../../.github/workflows/main.yaml), [headless-just-commands](../../.github/workflows/main.yaml), [headless-readme-acceptance](../../.github/workflows/main.yaml), [release](../../.github/workflows/main.yaml), [stream-readme-acceptance](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just docker build -t headless` | base | script/hooks/pre/build.sh、Dockerfile stage headless | [headless-just-commands](../../.github/workflows/main.yaml), [headless-readme-acceptance](../../.github/workflows/main.yaml), [release](../../.github/workflows/main.yaml), base#3015 | 已實跑（isaac 部分） |
| `just docker run -t headless -d` | base | script/hooks/pre/run.sh、Dockerfile stage headless | [headless-just-commands](../../.github/workflows/main.yaml), [headless-readme-acceptance](../../.github/workflows/main.yaml), base#3015 | 已實跑（isaac 部分） |
| `just run scene <usd>` | isaac | script/local/run/justfile.run 在 headless 容器播放 USD | [headless-readme-acceptance](../../.github/workflows/main.yaml) | 已實跑 |
| `just run scene <usd> --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d` | isaac | script/local/run/justfile.run 播放掛載的 USD、建立地面並讀取六種輸出 | [headless-readme-acceptance](../../.github/workflows/main.yaml) | 已實跑 |
| `just run scene https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d` | isaac | script/local/run/justfile.run 載入 README 的遠端 Nova Carter 模型（只驗證場景載入與 playing=True，不驗證六種輸出） | [headless-just-commands](../../.github/workflows/main.yaml) | 已接線，待 GPU CI 驗證（#834） |
| `just run scene <usd> --driver <file.py>` | isaac | script/local/run/justfile.run 從指定的 Python 檔載入 IsaacDriver | [headless-just-commands](../../.github/workflows/main.yaml) | 已實跑 |
| `just docker build -t gui` | base | script/hooks/pre/build.sh、Dockerfile stage gui | [gui-readme-acceptance](../../.github/workflows/main.yaml), base#3015 | 已實跑（isaac 部分） |
| `just docker run -t gui -d` | base | script/hooks/pre/run.sh、Dockerfile stage gui | [gui-readme-acceptance](../../.github/workflows/main.yaml), base#3015 | 已實跑（isaac 部分） |
| `just docker exec -t gui /isaac-sim/isaac-sim.sh` | base | Dockerfile stage gui 內啟動 Isaac Sim | [gui-readme-acceptance](../../.github/workflows/main.yaml), base#3015 | 已實跑（isaac 部分） |
| `just docker build -t stream` | base | script/hooks/pre/build.sh、Dockerfile stage stream | [stream-readme-acceptance](../../.github/workflows/main.yaml), base#3015 | 已實跑（isaac 部分） |
| `just docker run -t stream -d` | base | script/hooks/pre/run.sh、Dockerfile stage stream、script/hooks/post/run.sh、config/host.yaml 與 WebRTC viewer（CI 實跑帶 -vv） | [headless-just-commands](../../.github/workflows/main.yaml), base#3015 | 已實跑（isaac 部分） |
| `just run stream` | isaac | script/local/run/justfile.run、script/hooks/pre/run.sh、script/hooks/post/run.sh、config/host.yaml 與 WebRTC viewer | [stream-readme-acceptance](../../.github/workflows/main.yaml) | 已實跑 |
| `just docker stop` | base | script/hooks/pre/stop.sh、script/hooks/post/stop.sh 清理對應的 viewer | [docs-readme-dev-commands](../../.github/workflows/main.yaml), [gui-readme-acceptance](../../.github/workflows/main.yaml), [headless-just-commands](../../.github/workflows/main.yaml), [headless-readme-acceptance](../../.github/workflows/main.yaml), [stream-readme-acceptance](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just docker setup add --local volumes.mount "/path/to/models:/models:ro"` | base | 在 setup.local.toml 加入本機模型的唯讀掛載 | [headless-readme-acceptance](../../.github/workflows/main.yaml), base#3014 | 已實跑（isaac 部分） |
| `just docker setup set --local environment.env_10 "MODEL_PATH=/models"` | base | 在 setup.local.toml 設定容器內的模型目錄 | [headless-readme-acceptance](../../.github/workflows/main.yaml), base#3014 | 已實跑（isaac 部分） |
| `just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"` | base | 在 setup.local.toml 關閉 OmniHub 快取 | [headless-readme-acceptance](../../.github/workflows/main.yaml), base#3014 | 已接線，待 GPU CI 驗證（#834） |
| `just docker build` | base | script/hooks/pre/build.sh、Dockerfile stage devel | [docs-readme-dev-commands](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just docker build -t test` | base | script/hooks/pre/build.sh、Dockerfile stage devel-test | [core-just-build](../../.github/workflows/ci-just-build-stages.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just docker run -d` | base | script/hooks/pre/run.sh、Dockerfile stage devel | [docs-readme-dev-commands](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just docker exec bash` | base | Dockerfile stage devel 的開發環境 | [docs-readme-dev-commands](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just test` | isaac | script/local/test/justfile.test 預設執行 hosted | [docs-readme-dev-commands](../../.github/workflows/main.yaml) | 已實跑 |
| `just test hosted` | isaac | script/local/test/justfile.test 執行 hosted pytest 與基準檢查 | [docs-readme-dev-commands](../../.github/workflows/main.yaml) | 已實跑 |
| `just test coverage-badge <version>` | isaac | script/local/test/justfile.test 產生指定版本的覆蓋率徽章 | [docs-readme-dev-commands](../../.github/workflows/main.yaml) | 已實跑 |
| `python3 script/docker/install_plugins.py fixture.toml /opt/isaac/plugins` | isaac | script/docker/install_plugins.py 安裝指定標籤的外掛。core 單元測試使用本機 Git 儲存庫，映像建置流程待串接。 | - | 缺（#669） |
| `just` | base | 列出 isaac 的 docker、base、template 與本地 run、setup、test 模組 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just --list --list-submodules` | base | script/local/justfile.local 註冊的模組與指令 | [docs-readme-dev-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just docker` | base | 列出 isaac 可用的容器生命週期與設定指令 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just docker help` | base | 顯示 isaac 容器指令的英文說明 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just docker start` | base | script/hooks/pre/build.sh、script/hooks/pre/run.sh、Dockerfile stage devel | [headless-just-commands](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just docker run` | base | script/hooks/pre/run.sh、Dockerfile stage devel 前景容器 | [headless-just-commands](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just docker exec -T bash` | base | 在 isaac headless 服務中以非 TTY 模式執行 Bash | [headless-just-commands](../../.github/workflows/main.yaml), base#3015 | 已實跑（isaac 部分） |
| `just docker exec -i bash` | base | 將標準輸入送入 isaac headless 服務的 Bash 並核對輸出 | [headless-just-commands](../../.github/workflows/main.yaml), base#3015 | 已實跑（isaac 部分） |
| `just docker prune` | base | 驗證 isaac 的 prune 入口拒絕未選清理目標的呼叫 | [docs-base-commands](../../.github/workflows/main.yaml), base#3016 | 已實跑（isaac 部分） |
| `just docker prune --networks` | base | 核對網路清理預覽；在 GitHub 託管 runner 清除閒置測試網路並保留使用中的網路 | [docs-base-commands](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just docker setup` | base | 顯示 isaac 容器設定入口的子指令用法 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just docker setup show` | base | 核對缺少參數時的用法，並讀取 setup.toml 的 isaac 映像命名規則 | [docs-base-commands](../../.github/workflows/main.yaml), base#3014 | 已實跑（isaac 部分） |
| `just docker setup list` | base | 列出 isaac 的有效設定並核對 environment 的 EULA 設定 | [docs-base-commands](../../.github/workflows/main.yaml), base#3014 | 已實跑（isaac 部分） |
| `just docker setup set <section>.<key> <value>` | base | 修改 setup.toml 的映像命名規則，並驗證 --local 將環境變數寫入 setup.local.toml | [docs-base-commands](../../.github/workflows/main.yaml), base#3014 | 已實跑（isaac 部分） |
| `just docker setup add <section>.<list> <value>` | base | 在 isaac 的專案與本機設定檔新增唯讀掛載並核對來源與目標 | [docs-base-commands](../../.github/workflows/main.yaml), base#3014 | 已實跑（isaac 部分） |
| `just docker setup remove <section>.<key>` | base | 移除 isaac 專案與本機設定中已存在的環境變數 | [docs-base-commands](../../.github/workflows/main.yaml), base#3014 | 已實跑（isaac 部分） |
| `just docker setup check-drift` | base | 比對 isaac 設定與產生的環境檔，驗證修改後偵測到差異、重新套用後恢復同步 | [docs-base-commands](../../.github/workflows/main.yaml), base#3014 | 已實跑（isaac 部分） |
| `just docker setup reset` | base | 驗證非互動確認、備份並清除 isaac 專案設定後讀取範本預設值 | [docs-base-commands](../../.github/workflows/main.yaml), base#3014 | 已實跑（isaac 部分） |
| `just docker setup deploy` | base | 驗證 isaac 的部署計畫在非互動模式下要求 -y 確認 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just docker setup-tui` | base | 在終端機開啟 isaac 設定主選單並取消，核對 setup.toml 內容 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3016 | 已實跑（isaac 部分） |
| `just base` | base | 列出 isaac 固定版本的 base 管理指令 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just base help` | base | 顯示 isaac 所用 base 管理指令的英文說明 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just base init` | base | 在 isaac 複本初始化連結與本地腳本，核對再次初始化後的 Git 狀態 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just base update` | base | 查詢 isaac 固定的 base 版本及上游最新版本 | [docs-base-commands](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just base upgrade` | base | 以 isaac 固定版本執行升級，核對版本檔與 Git 狀態 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3016 | 已實跑（isaac 部分） |
| `just base completions install --shell bash` | base | 在暫存家目錄安裝 isaac 的 just Bash 補全腳本 | [docs-base-commands](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |
| `just template` | base | 列出 isaac 本地模組的範本建立指令 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just template help` | base | 顯示建立 isaac 本地指令模組的英文說明 | [docs-base-commands](../../.github/workflows/main.yaml), base mock/stub only, base#3014 | 已實跑（isaac 部分） |
| `just template new <name>` | base | 在 script/local 註冊並執行 foo 模組，驗證重複與無效名稱會遭拒 | [docs-base-commands](../../.github/workflows/main.yaml), base acceptance.sh (self-test) | 已實跑（isaac 部分） |

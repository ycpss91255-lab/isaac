# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

ドライバー、USD 入力、Python I/O のインターフェースは[ベースの契約](../src/doc/adr/0017-isaac-base-repo-convergence-contract.md)を参照してください。[設計判断の記録](../src/doc/adr/)から、過去の設計と現在の実装・保守先をたどれます。

## 前提条件

- NVIDIA Linux x86_64 ドライバー `595.58.03` 以降。 [公式要件](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（または同等）、VRAM `>= 16 GB`
- 約 50 GB の空きディスク容量

ホストに Git、curl、Docker Engine、Compose v2 以降の CLI、NVIDIA Container Toolkit を用意します。実行ユーザーには Docker の利用権限と NGC、GHCR へのアクセスが必要です。

## NVIDIA Isaac Sim を起動する

末尾が `_ws` のディレクトリの外にクローンし、この作業ツリーをコンテナの `~/work` にマウントします。

```bash
cd "$HOME"
git clone https://github.com/ycpss91255-lab/isaac.git isaac
cd isaac
```

`just --version` を確認します。未インストールまたは `1.33.0` 未満の場合は、ホストにこのリポジトリの推奨版をインストールします。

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

NVIDIA Isaac Sim EULA（`ACCEPT_EULA=Y`）に同意する場合は、この作業ツリー専用のイメージと Compose プロジェクトを設定します。

```bash
slug="isaac-$(pwd -P | sha256sum | cut -c1-12)"
just docker setup set --local image.rule_1 "string:$slug"
just docker setup set --local project.name "$slug"
just docker setup apply
```

この作業ツリーでコマンドを実行し、`nvcr.io/nvidia/isaac-sim:6.2.0.1` とホストの UID/GID を使って必要なモード（`gui`、`headless`、`stream`）をビルドします。

### 開発用シェル

```bash
just docker build
just docker run -d
just docker exec bash
```

コンテナ内で `pwd` を実行するとマウントしたワークスペースが表示されます。`exit` でホストに戻ります。

### ヘッドレスシミュレーション

```bash
just docker build -t headless
just docker run -t headless -d
just docker exec -t headless /isaac-sim/python.sh -c 'from isaacsim import SimulationApp; app = SimulationApp({"headless": True}); app.update(); print("KIT_OK", flush=True); app.close()'
```

`KIT_OK` が表示されてコマンドが終了したら、`just --list --list-submodules` で `run` の下に `scene usd *args` があることを確認し、同梱のシーンを起動します。

```bash
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

端末に `Simulation App Startup Complete`、続いて `app ready` が表示されたら、`isaac-sim/kit/logs/` にある今回の Kit ログで `cube_cylinder.usda opened successfully` を確認します。Ctrl+C でホストのプロンプトに戻っても、コンテナ内の `run_scene.py` が動き続けることがあります。再生とコンテナを停止するには、ホストの別の端末で同じ作業ツリーに移動し、次のコマンドを実行します。

```bash
just docker stop
```

## WebRTC livestream への接続

<a id="stream-viewer"></a>

同じホストで見る場合は既定値を使えます。LAN 経由の場合は `config/host.yaml.example` を `config/host.yaml` にコピーし、`network.public_ip` にクライアントから到達できるサーバーのアドレスを指定します。このファイルを使う場合は、起動フックのコピー先を `ISAAC_STREAM_CONTAINER` で指定します。

```bash
export ISAAC_STREAM_CONTAINER="$(sed -n 's/^PROJECT_NAME=//p' .env.generated)-stream-1"
just docker build -t stream
just docker run -t stream -d
```

Kit の処理は一度に一つだけ実行します。同梱シーンを起動し、端末に `[SBF] scene ready` が出たら、ビューアーで灰色の床に赤い立方体があることを確認します。

```bash
just docker exec -t stream bash -c 'exec /usr/local/bin/runheadless-host-config.sh --/app/window/hideUi=false --exec "$HOME/work/script/ci/visual_e2e/scene/min_scene.py"'
```

Kit の実行中に Chrome または Chromium で映像を確認します。サーバー上では `http://localhost:5173`、LAN 上の別の端末では `http://<server-address>:5173` を開いてください。`livestream.ports.serve` を設定した場合は、その HTTP ポートを使います。

サンプルシーンを読み込まずに対話セッションを始めるには、ラッパーを単独で実行します。

```bash
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

既定のストリーミングポートをテストするには、待機中のコンテナで 30 秒間のスモークテストを実行します。ビューアーに照明の当たった立方体が表示され、端末に `[smoke] DONE` が出ることを確認します。

```bash
just docker exec -t stream /isaac-sim/python.sh src/script/standalone_livestream_smoke.py
```

既定のビューアーイメージ `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0` を変更する場合は、ストリームコンテナの起動前に `OWV_IMAGE` を設定します。LAN ではビューアーの HTTP、シグナリングの TCP、メディアの UDP を許可します。

### checkout の停止

ホストの別の端末で同じ作業ツリーに移動し、プロジェクトとビューアーを停止します。

```bash
just docker stop
```

## ローカルの USD モデルをマウントする

`just docker build -t headless` で headless イメージをビルドします。このチェックアウトのコンテナが起動中なら、`just docker stop` で停止します。`/path/to/models` は [USD アセット](https://github.com/ycpss91255-lab/sim_asset) を置いたディレクトリの絶対パス（空白を含まないもの）に置き換えてください。マウントの追加は一度だけ行います。`my robot.usd` はそのディレクトリ内のファイル名に置き換えてください。

```bash
just docker setup add --local volumes.mount "/path/to/models:/models:ro"
just docker setup set --local environment.env_10 "MODEL_PATH=/models"
just docker setup apply
just docker run -t headless -d
just run scene "/models/my robot.usd"
```

## モデルを読み込んで出力を確認する

前節の手順で `asset_converter` または `sim_asset` の USD をマウントし、headless を起動します。再生には次のコマンドを使います。ファイル名を置き換え、確認したい出力の種類を指定してください。

```bash
just run scene "/models/my robot.usd" --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

各出力元について、種類、prim パス、シミュレーション時刻、形状、値または値の範囲が毎秒 1 行の JSON で表示されます。前後の関節データの `names` と `positions` を比べると関節の動きを確認できます。モデルに指定の出力元がない場合は「無此輸出」と表示されます。別の端末で `just docker stop` を実行すると再生が終了します。

## テスト

作業ツリーのルートで `./script/test --changed` を実行します。

テストイメージ内で Bats のグループを一つだけ実行するには、`bats --filter-tags core /smoke_test/` の `core` に対象のグループ名を指定します。

hosted core テストの実行前に、カンマ区切りの名前リストを `FORBIDDEN_NAMES` としてエクスポートすると、Git の追跡対象ファイルをスキャンできます。未設定の場合、スキャナーは `SKIPPED` と表示し、テストは続行します。

[運用・ドライバーリファレンス](operations.ja.md)

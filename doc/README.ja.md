# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

再利用可能な NVIDIA Isaac Sim 6.2.0 のベースリポジトリです。Docker 開発環境は [`ycpss91255-lab/base`](https://github.com/ycpss91255-lab/base)をベースに構築しています。

利用側は本リポジトリを Git サブモジュールとして固定し、[framework/isaac_devkit/](../framework/isaac_devkit/) から共通の Python フレームワークをインポートします。ドライバークラスは `from isaac_devkit.driver import IsaacDriver` でインポートします。[src/](../src/README.md) のドライバースクリプトは、利用側とのフレームワーク契約の対象外です。

シーンの構築には Isaac Sim Core Experimental を使用します。下流の ROS アプリケーションはドライバープラグイン経由で接続できます。[ROS I/O](https://github.com/ycpss91255-lab/isaac_ros_io)

ドライバー、USD 入力、Python I/O のインターフェースは[ベースの契約](../src/doc/adr/0017-isaac-base-repo-convergence-contract.md)を参照してください。[設計判断の記録](../src/doc/adr/)から、過去の設計と現在の実装・保守先をたどれます。

## 前提条件

- NVIDIA Linux x86_64 ドライバー `595.58.03`（NVIDIA が Isaac Sim 6.2.0 の検証に使用したバージョン）。[公式要件](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（または同等）、VRAM `>= 16 GB`
- 約 50 GB の空き領域。実行用イメージは約 21 GB で、20.7 GB の NGC ベースイメージを含みます。各 stage はレイヤーを共有します。BuildKit 用の領域に加え、初回起動後のキャッシュ用に 5–10 GB を確保してください。

ホストに Git、curl、Docker Engine、Compose v2 以降の CLI、NVIDIA Container Toolkit を用意します。実行ユーザーには Docker の利用権限と NGC、GHCR へのアクセスが必要です。

## NVIDIA 公式イメージとの違い

NVIDIA の `nvcr.io/nvidia/isaac-sim:6.2.0.1` をベースに、ホストの UID/GID に合わせたユーザー、書き込み可能な Kit キャッシュ、マウントしたドライバーフレームワーク、`gui`、`headless`、`stream` の起動モードを提供します。

## 初回起動

名前が `_ws` で終わるディレクトリの外に単独で clone します。checkout がコンテナの `~/work` にマウントされ、Python からシーンランチャーを読み込めます。

```bash
cd "$HOME"
git clone https://github.com/ycpss91255-lab/isaac.git isaac
cd isaac
```

just が未導入、または checkout の指定バージョンと異なる場合は、ホストで次を実行します。

```bash
pin="$(./.base/dist/script/base/just-version.sh)"
mkdir -p "$HOME/.local/bin"
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$pin"
export PATH="$HOME/.local/bin:$PATH"
just --version
docker compose version
nvidia-smi
```

clone のルートで次を実行し、checkout 専用のイメージと Compose プロジェクトを設定します。初回起動時に実行ユーザー所有のキャッシュが作成され、`ACCEPT_EULA=Y` が適用されます。NVIDIA Isaac Sim の EULA を確認し、同意したうえで起動してください。複数の checkout を同時に起動する手順は [multi_run](https://github.com/ycpss91255-lab/multi_run) を参照してください。

```bash
slug="isaac-$(pwd -P | sha256sum | cut -c1-12)"
just docker setup set --local image.rule_1 "string:$slug"
just docker setup set --local project.name "$slug"
just docker setup apply
```

次のいずれかのモードを選びます。コマンドはホストの同じ checkout から実行します。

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

Python コマンドはコンテナ内で Kit を起動し、一度更新して `KIT_OK` を出力して終了します。続けて次のコマンドでイメージ同梱の `cube_cylinder.usda` を再生できます。Ctrl+C で再生を終了します。

```bash
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

リポジトリのルートで `just --list --list-submodules` を実行すると、`run scene` の引数と説明を確認できます。

## WebRTC livestream への接続

<a id="stream-viewer"></a>

### ブラウザー viewer と standalone ドライバー

同じホストで見る場合は既定値を使えます。LAN 経由の場合は `config/host.yaml.example` を `config/host.yaml` にコピーし、`network.public_ip` にクライアントから到達できるサーバーのアドレスを指定します。このファイルを使う場合は、起動フックのコピー先を `ISAAC_STREAM_CONTAINER` で指定します。

```bash
export ISAAC_STREAM_CONTAINER="$(sed -n 's/^PROJECT_NAME=//p' .env.generated)-stream-1"
just docker build -t stream
just docker run -t stream -d
```

起動後の `stream` コンテナは待機状態です。post-run hook が `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0` でブラウザー viewer を起動します。 Kit のワークロードは一度に一つ実行します。映像を確認するには、同梱のシーンを起動してブラウザー viewer を開き、灰色の床に赤い立方体が見えることを確認してください。初回のシェーダーコンパイルには数分かかる場合があります。

```bash
just docker exec -t stream bash -c 'exec /usr/local/bin/runheadless-host-config.sh --/app/window/hideUi=false --exec "$HOME/work/script/ci/visual_e2e/scene/min_scene.py"'
```

Kit の実行中に Chrome または Chromium で映像を確認します。サーバー上では `http://localhost:5173`、LAN 上の別の端末では `http://<server-address>:5173` を開いてください。`livestream.ports.serve` を設定した場合は、その HTTP ポートを使います。

サンプルシーンを読み込まずに対話セッションを始めるには、ラッパーを単独で実行します。

```bash
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

30 秒間の smoke テストを行う場合は、代わりに standalone ドライバーを実行します。 standalone ドライバーは Kit の既定のシグナリングポートとメディアポートを使います。これらのポートを変更した場合は上記のラッパーを使ってください。

```bash
just docker exec -t stream /isaac-sim/python.sh src/script/standalone_livestream_smoke.py
```

smoke では地面に照明の当たった立方体が表示され、最後に端末に `[smoke] DONE` が出ます。自作ドライバーを使う場合は、同じコマンドでマウント済みのスクリプトのパスを指定してください。

viewer イメージを指定するには、ストリームコンテナの起動時に環境変数 `OWV_IMAGE` を設定します。LAN から見るには、クライアントとサーバー間で viewer の HTTP ポート、WebRTC シグナリング（TCP）、ネゴシエートされたメディアポート（UDP）を許可してください。

### checkout の停止

対話セッションは Kit の端末で Ctrl+C を押して終了します。各モードの利用後にホストで実行します。ストリーミング中は、同じ checkout で別の端末を開いて実行します。ビューアーも同時に削除されます。

```bash
just docker stop
```

## ローカルの USD モデルをマウントする

`setup.isaac_sample.toml` のマウントと `MODEL_PATH` の設定を既存の `setup.local.toml` に追加し、イメージ名とプロジェクト名を保持します。ローカルの `[[volumes]]` はリスト全体を置き換えるため、既存のマウントをすべて含めてください。モデルのソースに既存のディレクトリを指定し、コンテナの `~/models/sim_asset` を読み取り専用でマウントします。他のモデルディレクトリはコロン区切りで `MODEL_PATH` に追加します。[USD アセット](https://github.com/ycpss91255-lab/sim_asset)

上記の手順で headless を再起動してマウントを反映します。ファイル名は自分の USD に置き換えてください。独自のドライバーを使うには `--driver drivers/my_driver.py` を追加します。

```bash
just run scene "../models/sim_asset/my robot.usd"
```

## テストとリリース検証

変更の検証にはホストで `./script/test --changed` を実行します。キャッシュ、権限、複数インスタンス、ドライバープラグイン、Python 出力 API は次のリファレンスを参照してください。

テストイメージ内で Bats のグループを一つだけ実行するには、`bats --filter-tags core /smoke_test/` の `core` に対象のグループ名を指定します。

hosted core テストの実行前に、カンマ区切りの名前リストを `FORBIDDEN_NAMES` としてエクスポートすると、Git の追跡対象ファイルをスキャンできます。未設定の場合、スキャナーは `SKIPPED` と表示し、テストは続行します。

[運用・ドライバーリファレンス](operations.ja.md) · [テスト件数と基準値の変更履歴](test/TEST.md#tests-by-group-isaac434)

バージョン更新 bot に必要な権限と GPU ワークフローの更新手順は、[貢献ガイド](../CONTRIBUTING.md#維護-ci)を参照してください。

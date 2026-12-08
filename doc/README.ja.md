# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

ドライバー、USD 入力、Python I/O のインターフェースは[ベースの契約](adr/0017-isaac-base-repo-convergence-contract.md)を参照してください。[設計判断の記録](adr/)には、これらのインターフェースを採用した理由が記載されています。

## 前提条件

- NVIDIA Linux x86_64 ドライバー `595.58.03` 以降。 [公式要件](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（または同等）、VRAM `>= 16 GB`
- 約 50 GB の空きディスク容量

ホストに [just](https://just.systems/man/en/installation.html) 1.33.0 以降、Docker Engine、Compose v2 以降、NVIDIA Container Toolkit をインストールします。Docker を実行でき、NGC と GHCR からイメージを取得できることが必要です。

名前が `_ws` で終わるディレクトリの外に[このリポジトリ](https://github.com/ycpss91255-lab/isaac)をクローンし、リポジトリのルートで端末を開きます。コンテナにはこのディレクトリが `~/work` としてマウントされます。

## NVIDIA Isaac Sim を起動する

NVIDIA Isaac Sim EULA（`ACCEPT_EULA=Y`）に同意する場合は、このホストで未使用の名前を選び、以下の 2 か所の `isaac-lab1` を置き換えます。

```bash
just docker setup set --local image.rule_1 string:isaac-lab1
just docker setup set --local project.name isaac-lab1
just docker setup apply
```

以下のセッションから 1 つ選んで起動します。各イメージは `nvcr.io/nvidia/isaac-sim:6.2.0.1` とホストの UID/GID を使ってビルドされます。

### 開発用シェル

```bash
just docker build
just docker run -d
just docker exec bash
```

### ヘッドレスシミュレーション

Isaac Sim に同梱されている USD シーンを再生します。

```bash
just docker build -t headless
just docker run -t headless -d
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

端末に `app ready` が表示されたら、`isaac-sim/kit/logs/` にある今回の Kit ログで `cube_cylinder.usda opened successfully` を確認できます。

`just run scene` はフォアグラウンドで再生を続けるので、対話端末では Ctrl+C を押してプロンプトが戻るのを待ちます。`timeout` などでホスト側のコマンドだけを終了すると、コンテナ内で再生が続くことがあります。

## WebRTC livestream への接続

<a id="stream-viewer"></a>

```bash
just docker build -t stream
just docker run -t stream -d
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

セッションの実行中に、同じホストの Chrome または Chromium で <http://localhost:5173> を開きます。

## セッションを停止する

このチェックアウトのコンテナを停止して削除するには、ホスト上の同じディレクトリで次のコマンドを実行します。

```bash
just docker stop
```

## ローカルの USD モデルをマウントする

`just docker build -t headless` で headless イメージをビルドします。このチェックアウトのコンテナが起動中なら、`just docker stop` で停止します。`/path/to/models` は [sim_asset](https://github.com/ycpss91255-lab/sim_asset) から取得した USD アセットを置いたディレクトリの絶対パス（空白を含まないもの）に置き換えてください。マウントの追加は一度だけ行います。`my robot.usd` はそのディレクトリ内のファイル名に置き換えてください。

```bash
just docker setup add --local volumes.mount "/path/to/models:/models:ro"
just docker setup set --local environment.env_10 "MODEL_PATH=/models"
just docker setup apply
just docker run -t headless -d
just run scene "/models/my robot.usd"
```

USD モデルに `Payload/` サブディレクトリがある場合や、複数のモデルをまとめて使う場合は、共通の親ディレクトリを `/models` にマウントし、`just run scene` にコンテナ内のフルパス（例：`/models/tb3_waffle_pi_d457/turtlebot3_waffle_pi.usda`）を渡します。

モデルの読み込み時に、`Physics` バリアントセットを持つ prim でバリアントが未選択の場合、`just run scene` はその prim ごとに警告を表示し、選択できるバリアント名を列挙します。USD で必要なバリアントを選択してから、シーンを読み込み直してください。

## モデルを読み込んで出力を確認する

前節の手順で `asset_converter` または `sim_asset` の USD をマウントし、headless を起動します。再生には次のコマンドを使います。ファイル名を置き換え、確認したい出力の種類を指定してください。

```bash
just run scene "/models/my robot.usd" --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

空のシーンでは深度カメラや LiDAR が捉える物体がなく有効な測定値が得られないため、`--ground` で地面とロボット前方の 3 個の立方体を追加します。

各出力元について、種類、prim パス、シミュレーション時刻、形状、値または値の範囲が毎秒 1 行の JSON で表示されます。前後の関節データの `names` と `positions` を比べると関節の動きを確認できます。モデルに指定の出力元がない場合は「無此輸出」と表示されます。

任意の OmniHub キャッシュを無効にして `Hub failed to launch` 警告を止めるには、上記の `just docker setup apply` の前に `just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"` を実行します。

[運用・ドライバーリファレンス](operations.ja.md)

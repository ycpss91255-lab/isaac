# isaac

[![CI](https://github.com/ycpss91255-lab/isaac/actions/workflows/main.yaml/badge.svg)](https://github.com/ycpss91255-lab/isaac/actions/workflows/main.yaml)

![Language](https://img.shields.io/badge/Language-Python%20%7C%20Bash-blue?style=flat-square)
![Testing](https://img.shields.io/badge/Testing-pytest%20%7C%20Bats-orange?style=flat-square)
![ShellCheck](https://img.shields.io/badge/ShellCheck-Compliant-brightgreen?style=flat-square)
![Coverage](badge/coverage.svg)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue?style=flat-square)](../LICENSE)

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

NVIDIA Isaac Sim で USD シーンを再生し、関節やセンサーのデータを Python で読み取ります。

本リポジトリを使用すると [NVIDIA Isaac Sim EULA](https://www.nvidia.com/en-us/agreements/enterprise-software/isaac-sim-additional-software-and-materials-license/) に同意したものとみなされます。`setup.toml` の既定の動作は次のとおりです。
- `ACCEPT_EULA=Y` により、利用者に代わって NVIDIA Isaac Sim EULA に同意します。
- `PRIVACY_CONSENT` は未設定で、既定では NVIDIA のテレメトリに同意しません。有効にする手順は[運用ガイド](operations.ja.md)を参照してください。

## 目次

- [クイックスタート（ヘッドレス）](#クイックスタートヘッドレス)
- [デスクトップ GUI](#デスクトップ-gui)
- [WebRTC ストリーミング](#webrtc-ストリーミング)
- [実行例：NVIDIA 公式ロボット](#実行例nvidia-公式ロボット)
- [モデルの読み込みと出力の確認](#モデルの読み込みと出力の確認)
- [設定](#設定)
- [ROS 2](#ros-2)
- [開発とテスト](#開発とテスト)
- [NVIDIA 公式コンテナとの違い](#nvidia-公式コンテナとの違い)
- [関連リポジトリ](#関連リポジトリ)

## クイックスタート（ヘッドレス）

**前提条件**

Linux x86_64 ホストは、NVIDIA の Isaac Sim 6.2.0 要件ページの Minimum Spec 列を満たす必要があります。Ubuntu 22.04 または 24.04、Intel Core i7（第 7 世代）または AMD Ryzen 5、4 コア、32 GB RAM、50 GB SSD、GeForce RTX 4080（VRAM 16 GB）、Linux ドライバー 595.58.03 です。Docker Engine、Compose v2、NVIDIA Container Toolkit をインストールしてください。下記の just インストールには `curl` または `wget` が、ホスト側のコマンド（`just run scene`、`just run stream`、`just stream check`）には Python 3.10 以降（`python3`）が必要です。Ubuntu には `python3` が標準で入っていますが、`curl` は入っていないことがあります。`wget` しかない場合は下記の `wget` コマンドを使ってください。Docker の実行権限と、NGC および GHCR からイメージを取得できる環境が必要です。[NVIDIA の動作要件](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)

名前が `_ws` で終わるディレクトリの外に [isaac](https://github.com/ycpss91255-lab/isaac) をクローンすると、チェックアウトがコンテナの `~/work` にマウントされます。

```bash
git clone https://github.com/ycpss91255-lab/isaac.git
cd isaac
```

以降のコマンドはすべてリポジトリのルートで実行します。指定バージョンの just をインストールしてください。

```bash
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"
```

`curl` がなく `wget` がある場合は、次の同等コマンドを実行してください。インストールされるバージョンは同じです。

```bash
wget --https-only --secure-protocol=TLSv1_2 -qO- https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"
```

同じシェルで `export PATH="$HOME/.local/bin:$PATH"` を実行し、インストールした `just` が見つかるようにしてください。新しいシェルでも有効にするには、この行をシェルの起動ファイルに追加します。

インストーラーが確認するのは `~/.local/bin/just` が存在するかどうかだけなので、`PATH` 上の別の場所にある just ではエラーになりません。このファイルが存在すると、バージョンに関係なくインストーラーは `already exists` を出して終了コード 1 で終わります。`just --version` と `./.base/dist/script/base/just-version.sh` の出力を比べ、異なる場合は `bash -s --` の後ろに `--force` を付けてファイルを上書きしてください。非対話シェルでも `~/.local/bin` を `PATH` に含める必要があります。

以下の初回設定はすべての起動モードで共通です。

```bash
just setup slug
just docker setup apply
```

初回ビルドでは NGC からベースイメージ `nvcr.io/nvidia/isaac-sim:6.2.0.1` を取得します。ダウンロードは約 10.7 GB、ディスク使用量は約 31.9 GB です。イメージキャッシュも `docker login` もないホストでは、取得に NGC の認証情報は不要で、初回ビルドは実測で 12 分（729 秒）でした。実際の時間はネットワークに依存します。

Isaac Sim に付属する USD を再生します。

```bash
just docker build -t headless
just docker run -t headless -d
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

再生前に、ルートレイヤーに `timeCodesPerSecond` が未設定の場合は、ドライバーがセッションレイヤーで物理ステップ周波数に合わせます。設定済みの場合はその値を保持し、物理ステップ周波数と異なるときだけ警告を表示します。

USD が開いて再生が始まると、端末に `[isaac_driver] scene` の行が表示されます。USD のパス、`defaultPrim` のパス（未設定の場合は `<none>`）、実行中のステージに含まれる prim 数と articulation root 数、タイムラインの状態（再生中は `playing=True`）を確認できます。

Ctrl+C で再生を停止できます。このとき `just run scene` は終了コード 130 で終わり、just は `recipe scene failed` を表示します。これは想定どおりの動作で、失敗ではありません。フォアグラウンドの `just run scene` コマンドを終了した場合も、そのシーンは終了します。headless コンテナは起動したままなので、続けて次のシーンを再生できます。

モードを切り替える前に、ホストからこのチェックアウトのコンテナを停止してください。

```bash
just docker stop
```

## デスクトップ GUI

X11 の `DISPLAY` を設定したローカルのデスクトップ（XWayland も可）で GUI コンテナを起動し、Isaac Sim のウィンドウを開きます。GUI CI が検証するのは X11 のみです。setup は `GUI` を算出するときに `WAYLAND_DISPLAY` も検出しますが、Wayland のみのセッションは未検証です。どちらも未設定の場合、setup は `GUI=false` を算出しますが、gui ステージは `setup.toml` で強制的に有効になります（`gui.mode = "force"`）。コンテナは起動しますが、`isaac-sim.sh` は `GLFW initialization failed` で失敗し、ウィンドウは開きません。

```bash
just docker build -t gui
just docker run -t gui -d
just docker exec -t gui /isaac-sim/isaac-sim.sh
```

## WebRTC ストリーミング

<a id="stream-viewer"></a>

```bash
just docker build -t stream
just run stream
```

`just run stream` が `Viewer:` の後に表示する URL を Chrome または Chromium で開いてください。既定ではデフォルトルートのインターフェースの IPv4 と TCP ポート 5173 を使います。ブラウザークライアントは [omniverse_web_viewer](https://github.com/ycpss91255-lab/omniverse_web_viewer) が提供します。 ホストのストリームコマンドには `iproute2` と Python 3.10 以降が必要です。

## 実行例：NVIDIA 公式ロボット

この例では、NVIDIA が公開しているロボット Nova Carter を実行時に S3 から読み込むため、ホストから S3 に接続できる必要があります。モデルは NVIDIA のライセンスで提供され、このリポジトリには含まれません。今後は独自のモデルに置き換える予定です。

先に `just setup slug` と `just docker setup apply` を実行してください。直前に WebRTC ストリーミングまたはデスクトップ GUI を使った場合は、`just docker stop` を実行してからヘッドレスコンテナを起動します。最後のコマンドを実行する前に、[クイックスタート](#クイックスタートヘッドレス)の説明に従って Ctrl+C で再生を終了してください。

`joint_state` には既定の PhysX エンジンが必要です。`config/config.local.toml` で `engine = "newton"` を指定すると、現在はセンサーが関節を検出できず、ドライバーは `waiting for sample` を出力し続けます。詳細は [isaac#902](https://github.com/ycpss91255-lab/isaac/issues/902) を参照してください。

```bash
just docker build -t headless
just docker run -t headless -d
just run scene https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
just docker stop
```

起動のたびに `[carb.omniclient.plugin] OmniHub ... Hub failed to launch` という警告が多数表示されますが、これは想定どおりで、ロボットの読み込みに影響はありません。クライアント側の計測では、Isaac アプリの初回起動に約 22 秒、キャッシュがある状態でデータ取得の全工程に約 43 秒かかりました。所要時間はネットワーク環境によって変わります。

再生が始まると、端末にシーンの概要と次の出力が表示されます。

```text
[isaac_driver] scene usd=https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd defaultPrim=/nova_carter prims=1381 articulations=1 playing=True
```

- `joint_state` — `/nova_carter/chassis_link` から取得した関節状態の形状は `[7]` で、7 個の関節が `joint_caster_base`、`joint_wheel_left`、`joint_wheel_right`、`joint_swing_left`、`joint_swing_right`、`joint_caster_left`、`joint_caster_right` の順に並びます。
- `rgb` — カメラは 12 台あり、たとえば `front_owl` の形状は `[480, 640, 3]` です。最初の数秒間は `waiting for sample` と表示されます。ロボットは静止しているため、映像はほとんど変化しません。`--ground` で追加した床にはマテリアルがなく、RGB 画像は白っぽく見えます。
- `depth` — Nova Carter には深度カメラがないため、`{"kind": "depth", "status": "無此輸出"}` と表示されます。
- `imu` — IMU は 5 個あります。`chassis_imu` の `lin_acc` は約 `[0.0155, 0, 9.8066]`、`ang_vel` はゼロでした。
- `lidar_3d` — `XT_32` の点群の形状は `[15676, 3]` です。最初は形状が `[0, 3]` になるか、サンプルを待っていると表示されることがあります。
- `lidar_2d` — `front_RPLidar` の形状は `[3200]`、count は 463、最短距離は 0.40 m、最長距離は 3.80 m でした。ロボットの後方には物体がないため、`rear_RPLidar` の count は 0 でした。

## モデルの読み込みと出力の確認

実行中のセッションを停止してください。初回セットアップで実行した `just setup slug` がリポジトリのルートに `setup.local.toml` を作成しているため、サンプルファイルをコピーする必要はありません。

`setup.local.toml` を開き、既存のイメージとプロジェクトの設定を残したまま、`setup.isaac_sample.toml` のすべての `[[volumes]]` 項目を末尾に追記してください。サンプルファイルで `setup.local.toml` 全体を上書きしないでください。上書きすると、`just setup slug` が書き込んだイメージ名とプロジェクト名が失われます。

ローカル設定に `[[volumes]]` を定義すると、base はマウント一覧全体を置き換えるため、リポジトリのマウントはすべて残してください。不足があると、`just docker run` は `[run] WARNING: setup.local.toml is missing these mounts from setup.toml:` に続けて、不足しているマウントを列挙します。

`setup.local.toml` で編集するのは、モデルのマウント元を指定する `source = "/path/to/models"` の 1 行です。引用符内の値を、USD とその `Payload/` ディレクトリを含む共通の親ディレクトリの絶対パスに置き換えます。ホスト側のパスには空白を含めないでください。このディレクトリを一度マウントすれば、相対参照を解決できます。マウントは読み取り専用のままにします。`config/config.local.toml` の `models.search_path` に、コンテナ内の絶対パスを検索順に指定します。サンプルのマウント先は `/home/<user>/models` です。

以下の `my robot.usd` をマウントしたディレクトリからの相対パスに置き換えてください。後でホスト側のパスが変わった場合は、同じ `source` の行を編集し、`just docker setup apply` を実行してからセッションを再起動します。

```bash
just docker setup apply
just docker build -t headless
just docker run -t headless -d
just run scene "/home/$USER/models/my robot.usd" --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

`--ground` は床とロボット前方の 3 個の箱を追加し、深度カメラや LiDAR に検出対象を与えます。Newton では現在、`joint_state` を取得できません。データのある各ソースについて、毎秒 1 行の JSON が出力されます。関節の動きは各時刻の `names` と `positions` で、センサー値は配列の形状と値の範囲で確認できます。`無此輸出` は該当する種類のソースが USD にないことを示します。

モデルの読み込み時に、`Physics` バリアントセットを持つ prim でバリアントが未選択の場合、`just run scene` はその prim ごとに警告を表示し、選択できるバリアント名を列挙します。USD で必要なバリアントを選択してから、シーンを読み込み直してください。

任意の OmniHub キャッシュを無効にして `Hub failed to launch` の警告を止めるには、マウント設定を適用する前に `just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"` を実行します。

## 設定

### 既定値で起動する

設定ファイルを作成せずに Isaac を起動できます。Isaac とビューアーは `config/config.toml` の既定値を使います。このファイルは Git の管理対象なので、編集せずに使ってください。設定を変更する場合は `config/config.local.toml` を作成します。Git と Docker は `config/*.local.toml` または `config/config.*.toml` に一致する上書きファイルを無視します。

物理エンジン、モデル、Kit の設定は gui、headless、stream の各ステージに適用されます。

| キー | 既定値 | 指定できる値 | 説明 |
| --- | --- | --- | --- |
| `physics.engine` | `"physx"` | `physx` または `newton` | 起動時に使用する物理エンジンを選びます。 |

| キー | 既定値 | 指定できる値 | 説明 |
| --- | --- | --- | --- |
| `models.search_path` | `["models"]` | 空でない文字列のリスト | シーン YAML の読み込み時に、指定順にディレクトリを検索します。相対パスの起点はリポジトリのルートです。絶対パスはコンテナ内のディレクトリを指します。ディレクトリが存在しない場合はエラーになります。 |

`config/config.local.toml` の例です。各セクションで一つずつ上書きしています。

```toml
[physics]
engine = "newton"

[models]
search_path = ["models"]

[stream]
serve_port = 5174

[io]
plugin = ""

[kit]
extra_args = ["--/app/name=Robot Lab"]
```

モデルのディレクトリをマウントしたら、コンテナ内の絶対パスを先頭に指定します。例: `search_path = ["/home/<user>/models", "models"]`。指定したディレクトリが存在しないと、起動時にエラーになります。

### ポートや IP アドレスを変更する

stream ステージの配信設定は `[stream]` に記述します。

| キー | 既定値 | 指定できる値 | 説明 |
| --- | --- | --- | --- |
| `stream.public_ip` | `"auto"` | 小文字の `auto`、IPv4 アドレス、ホスト名 | Kit とビューアーが使用するアドレスです。`auto` は起動時にデフォルトルートのインターフェースの IPv4 アドレスを選びます。 |
| `stream.serve_port` | `5173` | 1 から 65535 までの整数 | ブラウザービューアーの HTTP ポート（TCP）。 |
| `stream.signal_port` | `49100` | 1 から 65535 までの整数 | WebRTC シグナリングポート（TCP）。 |
| `stream.media_port` | `47998` | 1 から 65535 までの整数 | WebRTC メディアポート（UDP）。 |
| `stream.ui` | `"ui"` | `ui` または `scene` | `ui` は画面全体を、`scene` はシーンだけを配信します。 |
| `stream.startup_timeout_s` | `60` | 正の整数 | ビューアーが待ち受けを開始するまでのタイムアウト秒数。 |

ポートが使用中の場合、起動処理は停止し、使用元（特定できない場合は `unknown`）と変更するキーを表示します。`just stream check` を実行すると、LAN の IP アドレス、各設定、ポートの使用元、空きポートの候補を確認できます。ファイルへの書き込みはありません。`config/config.local.toml` の該当するキーに候補のポート番号を設定して再実行してください。例えば、ビューアーの HTTP ポートの候補が 5174 なら、`[stream]` に `serve_port = 5174` を設定します（例は最初の小節にあります）。使用中のポートがある場合、`just stream check` は空きポートの候補を表示して終了コード 1 を返します。`public_ip = "auto"` でデフォルトルートがない場合も終了コード 1 を返します。ポートがすべて空きで、アドレスを解決できる場合は 0 を返します。

別のチェックアウトがポートを使用している場合は、そのチェックアウトで `just docker stop` を実行してください。

`config/host.yaml` が存在すると、ローダーは設定の移行を促すエラーを表示して終了します。旧ファイルの設定を `config/config.local.toml` に移してください。ネットワークと配信の設定は `[stream]` に記述します。

- トップレベルの `physics_engine` を `[physics]` セクションに移し、キー名を `engine` に変更します。既定値は引き続き `physx` です。Newton を使うには `engine = "newton"` を指定してください。
- `network.public_ip` を `stream.public_ip` に移します。
- `livestream.ports.serve`、`livestream.ports.signal`、`livestream.ports.media` をそれぞれ `serve_port`、`signal_port`、`media_port` に移します。
- `livestream.ui` を `ui` に移します。`livestream.ports.api` は廃止されたため省きます。
- ビューアーの起動タイムアウトを変更するには、新しいキー `startup_timeout_s` を設定します。

移行が済んだら旧ファイルを別の場所に移してください。

### 設定ファイルを切り替える

起動ごとに切り替えるには `just run stream --config lab.toml` または `just run scene robot.usd --config lab.toml` を使います。上書きファイルの優先順位は次のとおりです。

1. `--config <file>` で指定したファイル。
2. `ISAAC_CONFIG` 環境変数。シェルの値が優先され、次に `setup.local.toml`、続いて `setup.toml` の `[environment]` が使われます。どちらの設定ファイルでも、このセクションに `env_12 = "ISAAC_CONFIG=lab.toml"` を追加して指定できます。
3. `config/config.local.toml`（存在する場合）。

指定したファイルが `config/config.local.toml` に代わって読み込まれます。変更するキーだけを記述してください。上書きファイルが空の場合やコメントだけの場合は、すべての既定値が使われ、起動時の `[config] read:` の行にもファイル名が表示されます。相対パスの起点はリポジトリのルートです。指定したファイルが存在しない場合や設定に誤りがある場合はエラーで終了します。

### ROS 2 プラグイン（isaac_ros_io）を使う

| キー | 既定値 | 指定できる値 | 説明 |
| --- | --- | --- | --- |
| `io.plugin` | `""` | 空文字列または `module:function` | `IsaacDriver.run` が再生前にプラグインを呼び出すため、`just run scene`（`--driver` スクリプトを含む）にだけ適用されます。`just run stream` と gui コンテナは呼び出しません。空文字列で無効になります。 |

上書きファイルの `[io]` に `plugin` を設定します。`/clock`、関節状態、制御指令、センサートピックについては ROS 2 Humble 用プラグインを参照してください。現在はプレリリース段階です。依存関係と統合状況はプラグインの README に記載されています。[isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io)

### Kit に追加の引数を渡す

| キー | 既定値 | 指定できる値 | 説明 |
| --- | --- | --- | --- |
| `kit.extra_args` | `[]` | 文字列のリスト | 上級設定。各文字列を一つの Kit 引数として渡し、文字列内の空白を保持します。 |

空白を含むアプリ名を渡すには、`[kit]` に `extra_args = ["--/app/name=Robot Lab"]` を設定します。

## ROS 2

`/clock`、関節状態、制御指令、センサートピックについては [isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io) を参照してください。ROS 2 Humble 用プラグインはプレリリース段階です。依存関係と統合状況はプラグインの README に記載されています。

このフックが動作するのは `just run scene` だけです。`just run stream` と gui コンテナは呼び出さないため、そこで設定しても ROS トピックは発行されません。このリポジトリのイメージにはプラグインが同梱されていないので、`isaac_ros_io` パッケージをコンテナ内でインポートできる状態にしてください。Isaac Sim は起動時に ROS 2 bridge も有効にする必要があります。`config/config.local.toml`、または `--config` や `ISAAC_CONFIG` で選んだファイルに次を設定します。

```toml
[io]
plugin = "isaac_ros_io:attach"

[kit]
extra_args = ["--enable", "isaacsim.ros2.bridge", "--enable", "omni.graph"]
```

## 開発とテスト

チェックアウトを設定し、既定のイメージで開発用シェルを開きます。

```bash
just setup slug
just docker setup apply
just docker build
just docker run -d
just docker exec bash
```

Ctrl+D でシェルを終了します。シェルでコマンドを実行できることを確認するには、`just docker exec bash -lc true` を実行します。開発用コンテナは `just docker stop` で停止します。

引数なしの `just test` は hosted pytest をすべて実行し、約 2 分かかります（CPU ホストでの実測は 118 から 131 秒で、コンテナ内の `pip install` を含み、pytest 自体は約 83 秒です）。ホストから Docker 内の hosted pytest を実行します。リリース時は `just test coverage-badge v1.0.0` の引数に計測対象のバージョンを指定し、バッジを再生成してください。

```bash
just test hosted
```

`docs-base-commands` CPU ジョブは isaac の一時クローンで、設定の変更、TUI のキャンセル、テンプレートからのローカルコマンドグループ作成など、同梱の base コマンドを検証します。

GPU CI は空きポートを選び、一時設定を指定して `just run stream --config` を起動します。表示された URL の HTTP 200、黒一色でない映像フレーム、`just docker stop` によるコンテナの削除を確認します。

[テストと GPU 検証](test/TEST.md) · [ユーザーコマンドと CI の検証状況](test/COMMANDS.md) · [運用とドライバーのリファレンス](operations.ja.md)

## NVIDIA 公式コンテナとの違い

| 相違点 | 理由と出典 |
| --- | --- |
| イメージの固定 | `nvcr.io/nvidia/isaac-sim:6.2.0.1` に固定し、毎回同じ Kit とセンサーバージョンで実行します。ビルド時にホストの UID/GID に合わせることで、マウントしたファイルに書き込めます。[Dockerfile](../Dockerfile) |
| 起動コマンド | NVIDIA の手順ではコンテナを直接起動します。本リポジトリでは `just` でステージを選び、チェックアウトの Compose 設定を再利用します。[NVIDIA のインストール手順](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_container.html) · [レシピ](../script/docker/justfile.docker) |
| checkout の分離 | `just setup slug` はイメージ名と Compose プロジェクト名を `isaac-<checkout パスの SHA-256 の先頭 12 桁>` に設定するため、あるクローンを停止しても別のクローンは実行を継続できます。guard が共有名を検出すると `just setup slug` の実行を案内します。`./script/checkout_identity.sh isolate` はこのコマンドのエイリアスです。`./script/checkout_identity.sh show` で名前を、`docker images` でビルド済みのイメージを確認できます。 [Slug レシピ](../script/local/setup/justfile.setup) · [ADR-0019](adr/0019-remove-same-repo-multi-instance.md) |
| テストシーン | `--ground` は実行時に衝突形状を追加し、ロボットだけの USD でも深度カメラや LiDAR が値を取得できるようにします。[シーンの変更](https://github.com/ycpss91255-lab/isaac/pull/747) |
| Python 出力 API | `setup_output` は関節とセンサーのサンプルをコールバックに渡します。利用側は ROS を介さずデータを読み取れます。[基本インターフェース](adr/0017-isaac-base-repo-convergence-contract.md) · [ADR-0023](adr/0023-python-sole-external-interface.md) |
| カメラテスト | CI ではデータの準備を待ち、ステージを閉じる前にカメラを解放することで、上流テストの断続的な失敗を防ぎます。[#732](https://github.com/ycpss91255-lab/isaac/issues/732) |
| カメラと LiDAR のタイムスタンプ | 6.2 にはサンプルごとのシミュレーション時刻を取得する API がないため、リーダーが時刻を推定します。[#679](https://github.com/ycpss91255-lab/isaac/issues/679) |
| 2D LiDAR | 6.2 には非推奨の平面スキャンを置き換える API がないため、リーダーが反射点を一定角度のビンに振り分けます。[#680](https://github.com/ycpss91255-lab/isaac/issues/680) |

## 関連リポジトリ

| リポジトリ | 用途 |
| --- | --- |
| [isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io) | ROS 2 I/O プラグイン |

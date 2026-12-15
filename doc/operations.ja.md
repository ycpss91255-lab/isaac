# 運用・ドライバーリファレンス

[初回起動](README.ja.md)

## NVIDIA 公式イメージとの違い

既定の `BASE_IMAGE` は `nvcr.io/nvidia/isaac-sim:6.2.0.1` です。Isaac Sim の Python 実行環境、Newton コンポーネント、ROS 2 bridge 拡張機能は NVIDIA が提供しています。Isaac Lab が必要な場合は別プロジェクトの `isaac_lab` を使用します。この実行イメージでは同梱の NumPy を使い、Isaac Lab や Torch は追加インストールしません。

| 項目 | このプロジェクトでの変更 |
|---|---|
| 実行ユーザーとストレージ（`sys`、`devel`） | 公式イメージの UID/GID は 1234、ホームディレクトリは `/isaac-sim` です。ビルド時に UID/GID をホストに合わせ、マウントしたディレクトリ内でもファイルの所有者を維持します。ホーム、`~/.cache`、`~/.nv` に加え、Kit のデータ、キャッシュ、テスト出力にも書き込めます。 |
| Kit の起動（`devel`） | `/isaac-sim` 配下に `extsUser`、`kit/exts`、`kit/extsPhysics` をあらかじめ作成します。Kit は作業ディレクトリを走査せずに拡張機能のディレクトリを見つけられます。 |
| 実行モード | 公式イメージのエントリーポイントは `runheadless.sh` を実行します。`gui`、`headless`、`stream` の各ステージは起動後に待機し、`just docker exec` でドライバーを起動できます。X11 をマウントするのは `gui` だけです。配信用ドライバーは公式の `isaacsim.exp.full.streaming.kit` を使用し、クライアントに通知するアドレスを `config/config.toml` から読み取れます。 |
| ドライバーの拡張 | `kit.extra_args` で Kit に追加の引数を渡せます。`io.plugin` で指定したプラグインはシミュレーションのタイムライン開始前に読み込まれます。 |
| 開発・テスト環境 | `sys` は `setup.toml` の `APT_MIRROR_UBUNTU` で指定した Ubuntu パッケージミラーを使い、ロケールとタイムゾーンを設定します。`devel-base` で Git、Vim、tmux などを追加します。Compose の `test` サービスがビルドする `devel-test` には pytest、Bats、ShellCheck、Hadolint も含まれます。 |

`devel` とその派生ステージでは、`/usr/local/lib/base/entrypoint.sh` がログ記録を開始し、同じシェルで `script/entrypoint.sh`（イメージ内の `/entrypoint.sh`）を読み込みます。下流プロジェクトはこのフックで watchdog と実行コマンドに必要な環境変数をエクスポートできます。フックが制御を返すと、base のエントリーポイントが watchdog を起動し、指定されたコマンドを実行します。

ドライバーの起動を待っている間は Kit が動作していなくても正常なため、`devel` では Kit ログを参照する公式のヘルスチェックを無効にしています。

実装は [Dockerfile](../Dockerfile)、[ステージ設定](../setup.toml)、[ドライバー](../framework/isaac_devkit/driver.py)を参照してください。

## シーンとトラブルシューティング

ホストで `just run scene <usd>` を実行し、コンテナ内から読める USD のパスを指定します。相対パスの起点はリポジトリのルート（`~/work`）です。既定のドライバーは USD を開いてタイムラインを再生し、終了するまで更新を続けます。動作を変えるには、`IsaacDriver` のサブクラスを 1 つ定義した Python ファイルを指定します。クラスに `USD` を設定すると、そのパスが優先されます。

```bash
just run scene "models/my robot.usd"
just run scene "models/my robot.usd" --driver "drivers/my driver.py"
```

ROS I/O を使うには、`config/config.local.toml` または `--config` や `ISAAC_CONFIG` で選んだファイルの `[io]` に `plugin = "module:function"` を指定します。ドライバーは再生前にプラグインを呼び出します。未設定または空の場合、既定のドライバーは ROS モジュールを読み込みません。

D455 のカラー画像と深度画像を RViz で表示するには、ロボットの ROS bring-up に合わせてトピックと固定フレームを設定してください。 [元の設定と引き継ぎ記録](https://github.com/ycpss91255-lab/isaac_ros_io/issues/20)

単体の Python サンプルを実行する場合は、[Isaac Sim 公式サンプル](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/introduction/examples.html#standalone-examples)からヘッドレスで実行できるスクリプトを選び、`path/to/your_scene.py` をコンテナ内のパスに置き換えてください。相対パスの起点はリポジトリのルート（`~/work`）です。

```bash
just docker exec -t headless bash -c \
  'echo $$ > /tmp/isaac-driver.pid; exec /isaac-sim/python.sh path/to/your_scene.py'

```

Kit は session log を host 側の `isaac-sim/kit/logs/Kit/<app>/<version>/kit_<timestamp>.log` に書き込む。最新のものを追うには：

```bash
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"
```

container の `docker logs` には idle の main process（`sleep infinity`）しか出ず、exec で送り込んだスクリプトの出力は表示されない。

### 無視してよい起動時の警告

Kit は起動のたびに、実行に影響しない警告をいくつか出力する：

- `OmniHub: ... Hub encountered error. Trying to reconnect to Hub. retry_reason="Hub failed to launch: ..."`、最初の 2 秒で約 40 行。OmniHub は Nucleus asset 用の任意のローカル cache サービスである。その helper（`/usr/local/bin/hub`）は container 内で `Permission denied` で終了するため、Kit は asset を直接読み込む。
- `Extensions config 'extension.toml' doesn't exist '~/work/<dir>'`、repo のトップレベルディレクトリごとに 1 行（約 15 行）。これはこの修正より前に build した image で出る：experience ファイルの `extsUser` extension フォルダが image になく、container user もそれを作成できないため、Kit が代わりに作業ディレクトリで extension を探していた。現在の image はこのフォルダを作成する。まだこの警告が出る場合は `just docker build -t <stage>` でその stage を再 build すること。

### driver スクリプトの停止

対話的な `just docker exec` での Ctrl+C はスクリプトに届き、その SIGINT handler が Kit を shutdown する。しかし exec client が TTY でない場合や、client が kill された場合（terminal を閉じた、`timeout`、CI）、signal はスクリプトに届かず、**Kit は container 内で動き続ける**。確実に停止するには、上の例の `echo $$ > /tmp/isaac-driver.pid` のように、スクリプト起動時に PID を記録しておく。その上で、その process の子（`python.sh` が起動した Python）に SIGINT を送る：

```bash
just docker exec -t headless bash -c 'pkill -INT -P "$(cat /tmp/isaac-driver.pid)"'
```

各 container は独立した PID 名前空間を使うため、container 内の `pkill` から見えるのはその container の process だけ。同じ container 内の別の process にもマッチする可能性があるため、素の `pkill -f <script>` は使わないこと。すべてを停止したい場合は、`just docker stop` でこの checkout の container を削除すれば、内部で動いている Kit もまとめて停止する。

## checkout ごとに 1 つの image と 1 つの compose project

以前は同じ host 上のこの repo のすべての checkout が同じ image tag（`<hub>/isaac:<stage>`）と同じ compose project（`<hub>-isaac`）に解決されていた。そのため `just docker build` が別の checkout の build した image を prune し、`just docker stop` / `run` が別の checkout の container を削除していた（上流：[base#1550](https://github.com/ycpss91255-lab/base/issues/1550)、[base#1551](https://github.com/ycpss91255-lab/base/issues/1551)、[base#1552](https://github.com/ycpss91255-lab/base/issues/1552)）。base が修正するまでは：

- 各 checkout の初回設定では `just setup slug` を実行する。guard が共有名を検出した場合も `just setup slug` の実行を案内する。このコマンドは、イメージ名と Compose プロジェクト名を Git の管理対象外の `setup.local.toml` に保存する。どちらの名前も、checkout のルートでの `pwd -P` の出力（末尾の改行を含む）から求めた SHA-256 の先頭 12 桁に `isaac-` を前置したものになる。`./script/checkout_identity.sh isolate` はこのコマンドのエイリアスである。`./script/checkout_identity.sh show` で実際の名前を、`./script/checkout_identity.sh --help` で各サブコマンドと引数を確認できる。
- pre build / run / stop hook は共有名のままでは実行を拒否する。`ISAAC_ALLOW_SHARED_IDENTITY=1` で上書きできる（CI の build ステップが使用）。
- `just docker run` は既存の image を再 build しない（base#1552）。変更を pull したら `just docker run -t <stage>` の前に `just docker build -t <stage>` を実行する。
- ディスク使用量：build する checkout または worktree ごとに独自の image tag（`<hub>/<slug>:<stage>`）を持つ。`docker images` に表示される stage tag あたりのサイズは名目上、少なくとも 31.9 GB である。これは [README](README.ja.md) が記録する `6.2.0.1` ベースイメージ単体のディスク使用量。共有レイヤーがあるため、tag を削除して実際に回収できる容量はそれより少なく、別の checkout が追加で使うのは共有しないレイヤー分だけ。checkout ディレクトリを削除しても image は Docker daemon に残る。
- checkout を削除する前に `./script/checkout_identity.sh show` を実行し（`.env.generated` が必要）、後始末には出力の `image: <hub>/<slug>:<stage>` にある slug をそのまま使う。すでに削除した場合は、ディレクトリ名から形式を推測せず、`docker images` で確認する。`PROJECT_NAME` を独自に設定すると `<hub>-<slug>` と異なる場合がある。ラベルの出力から削除済み checkout の image を探し、その行の project 名をコピーする。

  ```bash
  SLUG='<slug>'
  docker ps -a --format '{{.Label "com.docker.compose.project"}}  {{.Image}}  {{.Names}}'
  PROJECT='<project>'
  docker ps -a --filter "label=com.docker.compose.project=${PROJECT}" --format '{{.Names}}'
  docker ps -aq --filter "label=com.docker.compose.project=${PROJECT}" | xargs -r docker rm -f  # 実行中のコンテナを強制終了するため、checkout がもう存在しない場合のみ実行する。現存する checkout には使わないこと
  docker images --filter "reference=*/${SLUG}:*"
  docker images --filter "reference=*/${SLUG}:*" --format '{{.Repository}}:{{.Tag}}' | xargs -r docker rmi
  ```

  filter は project と image の slug をそれぞれ完全一致で指定する。`docker rmi` で tag を外しても、別の checkout が使う共有レイヤーの容量は、それを参照する最後の tag がなくなるまで解放されない。`isaac*` に広げたり `docker image prune -a` を実行したりしない：共有の `test-tools:<base バージョン>` image（次の項目）はこの手順で削除してはならない。
- 1 つの image はまだ共有される：毎回の build で lint/bats 用ツール image `test-tools:<base バージョン>`も build され、その名前は pin した base バージョンだけで決まる。同じ base バージョンを pin する host 上のすべての checkout と repo が同じ tag を書き込むため、別の checkout が build 中かもしれないときは削除しないこと。`just docker build --clean-tools` は全員の分をまとめて削除する。これは base の `build.sh` に由来し、上流では [base#1551](https://github.com/ycpss91255-lab/base/issues/1551) で追跡している。
- isolate 前に起動した container は共有 project に残る。`docker compose -p <hub>-isaac ps -a` で一覧し、自分のものを名前で停止する。`ISAAC_ALLOW_SHARED_IDENTITY=1 just docker stop` は共有 project 全体（別の checkout の container を含む）を停止する。

## checkout ごとに 1 つのシミュレーションを実行

1 つの checkout につき 1 つのシミュレーションを実行するため、並列実行には別々の checkout を用意し、それぞれで `just setup slug` を実行します（[ADR-0019](adr/0019-remove-same-repo-multi-instance.md)）。

- Compose で手動起動したプロジェクトは、`docker compose -p <name> down` で停止します。`<name>` には起動時と同じプロジェクト名を指定します。
- 各 instance にはキャッシュとデータを格納する専用の `isaac-sim/` ディレクトリツリーが必要になる。書き込み可能なキャッシュディレクトリを共有すると、実行中の instance の Kit キャッシュが警告なしに破損する。[Cache レイアウト](#cache-レイアウト)を参照。
- headless で並列実行する場合、ポートの上書きは不要。ポートの上書きが必要なのはストリーミング時のみ。

## 実行時設定

Isaac とビューアーは `config/config.toml` の既定値を使います。変更するキーは Git の管理対象外の `config/config.local.toml` に記述します。六つの `stream.*` 設定は stream ステージで使います。物理エンジン、モデル、Kit の設定は gui、headless、stream で使います。 Git と Docker は `config/*.local.toml` または `config/config.*.toml` に一致する上書きファイル（例：`config/lab.local.toml`、`config/config.lab.toml`）を無視します。`config/config.toml` は引き続き Git の管理対象です。

起動ごとに切り替えるには `just run stream --config lab.toml` または `just run scene robot.usd --config lab.toml` を使います。優先順位はコマンドライン、シェルの `ISAAC_CONFIG=lab.toml`、`setup.local.toml`、`setup.toml` の順です。setup ファイルの `[environment]` に `env_12 = "ISAAC_CONFIG=lab.toml"` を追加すると、base がコンテナに渡します。指定ファイルは `config/config.local.toml` に代わって読み込まれ、必要なキーだけを上書きできます。相対パスの起点はリポジトリのルートです。上書きファイルが空の場合やコメントだけの場合は、すべての既定値が適用され、ファイル名も `[config] read:` の行に表示されます。読み込んだファイル名が表示され、指定ファイルが存在しない場合や設定に誤りがある場合はエラーで終了します。

| 設定項目 | 既定値 | 用途 |
| --- | --- | --- |
| `physics.engine` | `"physx"` | 起動時の物理エンジンを `physx` または `newton` から選びます。 |
| `models.search_path` | `["models"]` | シーン YAML の読み込み時に、指定順にディレクトリを検索します。相対パスの起点はリポジトリのルートで、絶対パスはコンテナ内のディレクトリを指します。 |
| `kit.extra_args` | `[]` | 各文字列を一つの Kit 引数として渡し、文字列内の空白を保持します。 |
| `stream.public_ip` | `"auto"` | Kit とビューアーが使用するアドレス。`auto` は起動時にデフォルトルートのインターフェースの IPv4 を選びます。IPv4 またはホスト名を直接指定することもできます。 |
| `stream.serve_port` | `5173` | ブラウザービューアーの HTTP ポート（TCP）。 |
| `stream.signal_port` | `49100` | WebRTC シグナリングポート（TCP）。 |
| `stream.media_port` | `47998` | WebRTC メディアポート（UDP）。 |
| `stream.ui` | `"ui"` | `ui` は全画面要素を、`scene` はシーンだけを配信します。 |
| `stream.startup_timeout_s` | `60` | ビューアーの待ち受け開始までのタイムアウト秒数。正の整数を指定します。 |

`just stream check` または `just stream check --config lab.toml` は LAN IP、各設定、ポートの使用者、空きポートの候補を表示します。ファイルへの書き込みはありません。ポートには 1 から 65535 までの整数を指定します。使用中の場合は、その checkout で `just docker stop` を実行するか、使用中の設定ファイルで表示されたキーを変更して再実行してください。モデルの検索ディレクトリが存在しない場合、Isaac はエラーで終了します。

## モデルのマウントとシーン YAML

USD モデルを格納したディレクトリをマウントします。シーン YAML 内の相対モデルパスは、`models.search_path` に列挙したコンテナ内のディレクトリを左から順に検索して解決します。
シーン YAML は利用側のプロジェクトに置き、`robot.model` には `models.search_path` に含まれるディレクトリを起点としたロボット USD の相対パスを指定してください。

シーン YAML で `environment.ground_plane: true` を指定する場合は、地面の USD ファイルのパスを `environment.ground_overrides.usd_path` に設定してください。パスを省略すると `ValueError` が発生します。従来の `ground_overrides.size` 設定は削除し、寸法はアセット側で指定してください。

USD アセットの検証には Isaac Sim 公式の [Asset Validation](https://docs.isaacsim.omniverse.nvidia.com/latest/robot_setup/asset_validation.html) ツールを使用してください。

## WebRTC livestream への接続

[WebRTC livestream への接続](README.ja.md#stream-viewer)

[NVIDIA WebRTC Streaming Client](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/manual_livestream_clients.html) も利用できます。サーバーのアドレスだけを入力し、ポートは省略してください。同時に接続できるクライアントは一つです。

旧 `config/host.yaml` の `network.public_ip`、`livestream.ports.serve/signal/media`、`livestream.ui` を以下の `config/config.local.toml` に移してください。トップレベルの `physics_engine` は `[physics]` の `engine` に移します。既定値は引き続き `physx` です。移行後は旧ファイルを別の場所に移動してください。HTTP 拡張機能のポートは Kit が管理します（既定は 8011）。

```toml
[stream]
public_ip = "sim.local"
serve_port = 5174
signal_port = 49200
media_port = 48000
ui = "scene"
startup_timeout_s = 60
```

stream ステージは環境変数を通じてアドレスとポートをビューアーに渡します。

すべてのステージで既定の物理エンジンは PhysX です。Newton では現在、`joint_state` を取得できません。Newton を使うには、次の設定を `config/config.local.toml` に追加してください。

```toml
[physics]
engine = "newton"
```

[ドライバーの GPU テスト](../test/integration/pytest/test_driver_joint_motion.py)では、選択したエンジンが実際に有効になり、Jetbot の両輪がドライバーの指令に応じて動くことを確認できます。

viewer イメージを指定するには、ストリームコンテナの起動時に環境変数 `OWV_IMAGE` を設定します。LAN から見るには、クライアントとサーバー間で viewer の HTTP ポート、WebRTC シグナリング（TCP）、設定したメディアポート（UDP）を許可してください。

## ドライバー設定

ドライバー設定の Python コマンドは開発コンテナ内で実行します。

`IsaacDriver` を継承する場合は、コンテナ内のステージのパスを `USD` に設定して `run()` を呼び出します。再生開始後の初期化には `setup(stage)` を、独自の更新ループには `main()` をオーバーライドします。ループが戻った後のリソース解放には `shutdown()` を使います。

`IsaacDriver.BOOT_EXTENSIONS` の既定値は `("isaacsim.core.nodes",)` です。Kit には物理エンジンの引数と `kit.extra_args` も渡されます。既定の PhysX では物理エンジン用の拡張機能を追加しません。Newton を選択すると、起動引数に `--enable isaacsim.physics.newton` が加わります。ストリーミング用の stage では、これらの引数の先頭に配信用の引数が加わります。ROS 2 を利用する場合は、外部プラグインの `module:function` を `io.plugin` に指定し、必要な Kit 拡張を `kit.extra_args` で有効にする。シーンが読み込むロボットやオブジェクトの USD にセンサーを定義します。

ドライバーが `build_scene` で YAML からシーンを構築する場合は、`robot` または `objects` の各項目の `variant` で USD のバリアントセット名と選択肢の対応を指定します。例えば Robotiq 2F-85 グリッパーで `variant: {Physics: Physx_Loop}` と書くと、アセットの参照時に `Physx_Loop` が選択されます。セットまたは選択肢が USD に定義されていない場合、`build_scene` は `ValueError` を送出し、prim パス、YAML キー、利用可能な選択肢を示します。

### 追加の Kit 引数（`kit.extra_args`）

`config/config.local.toml` に引数を一つずつ文字列として記述します。文字列内の空白は保持されます。

```toml
[kit]
extra_args = ["--/app/isaac_test/marker=1"]
```

### ビルド用プラグインソースのインストール

Python 3.11 以降と Git を用意し、テスト用 TOML と新規または空のディレクトリをスクリプトに渡します。次の例ではタグ `v1.0` の内容が `/opt/isaac/plugins/camera` に配置されます。

```toml
[plugins]
"example/camera" = { version = "v1.0" }
```

```sh
python3 script/docker/install_plugins.py fixture.toml /opt/isaac/plugins
```

キーには GitHub の `owner/repo` 形式、HTTPS またはローカルの `file://` リポジトリ URL を指定できます。リポジトリごとに異なるディレクトリ名と正確な Git タグが必要です。`[plugins]` が未指定または空なら何もインストールしません。バージョンが未指定の場合、タグが存在しない場合、取得に失敗した場合は、対象プラグインを表示して非ゼロで終了します。その際、インストール先にはどのプラグインも配置されません。イメージビルドへの組み込みは base#2021 の対応後に行います。

### 起動プラグイン（`io.plugin`）

`IsaacDriver.run` は `io.plugin`（`module:function`）を読む。stage の構築後、timeline の play 前に、その module を import し `function(stage, robot_prim, config)` を 1 回呼ぶ。`config` は opaque な dict（現在は `usd_path` と、stage の default prim パスである `robot_prim`）。未設定または空文字列なら何も呼ばず、ROS モジュールも import しない。形式の誤り、module を import できない、function が見つからない場合は、それぞれ原因を示して起動時に失敗する。対応するのは `IsaacDriver.run` だけで、`script/standalone_livestream_smoke.py` は非対応。

`config/config.local.toml` または `--config` や `ISAAC_CONFIG` で選んだファイルの `[io]` に `plugin = "module:function"` を指定します。

```toml
[io]
plugin = "my_pkg.io:setup_io"
```

ベースリポジトリから ROS 2 アプリのテンプレートを削除しました。以前の Python と C++ のパッケージおよび移管の検討状況は[下流の Issue](https://github.com/ycpss91255-lab/isaac_ros_io/issues/18)を参照してください。

### Python 出力 API（isaac#365）

`isaac_devkit.output.setup_output` は常に ROS を介さずにシミュレーションデータを Python コールバックへ渡します。出力方式を選ぶために環境変数を読み取ることはありません。種別：`rgb`（uint8 `(H, W, 3)`）、`depth`（float32 `(H, W)`）、`joint_state`（`names` / `positions` / `velocities` / `efforts`）、`imu`（`lin_acc` / `ang_vel` / `orientation`、順序 `w, x, y, z`）、`lidar_3d`（C 連続の float32 `(N, 3)` 配列。各行はメートル単位の XYZ 座標）、`lidar_2d`（`ranges` は距離［メートル］、`angles` は角度［ラジアン］。どちらも長さ N の float32 ベクトルで、USD の LiDAR 設定に基づく固定グリッドを方位角の昇順に並べる。未検出のビンには `-1`、同じビンに複数の反射がある場合は最後の GMO の距離を格納する）。コンシューマが登録された種別だけ GPU から CPU へコピーします。ROS 出力は `isaac_ros_io` が `io.plugin` を通じて提供します。
RGB、深度、2D・3D LiDAR のコールバックは、それぞれ同じサンプルを一度だけ渡します。レンダリング後に物理ステップだけを進めると、新しいサンプルが届くまでこれらのコールバックは呼ばれません。

深度値は公式 API が返す値のまま渡されます。物体がない画素の値は `+inf` です（有効な深度の判定には `== 0` ではなく `np.isfinite` を使用してください）。

各コールバックは `stamp`（シミュレーション時刻、秒、`float`）、`physics_step`（`int`）、`stamp_estimated`（`bool`） を返します。IMU と関節状態にはセンサーが報告した時刻とステップ番号を使います（`stamp_estimated=False`）。標準の `SimulationApp.update()` ループでは、RGB・深度カメラは読み出し時点の 2 物理ステップ前、RTX LiDAR の新しいスキャンは 5 ステップ前を推定値とします。時刻差は設定した物理刻み幅で秒に換算します。いずれも `stamp_estimated=True` で、誤差はホストと駆動ループによって変わります。カメラと LiDAR は重複サンプルをスキップし、hub は各センサーの値を個別に配信します。[時刻の測定結果と上流の API 要望](https://github.com/isaac-sim/IsaacSim/issues/960)。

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

## Cache レイアウト

Kit は実行時の状態を `${WS_PATH}/isaac-sim/` に保存します。`.env.generated` で `WS_PATH` を確認してください。単独の clone では checkout がマウントされます。上位に `*_ws` ディレクトリがあると、そこがワークスペースとして検出されることがあります。

| Host | Container | 用途 |
|------|-----------|------|
| `isaac-sim/kit/cache` | `/isaac-sim/kit/cache` | Kit framework cache |
| `isaac-sim/kit/data` | `/isaac-sim/kit/data` | Kit app data（`user.config.json`、pipapi envs）|
| `isaac-sim/kit/logs` | `/isaac-sim/kit/logs` | Kit app logs |
| `isaac-sim/ov/cache` | `~/.cache/ov` | Omniverse cache（主に shader build 成果物）|
| `isaac-sim/ov/data` | `~/.local/share/ov/data` | Omniverse data |
| `isaac-sim/ov/logs` | `~/.nvidia-omniverse/logs` | Omniverse logs |
| `isaac-sim/pip` | `~/.cache/pip` | pip cache |
| `isaac-sim/nvidia/glcache` | `~/.cache/nvidia/GLCache` | GL shader cache |
| `isaac-sim/nvidia/computecache` | `~/.nv/ComputeCache` | CUDA compute cache |
| `isaac-sim/documents` | `~/Documents` | User Documents（USD scenes 等）|

セルフホスト GPU ジョブはランナーコンテナ内で setup を実行します。コンテナのパッケージ情報からは、Docker ホストに NVIDIA Container Toolkit がインストールされているか判断できません。各ジョブは Compose 設定を生成する前に、チェックアウト先の `setup.local.toml` で `deploy.gpu_mode` を `force` に設定し、GPU デバイスを要求します。

共通のキャッシュスクリプトを使う GPU ジョブは、実行のたびに Kit と CUDA 計算キャッシュのコピーをマウントします。ランナーは `ISAAC_CI_CACHE_ROOT` で指定したディレクトリを優先し、未設定の場合は `$RUNNER_TEMP/isaac-ci-cache` を使います。`RUNNER_TEMP` も未設定の場合は `$HOME/isaac-ci-cache` を使います。GitHub Actions はジョブ間で `RUNNER_TEMP` を空にするため、デフォルトのキャッシュはそのジョブ内でのみ有効です。

キャッシュのコピー元はキャッシュルート配下の `<key>/seed` です。キーには Dockerfile の `BASE_IMAGE` タグ（`ISAAC_CI_CACHE_KEY` で上書き可能）と NVIDIA ドライバーのバージョンを使います。ドライバーのバージョンを取得できない場合は `nodriver` を使います。

通常のジョブは同じ階層の `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>[-<part>]` にシードをコピーします。分割ジョブでは `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>-pytest` のように末尾に分割名が付きます。成功時にロックを取得してシードを置き換え、失敗時やキャンセル時にはコピーを破棄します。RC タグ、パッチタグ、手動実行の **final_acceptance**、または `ISAAC_CI_COLD_CACHE=1` を指定した場合は空のキャッシュで開始し、終了時に破棄します。ランナーは 1 日を過ぎた未使用の実行ディレクトリを削除し、最近使った 2 つのキーを保持します。

RC タグ（`vX.Y.Z-rcN`）またはパッチタグ（`vX.Y.Z`、Z > 0）を push すると、全 CI グループが実行されます。次の 3 件を除く GPU ジョブに `ISAAC_CI_COLD_CACHE=1` が渡されます。`stream-readme-acceptance` は実行のたびに専用の Compose プロジェクトを設定します。`headless-readme-acceptance` と `headless-just-commands` はそれぞれ一時ディレクトリに用意した新しいリリースパッケージを使います。公開には `stream-visual-e2e` を含む `gate` の全ジョブの成功が必要です。結果の欠落やスキップがあれば公開を停止します。

`stream-visual-e2e` は成功時も失敗時も証跡をアップロードします。RC またはパッチ版の公開時には、リリースジョブが今回の成果物を取得し、記録されたコミット SHA と実行 ID を照合します（試行番号は成果物の記録に従うため、失敗したリリースジョブだけの再実行でも通ります）。保存された映像フレームと最後に合格した WebRTC サンプルを使って、赤い立方体の判定を再実行します。

Pull request とマージキューでは GPU ジョブを実行しません。`gate` は hosted ジョブの結果を確認し、方針に従ってスキップした GPU ジョブを一覧表示します。main への push では全グループが選ばれ、`docs-unit` と GPU ジョブも実行されます。正式版（`vX.Y.0`）への昇格時は検証済みの RC と照合し、テストとイメージビルドを省略します。GPU 関連パスを変更する PR にはローカルの GPU 実行結果を添付してください（isaac#858）。

Kit は `isaac-sim/documents/Kit/shared/screenshots` がまだ存在しない場合、mode 000 で作成する。`init_isaac_dirs.sh` はこれを 0755 で事前作成し、mode 000 になっているものは修復する。

container は health status を報告しない（`HEALTHCHECK NONE`）。NGC base image の check は Kit log を `App is loaded` で grep するが、これらの container は設計上 Kit なしで idle するため、すべて `unhealthy` と判定されていた。

初回 headless 起動時は shader compile に 1–3 分かかります；以降は cache hit で `< 30 秒` 起動。

## コンテナ User

コンテナは host UID と整合した非 root ユーザーで実行（`USER_NAME` は `.env.generated` から読み取り、デフォルト UID 1000）。このユーザーは base イメージの公式アカウント（`USER` から検出、固定値なし）の group に数値 gid で追加され、`/isaac-sim/*`（mode `0750`）が読み取り可能。MJCF インポーターとその UI の `data` ディレクトリ、およびインポーターの `data/mjcf` にはこのグループの書き込み権限があり、UI は入力 XML と同じ場所に USD を出力できる。`~/work`（host 側 `${WS_PATH}` に mount）経由で書いたファイルは host 側 owner を保持、`chown` 不要。

対話型 Bash は上流の設定を使って `~/.bashrc.d/*.sh` を読み込みます。旧 ROS ワークスペース用の `swc` コマンドは削除されました。

## コンテナの権限

デフォルトの権限は、ヘッドレスシミュレーションとライブ配信に必要な最小限のものです。GUI や特殊なデバイスで追加の権限が必要な場合は、以下の例から必要な設定だけを `setup.local.toml` に追加してください。単一のデバイスを公開する場合は、`/dev:/dev` を `/dev/video0:/dev/video0` のように対象のデバイスに合わせて変更してください。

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

セットアップでは既定で `ACCEPT_EULA=Y` を設定し、ライセンス条項に同意します。テレメトリへの参加には別途同意が必要です。参加する場合は `setup.toml` の `[environment]` に `env_2 = "PRIVACY_CONSENT=Y"` を追加し、`just docker setup apply` を実行してから新しいコンテナを起動してください。[NVIDIA のコンテナ環境変数](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_container.html#environment-variables)

## リリース候補から正式版を公開する

メジャーまたはマイナーバージョン（`vX.Y.0`）の公開時、CI は正式タグと同じバージョンで番号が最大の `vX.Y.0-rcN` を比較します。Git tree が一致し、その RC タグとコミットに対する直近の push で `main.yaml` が成功した場合に公開します。正式タグではテストとイメージビルドを省略します。ローカルでは全タグを取得し、Actions の読み取り権限で `gh` にログインしてから、`script/ci/check_release_tree.sh v1.2.0` のバージョンを公開対象に置き換えて実行してください。

正式版の GitHub Release を作成する前に、その RC の実行から映像の証跡を取得し、RC のコミットと実行 ID を照合して（試行番号は成果物の記録に従うため、RC のリリースジョブだけの再実行でも通ります）再検証します。成果物が欠落している場合や保存期限が切れている場合は公開を停止します。

昇格前に、[リリース候補とパッチ版の検証項目](test/TEST.md#rc-and-patch-release-checks-673)に沿って RC の CI 結果を確認してください。

## テストコマンド

テストイメージ内で Bats のグループを一つだけ実行するには、`bats --filter-tags core /smoke_test/` の `core` に対象のグループ名を指定します。

[GUI テスト用イメージ](../test/gui/Dockerfile)は、このチェックアウトの `gui` イメージに Xvfb を追加します。実行時テストは GLX 対応の Xvfb 上で Cube メニューの操作を実行し、USD ステージに Cube が追加されたことを確認します。[ローカルでの実行手順](test/TEST.md#gui-runtime-428)を参照してください。

hosted core テストの実行前に、カンマ区切りの名前リストを `FORBIDDEN_NAMES` としてエクスポートすると、Git の追跡対象ファイルをスキャンできます。未設定の場合、スキャナーは `SKIPPED` と表示し、テストは続行します。

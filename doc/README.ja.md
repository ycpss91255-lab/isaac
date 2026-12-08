# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

再利用可能な NVIDIA Isaac Sim 6.2.0 のベースリポジトリです。Docker 開発環境は [`ycpss91255-lab/base`](https://github.com/ycpss91255-lab/base)をベースに構築しています。

利用側は本リポジトリを Git サブモジュールとして固定し、[framework/isaac_devkit/](../framework/isaac_devkit/) から共通の Python フレームワークをインポートします。ドライバークラスは `from isaac_devkit.driver import IsaacDriver` でインポートします。[src/](../src/README.md) のドライバースクリプトは、利用側とのフレームワーク契約の対象外です。

シーン生成と articulation drive の既定値には Isaac Sim Core Experimental（`isaacsim.core.experimental`）を使用します。アセットの物理パラメータは sim_asset で設定し、asset_converter が USD に書き込みます。`IsaacDriver` は `isaacsim.SimulationApp` で Kit を起動する。下流のアプリケーションノード（CoreSAM、AGV bring-up）と Noetic 互換用の ROS 1 / ROS 2 bridge は隣接する docker folder に配置。

## 前提条件

- NVIDIA Linux x86_64 ドライバー `595.58.03`（NVIDIA が Isaac Sim 6.2.0 の検証に使用したバージョン）。[公式要件](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（または同等）、VRAM `>= 16 GB`
- Docker + nvidia-container-toolkit
- 約 50 GB の空き領域。実行用イメージは約 21 GB で、20.7 GB の NGC ベースイメージを含みます。各 stage はレイヤーを共有します。BuildKit 用の領域に加え、初回起動後のキャッシュ用に 5–10 GB を確保してください。

NGC イメージ（`nvcr.io/nvidia/isaac-sim:6.2.0.1`、6.2.0 GA ビルド；`:6.2.0` を使わない理由は `Dockerfile` の `BASE_IMAGE` コメント参照）は公開取得可能、`docker login nvcr.io` 不要。

## NVIDIA 公式イメージとの違い

既定の `BASE_IMAGE` は `nvcr.io/nvidia/isaac-sim:6.2.0.1` です。Isaac Sim の Python 実行環境、Newton コンポーネント、ROS 2 bridge 拡張機能は NVIDIA が提供しています。Isaac Lab が必要な場合は別プロジェクトの `isaac_lab` を使用します。この実行イメージでは同梱の NumPy を使い、Isaac Lab や Torch は追加インストールしません。

| 項目 | このプロジェクトでの変更 |
|---|---|
| 実行ユーザーとストレージ（`sys`、`devel`） | 公式イメージの UID/GID は 1234、ホームディレクトリは `/isaac-sim` です。ビルド時に UID/GID をホストに合わせ、マウントしたディレクトリ内でもファイルの所有者を維持します。ホーム、`~/.cache`、`~/.nv` に加え、Kit のデータ、キャッシュ、テスト出力にも書き込めます。 |
| Kit の起動（`devel`） | `/isaac-sim` 配下に `extsUser`、`kit/exts`、`kit/extsPhysics` をあらかじめ作成します。Kit は作業ディレクトリを走査せずに拡張機能のディレクトリを見つけられます。 |
| 実行モード | 公式イメージのエントリーポイントは `runheadless.sh` を実行します。`gui`、`headless`、`stream` の各ステージは起動後に待機し、`just docker exec` でドライバーを起動できます。X11 をマウントするのは `gui` だけです。配信用ドライバーは公式の `isaacsim.exp.full.streaming.kit` を使用し、クライアントに通知するアドレスを `config/host.yaml` から読み取れます。 |
| ドライバーの拡張 | `ISAAC_KIT_EXTRA_ARGS` で Kit に追加の引数を渡せます。`ISAAC_IO_PLUGIN` で指定したプラグインはシミュレーションのタイムライン開始前に読み込まれます。 |
| 開発・テスト環境 | `sys` は `setup.toml` の `APT_MIRROR_UBUNTU` で指定した Ubuntu パッケージミラーを使い、ロケールとタイムゾーンを設定します。`devel-base` で Git、Vim、tmux などを追加します。Compose の `test` サービスがビルドする `devel-test` には pytest、Bats、ShellCheck、Hadolint も含まれます。 |

`devel` とその派生ステージでは、`/usr/local/lib/base/entrypoint.sh` がログ記録を開始し、同じシェルで `script/entrypoint.sh`（イメージ内の `/entrypoint.sh`）を読み込みます。下流プロジェクトはこのフックで watchdog と実行コマンドに必要な環境変数をエクスポートできます。フックが制御を返すと、base のエントリーポイントが watchdog を起動し、指定されたコマンドを実行します。

ドライバーの起動を待っている間は Kit が動作していなくても正常なため、`devel` では Kit ログを参照する公式のヘルスチェックを無効にしています。

実装は [Dockerfile](../Dockerfile)、[ステージ設定](../setup.toml)、[ドライバー](../framework/isaac_devkit/driver.py)を参照してください。

## Quick Start

clone した直後の repo で、まず repo root から次の 2 つの初回手順を実行する：

```bash
./script/checkout_identity.sh isolate   # 初回のみ — この checkout 専用の image tag と compose project を割り当てる
./script/init_isaac_dirs.sh             # 初回のみ — ./script/setup.sh apply を実行し、host 所有の cache ディレクトリ 10 個を作成
```

> cache ディレクトリは、container が mount する **前に** 存在し、自分の所有になっている必要がある。そうでないと docker daemon がそれらを **root** で作成し、Kit が cache を書き込めない。`init_isaac_dirs.sh` がこれらを作成し、pre-run hook が毎回の `just docker run` の前に再実行する。すでに root 所有になっている場合、スクリプトは停止して `chown` による修正方法を表示する。
>
> `just docker run -t <stage>` は `setup.toml` と `setup.local.toml` を統合し、トップレベルと選択したステージのバインドマウントを確認する。マウント元が存在しない場合は、そのパスを表示し、コンテナを起動する前に終了する。`./models` のようなディレクトリなら、リポジトリのルートで `mkdir -p ./models` を実行する。ファイルをマウントする場合は、指定したパスにファイルを配置する。

次に経路を**1 つだけ**選ぶ。各 stage は互いに独立しており、実行する stage だけを build すればよい。headless の経路の前に devel を build する必要は**ない**。

| やりたいこと | Build | Run |
|---|---|---|
| ヘッドレスでシーンを実行する | `just docker build -t headless` | `just docker run -t headless -d`、続いて下の「Headless：Isaac を起動してシーンを実行する」 |
| 開発用の対話 shell | `just docker build`（devel） | `just docker run` |
| WebRTC でシミュレーションを見る | `just docker build -t stream` | `just docker run -t stream -d`、続いて「WebRTC livestream への接続」 |

初回ビルドでは 20.7 GB の NGC ベースイメージをダウンロードします。所要時間はネットワーク速度に依存します。以降のビルドでは stage 間でキャッシュ済みレイヤーを再利用します。

Production stage（両 stage とも起動後は idle — driver スクリプトを exec で実行中の container に送り込む）：

```bash
just docker run -t headless -d                             # pure sim, no streaming (ISAAC_LIVESTREAM=0)
just docker run -t stream -d                               # sim + WebRTC streaming (ISAAC_LIVESTREAM=2)
just docker exec -t stream /isaac-sim/python.sh <script>   # run a driver script
```

> Stage ツリー：`devel-base` -> `devel`（共通層：isaac コードと共通設定）-> `gui` / `stream` / `headless`。X11 を mount するのは `gui` service のみ（`setup.toml` の `["stage:gui"] "gui.mode" = "force"`。トップレベルの `[gui]` は `mode = "off"` なので `devel` と他の stage は mount しない）：`just docker run -t gui`。2 つの stage が [base #215](https://github.com/ycpss91255-lab/base/issues/215) により profile-gated compose service として auto-emit される：`headless`（pure sim、`ISAAC_LIVESTREAM=0`）、`stream`（sim + WebRTC、`ISAAC_LIVESTREAM=2`）。両者とも起動時は `CMD ["sleep","infinity"]` で idle（`runheadless.sh -v` ENTRYPOINT は無い）— container は起動したまま、`just docker exec -t <stage> <cmd>` で driver スクリプト（`/isaac-sim/python.sh <driver.py>`、`ISAAC_LIVESTREAM=2` を読んで stream を有効化）または一回限りの `/usr/local/bin/runheadless-host-config.sh` を送り込む；streaming 起動後は web-viewer が `:5173` で接続する。`just docker run -t <stage> -d` で起動。

### Headless：Isaac を起動してシーンを実行する

まずヘッドレスコンテナを起動します。以降のコマンドは同じコンテナを使います。

```bash
just docker build -t headless
just docker run -t headless -d
```

リポジトリのルートで `just --list --list-submodules` を実行すると、`run scene` の引数と説明を確認できます。

ホストで `just run scene <usd>` を実行し、コンテナ内から読める USD のパスを指定します。相対パスの起点はリポジトリのルート（`~/work`）です。既定のドライバーは USD を開いてタイムラインを再生し、終了するまで更新を続けます。動作を変えるには、`IsaacDriver` のサブクラスを 1 つ定義した Python ファイルを指定します。クラスに `USD` を設定すると、そのパスが優先されます。

```bash
just run scene "models/my robot.usd"
just run scene "models/my robot.usd" --driver "drivers/my driver.py"
```

ROS I/O を使うには、コンテナの環境変数に `ISAAC_IO_PLUGIN=module:function` を設定します。ドライバーは再生前にプラグインを呼び出します。未設定または空の場合、既定のドライバーは ROS モジュールを読み込みません。

D455 のカラー画像と深度画像を RViz で表示するには、ロボットの ROS bring-up に合わせてトピックと固定フレームを設定してください。 [元の設定と引き継ぎ記録](https://github.com/ycpss91255-lab/isaac_ros_io/issues/20)

単体の Python サンプルを実行する場合は、[Isaac Sim 公式サンプル](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/introduction/examples.html#standalone-examples)からヘッドレスで実行できるスクリプトを選び、`path/to/your_scene.py` をコンテナ内のパスに置き換えてください。相対パスの起点はリポジトリのルート（`~/work`）です。

```bash
./script/exec.sh -t headless bash -c \
  'echo $$ > /tmp/isaac-driver.pid; exec /isaac-sim/python.sh path/to/your_scene.py'

just docker stop
```

Kit は session log を host 側の `isaac-sim/kit/logs/Kit/<app>/<version>/kit_<timestamp>.log` に書き込む。最新のものを追うには：

```bash
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"
```

container の `docker logs` には idle の main process（`sleep infinity`）しか出ず、exec で送り込んだスクリプトの出力は表示されない。

> quote された `bash -c '...'` を含むコマンドは `just docker exec` ではなく `./script/exec.sh` を経由する。base v0.42.0 では `just` recipe が引数を再分割するため、quote したコマンドや `>` が host 側で実行されてしまう。base は v0.43.0-rc5（base PR #1298）で修正済みだが、本 repo はまだ v0.42.0 を pin している（#297）。

### 無視してよい起動時の警告

Kit は起動のたびに、実行に影響しない警告をいくつか出力する：

- `OmniHub: ... Hub encountered error. Trying to reconnect to Hub. retry_reason="Hub failed to launch: ..."`、最初の 2 秒で約 40 行。OmniHub は Nucleus asset 用の任意のローカル cache サービスである。その helper（`/usr/local/bin/hub`）は container 内で `Permission denied` で終了するため、Kit は asset を直接読み込む。
- `Extensions config 'extension.toml' doesn't exist '/home/<user>/work/<dir>'`、repo のトップレベルディレクトリごとに 1 行（約 15 行）。これはこの修正より前に build した image で出る：experience ファイルの `extsUser` extension フォルダが image になく、container user もそれを作成できないため、Kit が代わりに作業ディレクトリで extension を探していた。現在の image はこのフォルダを作成する。まだこの警告が出る場合は `just docker build -t <stage>` でその stage を再 build すること。

### driver スクリプトの停止

対話的な `just docker exec` での Ctrl+C はスクリプトに届き、その SIGINT handler が Kit を shutdown する。しかし exec client が TTY でない場合や、client が kill された場合（terminal を閉じた、`timeout`、CI）、signal はスクリプトに届かず、**Kit は container 内で動き続ける**。確実に停止するには、上の例の `echo $$ > /tmp/isaac-driver.pid` のように、スクリプト起動時に PID を記録しておく。その上で、その process の子（`python.sh` が起動した Python）に SIGINT を送る：

```bash
./script/exec.sh -t headless bash -c 'pkill -INT -P "$(cat /tmp/isaac-driver.pid)"'
```

各 container は独立した PID 名前空間を使うため、container 内の `pkill` から見えるのはその container の process だけ。同じ container 内の別の process にもマッチする可能性があるため、素の `pkill -f <script>` は使わないこと。すべてを停止したい場合は、`just docker stop` でこの checkout の container を削除すれば、内部で動いている Kit もまとめて停止する。

### checkout ごとに 1 つの image と 1 つの compose project

以前は同じ host 上のこの repo のすべての checkout が同じ image tag（`<hub>/isaac:<stage>`）と同じ compose project（`<hub>-isaac`）に解決されていた。そのため `just docker build` が別の checkout の build した image を prune し、`just docker stop` / `run` が別の checkout の container を削除していた（上流：[base#1550](https://github.com/ycpss91255-lab/base/issues/1550)、[base#1551](https://github.com/ycpss91255-lab/base/issues/1551)、[base#1552](https://github.com/ycpss91255-lab/base/issues/1552)）。base が修正するまでは：

- `./script/checkout_identity.sh isolate` が `[[image.rules]] rule = "string:isaac-<dir>-<hash>"` (and `[project] name`) を gitignore 済みの `setup.local.toml` に書き込む。image tag・compose project・container 名はすべてこれに従う。`./script/checkout_identity.sh show` でこの checkout の解決結果を表示できる。 `./script/checkout_identity.sh --help` で各サブコマンドと引数を確認できる。
- pre build / run / stop hook は共有名のままでは実行を拒否する。`ISAAC_ALLOW_SHARED_IDENTITY=1` で上書きできる（CI の build ステップが使用）。
- `just docker run` は既存の image を再 build しない（base#1552）。変更を pull したら `just docker run -t <stage>` の前に `just docker build -t <stage>` を実行する。
- ディスク使用量：build する checkout または worktree ごとに独自の image tag（`<hub>/isaac-<dir>-<hash>:<stage>`）を持つ。`docker images` に表示される stage tag あたり約 21 GB は名目上のサイズ。共有レイヤーがあるため、tag を削除して実際に回収できる容量はそれより少ない。checkout ディレクトリを削除しても image は Docker daemon に残る。
- 削除済み checkout の後始末：`./script/checkout_identity.sh show`（ディレクトリ削除前に実行。`.env.generated` が必要）または `docker images` から `isaac-<dir>-<hash>` の名前を確認する。`PROJECT_NAME` を独自に設定すると `<hub>-<slug>` と異なる場合がある。ラベルの出力から削除済み checkout の image を探し、その行の project 名をコピーする。

  ```bash
  SLUG='isaac-<dir>-<hash>'   # 正確な名前。例: "image: <hub>/<SLUG>:<stage>" から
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

削除対象の worktree を確認するには、[software_factory の worktree-tools](https://github.com/ycpss91255-lab/software_factory/tree/agent/worktree-tools) で `scripts/worktree-prune.sh <workspace> --dry-run` を実行します。従来の `just cleanup-merged` とマージ手順の移管状況は[引き継ぎの issue](https://github.com/ycpss91255-lab/software_factory/issues/618)で確認できます。

### 複数 instance の並列実行

この repo は checkout ごとに 1 つの instance を起動する設計を採用し、同じ checkout で複数の instance を管理する独自の仕組みを削除した（[ADR-0019](../src/doc/adr/0019-remove-same-repo-multi-instance.md)）。N 個の instance を実行するには、multi_run からこの repo の `compose.yaml` を使って N 回起動する。設計の詳細は [multi_run#15](https://github.com/ycpss91255-lab/multi_run/issues/15) を参照。

- `-p <name>` で instance ごとに異なる compose project 名を指定する。これで `just docker stop` が停止するのは対象の instance だけになり、起動時に前回の instance を誤って引き継ぐことも防げる。
- 各 instance にはキャッシュとデータを格納する専用の `isaac-sim/` ディレクトリツリーが必要になる。書き込み可能なキャッシュディレクトリを共有すると、実行中の instance の Kit キャッシュが警告なしに破損する。[Cache レイアウト](#cache-レイアウト)を参照。
- headless で並列実行する場合、ポートの上書きは不要。ポートの上書きが必要なのはストリーミング時のみ。

実用上の同時実行数は GPU の空きメモリで決まる。32607 MiB の GPU で実測したところ、実行中の Isaac instance は 1 つあたり約 3.9 GiB を使用し、6～7 個を同時に実行できる。手元の GPU の空きメモリを GiB に換算し、3.9 で割ると目安がわかる。GPU の演算資源は共有するため、各 instance の実行速度は低下する。

## ローカルの USD モデルをマウントする

[sim_asset](https://github.com/ycpss91255-lab/sim_asset) や `asset_converter` の出力先など、USD モデルを格納したディレクトリをマウントします。シーン YAML 内の相対モデルパスは、`MODEL_PATH` に列挙したコンテナ内のディレクトリを左から順に検索して解決します。
シーン YAML は利用側のプロジェクトに置き、`robot.model` には `MODEL_PATH` に含まれるディレクトリを起点としたロボット USD の相対パスを指定してください。

シーン YAML で `environment.ground_plane: true` を指定する場合は、地面の USD ファイルのパスを `environment.ground_overrides.usd_path` に設定してください。例えば、`sim_asset` の `env/room/ground` モデルを変換し、出力した USD のパスを指定できます。パスを省略すると `ValueError` が発生します。従来の `ground_overrides.size` 設定は削除し、寸法はアセット側で指定してください。

USD アセットの検証には Isaac Sim 公式の [Asset Validation](https://docs.isaacsim.omniverse.nvidia.com/latest/robot_setup/asset_validation.html) ツールを使用してください。

1. `setup.local.toml` がある場合は、チェックアウトの識別情報と既存のマウントを残し、サンプルの `environment.env_10` とマウント項目を統合してください。新規作成時は `cp setup.isaac_sample.toml setup.local.toml` を実行します。
2. モデルのマウント設定の `source` を、モデルがあるディレクトリに変更します。どのマシンでもシーンから同じパスを参照できるように、読み取り専用のマウント先は `/home/${USER_NAME}/models/sim_asset` のままにします。モデルのマウントを追加する場合は、対応するコンテナ内のパスをコロン区切りで `MODEL_PATH` に追加します。
3. `just docker run -t headless -d` でコンテナを起動します。

Base はローカル設定を適用するときに `[[volumes]]` のリスト全体を置き換えます。ローカル設定には `setup.toml` のマウントをすべて残し、リポジトリにマウントが追加されたら反映してください。 `just docker run` は、起動前に不足しているマウント元とマウント先の組み合わせを警告し、そのまま起動を続けます。ローカル設定にマウント一覧がなければ、リポジトリの設定が引き継がれます。

## WebRTC livestream への接続

Isaac Sim 6.2.0 は NVCF（`omni.services.livestream.nvcf`）livestream プロトコルを使用。デスクトップ client またはブラウザベースのビューアで接続：

1. [NVIDIA ドキュメント — manual livestream clients](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/manual_livestream_clients.html) から **Isaac Sim WebRTC Streaming Client** をダウンロード。NVIDIA ドキュメントがそこに記載する、お使いの Isaac Sim バージョンに対応した client バージョンを使用してください。
2. `stream` 実行中、client を起動し Server: `<server-ip>` を入力（同一マシン: `localhost`、リモート: server の LAN IP）。**`:8011` などの port サフィックスを付けないこと** — client が signaling / data port を内部で管理しており、port を付けると誤った経路に入って黒画面になります。
3. Connect をクリック。初回 shader compile に 1–3 分かかってから viewport が描画されます。

### Browser-based viewer (omniverse_web_viewer)

[`omniverse_web_viewer`](https://github.com/ycpss91255-lab/omniverse_web_viewer) リポジトリが、サイドカーコンテナとしてブラウザベースの client を提供。post-run hook は、固定バージョンの公開イメージ `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0` がローカルにない場合に取得する。

初回はホスト設定のサンプルをコピーします。既定のループバックアドレスで同じホストのブラウザーから接続できます。別の端末から接続する場合は、`network.public_ip` にクライアントから到達できるアドレスを設定してください。

```bash
cp config/host.yaml.example config/host.yaml

# idle な stream コンテナ + host.yaml + web-viewer を起動。
# post-run hook（base #440）が host.yaml をコピーし viewer を起動する。
just docker run -t stream -d

# Isaac Sim をコンテナに起動 -- 明示的なステップ（run = infra、
# exec = workload）。driver スクリプトを使う場合：
just docker exec -t stream /isaac-sim/python.sh <driver.py>
# ...または driver なしのクイックストリームには livestream wrapper：
#   just docker exec -t stream /usr/local/bin/runheadless-host-config.sh

# Watch Isaac Sim load: Kit's session log on the host (docker logs only
# shows the container's idle main process)
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"

# Chrome -> http://<host-ip>:5173 を開く
# そのまま映像ストリームが起動します（stream-only 自動起動。UI Option 選択画面なし）

# すべて停止（post-stop hook が web-viewer を削除する）
just docker stop
```

`config/host.yaml` は Git の管理対象外のホスト別設定ファイルで、両方のコンテナにマウントされる。web-viewer のエントリーポイントは `network.public_ip` を `SIGNALING_SERVER` に設定する。Isaac 側では `runheadless-host-config.sh` が Kit 引数 `--/exts/omni.kit.livestream.app/primaryStream/publicIp` にこのアドレスを渡す。`ISAAC_LIVESTREAM` が `1` または `2` の場合、Python の `IsaacDriver` もこの引数を設定する。ドライバーでは `PUBLIC_IP` がファイルの値より優先され、`ISAAC_KIT_EXTRA_ARGS` で明示したアドレスが最優先となる。

`SimulationApp(config)` を使うスクリプトでは、`ISAAC_LIVESTREAM=1` または `2` を指定すると `parse_livestream_env` がヘッドレスで WebRTC 拡張を有効にします。`IsaacDriver` はどちらの値でも NVIDIA 同梱のストリーミング experience を読み込みます。
ドライバーが `PUBLIC_IP` を使用する場合、値に `[A-Za-z0-9.-]` 以外の文字が含まれていると `ValueError` が発生する。

`config/host.yaml` の `livestream.ui` でメニュー、パネル、Stage ツリーも配信できます。次の例では四つのポートも指定しています。ストリームコンテナの起動前に必要な項目だけをコピーしてください。

```yaml
livestream:
  ui: ui
  ports:
    signal: 49200
    media: 48000
    serve: 5174
    api: 8222
```

ポートには 1 ～ 65535 の整数を指定します。省略時は WebRTC シグナリング（`signal`）が 49100、ブラウザービューアー（`serve`）が 5173 を使います。メディアポート（`media`）は SDP でネゴシエートし、HTTP API ポート（`api`）は Kit の既定値を使います。

`ui` を省略するか `scene` を指定すると、シーンだけを配信します。配信用の起動スクリプト（`runheadless-host-config.sh`）は Kit を直接起動し、`scene` では `--/app/window/hideUi=true` を、`ui` では `--/app/window/hideUi=false` を渡します。Python の `SimulationApp` ドライバーは、設定キー `hide_ui` を `scene` では `True` に、`ui` では `False` に設定します。 [NVIDIA SimulationApp 設定リファレンス](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/py/source/extensions/isaacsim.simulation_app/docs/index.html#isaacsim.simulation_app.SimulationApp.DEFAULT_LAUNCHER_CONFIG)

Newton を使うには、ストリームコンテナの起動前に `config/host.yaml` のトップレベルに `physics_engine` を設定します（`livestream:` の下に置くと無視されます）。

```yaml
physics_engine: newton
```

この設定を省略するか `physx` を指定すると、PhysX を使います。`newton` を指定すると、Kit 拡張機能 `isaacsim.physics.newton` も有効になります。
ヘッドレスコンテナを使う場合やスクリプトを直接実行する場合は配信用の post-run フックが実行されないため、実行環境で環境変数 `ISAAC_PHYSICS_ENGINE` を `physx` または `newton` に設定してください。

[両エンジンの GPU テスト](test/TEST.md#same-usd-on-physx-and-newton-420)を実行すると、同じ NVIDIA Cartpole USD でシミュレーション時間 10 秒間の関節の動きを検証できます。各エンジンのテストは、その回の計測結果を `[REFERENCE_PHYSICS]` 付きの JSON として 1 件ずつ出力します。

別のバージョンを使うには、`just docker run -t stream -d` の実行時に、環境変数または `.env` で `OWV_IMAGE=ghcr.io/ycpss91255-lab/omniverse_web_viewer:<tag>` を設定する。

要件：Chrome または Chromium（Firefox 非互換）。稼働中の Isaac Sim ごとに 1 つのインタラクティブ client のみ接続可能。

注意：

- streaming kit app は `8011`（NVCF signaling、FastAPI/uvicorn）、`49100`（self-host WebRTC）、`8211`（kit API / streaming viewer）を同時に listen。WebRTC Streaming Client が正しい方を選ぶので **port を書かないこと**
- **同時に 1 つの client のみ接続可能**（NVIDIA 制限）。2 つ目の接続は拒否されます
- `setup.toml` の `[network]` で `mode = "host"` が設定済みのため、コンテナ内の listen port = host の port。Host ファイアウォールで `8011/tcp` と `49100/tcp` を許可（`sudo ufw allow 8011/tcp && sudo ufw allow 49100/tcp`）
- `setup.toml` の `[deploy]` では `gpu_capabilities = "all"` により `video` が有効 — なければ nvidia-container-runtime が NVENC libs（`libnvidia-encode.so` / `libnvcuvid.so`）を mount せず、server 接続成功でも encode できない → 黒画面。
- Server 側で listener を確認：`ss -tln | grep -E ':8011|:49100'` で 2 つの `LISTEN` が見えるはず

## ドライバー設定

`IsaacDriver` が起動時に既定で有効にする拡張は `isaacsim.core.nodes` のみ。ROS 2 を利用する場合は、外部プラグインの `module:function` を `ISAAC_IO_PLUGIN` に指定し、必要な Kit 拡張を `ISAAC_KIT_EXTRA_ARGS` で有効にする。センサーは sim_asset の TOML で定義する。asset_converter がロボットや物体の USD に書き込み、シーンがその USD を読み込む。

ドライバーが `build_scene` で YAML からシーンを構築する場合は、`robot` または `objects` の各項目の `variant` で USD のバリアントセット名と選択肢の対応を指定します。例えば Robotiq 2F-85 グリッパーで `variant: {Physics: Physx_Loop}` と書くと、アセットの参照時に `Physx_Loop` が選択されます。セットまたは選択肢が USD に定義されていない場合、`build_scene` は `ValueError` を送出し、prim パス、YAML キー、利用可能な選択肢を示します。

### 追加の Kit 引数（`ISAAC_KIT_EXTRA_ARGS`）

`IsaacDriver.run` は `ISAAC_KIT_EXTRA_ARGS` を読み、空白で分割して Kit 起動時の既存引数（組み込みの boot 引数）の後ろに追加する。未設定、空文字列、空白のみの場合は動作が変わらない。この変数を読むのは `IsaacDriver` だけで、`src/script/` 配下のスクリプトは非対応。

```bash
export ISAAC_KIT_EXTRA_ARGS='--/app/isaac_test/marker=1'
/isaac-sim/python.sh my_driver.py
# または 1 行で：
ISAAC_KIT_EXTRA_ARGS='--/app/isaac_test/marker=1' /isaac-sim/python.sh my_driver.py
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

### 起動プラグイン（`ISAAC_IO_PLUGIN`）

`IsaacDriver.run` は `ISAAC_IO_PLUGIN`（`module:function`）を読む。stage の構築後、timeline の play 前に、その module を import し `function(stage, robot_prim, config)` を 1 回呼ぶ。`config` は opaque な dict（現在は `usd_path` と、stage の default prim パスである `robot_prim`）。未設定または空文字列なら何も呼ばず、ROS モジュールも import しない。形式の誤り、module を import できない、function が見つからない場合は、それぞれ原因を示して起動時に失敗する。対応するのは `IsaacDriver.run` だけで、`src/script/` 配下のスクリプトは非対応。

```bash
export ISAAC_IO_PLUGIN='my_pkg.io:setup_io'
/isaac-sim/python.sh my_driver.py
# 1 行で書く場合：
ISAAC_IO_PLUGIN='my_pkg.io:setup_io' /isaac-sim/python.sh my_driver.py
```

ベースリポジトリから ROS 2 アプリのテンプレートを削除しました。以前の Python と C++ のパッケージおよび移管の検討状況は[下流の Issue](https://github.com/ycpss91255-lab/isaac_ros_io/issues/18)を参照してください。

### Python 出力 API（isaac#365）

`isaac_devkit.output.setup_output` は常に ROS を介さずにシミュレーションデータを Python コールバックへ渡します。出力方式を選ぶために環境変数を読み取ることはありません。種別：`rgb`（uint8 `(H, W, 3)`）、`depth`（float32 `(H, W)`）、`joint_state`（`names` / `positions` / `velocities` / `efforts`）、`imu`（`lin_acc` / `ang_vel` / `orientation`、順序 `w, x, y, z`）、`lidar_3d`（C 連続の float32 `(N, 3)` 配列。各行はメートル単位の XYZ 座標）、`lidar_2d`（`ranges` は距離［メートル］、`angles` は角度［ラジアン］。どちらも長さ N の float32 ベクトルで、USD の LiDAR 設定に基づく固定グリッドを方位角の昇順に並べる。未検出のビンには `-1`、同じビンに複数の反射がある場合は最後の GMO の距離を格納する）。コンシューマが登録された種別だけ GPU から CPU へコピーします。ROS 出力は `isaac_ros_io` が `ISAAC_IO_PLUGIN` を通じて提供します（ADR-0025 は新しい決定に置き換えられました）。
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

1 ステップあたりのコストの測定方法と再現手順は、[OutputHub ベンチマークの引き継ぎ記録](https://github.com/ycpss91255-lab/isaac_physics_test/issues/37)を参照してください。

## Cache レイアウト

すべての Isaac Sim runtime state は host 側の `${WS_PATH}/isaac-sim/` に永続化される。`WS_PATH` は repo root に解決されるため、checkout 内の `isaac-sim/` がこれに当たる。gitignore 済みで、`.dockerignore` により docker build context からも除外されている：

| Host | Container | 用途 |
|------|-----------|------|
| `isaac-sim/kit/cache` | `/isaac-sim/kit/cache` | Kit framework cache |
| `isaac-sim/kit/data` | `/isaac-sim/kit/data` | Kit app data（`user.config.json`、pipapi envs）|
| `isaac-sim/kit/logs` | `/isaac-sim/kit/logs` | Kit app logs |
| `isaac-sim/ov/cache` | `/home/${USER_NAME}/.cache/ov` | Omniverse cache（主に shader build 成果物）|
| `isaac-sim/ov/data` | `/home/${USER_NAME}/.local/share/ov/data` | Omniverse data |
| `isaac-sim/ov/logs` | `/home/${USER_NAME}/.nvidia-omniverse/logs` | Omniverse logs |
| `isaac-sim/pip` | `/home/${USER_NAME}/.cache/pip` | pip cache |
| `isaac-sim/nvidia/glcache` | `/home/${USER_NAME}/.cache/nvidia/GLCache` | GL shader cache |
| `isaac-sim/nvidia/computecache` | `/home/${USER_NAME}/.nv/ComputeCache` | CUDA compute cache |
| `isaac-sim/documents` | `/home/${USER_NAME}/Documents` | User Documents（USD scenes 等）|

セルフホスト GPU CI では、ジョブごとに Kit と CUDA 計算キャッシュのコピーをマウントします。キャッシュのコピー元は `${ISAAC_CI_CACHE_ROOT:-$HOME/isaac-ci-cache}/<key>/seed` です。キーには Dockerfile の `BASE_IMAGE` タグ（`ISAAC_CI_CACHE_KEY` で上書き可能）と NVIDIA ドライバーのバージョンを使います。ドライバーのバージョンを取得できない場合は `nodriver` を使います。

通常のジョブは同じ階層の `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>` にシードをコピーします。成功時にロックを取得してシードを置き換え、失敗時やキャンセル時にはコピーを破棄します。リリースタグ、手動実行の **final_acceptance**、または `ISAAC_CI_COLD_CACHE=1` を指定した場合は空のキャッシュで開始し、終了時に破棄します。ランナーは 1 日を過ぎた未使用の実行ディレクトリを削除し、最近使った 2 つのキーを保持します。

RC タグ（`vX.Y.Z-rcN`）またはパッチタグ（`vX.Y.Z`、Z > 0）を push すると、全 CI グループが実行され、GPU ジョブに `ISAAC_CI_COLD_CACHE=1` が渡されます。公開には `stream-visual-e2e` を含む `gate` の全ジョブの成功が必要です。結果の欠落やスキップがあれば公開を停止します。

2026-05-21 以前の layout（`cache/{kit,ov,pip,glcache,computecache}`、flat `logs/`、flat `data/`）はアップグレード後の初回 `./script/init_isaac_dirs.sh` 実行で新しい namespaced path に自動 migrate されます（issue #21 fix-A）。既存の shader / pip / compute cache は mv で保持されます。

Kit は `isaac-sim/documents/Kit/shared/screenshots` がまだ存在しない場合、mode 000 で作成する。`init_isaac_dirs.sh` はこれを 0755 で事前作成し、mode 000 になっているものは修復する。

container は health status を報告しない（`HEALTHCHECK NONE`）。NGC base image の check は Kit log を `App is loaded` で grep するが、これらの container は設計上 Kit なしで idle するため、すべて `unhealthy` と判定されていた。

初回 headless 起動時は shader compile に 1–3 分かかります；以降は cache hit で `< 30 秒` 起動。

## コンテナ User

コンテナは host UID と整合した非 root ユーザーで実行（`USER_NAME` は `.env` から読み取り、デフォルト UID 1000）。このユーザーは base イメージの公式アカウント（`USER` から検出、固定値なし）の group に数値 gid で追加され、`/isaac-sim/*`（mode `0750`）が読み取り可能。MJCF インポーターとその UI の `data` ディレクトリ、およびインポーターの `data/mjcf` にはこのグループの書き込み権限があり、UI は入力 XML と同じ場所に USD を出力できる。`/home/${USER_NAME}/work`（host 側 `${WS_PATH}` に mount）経由で書いたファイルは host 側 owner を保持、`chown` 不要。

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

`ACCEPT_EULA=Y` と `PRIVACY_CONSENT=Y` は `setup.toml [environment]` 経由で注入。注意：Isaac Sim 6.x は privacy consent を `OMNI_ENV_PRIVACY_CONSENT` から読む（この名前は 5.1 で採用され、5.1 より前の版とは異なる）；現在設定している `PRIVACY_CONSENT=Y` は無害だが実際には作用しません。telemetry opt-in したい場合は正しい変数名を設定してください。

## Smoke Tests

`./script/test --changed` はローカルの lint と変更に対応する hosted pytest のグループを実行します。docs は毎回実行します。`./script/test --all` は hosted テストをすべて実行します。変更範囲は `HEAD` と `origin/main` の共通祖先から作業ツリーまでで、無視対象外の新規パスも含みます。基準は `ISAAC_TEST_BASE` で変更できます。どちらも Docker が必要です。

クローンごとに `git config --local core.hooksPath .githooks` を一度実行すると pre-push が有効になります。フックは送信する各ブランチのコミットを一時 worktree で検査します。既存ブランチではリモート側の先端、新規ブランチでは `<remote>/main` を基準とし、どちらも `ISAAC_TEST_BASE` で上書きできます。lint またはテストに失敗すると push は中止されます。

詳細は [doc/test/TEST.md](test/TEST.md) を参照。

CI を手動で実行する際は、`groups` に `gui,stream` のようにグループ名をカンマで区切って指定できます。`docs` グループは自動的に追加されます。

すべてのテストはちょうど 1 つの範囲グループ（`core`、`gui`、`stream`、`headless`、`docs`）に属します。pytest モジュールは `pytestmark = pytest.mark.<グループ>`（1 グループだけ実行するには `pytest -m <グループ>`）、bats spec は `# bats file_tags=<グループ>` を書きます。グループのないテストは収集時に失敗します。`test/pytest-baseline.txt` にはグループごとの下限があります。件数は TEST.md のグループ表を参照。

テストイメージ内で Bats のグループを一つだけ実行するには、`bats --filter-tags core /smoke_test/` の `core` に対象のグループ名を指定します。

GUI の実行時テストは Docker 内で GLX 対応の Xvfb を起動し、Cube メニューのアクションを実行し、 USD ステージに追加されたことを確認します。[ローカルでの実行手順](test/TEST.md#gui-runtime-428)を参照してください。

GUI を変更した PR には、シーンを読み込んだ画面のスクリーンショットまたは録画を添付し、実行コマンド、GPU 型番、ドライバーのバージョンを記載してください。詳しくは[貢献ガイド](../CONTRIBUTING.md)を参照してください。

GPU ジョブ `stream-smoke` はクライアントを接続し、ストリームが動作し続けることを確認します。`stream-visual-e2e` は、赤いテスト用キューブが映ったフレームを Chromium が継続して受信できることを確認します。

`core-gpu-pythontests-asset` ジョブは Isaac Sim 公式の `asset` と `deprecated` の Python テストを順に実行し、両方の JUnit レポートを `official-tests-pythontests-asset` アーティファクトに保存します。

Python テストのグループごとの実行時間の上限は、既定で `asset` 900 秒、`deprecated` 300 秒、`core` 2700 秒、`sensors` 4500 秒です。各ジョブでは、グループごとの上限の合計にビルドとクリーンアップ用の 600 秒を加えた時間が、ステップの制限時間（asset と deprecated は合わせて 30 分、core は 80 分、sensors は 90 分）に収まる必要があります。`BUCKET_TIMEOUT_SECONDS` を設定すると、すべてのグループに同じ秒数を指定できます。タイムアウトすると、ジョブは該当するコンテナを削除し、失敗を記録してから残りのグループを実行します。

core の変更範囲に応じて起動する `core-official-nativepython` ジョブは、NVIDIA 公式の standalone Python テスト一式と livestream、hello_world のサンプルを実行します。各ケースの出力は実行中に CI ログで確認できます。テスト一式の各ケースは既定で 1500 秒、実行ステップは 55 分、ジョブ全体は 60 分でタイムアウトします。ローカル実行手順と成果物は [TEST.md](test/TEST.md#official-isaac-sim-standalone-tests-437) を参照してください。

Workflow と job の命名規則は [doc/workflow-naming.md](workflow-naming.md) を参照。`script/ci/lint_workflow_names.py` が検査します。

## Python テストツールキット（devel-test ステージ）

`devel-test` ステージには `pytest`、`pyyaml`、`pytest-cov` が Isaac Sim 同梱の Python（`/isaac-sim/python.sh`）にインストールされており、consumer repos がコンテナ内で Python unit / integration test を実行できる。runtime `devel` ステージにはこれらの依存を入れないため、軽量なまま — テストツールのサイズコストは `devel-test` だけで負担する。

使い方：

```bash
just docker build -t test                                                 # devel-test ステージをビルド (compose service `test`)
just docker run -t test -- /isaac-sim/python.sh -m pytest test/unit/
just docker run -t test -- /isaac-sim/python.sh -m pytest --cov=<pkg> test/
```

ホストのリポジトリルートで `./test/assert_pytest_baseline.sh` を実行すると、Docker 内で `framework/pyproject.toml` の除外設定を使って `isaac_devkit` のカバレッジを測定できます。

hosted core テストの実行前に、カンマ区切りの名前リストを `FORBIDDEN_NAMES` としてエクスポートすると、Git の追跡対象ファイルをスキャンできます。未設定の場合、スキャナーは `SKIPPED` と表示し、テストは続行します。

システムの `python3` ではこれらのパッケージはインストールできない（Isaac base image の PEP 668 が `pip` をブロック）— 必ず `/isaac-sim/python.sh -m pytest ...` を使い、`pytest ...` は使わない。

GPU integration test（Isaac Sim の実起動が必要なもの、例: ヘッドレスでのカメラ prim のテスト、#127）は `test` compose service で実行する。この service の NVIDIA GPU reservation は `setup.toml` の `["stage:devel-test"]` override（`"deploy.gpu_mode" = "force"`、base #493）に由来する:

```bash
just docker run -t test -- /isaac-sim/python.sh -m pytest \
    test/integration/pytest/test_camera_headless.py
```

CI の `core-gpu-pythontests-core` と `core-gpu-pythontests-sensors` ジョブは、Isaac Sim 公式の `core` と `sensors` の Python テストを並行して実行する。実行条件、成果物、既知の例外は[テストガイド](test/TEST.md#official-isaac-sim-python-buckets-438-440)を参照。

`test/integration/` を指定すると、GPU 統合テストと [ROS 非依存の検証](../test/integration/no_ros/README.md) の両方を実行できます。

`./test/assert_pytest_baseline.sh --gpu` は GPU の JUnit レポートを単独で検証します。収集件数が `GPU_INTEGRATION_BASELINE` 以上で、少なくとも 1 件が合格し、失敗とエラーがいずれも 0 件であることが条件です。

ヘッドレスカメラのテストでは、stdout の `[BOOT OK]`、`[CAMERA PRIM]`、`[EXIT CLEAN]` を確認する。ドライバーは正常終了時に終了コード 0 で Kit を閉じる。ライフサイクル中に例外が発生した場合は、トレースバックを表示し、出力をフラッシュしてから終了コード 1 で Kit を閉じる。詳細は [doc/test/TEST.md](test/TEST.md) を参照。

## リリース候補から正式版を公開する

メジャーまたはマイナーバージョン（`vX.Y.0`）の公開時、CI は正式タグと同じバージョンで番号が最大の `vX.Y.0-rcN` を比較します。Git tree が一致し、その RC タグとコミットに対する直近の push で `main.yaml` が成功した場合に公開します。正式タグではテストとイメージビルドを省略します。ローカルでは全タグを取得し、Actions の読み取り権限で `gh` にログインしてから、`script/ci/check_release_tree.sh v1.2.0` のバージョンを公開対象に置き換えて実行してください。

昇格前に、[リリース候補とパッチ版の検証項目](test/TEST.md#rc-and-patch-release-checks-673)に沿って RC の CI 結果を確認してください。

バージョン更新 bot に必要な権限と GPU ワークフローの更新手順は、[貢献ガイド](../CONTRIBUTING.md#維護-ci)を参照してください。

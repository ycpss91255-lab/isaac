# IsaacDriver Base Class: Lifecycle-Only Pattern

目前的 [IsaacDriver](../../framework/isaac_devkit/driver.py) 以 `USD` 開啟場景，並提供 `setup(stage)`、`main()`、`shutdown()`。下文的 Isaac Lab 啟動方案已由 [ADR-0026](0026-drop-isaac-lab-dependency.md) 取代。

4 個 driver script 共享 ~60 行 boilerplate（SimulationApp init、signal handler、stage open、scene defaults、shutdown）。隨著 Docker stage 整合（ycpss91255-lab/isaac#28）引入 `ISAAC_LIVESTREAM` env var，需要一個共用入口讀取該 env var 並配置 `SimulationApp`。直接在 4 個 driver 各自 patch 是 copy-paste — 應該抽 base class。

**Decision**: 採 **Lifecycle-Only Pattern**（Pattern B）— base class 管 init/shutdown lifecycle，subclass 完全控制 main loop。

## Considered Options

- **(a) Template Method (Pattern A)** — base class 擁有 main loop，subclass override `tick()` hook，base class 每 tick 呼叫 `tick()` → `app.update()`
- **(b) Lifecycle-Only (Pattern B)** (**選此**) — base class 管 init（SimulationApp、signal、stage open、scene defaults、timeline）和 shutdown（`app.close()`），subclass override `main()` 完全控制 loop body

## Why (b)

業界調查：Isaac 生態系一致用 Pattern B。

| Framework | Pattern | Loop 誰控制 |
|---|---|---|
| IsaacLab `AppLauncher` | B | User 寫 `while app.is_running(): sim.step()` |
| Isaac Sim standalone examples | B | User 寫 `while app.is_running(): app.update()` |
| Gymnasium `Env` | B | User 寫 training loop |
| PyBullet | B | User 寫 physics loop |
| ROS 2 LifecycleNode | A | Framework executor 控制（有自己的 runtime） |
| Unity ML-Agents | A | Unity engine 控制（有自己的 runtime） |

Pattern A 適合有自己 runtime engine 的框架（ROS 2 executor、Unity engine）。Isaac Sim 沒有 — Kit 的 `app.update()` 是被動呼叫，不是 framework-driven event loop。

實際問題：4 個 driver 有兩種 update 模式（`app.update()` vs `world.step(render=True)`），Pattern A 的 base class 無法統一呼叫哪個 — 要嘛加 flag 區分，要嘛 subclass 繞過 base class 的 tick 順序。Pattern B 直接把 loop 交給 subclass，沒有這個問題。

## Key Sub-Decisions

### rclpy signal handler（原決策，已由 isaac#276 取代）

Isaac Sim 5.1 的 3-way signal handler 衝突（Kit handler + driver handler + rclpy handler）會導致 segfault。當時的 base class 提供 `init_rclpy()` 讓 subclass 在 `setup()` 中顯式呼叫，而非 `use_rclpy = True` auto-flag。理由：subclass 控制 init 時機（先 `init_rclpy()` 才能 `Node()`），顯式呼叫比隱式 flag 清楚。isaac#276 已將 ROS 初始化移交給外部插件，目前由 `io.plugin` 指定。

### USD 路徑: repo-relative（不是絕對 hardcode）

現有 3/4 driver hardcode 容器內的模型絕對路徑，綁死容器 mount 點。改為 subclass 設 repo-relative path（如 `"model/usd/robot/camera_bot/camera_bot.usda"`），base class 從 `__file__` 推算 repo root 後 resolve。

### Scene defaults（原決策）

當時 3/4 的 driver 在開啟 stage 後補建 SunLight 與 GroundPlane，因此原決策將兩者列為 base class 的預設行為。現行 `IsaacDriver._ensure_scene_defaults` 會在 `/World/light` 與 `/World/SunLight` 都不存在時補建 SunLight。`IsaacDriver.ground` 預設為 `False`，執行場景時須加上 `--ground` 才會補建地面。

### 模組位置: `script/isaac_driver.py`（flat）

> 現行模組位於 [`framework/isaac_devkit/driver.py`](../../framework/isaac_devkit/driver.py)。

跟現有 `camera_setup.py` 同級。當 `script/` 下 helper 超過 2 個時重構為 `script/lib/` 子目錄。

## Consequences

- 新 driver 只需 class + `USD` + `setup()` + `main()` 起步，不再複製 60 行 boilerplate
- 原實作由 `create_sim_app()` 讀取 `ISAAC_LIVESTREAM`。現行 `parse_livestream_simulation_app` 依 `ISAAC_STAGE=stream` 選用串流設定，再由 `IsaacDriver._run_with_settings` 建立 `SimulationApp`。
- Signal handling / stage open / shutdown 的 bug fix 只改一處
- `main()` 提供預設實作（simple `app.update()` loop），但預期多數 driver 會 override

## Cross-references

- **ycpss91255-lab/isaac#28**: Docker stage 整合（headless / headless-stream），`ISAAC_LIVESTREAM` env var 來源
- **ycpss91255-lab/isaac#23**: 實作 issue
- **ADR-0007**: 原實作的 `create_sim_app()` 在 `ISAAC_LIVESTREAM=2` 時選用自訂 Kit experience `isaacsim.exp.base.python.streaming.kit`。該 experience 已由 [isaac#484](https://github.com/ycpss91255-lab/isaac/issues/484) 取代。
- 物理實驗儲存庫保存 L2/L3 的驗證紀錄。

## Editorial note (2026-06-11)

Incidental application-specific example names in this ADR were replaced with generic wording (camera-bot example) as part of the base-repo convergence (ADR-0017, #128). At the time, ADR-0017 section 9 specified `SCENE` in place of `USD`. The [current driver](../../framework/isaac_devkit/driver.py) opens the stage specified by `USD`.

## Amendment: realized on Isaac Lab AppLauncher + SimulationContext (ADR-0018, 2026-06-15)

> [ADR-0026](0026-drop-isaac-lab-dependency.md) supersedes the Isaac Lab implementation described in this amendment. The current [`IsaacDriver`](../../framework/isaac_devkit/driver.py) starts Isaac Sim directly.

This ADR chose the lifecycle-only pattern (base class owns init/shutdown, subclass owns the main loop) and pointed at Isaac Lab's `AppLauncher` and the Isaac Sim standalone examples as the industry precedent for it. ADR-0018 (the Isaac Lab spawn-backend re-base) now *realizes* the driver on those very primitives instead of merely aligning with them: `IsaacDriver` launches the app via Isaac Lab `AppLauncher` (using its `app`) rather than constructing a raw `SimulationApp`, and runs the loop via `SimulationContext` (`sim.step()`). The `ISAAC_LIVESTREAM` (0/1/2) selection described above maps directly onto `AppLauncher`'s `HEADLESS` / `LIVESTREAM={1,2}` env vars (CLI args override), so `create_sim_app` becomes "set these env/args and hand back `AppLauncher(...).app`"; `enable_cameras` must be set so cameras render under headless (watch the known headless+enable_cameras item, Isaac Lab issue #3250).

The lifecycle-only pattern itself is **unchanged**: the `setup` / `main` / `shutdown` hooks are kept as a thin wrapper over `AppLauncher` + `SimulationContext`, so everything decided here (subclass owns the loop, repo-relative scene paths, opt-out scene defaults) still stands. Only the underlying primitive moves from `SimulationApp` to `AppLauncher` + `SimulationContext` — which also makes the later move to Isaac Lab `InteractiveScene` cheap. See ADR-0018 (decision 8) and ADR-0017 section 9, whose driver-lifecycle first line changes accordingly from `SimulationApp(parse_livestream_env(...))` to `AppLauncher(...).app` + `SimulationContext`.

# isaac#811 實測證據

PR：`just run scene` 接受 https 等遠端 USD 網址。本 branch 只放證據，不併入 main。

- Isaac Sim 6.2.0.1（headless stage）、RTX 5090、2026-12-10
- 場景：`https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd`，加 `--ground`（地面與三個箱子障礙）

## 指令

```bash
just docker run -t headless -d
just run scene <上述網址> --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
just run scene <上述網址> --ground --driver evidence-tools/capture_driver.py
```

第一行輸出的數據存在 `outputs.txt`。第二行用 `evidence-tools/capture_driver.py` 記錄 front_hawk 左相機的 RGB 與 depth（5 秒、約 60 fps、301 幀）與 XT_32 3D lidar，再用 `evidence-tools/render.py` 在一次性容器內畫成圖，MP4 以 ffmpeg（libx264）轉出。

## 檔案

| 檔案 | 內容 |
|---|---|
| `outputs.txt` | `[isaac_driver] scene` 行與各輸出的 JSON 摘要 |
| `rgb.png` / `rgb.gif` / `rgb.mp4` | 機器人 front_hawk 左相機畫面（機器人靜止，所以畫面變化小） |
| `depth.png` | 同一相機的 distance_to_image_plane（公尺） |
| `lidar_top.png` / `lidar_scan.xyz` | XT_32 一圈點雲的俯視圖與原始座標 |

## 注意

- Nova Carter 沒有 depth 相機，`--outputs depth` 印「無此輸出」；`depth.png` 是在相機 prim 上另掛 distance_to_image_plane annotator 取得。
- `--ground` 的地面是無材質平面，擷取時為降低過曝將 `/rtx/post/tonemap/filmIso` 設 20 並開啟 histogram 自動曝光，地面仍偏白。

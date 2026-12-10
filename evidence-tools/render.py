"""Render evidence images from capture.npz (run in a throwaway container)."""
import sys
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image

src = Path(sys.argv[1])
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
d = np.load(src / "capture.npz", allow_pickle=True)
rgb, depth = d["rgb"], d["depth"]
print("rgb", rgb.shape, rgb.dtype, rgb.mean(), "depth", depth.shape, np.nanmin(depth), np.nanmax(depth[np.isfinite(depth)]))
rgb = rgb[..., :3].astype(np.uint8)

Image.fromarray(rgb[len(rgb) // 2]).save(out / "rgb.png")
step = max(1, len(rgb) // 40)
frames = [Image.fromarray(f).resize((480, 360)) for f in rgb[::step]]
frames[0].save(out / "rgb.gif", save_all=True, append_images=frames[1:], duration=int(1000 * step / 60), loop=0, optimize=True)

import cv2
vw = None
for code in ("avc1", "H264", "mp4v"):
    vw = cv2.VideoWriter(str(out / "rgb.mp4"), cv2.VideoWriter_fourcc(*code), 30, (640, 480))
    if vw.isOpened():
        print("codec", code)
        break
for f in rgb[::2]:
    vw.write(cv2.cvtColor(f, cv2.COLOR_RGB2BGR))
vw.release()

z = depth[len(depth) // 2].squeeze().astype(np.float32)
z = np.where(np.isfinite(z), z, np.nan)
fig, ax = plt.subplots(figsize=(6.4, 4.8), dpi=100)
im = ax.imshow(z, cmap="turbo", vmin=0, vmax=np.nanpercentile(z, 98))
ax.set_title("depth (distance_to_image_plane, m)")
ax.axis("off")
fig.colorbar(im, ax=ax, fraction=0.046)
fig.savefig(out / "depth.png", bbox_inches="tight")
plt.close(fig)

scans = [np.asarray(s, dtype=np.float32) for s in d["lidar"] if np.asarray(s).size]
pts = scans[len(scans) // 2]
r = np.hypot(pts[:, 0], pts[:, 1])
fig, ax = plt.subplots(figsize=(6, 6), dpi=100)
sc = ax.scatter(pts[:, 0], pts[:, 1], c=pts[:, 2], s=1.5, cmap="viridis")
ax.plot([0], [0], "r^", markersize=10)
ax.set_aspect("equal")
ax.set_xlabel("x (m, sensor frame)")
ax.set_ylabel("y (m, sensor frame)")
ax.set_title(f"XT_32 lidar top view ({len(pts)} points)")
fig.colorbar(sc, ax=ax, label="z (m)", fraction=0.046)
fig.savefig(out / "lidar_top.png", bbox_inches="tight")
np.savetxt(out / "lidar_scan.xyz", pts, fmt="%.4f")
print("lidar pts", pts.shape, "r max", r.max())

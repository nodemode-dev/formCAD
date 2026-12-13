import hashlib
import os

import numpy as np

MAX_BYTES = 64 * 1024 * 1024
SIZE = 512


def _load(path: str) -> np.ndarray:
    from app.doc import underlays

    ext = os.path.splitext(path)[1].lower()
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("A photo is at most 64 MB.")
    if ext == ".png":
        with open(path, "rb") as fh:
            return underlays.decode_png(fh.read())
    if ext in (".jpg", ".jpeg"):
        return underlays.decode_jpeg(path)
    raise ValueError("A material photo is a PNG or JPEG file.")


def _resize(a: np.ndarray, n: int) -> np.ndarray:
    h, w = a.shape[:2]
    ys = (np.arange(n) + 0.5) * h / n
    xs = (np.arange(n) + 0.5) * w / n
    y0 = np.clip(np.floor(ys - 0.5).astype(int), 0, h - 1)
    x0 = np.clip(np.floor(xs - 0.5).astype(int), 0, w - 1)
    y1, x1 = np.clip(y0 + 1, 0, h - 1), np.clip(x0 + 1, 0, w - 1)
    fy = np.clip(ys - 0.5 - y0, 0, 1)[:, None, None]
    fx = np.clip(xs - 0.5 - x0, 0, 1)[None, :, None]
    a = a.astype(np.float32)
    top = a[y0][:, x0] * (1 - fx) + a[y0][:, x1] * fx
    bot = a[y1][:, x0] * (1 - fx) + a[y1][:, x1] * fx
    return top * (1 - fy) + bot * fy


def tileable(rgb: np.ndarray, blend: float = 0.25) -> np.ndarray:
    n = rgb.shape[0]
    shifted = np.roll(np.roll(rgb, n // 2, axis=0), n // 2, axis=1)
    k = max(2, int(n * blend))
    r = np.minimum(np.arange(n), n - 1 - np.arange(n)).astype(np.float32)
    w1 = np.clip(r / k, 0.0, 1.0)
    w = np.minimum(w1[:, None], w1[None, :])[:, :, None]
    return rgb * w + shifted * (1.0 - w)


def seam(img: np.ndarray) -> float:
    a = img.astype(np.float32)
    return float((np.abs(a[0] - a[-1]).mean() + np.abs(a[:, 0] - a[:, -1]).mean()) / 2.0)


def make(path: str, out_dir: str, name: str = "") -> dict:
    from app.review.pages import png

    src = _load(path)
    h, w = src.shape[:2]
    s = min(h, w)
    crop = src[(h - s) // 2:(h - s) // 2 + s, (w - s) // 2:(w - s) // 2 + s, :3]
    small = _resize(crop, SIZE)
    tile = np.clip(tileable(small), 0, 255).astype(np.uint8)
    colour = (small.reshape(-1, 3).mean(axis=0) / 255.0).round(4).tolist()
    os.makedirs(out_dir, exist_ok=True)
    key = hashlib.sha256(tile.tobytes()).hexdigest()[:16]
    target = os.path.join(out_dir, "%s.png" % key)
    with open(target, "wb") as fh:
        fh.write(png(np.ascontiguousarray(tile)))
    return {"name": (name or os.path.splitext(os.path.basename(path))[0])[:60], "texture": target, "colour": colour, "size": SIZE,
            "seam_before": round(seam(small), 2), "seam_after": round(seam(tile), 2)}

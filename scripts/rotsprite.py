#!/usr/bin/env python3
"""RotSprite 预烘焙旋转：先把像素图放大 8 倍（连续三次 2 倍，每次做四邻填角），
旋转后再按覆盖率缩回原尺寸，从而让 1px 细线、白边、刀刃这些元素转起来不断。

为什么不能靠引擎实时旋转：目标像素只按中心点采样时，1px 宽的细线在浅角度就会
缺块、断成一截一截。放大域里旋转 + 填角 + 覆盖率缩回，能把连通性提升约一倍。

用法：
  python3 rotsprite.py sprite.png --angles 0,22.5,45,67.5,90 --out ./out
  python3 rotsprite.py sprite.png --mode direct --angles 37 --out ./cmp     # 对照组
  python3 rotsprite.py --selftest                                          # 断线自检
  python3 rotsprite.py --selftest --json                                   # 机器可读

指标口径（自检用）：
  * 段数 = 4 邻连通分量数，越少越不“碎”。45° 附近的 1px 对角阶梯本来就只在对角
    相接，段数偏高属正常，判据只对 37° 以内生效。
  * 保留率 = 旋转后不透明像素数 / 原始像素数。RotSprite 通常略微增粗（+10~25%），
    这是它的已知代价，想收细就调高 --alpha-threshold。
"""

import argparse
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCALE2X_TIMES = 3          # 连续三次 2 倍 = 8 倍，与 RotSprite 原始做法一致
ALPHA_THRESHOLD = 0.5      # 缩回时该格不透明子格占比低于此值判为透明


def load_rgba(path):
    return np.array(Image.open(path).convert("RGBA"), dtype=np.uint8)


def save_rgba(arr, path):
    Image.fromarray(arr, mode="RGBA").save(path)


def _key(arr):
    """把 RGBA 压成整数，便于整像素比较颜色是否相同。"""
    a = arr.astype(np.uint32)
    return (a[..., 0] << 24) | (a[..., 1] << 16) | (a[..., 2] << 8) | a[..., 3]


def scale2x(arr):
    """一次 2 倍放大（Scale2x / EPX）：四邻同色、对角异色时把角填上。

    以左上子格为例：上邻与左邻同色、且都不同于下邻与右邻，说明这是拐角内侧，
    左上子格取左邻颜色——这一步就是“填角”，缺了它拐角和细线会被削掉。
    """
    e = arr
    a = np.pad(arr, ((1, 0), (0, 0), (0, 0)), mode="edge")[:-1, :, :]   # 上
    b = np.pad(arr, ((0, 0), (0, 1), (0, 0)), mode="edge")[:, 1:, :]    # 右
    c = np.pad(arr, ((0, 0), (1, 0), (0, 0)), mode="edge")[:, :-1, :]   # 左
    d = np.pad(arr, ((0, 1), (0, 0), (0, 0)), mode="edge")[1:, :, :]    # 下

    ka, kb, kc, kd = _key(a), _key(b), _key(c), _key(d)
    m0 = (kc == ka) & (kc != kd) & (ka != kb)
    m1 = (ka == kb) & (ka != kc) & (kb != kd)
    m2 = (kd == kc) & (kd != kb) & (kc != ka)
    m3 = (kb == kd) & (kb != ka) & (kd != kc)

    e0 = np.where(m0[..., None], a, e)
    e1 = np.where(m1[..., None], b, e)
    e2 = np.where(m2[..., None], c, e)
    e3 = np.where(m3[..., None], d, e)

    h, w = arr.shape[:2]
    out = np.empty((h * 2, w * 2, 4), dtype=np.uint8)
    out[0::2, 0::2] = e0
    out[0::2, 1::2] = e1
    out[1::2, 0::2] = e2
    out[1::2, 1::2] = e3
    return out


def upscale(arr, times=SCALE2X_TIMES):
    for _ in range(times):
        arr = scale2x(arr)
    return arr


def rotate_rgba(arr, angle):
    img = Image.fromarray(arr, mode="RGBA").rotate(
        angle, resample=Image.NEAREST, expand=True, fillcolor=(0, 0, 0, 0)
    )
    return np.array(img, dtype=np.uint8)


def downscale(arr, factor, alpha_threshold=ALPHA_THRESHOLD):
    """按 factor 缩回：每格取不透明子格里出现最多的颜色，覆盖率不足则透明。"""
    h, w = arr.shape[0] // factor, arr.shape[1] // factor
    cells = arr[: h * factor, : w * factor].reshape(h, factor, w, factor, 4)
    cells = cells.transpose(0, 2, 1, 3, 4).reshape(h, w, factor * factor, 4)
    out = np.zeros((h, w, 4), dtype=np.uint8)
    for y in range(h):
        for x in range(w):
            sub = cells[y, x]
            opaque = sub[sub[:, 3] > 0]
            cov = len(opaque) / float(factor * factor)
            if cov < alpha_threshold or len(opaque) == 0:
                continue
            keys = (
                (opaque[:, 0].astype(np.uint32) << 16)
                | (opaque[:, 1].astype(np.uint32) << 8)
                | opaque[:, 2].astype(np.uint32)
            )
            vals, counts = np.unique(keys, return_counts=True)
            k = vals[np.argmax(counts)]
            out[y, x] = ((k >> 16) & 255, (k >> 8) & 255, k & 255, 255)
    return out


def rotsprite(arr, angle, times=SCALE2X_TIMES, alpha_threshold=ALPHA_THRESHOLD):
    big = upscale(arr, times)
    return downscale(rotate_rgba(big, angle), 2 ** times, alpha_threshold)


# ---------- 量化 ----------

def count_components(arr, connectivity=8):
    """无透明像素的连通分量数。connectivity=4 更贴近“看起来断没断”。"""
    mask = arr[..., 3] > 0
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    n = 0
    if connectivity == 8:
        neigh = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy, dx) != (0, 0)]
    else:
        neigh = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    for y in range(h):
        for x in range(w):
            if mask[y, x] and not seen[y, x]:
                n += 1
                stack = [(y, x)]
                seen[y, x] = True
                while stack:
                    cy, cx = stack.pop()
                    for dy, dx in neigh:
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            stack.append((ny, nx))
    return n


def opaque_count(arr):
    return int((arr[..., 3] > 0).sum())


# ---------- 自检图形 ----------

def test_ring(size=33, r=12):
    """1px 描边圆环：最接近刀刃、白边、披风轮廓这类薄线元素。"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = size // 2
    d.ellipse([m - r, m - r, m + r, m + r], outline=(255, 255, 255, 255), width=1)
    return np.array(img, dtype=np.uint8)


def test_corner(size=41):
    """1px 直角：一条横臂 + 一条竖臂，复现细线转折处的缺失。"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = size // 2
    d.line([(6, m), (size - 7, m)], fill=(255, 255, 255, 255), width=1)
    d.line([(m, m), (m, size - 7)], fill=(255, 255, 255, 255), width=1)
    return np.array(img, dtype=np.uint8)


def contact_sheet(frames, labels, pad=6, bg=(26, 26, 30, 255)):
    h = max(f.shape[0] for f in frames) + 22
    w = max(f.shape[1] for f in frames) + pad
    sheet = Image.new("RGBA", (w * len(frames), h), bg)
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default()
    except Exception:
        font = None
    for i, (f, label) in enumerate(zip(frames, labels)):
        im = Image.fromarray(f, mode="RGBA")
        sheet.paste(im, (i * w + pad // 2, 18), im)
        d.text((i * w + 2, 3), label, fill=(225, 225, 225, 255), font=font)
    return sheet


# ---------- 子命令 ----------

def cmd_selftest(args):
    angles = [float(a) for a in args.angles.split(",")]
    shapes = {"ring": test_ring(), "corner": test_corner()}
    rows, frames, labels = [], [], []
    per_shape = {}
    for shape_name, sprite in shapes.items():
        base = opaque_count(sprite)
        stat = per_shape.setdefault(shape_name, {"base": base, "d": [], "g": [], "px_ok": True})
        for ang in angles:
            direct = rotate_rgba(sprite, ang)
            good = rotsprite(sprite, ang, args.scale_times, args.alpha_threshold)
            dp, gp = opaque_count(direct), opaque_count(good)
            df, gf = count_components(direct, 4), count_components(good, 4)
            rows.append(
                {
                    "shape": shape_name,
                    "angle": ang,
                    "base_px": base,
                    "direct_px": dp,
                    "rotsprite_px": gp,
                    "direct_fragments": df,
                    "rotsprite_fragments": gf,
                }
            )
            if ang <= 37.01:
                stat["d"].append(df)
                stat["g"].append(gf)
                if gf > df:            # 不允许比直接旋转更碎
                    stat["px_ok"] = False
                if gp < dp * 0.95:     # 不能比直接旋转更瘦（细线被磨掉）
                    stat["px_ok"] = False
                if gp > base * 1.5:    # 也不能肥得离谱
                    stat["px_ok"] = False
            if ang in (0.0, angles[-1]):
                frames += [direct, good]
                labels += [f"{shape_name} direct {ang:g}", f"{shape_name} rot {ang:g}"]
    print(f"{'shape':<7}{'angle':>7}{'direct':>16}{'rotsprite':>18}")
    for r in rows:
        print(
            f"{r['shape']:<7}{r['angle']:>6g}°"
            f"{r['direct_px']:>8}px/{r['direct_fragments']:>3}段"
            f"{r['rotsprite_px']:>9}px/{r['rotsprite_fragments']:>3}段"
        )
    reductions = {}
    for name, st in per_shape.items():
        dd, gg = sum(st["d"]), sum(st["g"])
        red = 0.0 if dd == 0 else 1 - gg / float(dd)
        reductions[name] = red
        print(f"\n[{name}] 37° 内平均段数 direct {dd} → rotsprite {gg}，下降 {red:.0%}")
    ok = all(st["px_ok"] for st in per_shape.values()) and (
        sum(reductions.values()) / len(reductions) >= 0.15
    )
    verdict = "PASS" if ok else "FAIL"
    print(
        f"\n验证结果：{verdict}"
        "（判据：单一角度不得比直接旋转更碎、像素数不低于直接旋转的 95% 且不超过原图 1.5 倍、整体平均段数下降 ≥15%）"
    )
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        sheet = contact_sheet(frames, labels)
        p = os.path.join(args.out, "selftest.png")
        sheet.save(p)
        print("对照图：", p)
    if args.json:
        print(json.dumps({"verdict": verdict, "rows": rows}, ensure_ascii=False))
    return 0 if ok else 1


def cmd_frames(args):
    sprite = load_rgba(args.input)
    angles = [float(a) for a in args.angles.split(",")]
    outdir = args.out or "rotsprite_out"
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(args.input))[0]
    frames, labels, stats = [], [], []
    for ang in angles:
        if args.mode == "direct":
            frame = rotate_rgba(sprite, ang)
        else:
            frame = rotsprite(sprite, ang, args.scale_times, args.alpha_threshold)
        name = f"{stem}@{ang:g}.png"
        save_rgba(frame, os.path.join(outdir, name))
        frames.append(frame)
        labels.append(f"{args.mode} {ang:g}")
        stats.append(
            {
                "angle": ang,
                "file": name,
                "size": [int(frame.shape[1]), int(frame.shape[0])],
                "opaque_px": opaque_count(frame),
                "fragments4": count_components(frame, 4),
            }
        )
    sheet = contact_sheet(frames, labels)
    sheet.save(os.path.join(outdir, "contact_sheet.png"))
    print(f"导出 {len(frames)} 帧 → {outdir}")
    print("对照表：", os.path.join(outdir, "contact_sheet.png"))
    for s in stats:
        print(f"  {s['file']}  {s['size'][0]}x{s['size'][1]}  像素 {s['opaque_px']}  段 {s['fragments4']}")
    if args.json:
        print(json.dumps({"mode": args.mode, "frames": stats}, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser(description="RotSprite 预烘焙旋转")
    ap.add_argument("input", nargs="?", help="输入 RGBA PNG")
    ap.add_argument(
        "--angles",
        default="0,5,11.25,22.5,33.75,37",
        help="旋转角度，逗号分隔；导出帧时常用 0,22.5,45,67.5,90",
    )
    ap.add_argument("--out", default="", help="输出目录")
    ap.add_argument("--mode", choices=["rotsprite", "direct"], default="rotsprite")
    ap.add_argument("--scale-times", type=int, default=SCALE2X_TIMES, help="2 倍缩放次数，3=8 倍")
    ap.add_argument("--alpha-threshold", type=float, default=ALPHA_THRESHOLD)
    ap.add_argument("--selftest", action="store_true", help="1px 细线断线自检")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return cmd_selftest(args)
    if not args.input:
        ap.error("缺少输入 PNG，或用 --selftest 做自检")
    return cmd_frames(args)


if __name__ == "__main__":
    sys.exit(main())

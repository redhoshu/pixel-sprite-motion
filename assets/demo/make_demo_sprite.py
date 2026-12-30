#!/usr/bin/env python3
"""生成示例像素剑（1px 刃口），用来试跑 scripts/rotsprite.py。

    python make_demo_sprite.py            # 写到同目录 blade.png
    python make_demo_sprite.py out.png
"""

import os
import sys

from PIL import Image, ImageDraw

STEEL = (214, 222, 232, 255)
EDGE = (255, 255, 255, 255)
GUARD = (196, 150, 60, 255)
GRIP = (96, 64, 40, 255)


def make_blade(size=24):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.line([(8, 18), (18, 6)], fill=STEEL, width=2)      # 刃身
    d.line([(7, 19), (17, 7)], fill=EDGE, width=1)       # 一侧白边
    d.line([(9, 17), (19, 5)], fill=EDGE, width=1)       # 另一侧白边
    d.line([(5, 15), (12, 21)], fill=GUARD, width=2)     # 护手
    d.line([(6, 18), (3, 22)], fill=GRIP, width=2)       # 剑柄
    return img


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "blade.png")
    make_blade().save(out)
    print("saved", out)

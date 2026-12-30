# pixel-sprite-motion · 像素角色动作

把像素角色做得"会动、像立体"的一套可执行方法论：**部件绑定骨骼 → 8 方向朝向换图 → RotSprite 预烘焙旋转 → 动作匹配**。四层各管一件事，先判层级再动手。

这是一个 Agent Skill（`SKILL.md` + 脚本 + 参考文档），把目录整个丢进你的 skills 文件夹即可复用。

## 快速上手

```bash
# 1. 断线自检：1px 圆环 / 1px 直角在直接旋转 vs RotSprite 下的段数对比
python scripts/rotsprite.py --selftest --out out

# 2. 造个示例（1px 刃口的剑）
python assets/demo/make_demo_sprite.py assets/demo/blade.png

# 3. 预烘焙旋转帧（进游戏只查表）
python scripts/rotsprite.py assets/demo/blade.png --angles 0,15,30,45,60,75 --out out/blade

# 4. 对照组：直接旋转，用来向美术/策划证明差异
python scripts/rotsprite.py assets/demo/blade.png --mode direct --angles 30 --out out/cmp
```

依赖：Python 3.9+、Pillow、numpy。

## 它到底解决了什么

| 层 | 症状 | 本仓库对应 |
|---|---|---|
| 部件绑定骨骼 | 转身像纸片滑动 | `references/animation-architecture.md` |
| 8 方向换图 | 只有一个正面，转身是翻面 | `references/animation-architecture.md` + `assets/angle_presets.json` |
| RotSprite 预烘焙 | 1px 细线一转断成几截 | `scripts/rotsprite.py` + `references/rotsprite-algorithm.md` |
| 动作匹配 | 滑步、急停像急刹、硬切 | `references/motion-matching.md` |
| 等距深度 | 角色和地砖前后跳序 | `references/isometric-depth.md` |

## 实测数字（可复现）

`python scripts/rotsprite.py --selftest`：

- 1px **圆环**：37° 以内平均 4 邻连通段数 **168 → 103（-39%）**
- 1px **直角**：**69 → 57（-17%）**

代价：像素数 **+15~24%**（线会轻微变粗），用 `--alpha-threshold` 收窄。
结论：**薄线轮廓（刀刃、白边、披风边、细描边图标）受益最大；本来就是拐角的折线收益很小。**

云主机 Python 3.12 与 Windows Python 3.13 跑出的数字完全一致。

## 结构

```
pixel-sprite-motion/
├── SKILL.md                              # 触发词、四层分工、工作流、红线
├── scripts/rotsprite.py                  # 预烘焙旋转 + 断线自检（核心）
├── assets/angle_presets.json             # 8 方向 / 16 档弧 / 6 档精细角度
├── assets/demo/make_demo_sprite.py       # 示例素材生成器
└── references/
    ├── animation-architecture.md         # 部件清单、骨骼挂点、镜像陷阱
    ├── rotsprite-algorithm.md            # 算法四步、调参、实测
    ├── motion-matching.md                # 特征设计、动作库、Godot 接法
    └── isometric-depth.md                # 等距深度公式、影子与遮挡
```

## 红线（踩了就白做）

- 非对称部件（武器、披风、伤疤、单边护肩）**不要镜像**
- 8 方向只能表达绕竖直轴的变化，仰头俯身靠骨骼
- 薄线不要引擎实时旋转，预烘焙或接受断线
- 45° 附近的对角阶梯段数天然偏高，别当 bug
- 等距场景不要按屏幕 y 排深度

## 许可

MIT。方法与参数整理自公开的像素动作开发实践；脚本为独立实现，与任何商业引擎、插件无隶属关系。

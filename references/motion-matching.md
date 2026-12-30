# 动作匹配（Motion Matching）接线

## 1. 为什么不用状态机

状态机只能"切换动作"，转弯时脚与地面速度不匹配就滑步、急停没有惯性、走跑切换硬切。动作匹配改成"从库里挑最像当前状态的一帧接着播"，这三点一起解决。

## 2. 特征设计（决定成败的部分）

每帧记录：

- **姿态特征**：腰、膝盖、脚踝的世界坐标（3 关节 × 3 维 = 9 维），有手部参与的动作再加双手 6 维。
- **轨迹特征**：未来 0.2s / 0.4s / 0.6s 的期望位置与朝向（3 点 × 3 维 = 9 维），就是地上那几个预测点。
- **可选**：当前速度、角速度（各 2 维）。

归一化：位置按角色身高归一，角度按 π 归一，否则某一维会主导距离。

起步阶段别加太多特征——**9 + 9 维足够**，特征维度爆炸会让搜索变慢且容易抖动。

## 3. 动作库构建

1. 走路、跑步（可按速度分 2~3 档）、转弯（左右各一组）、急停各录一段。
2. 每段逐帧算特征，写入数组，记录 `clip_id` + `frame_index`。
3. 构建索引：小库（几千帧）暴力最近邻足够；上万帧再上 kd-tree 这类加速结构。

## 4. 运行时循环（伪代码）

```python
def update(dt):
    desired_vel = input_dir * speed            # 玩家意图
    traj = predict_trajectory(pos, desired_vel, horizon=[0.2, 0.4, 0.6])
    feat = build_features(current_pose, traj)
    idx = db.nearest(feat, clip_filter=allowed_clips)
    if should_restart(idx):                     # 惯性窗口：不是每帧都跳
        play_from(clip[idx.clip], idx.frame)
    if action_active:                           # 出招时接管
        play_action_clip()
```

三个必须加的护栏：

1. **惯性窗口**：新帧必须比当前播放位置"明显更好"（超过阈值）才切，否则每帧都切会抖。
2. **搜索排除自身**：库里排除当前帧附近 ±N 帧，不然永远选自己。
3. **招式优先级**：出招动画直接接管，结束回库时用"当前姿态"重新搜索接续帧，别硬切回 Idle。

## 5. Godot 接法

- Godot 生态有开源 Motion Matching 插件（AssetLib / GitHub 搜 "motion matching godot"），能直接吃 AnimationTree 的动作库；也可按上面伪代码自写，`Skeleton3D` 取骨点、`AnimationPlayer` 播片段，几千帧暴力搜索在 GDScript 里也够用。
- 骨点坐标从 `Skeleton3D.get_bone_global_pose()` 取，注意统一到角色本地空间，否则世界位移会污染特征。
- 播放用 `seek()` 定位到帧再推进，不要 `play()` 从头来。
- 2D 项目（Canvas / 自绘）同样适用：把骨点换成 2D 关节点，特征只剩每关节 2 维。

## 6. 常见病

| 症状 | 根因 | 修法 |
|---|---|---|
| 脚在地上滑 | 特征里没有轨迹点，只有姿态 | 加预测轨迹维 |
| 动作抖 / 反复横跳 | 没惯性窗口或阈值太低 | 加切换代价 + 提高阈值 |
| 急停还是像急刹 | 库里没有"减速到停"的过渡段 | 补录 deceleration 片段 |
| 转身绕小圈 | 轨迹朝向维权重太低 | 提高角度维权重 |
| 出招后回 Idle 突兀 | 硬切回库 | 用当前姿态重搜接续帧 |

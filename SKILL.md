---
name: blender-davinci-cinema
description: 搭建、执行或排查 Blender 到 DaVinci Resolve 免费版的电影动画工作流。用于 Cycles 连续帧质检、单层 EXR 和 RGB 对象遮罩交接、ACEScg 或 Linear Rec.709 色彩管理、免费版调色与 Fairlight 混音，以及 FFmpeg 10-bit 压片。适用于 Blender 与达芬奇协作；Resolve Studio 的外部脚本自动化不在此技能范围内。
metadata:
  version: "V202612281"
---

# Blender × DaVinci Resolve 免费版

Blender 负责渲染与分轨，Resolve 免费版负责剪辑、调色与混音，FFmpeg 负责成片压制。先确认现有工程的帧范围、帧率、分辨率、色彩空间和目标平台。已有工程沿用确认过的规格。无既定规格的电影动画可从 24 fps 和 180° 快门起步。

## 1. 定义交接

- 读取 [色彩管理](references/color-management.md)。根据 **EXR 实际写入的空间** 选一条路径。ACEScg EXR 用 Resolve 的 ACES 输入变换。Linear Rec.709 EXR 用输入 CST 转换到 DWG/Intermediate。每条路径只做一次面向目标显示的变换。AgX 和 ACES 2.0 的 Blender 视图设置不决定 EXR 的工作色域。
- 逐镜头记录输出空间、分辨率、准确帧率、首尾帧（含端点）、层名、Alpha 和遮罩通道对象对应关系。不同镜头或修订使用不同输出目录。
- Beauty 用单层半浮点 RGBA EXR，ZIP 为默认。Mist 用单层 32 位浮点 ZIP EXR，作为数据遮罩。RGB ID Matte 以 Blender 已解析的 R/G/B 覆盖率交接，使用单层半浮点 ZIP EXR。原始 Cryptomatte 的哈希通道需要足够位深和无损保存，并留在支持其读取的管线。Resolve 免费版流程不依赖 Fusion 多层 EXR、原生 Cryptomatte、Deep 或外部 Resolve API。

## 2. 配置与验证 Blender

用 Blender 5.x 后台执行 [配置脚本](scripts/setup_blender_cinema_pipeline.py)，先运行 `--help` 了解参数。示例保留镜头 FPS 和分辨率，并显式启用 180° 快门。

```text
blender --background "shot.blend" --python-exit-code 1 --python scripts/setup_blender_cinema_pipeline.py -- --output-dir "renders/shot010_v001" --save-as "shot010_v001.blend" --color-mode agx --samples 256 --motion-blur --hero-id "Hero" --mid-id "Prop" --bg-id "Set"
```

- `--color-mode aces` 要求文件已采用 ACEScg，`agx` 要求 Linear Rec.709。脚本会验证工作空间。应在新文件开始制作前设置色域。已有合成树按[色彩管理里的手动交接](references/color-management.md#已有合成树与旧版本)保留节点并接出分轨。
- 路径都以启动目录为基准。输入工程在脚本前加载，`--save-as` 指向新文件。对象组可省略，或用重复的 `--hero-id` 等参数指定多个对象。需要 GPU 或 CPU 渲染时沿用已配置的设备。遇到合成器设备问题可试 `--headless-cpu-comp`。
- 用同一测试目录渲染连续 3–4 帧（选运动、高光或噪点最明显的位置）并按目标帧率播放。检查去噪闪烁、透明边和色带。检查三类序列编号对应、Beauty 值域、Mist 远近方向及各遮罩通道是否命中选中的物体。玻璃、毛发、薄片和体积镜头优先在 Cycles 处理景深。Mist 用于空气透视。

## 3. 在 Resolve 免费版完成后期

读取 [免费调色与光学效果](references/resolve-free-grade-recipes.md) 和 [Fairlight 与交付](references/fairlight-delivery-specs.md)。先在本机版本短测 EXR 序列、External Matte、节点和母版格式。遇到 Studio 提示或水印时使用原生基础节点的替代做法。交付前用外部播放器检查短样。

## 4. 压制交付并复核

从 Resolve 导出已完成显示转换的 SDR Rec.709 帧内母版。以安装在本机的编码器实际选项为准，优先考虑 ProRes 422 HQ 或 DNxHR HQX。需要 HDR 或非 Rec.709 母版时，改用独立交付方案。

```text
python scripts/master_transcode.py --input "master.mov" --output "final.mp4" --profile hevc10
```

编码支持 HEVC Main10（`hvc1`）、AV1 10-bit 和 H.264 8-bit（兼容副本）。脚本用 ffprobe 验证并比较母版与成片属性。若母版缺少标签，只有在 Resolve 工程和导出设置确认其含义后，才可用 `--confirm-bt709` / `--input-range` 补充。输出完整后检查实际观感、音画同步和平台播放，记录已验证的步骤与尚未实测的步骤。

# Blender × DaVinci Resolve Free

`V202612281`

用于 Blender 渲染、Resolve 免费版调色与 Fairlight 混音、FFmpeg 交付压片的 Codex 技能。包含可执行的 Blender 分轨与成片压制脚本，以及 ACEScg、Linear Rec.709、External Matte、光学效果和母版交接指南。

将仓库克隆到 Codex 当前用户的技能目录，文件夹名用 `blender-davinci-cinema`。切换到 `V202612281` 标签，在新会话中调用：

> $blender-davinci-cinema 帮我配置 Blender 分轨输出，并给出达芬奇免费版调色和 10-bit 成片步骤。

用 Blender 5.x 执行分轨配置。已有合成树或 Blender 4.5 工程请按[手动交接](references/color-management.md#已有合成树与旧版本)配置。压片脚本需要 Python 3.9+ 和带对应编码器的 FFmpeg / ffprobe。Resolve 中通过界面完成调色和导出，先按本机版本测试遮罩、节点和编解码能力。

调用示例及交接检查见 [SKILL.md](SKILL.md)。

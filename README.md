# Blender × DaVinci Resolve Cinema Skill

`V202612301`

面向 Codex、Claude Code 与 Antigravity 的**全流程电影级三维动画创作与后期交付技能**。从**读取项目文件 + 联网检索考据**出发，串联**播音腔普通话配音合成与四维闭环校核**、**Blender 5.x 精准物理建模与全画幅电影运镜单层 EXR 分轨渲染**、**DaVinci Resolve（Studio 实时 MCP / 离线 Advanced MCP / 免费版 FCPXML）分镜配色混音与离线字幕**，直至 **FFmpeg 10-bit 电影母版压制与全项质检**。

---

## 核心能力与生态封装

1. **项目解析与联网考据驱动（Context + Web → Storyboard Brief）**
   - 解析本地项目代码、CAD/技术参数、文档与参考图，结合联网检索核实物理尺寸（`1 BU = 1 m`）、材质光学特征与专业术语/多音字标准读音，生成结构化分镜脚本 `cinema_brief.json`。
2. **播音腔普通话配音与四维校核（`scripts/voiceover_tts_qc.py`）**
   - 默认采用新闻/纪录片播音腔（`zh-CN-YunyangNeural` 等，亦支持 `--input-wav` 外部干声），内置播音 EQ、动态控制与 EBU R128 `-16 LUFS` / `≤ -1.5 dBTP` 母版链（`48 kHz / 24-bit PCM`）。
   - **强制四维校核**：本地离线 `faster-whisper`（兼容 `tmoroney/auto-subs` CLI）+ `pypinyin` 音节准确率校核、净语速与分句均匀度（CV）校核、响度/真峰值防削波校核、24 fps 帧对齐与零错字单行电影 `.srt` 字幕生成。
3. **Blender 精准建模与电影摄影封装（`scripts/build_cinema_shot.py` & `scripts/setup_blender_cinema_pipeline.py`）**
   - 统一封装 [blender/blender](https://github.com/blender/blender) 后台 `bpy` 参数化构建、[ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) 实时视口交互审片（`look` 截图闭环）与 [arjun988/blender-skills](https://github.com/arjun988/blender-skills) 专精学科路由规范。
   - 自动配置硬表面倒角与加权法线、微表面粗糙度 PBR 材质、36 mm 全画幅物理景深摄影机运镜（`dolly_in` / `orbit` / `crane` / `push_in` / `rack_focus`）、电影光比布光，以及单层 EXR 三轨交接（`beauty` 16-bit RGBA、`mist` 32-bit float、`idmatte` 16-bit RGB 对象遮罩）。
4. **DaVinci Resolve 分镜、电影配色、混音与字幕（`scripts/assemble_cinema_timeline.py`）**
   - 统一封装 [samuelgursky/davinci-resolve-mcp](https://github.com/samuelgursky/davinci-resolve-mcp)（`davinci-resolve` 实时 API + `davinci-resolve-advanced` 离线 `.drt`/`.drx`）、[tmoroney/auto-subs](https://github.com/tmoroney/auto-subs) 本地字幕桥接与实战剪辑节奏规范（兼容 [appariciojunior/video-editor-skills](https://github.com/appariciojunior/video-editor-skills) 方法论）。
   - 自动生成 33³ 电影风格 `.cube` 3D LUT（`clean_tech_film` / `teal_amber_cinema` / `warm_kodak_2383` / `neutral_rec709`）、一键导入达芬奇免费版/Studio 版的 **FCPXML 1.9 多轨时间线（`.fcpxml`）**、侧链闪避（Ducking）氛围配乐以及 10-bit ProRes 422 HQ BT.709 母版。
5. **10-bit 成片压制与交付核验（`scripts/master_transcode.py`）**
   - 支持 `hevc10`（`hvc1` Main10）、`av1`（10-bit）和 `h264`（8-bit 兼容版），支持电影级硬字幕烧录（`burn`）或软字幕封装（`soft`），并通过 `ffprobe` 与 `ebur128` 自动核验像素格式、色彩三元组、帧数与综合响度。

---

## 安装与使用

将仓库克隆到技能目录（文件夹名 `blender-davinci-cinema`），可检出 `V202612301` 标签：

```bash
git clone https://github.com/Prince-9527/blender-davinci-cinema.git
cd blender-davinci-cinema
git checkout V202612301
```

在会话中调用：

> `/blender-davinci-cinema` 读取当前项目文件并结合网上资料，制作一段电影级三维动画：Blender 精准建模与运镜渲染，播音腔普通话配音并做校核，DaVinci Resolve 完成分镜配色与字幕，导出 10-bit 成片。

### 环境依赖

- **Blender 5.x**（实测 Blender 5.3.1，支持 GPU OptiX/CUDA/HIP/Metal 与后台 `--background` 执行）
- **DaVinci Resolve 20 / 21+**（同时支持 Resolve Free 免费版与 Resolve Studio）
- **Python 3.10+**（配音与本地校核推荐安装 `edge-tts`、`faster-whisper`、`pypinyin`）
- **FFmpeg & ffprobe**（需包含 `libx265`、`libsvtav1` / `libaom-av1`、`libx264`、`prores_ks`、`libass`）

完整工作流说明见 [SKILL.md](SKILL.md)，版本演进记录见 [CHANGELOG.md](CHANGELOG.md)。

## 许可证

本仓库代码与文档基于 [MIT License](LICENSE) 开源。若在本地配合第三方外部 MCP 或技能包使用，请同时遵循各上游项目的对应许可证（例如 `mcp-for-blender` 为 GPL-3.0、`davinci-resolve-mcp` / `blender-skills` / `auto-subs` 为 MIT、`video-editor-skills` 为 CC BY-NC 4.0 非商用协议）。

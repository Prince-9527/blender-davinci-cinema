# Changelog

## V202612301 - 2026-12-30

### 新功能
- **全流程电影动画工作流升级**：新增“项目文件解析 + 联网检索考据 → 先声后画播音配音与四维校核 → Blender 精准建模与全画幅运镜分轨 → DaVinci Resolve 多通道剪辑配色字幕 → FFmpeg 10-bit 交付”五阶段闭环。
- **播音腔普通话配音与四维校核脚本（`scripts/voiceover_tts_qc.py`）**：封装播音级普通话合成（默认 `zh-CN-YunyangNeural`）、播音 EQ 与 EBU R128 `-16 LUFS` 母版处理，以及本地 `faster-whisper`（兼容 `autosubs` CLI）+ `pypinyin` 音节准确率、净语速/均匀度 CV、响度防削波与 24 fps 单行电影 `.srt` 字幕生成及自动重试闭环。
- **Blender 精准建模与电影摄影构建器（`scripts/build_cinema_shot.py`）**：封装 `blender` 官方 `bpy`、`mcp-for-blender` 视口审片与 `blender-skills` 专精路由规范；内置硬表面倒角/加权法线处理、微粗糙度程序化 PBR 材质库、36 mm 全画幅物理景深运镜绑定（`dolly_in`、`orbit`、`crane`、`push_in`、`rack_focus`）与电影三点+轮廓布光。
- **DaVinci Resolve 时间线装配与电影调色脚本（`scripts/assemble_cinema_timeline.py`）**：封装 `davinci-resolve-mcp`（实时 Studio / 离线 Advanced）与 `auto-subs` 字幕工作流；支持生成 33³ 电影 3D `.cube` LUT、FCPXML 1.9 多轨时间线（`.fcpxml`）、侧链闪避（Ducking）电影氛围配乐及 10-bit ProRes 422 HQ BT.709 母版渲染。
- **分轨与压片脚本增强**：`setup_blender_cinema_pipeline.py` 新增多机位 `--camera`、帧区间、分辨率、`--device AUTO` GPU 加速与 `--replace-compositor` 支持；`master_transcode.py` 新增 Windows FFmpeg 自动发现、电影硬/软字幕封装（`--subtitles` / `--subtitle-mode`）与成片 EBU R128 响度复核（`--check-loudness`）。

### 文档
- 新增 [references/blender-precision-cinematography.md](references/blender-precision-cinematography.md)、[references/resolve-mcp-editing-subtitles.md](references/resolve-mcp-editing-subtitles.md) 与 [references/voiceover-mandarin-qc.md](references/voiceover-mandarin-qc.md)。
- 更新 [references/color-management.md](references/color-management.md)、[references/resolve-free-grade-recipes.md](references/resolve-free-grade-recipes.md) 与 [references/fairlight-delivery-specs.md](references/fairlight-delivery-specs.md)，补充 MIT [LICENSE](LICENSE)。

## V202612281 - 2026-12-28

### 新功能
- 首版 Codex Skill：支持 Blender 5.x 单层 EXR 分轨（Beauty、Mist、RGB ID Matte）、DaVinci Resolve 免费版 ACEScg / Linear Rec.709 色彩管理与光学节点配方，以及 FFmpeg HEVC Main10 / AV1 10-bit / H.264 8-bit 交付编码校验。

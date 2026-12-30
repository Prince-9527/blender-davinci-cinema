---
name: blender-davinci-cinema
description: 全流程电影级三维动画创作与后期交付技能：读取项目文件并结合联网检索考据，编写电影分镜与播音文稿，生成并四维校核播音腔普通话配音与精准字幕，调动 Blender（官方 bpy/CLI、mcp-for-blender、blender-skills）建立精准物理模型与电影运镜渲染单层 EXR 分轨，调动 DaVinci Resolve（davinci-resolve-mcp 实时/离线服务、auto-subs、实战剪辑规范）完成分镜剪辑、电影配色、配乐闪避混音与字幕封装，并通过 FFmpeg 输出经校验的 10-bit 成片。
metadata:
  version: "V202612301"
---

# Blender × DaVinci Resolve 电影级全链路动画工作流

本技能将**项目考据 → 播音腔普通话配音与四维校核 → Blender 精准建模与电影运镜渲染 → DaVinci Resolve 分镜配色混音与字幕 → FFmpeg 10-bit 交付压片**封装为统一闭环管线，自适应支持 **DaVinci Resolve Studio（实时 MCP）**、**离线工程生成（`davinci-resolve-advanced` + FCPXML）** 与 **DaVinci Resolve 免费版**。无既定规格时默认采用 `1920×1080`（或 `2048×858` 宽银幕）、`24 fps`、`180°` 快门、播音干声 `-16 LUFS` 与 `hevc10`（`hvc1` 10-bit）交付。

---

## 1. 读取项目文件并结合联网检索，确立分镜与建模蓝图

动手制作前必须先建立事实基准，严禁凭空臆造尺寸、结构或读音：

1. **项目内文件深度解析**：扫描工作区内的需求文档、源码、CAD/参数表、图纸、参考图或已有 `.blend` / 媒体资产，提取核心结构尺寸（换算为米，`1 BU = 1 m`）、运动逻辑、品牌配色与关键技术指标。
2. **联网检索交叉考据**：补充检索目标对象真实外观比例、物理材质反射/粗糙度特征、电影摄影参考，以及专业术语和多音字的标准普通话读音（如 `校核 jiào hé`、`帧率 zhēn lǜ`、`负载 fù zài`）。
3. **输出结构化视听脚本（`cinema_brief.json`）**：逐镜头定义 `id`、叙事目的、景别与等效全画幅焦距（24mm 宏大建立 / 50mm 结构叙事 / 85–105mm 英雄特写）、主导运镜（`dolly_in` / `orbit` / `crane` / `push_in` / `rack_focus`）、光影基调、遮罩分组（`Hero` / `Mid` / `BG`）、**屏显字幕文本（`caption_text`）**与数字/单位已展开的**播音发声文本（`spoken_text`）**。

---

## 2. 播音腔普通话配音合成、四维校核与字幕生成（先声后画）

读取 [播音腔配音与四维校核规范](references/voiceover-mandarin-qc.md)。严格遵循**先声后画（Audio-First Pre-lay）**：先锁定经校核合格的旁白时长，再决定每个 Blender 分镜的精确起止帧。

```text
python scripts/voiceover_tts_qc.py --brief "cinema_brief.json" --output-dir "build/audio" --voice "zh-CN-YunyangNeural" --rate "-4%" --pitch "-2Hz" --fps 24
```

- **播音腔标准**：默认选用新闻/纪录片播音男声 `zh-CN-YunyangNeural`（可选浑厚叙事 `zh-CN-YunjianNeural`、知性女播音 `zh-CN-XiaoxiaoNeural`，或通过 `--input-wav` 接入外部录音/本地 TTS 干声），自动执行 `80 Hz` 低切、`240 Hz` 去闷、`3.5 kHz` 咬字增强、轻压缩及 `-16 LUFS` / `≤ -1.5 dBTP` 母版标准化（输出 `48 kHz / 24-bit PCM WAV`）。
- **强制四维校核（QC Gate）**：
  1. **字音准确率**：调用本地离线 `faster-whisper`（或 `tmoroney/auto-subs` CLI）与 `pypinyin` 核验拼音音节准确率（默认 `≥ 94%–96%`），精准捕获漏字、吞字与多音字误读；
  2. **语速均匀度**：核验净语速处于播音黄金区间（`3.0–4.8 字/秒`）且分句变异系数 `CV ≤ 0.25`，不合格时自动按比例回调语速重合成；
  3. **声学响度合规**：核验 EBU R128 综合响度与真峰值无削波；
  4. **帧级时长与电影字幕**：输出每镜含呼吸留白的精确帧数至 `cinema_brief_timed.json`，并以原始校对文稿对齐时间戳生成干净单行 `.srt` 字幕（去除独立行尾句逗、单行 `≤ 19 字`、最短驻留 `0.9 s`、零时间重叠）。

---

## 3. 调动 Blender 建立精准模型、电影运镜与 EXR 分轨渲染

读取 [Blender 精准建模与电影摄影](references/blender-precision-cinematography.md) 与 [色彩管理](references/color-management.md)。按以下三层封装协同操作 Blender 5.x：

- **学科路由与交互审片**：按 `blender-skills` 路由规范组织 `COL_Hero` / `COL_Midground` / `COL_Environment` / `COL_Lights` / `COL_Cameras`；硬表面全部应用变换后添加 `Bevel` + `Weighted Normal` 捕捉电影倒角高光，微表面叠入程序化粗糙度变化。若 `ahujasid/mcp-for-blender` 在线，用 `get_scene_info`、`execute_blender_code` 与 `look` 截图闭环校验剪影、比例与高光落点；也可由后台脚本确定性构建。
- **一键建场、绑定物理摄影机与分轨渲染**：

```text
blender --background --python-exit-code 1 --python scripts/build_cinema_shot.py -- --brief "build/audio/cinema_brief_timed.json" --shot-id "shot010" --builder-script "model_builder.py" --output-dir "build/renders/shot010" --save-as "build/blends/shot010.blend" --color-mode agx --samples 128 --device AUTO --render-mode qc
```

- 已有 `.blend` 工程可直接调用底层分轨脚本 [setup_blender_cinema_pipeline.py](scripts/setup_blender_cinema_pipeline.py)（支持 `--camera`、`--frame-start`、`--frame-end`、`--resolution`、`--device AUTO`、`--replace-compositor` 及 `--hero-id` / `--mid-id` / `--bg-id`）。
- **分轨质检**：先用 `--render-mode qc` 渲染首/中/尾关键帧或连续 3–4 帧运动高光段，确认 `beauty`（16-bit 线性 RGBA EXR）、`mist`（32-bit 深度 EXR）、`idmatte`（16-bit RGB 对象遮罩 EXR）帧号对齐、物理景深焦点准确、无去噪闪烁后再跑 `--render-mode all` 全序列渲染。

---

## 4. 调动 DaVinci Resolve 完成分镜、配色、混音与字幕

读取 [Resolve 多轨调度、剪辑与离线字幕](references/resolve-mcp-editing-subtitles.md)、[电影配色与光学配方](references/resolve-free-grade-recipes.md) 与 [Fairlight 混音与交付](references/fairlight-delivery-specs.md)。

1. **多通道自适应装配**：执行 [assemble_cinema_timeline.py](scripts/assemble_cinema_timeline.py) 汇总全部分镜 EXR 序列、校核后的 `voiceover_master.wav` 与 `subtitles.srt`：

```text
python scripts/assemble_cinema_timeline.py --brief "build/audio/cinema_brief_timed.json" --renders-root "build/renders" --output-dir "build/post" --look "teal_amber_cinema" --generate-ambience --live-resolve --render-master "build/post/master_prores422hq.mov"
```

2. **达芬奇实时 / 离线协同**：
   - **Resolve Studio 在线**：通过 `samuelgursky/davinci-resolve-mcp`（`resolve_control`、`media_pool`、`timeline`、`color_group`、`render`）及 `--live-resolve` 直接创建工程、导入 FCPXML 多轨时间线与字幕并套用调色。
   - **Resolve 免费版或离线环境**：调用 `davinci-resolve-advanced` 生成/审计 `.drt` / `.drx`，并在达芬奇中通过 `File > Import > Timeline...` 一键导入脚本生成的 `timeline.fcpxml`（含 V1 多镜分镜与运镜标记、A1 播音干声、A2 电影氛围配乐）及 `resolve_subtitles.srt`；按九步调色树接入 External Matte（R=主体、G=中景、B=背景）与 Mist 空气透视，叠加无水印原生 Halation、Bloom、暗角与微颗粒。
   - **字幕与混音细节**：若需对外部实拍成片做本地离线转写，优先调用 `tmoroney/auto-subs`（`autosubs` CLI 或达芬奇文件信箱桥接，免费版严禁触碰 `fu.UIManager`）。混音确保配乐在人声段自动侧链闪避（Ducking `10–14 dB`），静音片段绝不误做增益标准化。

---

## 5. 10-bit 电影母版压制与全链路复核

从 Resolve 导出（或由上一步 `--render-master` 生成）已完成 SDR Rec.709 显示转换的 10-bit ProRes 422 HQ / DNxHR HQX 母版后，调用 [master_transcode.py](scripts/master_transcode.py) 压制最终成片并烧录/封装电影字幕：

```text
python scripts/master_transcode.py --input "build/post/master_prores422hq.mov" --output "build/final_cinema_10bit.mp4" --profile hevc10 --subtitles "build/post/resolve/resolve_subtitles.srt" --subtitle-mode burn --check-loudness
```

- 支持 `hevc10`（10-bit `hvc1`，主力防断层交付）、`av1`（10-bit）与 `h264`（8-bit 兼容副本），`--subtitle-mode` 可选 `burn`（微软雅黑/Arial 电影级硬字幕）或 `soft`（`mov_text` 软字幕轨）。
- 脚本自动以 `ffprobe` 与 `ebur128` 严格复核输出分辨率、精确帧率、总帧数、`bt709` 色彩三元组、`tv` 范围、48 kHz AAC 音轨及综合响度/真峰值。交付前抽检首中尾与切点画面，确认声画同步、字幕干净准确、光影逼近电影质感。

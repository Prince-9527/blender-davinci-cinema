# DaVinci Resolve 多轨调度、分镜剪辑与离线字幕集成

本指南封装以下三套 DaVinci Resolve 后期能力，并支持 **Studio 实时 MCP**、**离线文件生成（无需启动 Resolve）** 与 **免费版（Free 21.x）** 三种运行环境无缝切换：

1. **Resolve 双核 MCP**（[samuelgursky/davinci-resolve-mcp](https://github.com/samuelgursky/davinci-resolve-mcp)）：
   - `davinci-resolve`（Python 实时服务）：在 DaVinci Resolve Studio 开启 `External scripting using: Local` 时，实时驱动媒体池、时间线、调色节点、Fairlight 混音与渲染队列。
   - `davinci-resolve-advanced`（Node 离线服务）：无需打开达芬奇即可直接读写与校验 `.drp` / `.drt` / `.drx`、审计色彩链路与音频总线。
2. **本地离线字幕与时间线桥接**（[tmoroney/auto-subs](https://github.com/tmoroney/auto-subs) + 内置 `faster-whisper`）：
   - 优先使用本地词级时间戳对齐剧本台词，支持 `autosubs` 无头 CLI（`autosubs <media> -o subs.srt`）与内置 `faster-whisper` 双引擎。
3. **电影与叙事剪辑工程规范**（整合并适配实战剪辑方法论，本机参考包位于 `D:\Program Files (x86)\blender-davinci-cinema-packs\video-editor-skills`）：
   - 先声后画（Audio-First Pre-lay）定帧、呼吸留白、J/L-Cut 声画错位衔接、配乐自动闪避（Ducking）与干净的单行电影字幕。

---

## 1. 环境自适应路由策略

执行达芬奇环节前，先判定当前机器可用通道：

| 环境状态 | 自动选用通道 | 交付产物 |
| --- | --- | --- |
| **Resolve Studio 在线**（`resolve_control get_version` 返回版本号） | `davinci-resolve` 实时 MCP + `scripts/assemble_cinema_timeline.py --live-resolve` | 自动建时间线、入库 EXR 序列与 24-bit 配音、套用 LUT/CDL、挂载字幕并触发母版渲染。 |
| **Resolve 免费版（21.1/21.2+）或 Resolve 未启动** | `davinci-resolve-advanced` 离线 MCP + `scripts/assemble_cinema_timeline.py` | 生成一键导入达芬奇的 **FCPXML 1.9 多轨时间线（`.fcpxml`）** + **3D 电影调色 `.cube` LUT** + **`00:00:00,000` 锚定 `.srt` 字幕**，并可同步用 `--render-master` 直出 10-bit ProRes 422 HQ BT.709 母版。 |

> **Resolve 21.1+ 免费版避坑约束（源自实测）**：
> - 免费版 21.1+ 已沙盒化 Lua 并移除了外部 Python `scriptapp("Resolve")` 访问；切勿在免费版 Lua 脚本中探测 `fu.UIManager`（仅读取该属性就会弹出付费升级提示窗），也不要用 `fusion:Execute` 跑常驻循环。
> - 免费版导入多镜头分镜最高效、零弹窗的路径是 **`File > Import > Timeline...` 导入 `.fcpxml`**，再通过 **`File > Import > Subtitle...` 导入 `.srt`**。

---

## 2. 分镜节奏与声画剪辑准则（Editorial & Pacing）

1. **先声后画定帧（Audio-First Pre-lay）**：
   - 每个镜头的帧数由**已校核通过的播音腔配音时长**反推：
     `镜头总帧数 = ceil((该镜配音净时长 + 前留白 + 后留白) × 24)`。
   - **标准呼吸留白**：开篇首镜前留白 `0.35–0.50 s`（8–12 帧）；镜头切换处句间留白 `0.25–0.40 s`（6–10 帧）；收尾落幅留白 `0.80–1.20 s`（20–28 帧），让高光与余韵自然落定，杜绝“话音未落画面硬切”。
2. **运镜顺接与景别跳切保护**：
   - 相邻镜头遵循 **30° 机位角差或景别跨越法则**（例如：远景建立 `24mm` → 中景结构 `50mm` → 英雄特写 `100mm`），禁止同轴同焦距近似机位硬切造成视觉跳帧。
   - 前一镜头结束前的相机速度矢量与后一镜头起始运动方向保持顺畅（或由动接静聚焦核心结论）。
3. **音轨分层规范**：
   - `A1（Narration）`：48 kHz / 24-bit 播音腔普通话干声（经 EQ 与 `-16 LUFS` 标准化）。
   - `A2（Ambience / SFX）`：机械运转、空间底噪或转场低频冲击（Whoosh / Sub-drop），电平控制在 `-26 ~ -22 LUFS`，严禁静音片段被错误执行自动标准化而拉出 `+30 dB` 底噪。
   - `A3（Score / BGM）`：电影氛围配乐，有人声播音时自动闪避（Ducking）压低至 `-28 ~ -24 LUFS`（低于人声 `10–14 dB`），无对白过场平缓回升。

---

## 3. 电影级字幕规范（Clean Cinema Captions）

结合 `tmoroney/auto-subs` 与影视成片字幕标准，`voiceover_tts_qc.py` 与 `assemble_cinema_timeline.py` 强制执行以下字幕规则：

1. **文稿为本、时间戳对齐**：字幕文本严格取自经过校对的标准播音文稿（剔除口癖与重复标点），仅用本地 ASR 词级时间戳做毫秒级起止对齐，杜绝同音错别字上屏。
2. **单行精炼排版**：
   - 中文单行不超过 **18–20 字**（含内嵌英文/数字折算宽度不超过 ~40 半角字符），长句在语法停顿处自然拆分为连续单行字幕。
   - 独立成行的中文字幕**去除句尾句号与逗号**（保留必要的问号、感叹号、专名引号与单位符号），视觉更干净、更具电影感。
3. **时长与防闪烁保护**：
   - 单条最短驻留 `0.90 s`，语音结束后延展 `0.20 s` 缓冲（不超过下一条起点前 `0.06 s`，绝对零重叠）。
4. **达芬奇零偏移锚点**：
   - DaVinci Resolve 手动导入 `.srt` 时若首条字幕不从零时刻开始，部分导入模式会以首条字幕起点对齐当前播放头。脚本生成的达芬奇专用 `.srt` 与 `.fcpxml` 统一与时间线零点（`00:00:00,000` / `01:00:00:00`）精确对齐。
5. **字体与安全区**：
   - 中文推荐 **微软雅黑（Microsoft YaHei）**、英文与数字使用 **Arial**，居中置于画面底部安全线（距底边 `9%–11%`），配微柔暗色描边/投影，不遮挡主体核心动作区。

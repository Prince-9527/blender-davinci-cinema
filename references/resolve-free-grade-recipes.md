# Resolve 电影配色、节点树与光学质感配方（Studio MCP 与免费版通用）

## 1. 电影配色体系与视觉基调

在进入节点微调前，根据项目属性选定统一的全片色彩剧本（Color Script），确保分镜之间色温、反差与主辅色相协调：

| 电影视觉取向 | 适用题材 | 影调与配色策略（`assemble_cinema_timeline.py --look`） |
| --- | --- | --- |
| **冷峻工业科技（`clean_tech_film`）** | 精密硬件、芯片半导体、航空工业、架构可视化 | 暗部微偏冷青蓝，高光保持纯净中性偏暖白，中灰克制低饱和，核心指示灯/能量流保留高纯度点缀色。 |
| **经典青橙大片（`teal_amber_cinema`）** | 机械动作、产品大片、科幻叙事 | 阴影与环境冷青（Teal），主光与金属反射偏琥珀暖金（Amber），反差扎实，高光柔和滚降。 |
| **胶片纪实暖调（`warm_kodak_2383`）** | 品牌故事、人文建筑、自然与历史题材 | 模拟 Kodak 2383 D65 印片曲线，暗部厚重有密度，红色与金色温暖饱满，配合细腻 35mm 颗粒。 |
| **忠实参考还原（`neutral_rec709`）** | 严格色准展示、科研仿真对比 | 中性灰阶零偏色，仅做高光胶片滚降与微反差拉伸。 |

---

## 2. 标准九步调色节点树

先设工程帧率（默认 `24 fps`），将同一前缀的连续 EXR 识别为图像序列，核对起止帧。在 **Studio 实时 MCP** 下可通过 `color_group` / `lut` / `timeline_item_color` 或离线 `davinci-resolve-advanced` 的 `drx` 工具批量灌入预设；在 **Resolve 免费版** 下按以下节点次序构建 PowerGrade：

| 节点次序 | 节点职责 | 关键操作 |
| --- | --- | --- |
| 1 | 输入色彩转换 | DWG 路径设输入 CST（`Linear` → `DWG/Intermediate`）；ACES 路径由项目输入变换处理。 |
| 2 | 一级曝光与镜头匹配 | 用 HDR Global / 主色轮统一相邻分镜的黑位、主光亮度与白平衡。 |
| 3 | 影调反差造型 | 用 Contrast、Pivot 与自定义 S 曲线拉开主次明暗层次，保护暗部与超白细节。 |
| 4 | RGB ID Matte 分区精修 | 将 `idmatte` 序列添加为 External Matte，分别抽取 R（Hero 主体提亮塑形）、G（中景道具压顺）、B（背景压暗收拢视线）。 |
| 5 | Mist 空气透视 | 将 32-bit `mist` 接入 Key 输入，为远景注入微量冷雾或降低远景对比度，强化三维空间纵深。 |
| 6 | 色彩密度（Subtractive Sat） | 用 ColorSlice 或 HSV 饱和度减法增加色彩厚重感，避免廉价荧光高饱和。 |
| 7 | 光学柔光（Halation & Bloom） | 并行/图层节点提取窄高光做胶片红橙光晕与宽半径柔光，逐项旁路对比防止发灰。 |
| 8 | 单次输出显示转换 | DWG 路径输出 CST 至 `Rec.709 / Gamma 2.4`（或接 Cineon → Kodak 2383 LUT）。 |
| 9 | 胶片暗角与微颗粒 | 柔和羽化四角暗角（Vignette）收敛视觉中心，叠入克制的微颗粒消除 CG 暗部断层（Banding）。 |

---

## 3. 免费版原生光学效果无水印实现

Resolve 免费版不依赖仅限 Studio 的 Film Look Creator、Halation、Film Grain 或时域降噪 OFX，直接用原生节点即可获得同等电影质感：

- **Halation（胶片高光边缘红晕）**：用 Qualifier 仅键控极亮高光边缘，Blur 半径微扩后在 Gain 推入淡红橙色，用 Layer Mixer（Add / Screen，低混合度 `0.08–0.15`）在线性/对数分支叠回。
- **Bloom（光学漫射柔光）**：高阈值提取受光金属倒角与发光体，赋予大半径高斯模糊与低不透明度（`0.10–0.20`），柔化 CG 锐利像素边。
- **边缘微色散（Chromatic Aberration）**：在 Fusion 或 RGB 拆分节点将红/蓝通道做 `1.001–1.002` 极微量缩放，并用反转椭圆遮罩保护画面中心绝对清晰（尤其保护中心机械细节与文字）。
- **暗角（Vignette）**：反转圆形 Power Window，充分羽化（Softness `> 60`），Gamma/Gain 微降 `5%–10%`。

交付前务必从 Gallery 保存 Still 复用至同场分镜，并导出 3–5 秒全分辨率样片在外部播放器检查：确认无 Studio 水印、无遮罩错帧、无暗部色带。

来源：[Blackmagic Resolve 20 新功能指南](https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_20_New_Features_Guide.pdf) · [Resolve 20 Fusion 指南](https://documents.blackmagicdesign.com/UserManuals/DaVinci-Resolve-20-Fusion-Visual-Effects.pdf)

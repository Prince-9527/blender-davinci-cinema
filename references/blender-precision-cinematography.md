# Blender 精准建模、电影运镜与多层调度封装

本指南将以下三层 Blender 生产力工具统一封装到 `blender-davinci-cinema` 管线中：

1. **官方 `blender` CLI / `bpy` 参数化内核**（[blender/blender](https://github.com/blender/blender)）：确定性后台建模、修改器栈、相机/灯光绑定与 Cycles 单层 EXR 分轨渲染。
2. **实时视口 MCP**（[ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender)）：通过 `get_scene_info`、`execute_blender_code`、`look` 视口截图回环以及 PolyHaven / Sketchfab 资产检索与导入，完成交互式造型与构图审片。
3. **专精学科路由体系**（兼容 [arjun988/blender-skills](https://github.com/arjun988/blender-skills) 95 项专精规范；本机若安装于 `D:\Program Files (x86)\blender-davinci-cinema-packs\blender-skills` 或用户技能目录，可按需深度加载对应子技能）：在单一电影工作流内完成从结构考据、精准建模到摄影灯光与 QA 验收的闭环。

---

## 1. 专精学科路由矩阵（Director Routing）

在动手建任何网格之前，先基于项目内文件（代码、CAD/图纸、Markdown 规格、参考图）和联网检索确定的物理尺寸与材质事实，按目标对象选择建模与视觉策略：

| 镜头对象类型 | 学科策略 | 建模与拓扑硬指标 |
| --- | --- | --- |
| 工业硬件 / 精密仪器 / 机械结构 | `hard-surface` + `blender-modeler` | 严格采用真实物理单位（`1 BU = 1 m`），全部零件在应用变换（`Apply Scale`）后再加 `Bevel`（2–3 段，`Harden Normals` / `Weighted Normal`），严禁无倒角的理想锋利直角（真实世界不存在零半径边缘，无倒角便无电影高光）。 |
| 核心叙事道具 / 产品特写 | `prop-artist` + `materials` + `lookdev` | 区分主视觉件（Hero）与次级件（Mid），主件保留微表面粗糙度变化（指纹/拉丝/阳极氧化微噪波），避免塑料感纯色 Principled BSDF。 |
| 载具 / 航空航天 / 运动机构 | `vehicle-artist` + `rigging` + `animation` | 旋转轴、铰链与父子层级按真实机械运动中心对齐；高速旋转件启用 180° 快门运动模糊。 |
| 建筑空间 / 实验室 / 展厅环境 | `archviz` + `environment-artist` + `set-dressing` | 建立前/中/后景空间层次（遮挡前景、主舞台、纵深背景墙或体积雾），地平线严格水平（除非刻意使用荷兰角）。 |
| 程序化阵列 / 数据流 / 粒子特效 | `geometry-nodes` + `procedural-modeling` + `vfx-fx` | 用几何节点驱动重复结构、能量流或公差阵列，保持非破坏性参数输入以便按配音时长微调速率。 |
| 角色 / 生物 | `character-artist` / `creature-artist` + `hair-groom` + `cloth-sim` | 关节处保持环形四边面拓扑，特写镜头优先在 Cycles 渲染真实景深与次表面散射（SSS）。 |

---

## 2. 集合命名与精准建模校核（QA Gate）

所有生成的 `.blend` 场景统一使用以下集合与对象命名规范，确保 Cryptomatte 对象遮罩与多镜头脚本可无歧义绑定：

- `COL_Hero`：核心主体（绑定至 `idmatte` 的 **Red** 通道，`--hero-id`）
- `COL_Midground`：辅助结构/道具/交互件（绑定至 `idmatte` 的 **Green** 通道，`--mid-id`）
- `COL_Environment`：地面、背景建筑、布景（绑定至 `idmatte` 的 **Blue** 通道，`--bg-id`）
- `COL_Lights`：主光（Key）、辅光（Fill）、轮廓光（Rim）、体积/环境光
- `COL_Cameras`：`CAM_<ShotID>` 与对焦空物体 `EMPTY_Focus_<ShotID>`

**建模后必做五项几何校核**：
1. **尺寸核验**：检查主对象的 `dimensions`（米）与项目文档或联网考据的真实尺寸误差在设计公差内。
2. **变换归零**：所有静态网格 `scale == (1.0, 1.0, 1.0)`，避免倒角和 UV 拉伸畸变。
3. **法线一致性**：外表面法线朝外，硬表面开启平滑着色 + `Weighted Normal`，消除黑斑伪影。
4. **接触阴影（Contact Grounding）**：物体与地面/台面接触处有合理倒角或装配缝隙（0.2–1.0 mm），拒绝“悬浮感”。
5. **视口三帧审片**：若 `mcp-for-blender` 在线，用 `look`（或后台渲染首/中/尾三张低采样预览图）检查剪影可读性、边缘相切（Tangent Merger）与高光落点。

---

## 3. 电影摄影机与运镜语言（Cinema Camera & Motion）

所有摄影机统一采用 **36 mm 全画幅传感器基准（`sensor_width = 36.0`）**，禁止无意图地全片使用默认 50 mm 静态机位：

| 景别与叙事意图 | 等效焦距 | 推荐光圈（f-stop） | 典型运镜方式（`build_cinema_shot.py`） |
| --- | --- | --- | --- |
| 宏大建立镜头（Establishing） | `20–28 mm` | `f/5.6 – f/8.0` | `crane`（升降俯仰）或缓慢 `dolly_in`（纵深推进） |
| 标准叙事 / 结构全景（Medium） | `35–50 mm` | `f/2.8 – f/4.0` | `orbit`（受控弧线环绕）或 `slide`（横向轨道平移，制造视差） |
| 英雄特写 / 精密细节（Hero Close-up） | `85–135 mm` | `f/1.8 – f/2.8` | `push_in`（微距慢推）+ `rack_focus`（焦点从前景转移至核心部件） |
| 技术拆解 / 爆炸视图（Exploded / Ortho-feel） | `100–150 mm` | `f/4.0 – f/5.6` | `orbit` 或锁定机位配合部件平滑拆解动画 |

**电影感运镜铁律**：
- **动机明确与速度克制**：单个 3–6 秒分镜只做**一种**主导运镜；收尾切镜头前若需要与下一镜头顺接（Match Cut on Action），运镜曲线用缓入轻缓出或恒速切出，避免急停突兀感。
- **对焦绑定**：`camera.data.dof.use_dof = True`，`focus_object` 指向 `EMPTY_Focus_<ShotID>`，拉焦镜头通过移动焦点空物体实现平滑焦点过渡。
- **快门法则**：24 fps 电影帧率固定开启 `180°` 快门（`motion_blur_shutter = 0.5`）。

---

## 4. 电影级光影与材质配方（Cinematic Lighting & Lookdev）

避免均匀平光或单一白色点光源：
1. **光比控制（Key : Fill : Rim）**：
   - 科技/工业电影风：主光（大面积柔光 Area Light，色温 `5200–5600 K`）置侧逆 `35°–55°`；辅光压低 `2.5–3.5 档`（色温偏冷 `6500–7500 K`）；轮廓光（Rim / Kicker，高对比暖色或冷青色）勾勒硬表面倒角高光，将主体与暗部背景剥离。
2. **空间纵深与空气感**：
   - 背景切忌死黑纯平：用低照度渐变背景灯（Practical / Backdrop Wash）或浅体积雾 + `Mist` 深度通道营造空间衰减。
3. **脚本一键搭建**：
   - 使用 `scripts/build_cinema_shot.py` 可根据 `cinema_brief.json` 或单镜头 JSON 自动生成标准集合、PBR 材质预设、全画幅运镜绑定、电影三点+轮廓布光，并自动调用 `setup_blender_cinema_pipeline.py` 完成 EXR 分轨合成树配置。

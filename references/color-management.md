# Blender 到 Resolve 的色彩交接

## 路径 A：ACEScg EXR

1. 新 Blender 文件在 Color Management 中选 ACEScg 文件工作空间，预览可用 ACES 2.0。检查粗糙度、法线、置换等数据贴图仍使用 `Non-Color`。已有工程转换工作空间时先另存并复核灯光、纹理和材质。
2. Beauty 导单层线性 ACEScg EXR（16-bit half float ZIP）。调色前在 Resolve 的 ACEScct 项目中选择当前版本提供的 ACES 2.0，并对 Beauty 指定 ACEScg 输入变换，输出选交付所需的 Rec.709。对其他实拍或图形素材逐条指定正确输入色域。
3. 用同帧灰阶和高光比较。显示设备、预览曝光、Look、输出变换或监看模式不同，两个界面可能呈现不同结果。以目标参考监看为准，**全链路只做一次面向目标显示的变换**。

## 路径 B：Linear Rec.709 EXR（默认通用电影路径）

1. Blender 文件保持 `Linear Rec.709`，`AgX` 作为视口预览（高对比场景预览可选 `AgX - Medium High Contrast`，注意 EXR 写入的仍是未烘焙 View Transform 的原始线性场景光）。
2. 在 Resolve 用 `DaVinci YRGB` 手工节点管理：
   - **首节点 CST（Input）**：输入 `Rec.709 / Linear`，输出 `DaVinci Wide Gamut / DaVinci Intermediate`。入场转换关闭 Tone Mapping 和 Forward OOTF（若显示该选项），完整保留超白高光。
   - **中段节点**：在 DWG/Intermediate 大色域对数空间内完成一级曝光平衡、RGB ID Matte 分区造型、Mist 空气透视与光学质感（Halation / Bloom）。
   - **末端节点（Output，三选一）**：
     - **标准电影 SDR**：CST 从 `DWG/Intermediate` → `Rec.709 / Gamma 2.4`（或网页直发 `Rec.709-A` / `BT.709`），开启 `Luminance Mapping` 与 `Saturation Compression`，检查高光滚降。
     - **Kodak 2383 胶片印片**：先用 CST 从 `DWG/Intermediate` 转至 `Cineon Film Log`（色彩空间 `Rec.709`），后接 Resolve 内置 `Rec709 Kodak 2383 D65` LUT。该 LUT 已包含目标显示映射，其后不再叠加输出 CST。
     - **无头自动母版 / 预览一致性 LUT**：使用 `scripts/assemble_cinema_timeline.py` 生成的 `.cube` 3D LUT 时，脚本会先在线性 EXR 上执行电影 S 曲线高光滚降与 `bt709` 传递函数转换，再应用风格 LUT，确保无头直出母版与达芬奇时间线影调一致。

在 macOS / Windows 比较播放器、浏览器和 Resolve Viewer 时，分别记录项目输出变换、导出色彩标签（`1-1-1` / `bt709`）、系统显示配置和 Viewer 偏好。修改容器标签只改变播放器如何解释像素，不能替代色彩空间变换。

## 已有合成树与多镜头批量交接

- `scripts/setup_blender_cinema_pipeline.py` 默认保护已有合成树；若确认由标准电影分轨树接管，可传入 `--replace-compositor` 重建合成树，并支持 `--camera`、`--frame-start`、`--frame-end`、`--resolution` 按分镜脚本批量导出独立镜头目录（如 `renders/shot010/`、`renders/shot020/`）。
- 手动合并已有合成树时：保留原主输出，从 `Render Layers` 引出 `Mist` → 32 位 ZIP EXR；启用 `Object Cryptomatte`，用三个 `Cryptomatte` 节点提取主体/中景/背景并汇入 `Combine Color` 的 R/G/B 通道，输出单层 16 位 ZIP EXR。
- 验收时检查 Beauty 是否保留超白线性值（未被意外烘焙显示曲线），遮罩通道在达芬奇中必须绕过色彩变换按纯数据键值使用。

来源：[Blender 5.0 色彩管理](https://developer.blender.org/docs/release_notes/5.0/color_management/) · [合成器迁移](https://developer.blender.org/docs/release_notes/5.0/migration/compositor_migration/) · [Blackmagic Resolve 20 调色指南](https://documents.blackmagicdesign.com/UserManuals/DaVinci-Resolve-20-Colorist-Guide.pdf)

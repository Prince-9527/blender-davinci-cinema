# Blender 到 Resolve 的色彩交接

## 路径 A：ACEScg EXR

1. 新 Blender 文件在 Color Management 中选 ACEScg 文件工作空间，预览可用 ACES 2.0。检查粗糙度、法线等数据贴图仍使用 Non-Color。已有工程转换工作空间时先另存并复核灯光、纹理和材质。
2. Beauty 导单层线性 ACEScg EXR。调色前在 Resolve 的 ACEScct 项目中选择当前版本提供的 ACES 2.0，并对 Beauty 指定 ACEScg 输入变换，输出选交付所需的 Rec.709。对其他摄像机素材逐条指定正确输入。
3. 用同帧灰阶和高光比较。显示设备、预览曝光、Look、输出变换或监看模式不同，两个界面可能呈现不同结果。以目标监视器与已知参考为准。

## 路径 B：Linear Rec.709 EXR

1. Blender 文件保持 Linear Rec.709，AgX 作为预览。EXR 保持线性。
2. 在 Resolve 用 DaVinci YRGB 手工管理。首节点 CST 输入 Rec.709 / Linear，输出 DaVinci Wide Gamut / DaVinci Intermediate。入场转换关闭 Tone Mapping 和 Forward OOTF（若显示该选项），保留原始高光范围。
3. 在中段调色。末端选一条显示路径：
   - **标准 SDR**：DWG/Intermediate → Rec.709/Gamma 2.4，从 Luminance Mapping 开始并检查高光滚降和饱和度。
   - **Kodak 2383**：向 Resolve 内置 Rec709 Kodak 2383 D65 LUT 供给其规定的 Cineon Film Log 输入。用 CST 搭桥并检查动态范围。LUT 已完成目标显示映射。
   - **AgX 匹配**：CST 从 DWG/Intermediate 回到 Rec.709/Linear，关闭 Tone Mapping。若当前 Resolve 的 OCIO 工具能读入 Blender 完整配置和相对资源，用 OCIO Display 选择相同 Display、AgX View 和 Look。用灰阶与高光确认匹配。配置解析失败时用标准 SDR 路径。

在 macOS 比较 QuickTime、浏览器和 Resolve Viewer 时，分别记录项目输出变换、导出标签、系统显示模式和 Viewer 偏好。对参考监看按交付规格设 Rec.709/Gamma 2.4。针对 Apple 播放环境的变体需另做短样。修改容器标签只改变播放器如何解释像素。

## 已有合成树与旧版本

复制镜头工程。保留已有主输出与 File Output 节点，检查它们原来写入哪里，然后增设分支：Render Layers 的 Mist → 32 位 ZIP EXR。启用 Object Cryptomatte，在 Blender 内分别提取三组对象，把三路 Matte 接入 Combine Color 的 RGB，输出单层 16 位 ZIP EXR。选择对应的 View Layer，并在分组标签中记住 R/G/B 对应对象。若用 16 位 PNG 交接，应使用 Raw 数据输出并以边缘样本验证没有应用显示曲线。

Blender 5.x 使用 Compositing Node Group 和 Group Output。4.5 用其界面中的旧合成树和 File Output，不调用此技能的 5.x Python 助手。跨版本或遇自定义 OCIO 时，以可用的工作空间选项及渲染像素为准。

验收时检查 Beauty 是否意外烘焙显示变换。对照景深或合成设计检查 Alpha 边缘、Mist 方向、RGB 遮罩黑白端点与运动边缘。明亮灰阶应能从 EXR 中保留超白；遮罩应按数值使用，绕过 Beauty 的输入 CST、创意 Look 和显示变换。

来源：[Blender 5.0 色彩管理](https://developer.blender.org/docs/release_notes/5.0/color_management/) · [合成器迁移](https://developer.blender.org/docs/release_notes/5.0/migration/compositor_migration/) · [Blackmagic Resolve 20 调色指南](https://documents.blackmagicdesign.com/UserManuals/DaVinci-Resolve-20-Colorist-Guide.pdf)

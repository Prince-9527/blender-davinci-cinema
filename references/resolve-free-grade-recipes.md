# Resolve 免费版调色与光学效果

## 素材与调色节点

先设工程帧率，通过 Media Storage 把同一前缀和连续编号的 EXR 识别为序列。对照 Blender 清单核查起止帧。将对应的 RGB 遮罩或 Mist 添加为 External Matte，再接选定通道的 Key 输出到校正节点的 Key 输入。若 Color 页面没有显示目标 Matte，检查它是否被导入为普通媒体、剪辑与遮罩帧起点是否一致，以及通道预览是否显示分离的覆盖率。必要时先在 Fusion 从单层 RGB 图提取单通道，再用当前版本可用的遮罩交接。用运动帧验证贴合，尤其留意时间线变速和剪辑入点。

| 次序 | 操作 |
| --- | --- |
| 1 | 手工 DWG 路径设输入 CST。项目管理的 ACES 路径由项目输入变换处理。 |
| 2 | 用 HDR Global 或主色轮定曝光、白平衡和镜头匹配。 |
| 3 | 用 Contrast、Pivot 与曲线定影调。留意高光和暗部的细节。 |
| 4 | 用 RGB Matte 分别调整主体、道具与背景的曝光和色彩。 |
| 5 | 用 Mist 少量调整远景颜色或亮度。先核查原始远近方向。 |
| 6 | 用当前版本提供的 ColorSlice 或色相/饱和度曲线微调色彩密度。 |
| 7 | 分支加 Halation、Bloom、暗角或色散。逐项旁路对比。 |
| 8 | DWG 路径做单次输出转换。ACES 路径由项目输出变换处理。 |
| 9 | 用独立轨道或分支控制颗粒。复查叠加位置、颜色和导出后的压缩表现。 |

## 免费实现的起点

- **Halation**：亮部键控分出窄范围高光，模糊后染淡红橙，少量叠回。可用 Layer Mixer 或 Fusion 基础 Glow/Blur 加合成来构建。在线性光分支中比较叠加与原画，控制溢出。
- **Bloom**：单独提取亮区，用比 Halation 更宽的模糊半径和低混合量。用高阈值保护中间调。
- **色散**：必要时拆分 R/G/B，将红蓝轻微错位后合并，使用带羽化的外圈遮罩约束范围。在边角查看细线。
- **暗角**：用反转的圆形 Power Window 降低四角亮度，边缘充分羽化。需要镜头畸变时先在当前版本试验 Fusion 的基础几何节点。
- **颗粒**：使用自制或已获许可的颗粒扫描素材，在 V2 试 Overlay 或 Soft Light，从低透明度起调。镜头及压缩后都看一遍，确认颗粒不会吞掉暗部。

调好后从 Gallery 保存 Still 到 PowerGrade。接到其他镜头时重新指定遮罩、校验颜色路径和节点许可。第三方 PowerGrade 或调节层可能带入仅 Studio 可用的效果。遇到水印，在 Clip、Group、Timeline、Adjustment Clip、Fusion 及 Inspector 依次隔离可疑效果。检查 Halation、Film Grain、Film Look Creator、DCTL、时域降噪等名称。替换后清理当前测试片段的缓存，导出几秒全分辨率文件，用外部播放器检查实际成片。

来源：[Blackmagic Resolve 20 新功能指南](https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_20_New_Features_Guide.pdf) · [Resolve 20 Fusion 指南](https://documents.blackmagicdesign.com/UserManuals/DaVinci-Resolve-20-Fusion-Visual-Effects.pdf)

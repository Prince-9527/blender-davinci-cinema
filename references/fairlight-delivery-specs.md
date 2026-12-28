# Fairlight、帧内母版与分发

在 Fairlight 把对白、拟音、环境和配乐分轨。对白先用 Clip Gain / EQ 整理，再按需加 Expander、Compressor、De-Esser。主输出留峰值余量并测综合响度与 True Peak。网页分发可从约 −14 LUFS-I、≤ −1 dBTP 开始。按客户、平台或广播规范调整，在成片 AAC 重编码后再测一遍。母版音频通常为 48 kHz、24 位 PCM。

Deliver 先以当前 OS、版本、授权和目标规格试导几秒。尝试 QuickTime / ProRes 422 HQ 或 QuickTime、MXF / DNxHR HQX。复核 ffprobe 的实际像素格式、分辨率、帧率、色彩标签、Range 和音轨。确认已由 Resolve 做 SDR Rec.709 显示转换。母版若是 HDR、线性 EXR 或宽色域 Log，需要由适当的色彩管线完成交付变换。

## 分发工具

| 情况 | 起点 |
| --- | --- |
| 10-bit HEVC 成片 | `hevc10`，CRF 18、容器标记 hvc1。对暗部和颗粒做短样。 |
| 10-bit AV1 | `av1`，CRF 26。先验证预期平台与设备支持。 |
| 旧设备兼容副本 | `h264`，8-bit 4:2:0，CRF 17。 |
| 图形界面 | Shutter Encoder 中选择 H.265 10-bit 或 AV1，按当前版本核对像素格式、码率控制和音频，再用 ffprobe 复核。 |

脚本要求 FFmpeg 和 ffprobe，可用 `--ffmpeg`、`--ffprobe` 指定路径。HEVC 用 libx265，H.264 用 libx264，AV1 优先用 libsvtav1，也支持 libaom-av1。多音轨母版用 `--audio-track` 选成片应包含的混音（从 0 计数）。缺失标签时优先在 Resolve 重导正确母版。如果已从导出设置确认色域/传递/矩阵，`--confirm-bt709` 可填写缺失信息。Range 缺失时用 `--input-range tv` 或 `pc` 表明已知的实际电平码值。全范围母版会经过压制滤镜映射到有限范围。

按目标播放设备检查暗部色带、高光、颗粒、文字边缘、切点、同步和水印。元数据合格只能证明编码参数合格。需要量化时，可用 `ebur128=peak=true` 测响度，或在对齐范围、尺寸和帧号后用带 libvmaf 的构建作对照。

来源：[Resolve 20 支持的编码格式](https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_20_Supported_Codec_List.pdf) · [FFmpeg 编码器](https://ffmpeg.org/ffmpeg-codecs.html) · [ffprobe 文档](https://ffmpeg.org/ffprobe.html)

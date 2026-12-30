# Fairlight 播音混音、帧内母版与 10-bit 成片分发

## 1. Fairlight 分轨混音与响度标准

在 Fairlight（或 `assemble_cinema_timeline.py` 自动混音总线）将声音严格拆分为三条逻辑总线：

1. **A1 播音旁白轨（Dialogue / Narration）**：
   - 使用经 `scripts/voiceover_tts_qc.py` 四维校核合格的 `48 kHz / 24-bit PCM` 播音腔普通话干声。
   - **标准播音 EQ 配方**：`80 Hz` 高通切除低频轰鸣 → `240 Hz` 衰减 `2.5–3 dB`（Q `1.2`，去闷） → `3.5 kHz` 提升 `2–3 dB`（Q `1.0`，增强咬字清晰度） → `10 kHz` 高架提升 `1.5 dB`（空气感），后接轻柔 De-Esser 与压缩器。
   - 在达芬奇内执行 `Normalize Audio Levels` 时选用 **ITU-R BS.1770-4**，独立片段目标 `-16 LKFS`、真峰值 `-1.5 ~ -2.0 dBTP`。**切记跳过纯静音或无声 B-Roll 片段**，防止自动标准化将底噪放大 `+30 dB`。
2. **A2 环境与拟音轨（Ambience & Foley / SFX）**：
   - 依据画面运镜速度与机械动作匹配的空气底噪、精密机构声或低频转场氛围（约 `-26 ~ -22 LUFS`），增强物理真实感。
3. **A3 配乐轨（Score / BGM）与智能闪避（Ducking）**：
   - 旁白发声期间通过侧链压缩或关键帧包络自动压低配乐 `10–14 dB`（保持在 `-28 ~ -24 LUFS`），绝不掩盖播音吐字；无旁白段落平滑回升至 `-18 LUFS` 烘托情绪。
4. **总线交付响度目标**：
   - 网页与流媒体成片综合响度目标 **`-14.0 ~ -16.0 LUFS-I`**，真峰值 **`≤ -1.0 dBTP`**（AAC 编码前建议母版留足 `≤ -1.5 dBTP` 余量）。

---

## 2. 帧内母版与 `master_transcode.py` 成片压制

从 DaVinci Resolve `Deliver` 页面（或 `assemble_cinema_timeline.py --render-master`）导出已完成 SDR Rec.709 显示转换的 **10-bit 帧内母版**（优先 `QuickTime ProRes 422 HQ` 或 `DNxHR HQX`，音频 `48 kHz / 24-bit Linear PCM`），再交由 `scripts/master_transcode.py` 压制最终分发 MP4：

| 分发档位 | 参数与特性 | 适用场景 |
| --- | --- | --- |
| `hevc10`（默认首选） | `libx265` Main10，`yuv420p10le`，`hvc1` 标签，CRF 18，`sao=0:aq-mode=3` | 电影级主力交付：有效消除三维渐变暗部与体积雾的 8-bit 色彩断层（Banding），原生兼容 Apple / Windows / 主流视频平台。 |
| `av1` | `libsvtav1` / `libaom-av1` 10-bit，`yuv420p10le`，CRF 26 | 高压缩比次世代网页与流媒体存档。 |
| `h264` | `libx264` 8-bit，`yuv420p`，`avc1`，CRF 17 | 旧版浏览器、会议系统或特定政企播放终端兼容副本。 |

### 字幕封装与成片核验

- **字幕压制/封装**：`master_transcode.py` 支持 `--subtitles subs.srt` 与 `--subtitle-mode burn|soft`：
  - `burn`（硬字幕）：以电影级排版（微软雅黑 / Arial，底部安全边距、柔和暗描边）在 10-bit 像素管线内清晰渲染。
  - `soft`（软字幕）：封装 `mov_text` 轨，供播放器按需开关。
- **全项自动化校验**：压片完成后脚本自动运行 `ffprobe` 校验分辨率、帧率、总帧数、像素格式、`bt709` 色彩三元组、Limited Range（`tv`）及 48 kHz AAC 音轨，开启 `--check-loudness` 时额外复核成片 EBU R128 综合响度与真峰值。

来源：[Resolve 20 支持的编码格式](https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_20_Supported_Codec_List.pdf) · [FFmpeg 编码器](https://ffmpeg.org/ffmpeg-codecs.html) · [ffprobe 文档](https://ffmpeg.org/ffprobe.html)

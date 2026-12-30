"""Synthesize broadcast Mandarin voiceover, run 4D ASR/Pinyin/Loudness QC, and emit Resolve-safe subtitles."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from typing import Any


DEFAULT_DEDICATED_PYTHON = Path(r"D:\Program Files (x86)\blender-davinci-cinema-env\Scripts\python.exe")
DEFAULT_WINDOWS_FFMPEG_DIR = Path(r"D:\Program Files (x86)\FFmpeg\bin")
DEFAULT_WINDOWS_CACHE_ROOT = Path(r"D:\ProgramData\blender-davinci-cinema")


def maybe_reexec_into_dedicated_env() -> None:
    if os.environ.get("BLENDER_DAVINCI_REEXEC") == "1":
        return
    try:
        import edge_tts  # noqa: F401
        import pypinyin  # noqa: F401
        return
    except ImportError:
        pass
    candidate = Path(os.environ.get("BLENDER_DAVINCI_PYTHON", str(DEFAULT_DEDICATED_PYTHON)))
    if candidate.is_file() and candidate.resolve() != Path(sys.executable).resolve():
        env = os.environ.copy()
        env["BLENDER_DAVINCI_REEXEC"] = "1"
        completed = subprocess.run([str(candidate), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
        sys.exit(completed.returncode)


maybe_reexec_into_dedicated_env()


def resolve_media_tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        candidate = DEFAULT_WINDOWS_FFMPEG_DIR / f"{name}.exe"
        if candidate.is_file():
            return str(candidate)
    raise ValueError(f"Cannot find {name!r}. Add FFmpeg to PATH or pass --{name}.")


def default_cache_root() -> Path:
    override = os.environ.get("BLENDER_DAVINCI_CACHE_DIR")
    if override:
        return Path(override)
    if os.name == "nt" and Path(r"D:\ProgramData").is_dir():
        return DEFAULT_WINDOWS_CACHE_ROOT
    return Path.home() / ".cache" / "blender-davinci-cinema"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--brief", type=Path, help="Path to cinema_brief.json containing shots[].")
    source.add_argument("--text", help="Single-segment caption text.")
    parser.add_argument("--spoken-text", help="Optional spoken normalization override when --text is used.")
    parser.add_argument("--input-wav", type=Path, help="Existing WAV file to master and verify instead of TTS.")
    parser.add_argument("--output-dir", required=True, type=Path, help="Output directory for WAV, SRT, and QC JSON.")
    parser.add_argument("--voice", default="zh-CN-YunyangNeural", help="Broadcast Mandarin Neural TTS voice.")
    parser.add_argument("--rate", default="-4%", help="Initial TTS rate adjustment, e.g. -4%% or +0%%.")
    parser.add_argument("--pitch", default="-2Hz", help="TTS pitch adjustment, e.g. -2Hz.")
    parser.add_argument("--fps", type=int, default=24, help="Timeline integer frame rate (default: 24).")
    parser.add_argument("--asr-backend", choices=("auto", "faster-whisper", "autosubs", "none"), default="auto")
    parser.add_argument("--whisper-model", default="small", help="Whisper model size for local verification.")
    parser.add_argument("--hotwords", help="Optional comma-separated domain glossary terms for ASR disambiguation.")
    parser.add_argument("--min-pinyin-accuracy", type=float, default=0.95, help="Minimum syllable accuracy [0-1].")
    parser.add_argument("--min-rate", type=float, default=3.0, help="Minimum net speaking rate (chars/sec).")
    parser.add_argument("--max-rate", type=float, default=4.8, help="Maximum net speaking rate (chars/sec).")
    parser.add_argument("--max-cv", type=float, default=0.25, help="Max inter-shot speaking rate CV.")
    parser.add_argument("--max-retries", type=int, default=2, help="Auto-retry count if speaking rate/QC drifts.")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    norm_argv: list[str] = []
    raw_argv = sys.argv[1:]
    idx = 0
    while idx < len(raw_argv):
        token = raw_argv[idx]
        if token in ("--rate", "--pitch") and idx + 1 < len(raw_argv):
            norm_argv.append(f"{token}={raw_argv[idx + 1]}")
            idx += 2
        else:
            norm_argv.append(token)
            idx += 1
    args = parser.parse_args(norm_argv)
    args.ffmpeg = resolve_media_tool(args.ffmpeg) if args.ffmpeg in ("ffmpeg", "ffmpeg.exe") else args.ffmpeg
    args.ffprobe = resolve_media_tool(args.ffprobe) if args.ffprobe in ("ffprobe", "ffprobe.exe") else args.ffprobe
    if not 1 <= args.fps <= 120:
        parser.error("--fps must be between 1 and 120.")
    return args


CJK_PUNCT_STRIP = re.compile(r"[\s，。！？；：、“”‘’（）《》【】—…,\.!?;:\"'()\[\]\-]+")


def clean_spoken_chars(text: str) -> str:
    return CJK_PUNCT_STRIP.sub("", text)


def count_pronounceable_units(text: str) -> int:
    cleaned = clean_spoken_chars(text)
    cjk = sum(1 for ch in cleaned if "\u4e00" <= ch <= "\u9fff")
    alnum_words = re.findall(r"[A-Za-z0-9]+", cleaned)
    return max(1, cjk + len(alnum_words))


def to_pinyin_syllables(text: str, with_tone: bool = False) -> list[str]:
    from pypinyin import Style, lazy_pinyin

    cleaned = clean_spoken_chars(text)
    if not cleaned:
        return []
    style = Style.TONE3 if with_tone else Style.NORMAL
    return [token.lower() for token in lazy_pinyin(cleaned, style=style, errors="ignore") if token.strip()]


def levenshtein_distance(seq_a: list[Any], seq_b: list[Any]) -> int:
    if not seq_a:
        return len(seq_b)
    if not seq_b:
        return len(seq_a)
    prev = list(range(len(seq_b) + 1))
    for i, item_a in enumerate(seq_a, start=1):
        curr = [i]
        for j, item_b in enumerate(seq_b, start=1):
            cost = 0 if item_a == item_b else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def parse_rate_percent(rate_str: str) -> int:
    match = re.match(r"^([+-]?\d+)%$", rate_str.strip())
    return int(match.group(1)) if match else -4


def format_rate_percent(value: int) -> str:
    clamped = max(-35, min(35, value))
    return f"{clamped:+d}%"


async def synthesize_edge_tts(text: str, voice: str, rate: str, pitch: str, raw_mp3: Path) -> list[dict[str, Any]]:
    import edge_tts

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    boundaries: list[dict[str, Any]] = []
    with open(raw_mp3, "wb") as audio_out:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_out.write(chunk["data"])
            elif ctype in ("WordBoundary", "SentenceBoundary"):
                boundaries.append({
                    "type": ctype,
                    "text": chunk.get("text", ""),
                    "offset_sec": round(chunk.get("offset", 0) / 10_000_000.0, 4),
                    "duration_sec": round(chunk.get("duration", 0) / 10_000_000.0, 4),
                })
    return boundaries


def probe_duration(ffprobe: str, path: Path) -> float:
    res = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, encoding="utf-8", errors="replace", check=True,
    )
    return float(json.loads(res.stdout)["format"]["duration"])


def detect_speech_bounds(ffmpeg: str, ffprobe: str, wav_path: Path) -> tuple[float, float, float]:
    total = probe_duration(ffprobe, wav_path)
    res = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-i", str(wav_path),
         "-af", "silencedetect=noise=-38dB:d=0.08", "-f", "null", "-"],
        capture_output=True, encoding="utf-8", errors="replace", check=True,
    )
    starts = [float(m.group(1)) for m in re.finditer(r"silence_start:\s*([0-9.]+)", res.stderr)]
    ends = [float(m.group(1)) for m in re.finditer(r"silence_end:\s*([0-9.]+)", res.stderr)]
    speech_start = 0.0
    if starts and ends and starts[0] <= 0.03:
        speech_start = min(ends[0], total)
    speech_end = total
    if starts and (len(starts) > len(ends) or (ends and starts[-1] >= total - 0.5 and ends[-1] >= total - 0.05)):
        last_start = starts[-1]
        if last_start > speech_start + 0.15:
            speech_end = last_start
    return speech_start, speech_end, total


def master_broadcast_voice_segment(
    ffmpeg: str, ffprobe: str, raw_audio: Path, out_wav: Path, pad_in: float, pad_out: float, fps: int
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=".vo-seg-") as tmp_dir:
        tmp = Path(tmp_dir)
        eq_wav = tmp / "eq_norm.wav"
        # Broadcast Mandarin vocal chain: HPF 80Hz -> mud cut 240Hz -> presence 3.5kHz -> air 10kHz -> compressor -> EBU R128 -16 LUFS
        af_chain = (
            "highpass=f=80,"
            "equalizer=f=240:t=q:w=1.2:g=-2.5,"
            "equalizer=f=3500:t=q:w=1.0:g=2.0,"
            "treble=g=1.5:f=10000,"
            "acompressor=threshold=-18dB:ratio=2.5:attack=15:release=180:makeup=1.5dB,"
            "loudnorm=I=-16.0:TP=-1.5:LRA=7.0"
        )
        subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(raw_audio),
             "-af", af_chain, "-ar", "48000", "-ac", "1", "-c:a", "pcm_s24le", str(eq_wav)],
            capture_output=True, encoding="utf-8", errors="replace", check=True,
        )
        s_start, s_end, raw_total = detect_speech_bounds(ffmpeg, ffprobe, eq_wav)
        trimmed_wav = tmp / "trimmed.wav"
        clip_start = max(0.0, s_start - 0.03)
        clip_end = min(raw_total, s_end + 0.05)
        subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(eq_wav),
             "-af", f"atrim=start={clip_start:.4f}:end={clip_end:.4f},asetpts=PTS-STARTPTS,"
                    f"afade=t=in:st=0:d=0.015,afade=t=out:st={max(0.0, (clip_end - clip_start) - 0.025):.4f}:d=0.025",
             "-ar", "48000", "-ac", "1", "-c:a", "pcm_s24le", str(trimmed_wav)],
            capture_output=True, encoding="utf-8", errors="replace", check=True,
        )
        speech_dur = probe_duration(ffprobe, trimmed_wav)
        min_total = pad_in + speech_dur + pad_out
        target_frames = max(int(math.ceil(min_total * fps)), int(math.ceil(1.5 * fps)))
        exact_total = target_frames / float(fps)
        delay_ms = int(round(pad_in * 1000.0))
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(trimmed_wav),
             "-af", f"adelay={delay_ms}|{delay_ms},apad=whole_dur={exact_total:.6f}",
             "-ar", "48000", "-ac", "1", "-c:a", "pcm_s24le", str(out_wav)],
            capture_output=True, encoding="utf-8", errors="replace", check=True,
        )
        return {
            "speech_duration_sec": round(speech_dur, 4),
            "speech_offset_in_shot_sec": round(pad_in, 4),
            "total_duration_sec": round(exact_total, 4),
            "duration_frames": target_frames,
        }


def concat_shot_wavs(ffmpeg: str, shot_wavs: list[Path], master_wav: Path) -> None:
    master_wav.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as lst:
        list_path = Path(lst.name)
        for wav in shot_wavs:
            escaped = str(wav.resolve()).replace("'", "'\\''")
            lst.write(f"file '{escaped}'\n")
    try:
        subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-y", "-f", "concat", "-safe", "0",
             "-i", str(list_path),
             "-af", "loudnorm=I=-16.0:TP=-1.5:LRA=7.0",
             "-ar", "48000", "-ac", "2", "-c:a", "pcm_s24le", str(master_wav)],
            capture_output=True, encoding="utf-8", errors="replace", check=True,
        )
    finally:
        list_path.unlink(missing_ok=True)


def measure_ebu_r128(ffmpeg: str, wav_path: Path) -> dict[str, float]:
    res = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-i", str(wav_path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, encoding="utf-8", errors="replace", check=True,
    )
    i_matches = re.findall(r"I:\s*([+-]?[0-9.]+)\s*LUFS", res.stderr)
    tp_matches = re.findall(r"Peak:\s*([+-]?[0-9.]+)\s*dBFS", res.stderr)
    lra_matches = re.findall(r"LRA:\s*([+-]?[0-9.]+)\s*LU", res.stderr)
    return {
        "integrated_lufs": float(i_matches[-1]) if i_matches else -99.0,
        "true_peak_dbtp": float(tp_matches[-1]) if tp_matches else 0.0,
        "lra_lu": float(lra_matches[-1]) if lra_matches else 0.0,
    }


def transcribe_asr(wav_path: Path, backend: str, model_name: str, hotwords: str | None = None) -> dict[str, Any]:
    if backend == "none":
        return {"backend": "none", "text": "", "words": []}
    autosubs_bin = shutil.which("autosubs")
    if backend == "autosubs" or (backend == "auto" and autosubs_bin and os.environ.get("PREFER_AUTOSUBS") == "1"):
        if not autosubs_bin:
            raise ValueError("autosubs CLI was requested but not found on PATH.")
        with tempfile.TemporaryDirectory(prefix=".autosubs-") as tmp:
            out_json = Path(tmp) / "transcript.json"
            cmd = [autosubs_bin, str(wav_path), "--model", model_name, "--lang", "zh", "-o", str(out_json)]
            if hotwords:
                cmd += ["--prompt", hotwords]
            subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8", errors="replace")
            payload = json.loads(out_json.read_text(encoding="utf-8"))
            segments = payload.get("segments", [])
            words = [w for seg in segments for w in seg.get("words", [])]
            full_text = "".join(seg.get("text", "") for seg in segments)
            return {"backend": "autosubs", "text": full_text, "words": words}

    cache_dir = default_cache_root() / "models"
    cache_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(cache_dir))
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    from faster_whisper import WhisperModel

    snap_glob = sorted((cache_dir / f"models--Systran--faster-whisper-{model_name}" / "snapshots").glob("*"))
    local_snap = next((p for p in snap_glob if (p / "model.bin").is_file()), None)
    if local_snap is not None:
        model = WhisperModel(str(local_snap), device="cpu", compute_type="int8")
    else:
        os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
        model = WhisperModel(model_name, device="cpu", compute_type="int8", download_root=str(cache_dir))
    segments_iter, _ = model.transcribe(
        str(wav_path),
        language="zh",
        initial_prompt="普通话纪录片播音。",
        hotwords=hotwords,
        word_timestamps=True,
        vad_filter=True,
    )
    texts: list[str] = []
    words: list[dict[str, Any]] = []
    for seg in segments_iter:
        texts.append(seg.text)
        for w in seg.words or []:
            words.append({"word": w.word, "start": round(float(w.start), 3), "end": round(float(w.end), 3)})
    return {"backend": f"faster-whisper({model_name})", "text": "".join(texts), "words": words}


def split_cinema_caption_lines(caption_text: str, max_units: int = 19) -> list[str]:
    raw_clauses = [part.strip() for part in re.split(r"[，。；！？,\.!?;]+", caption_text) if part.strip()]
    lines: list[str] = []
    for clause in raw_clauses:
        if len(clause) <= max_units:
            lines.append(clause)
            continue
        # Split long clause near middle whitespace or conjunctions
        midpoint = len(clause) // 2
        split_idx = midpoint
        for offset in range(0, min(6, midpoint)):
            for candidate in (midpoint + offset, midpoint - offset):
                if 3 < candidate < len(clause) - 3 and clause[candidate] in " 与及和或并向在从将把对为":
                    split_idx = candidate
                    break
            else:
                continue
            break
        lines.append(clause[:split_idx].strip(" ，。、"))
        lines.append(clause[split_idx:].strip(" ，。、"))
    return [line.rstrip("，。；、,.;") for line in lines if line.strip("，。；、,.;")]


def format_srt_timestamp(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000.0)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_shot_cues(shots_meta: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cues: list[dict[str, Any]] = []
    for shot in shots_meta:
        lines = split_cinema_caption_lines(shot["caption_text"])
        if not lines:
            continue
        speech_start = shot["timeline_start_sec"] + shot["speech_offset_in_shot_sec"]
        speech_dur = shot["speech_duration_sec"]
        weights = [max(1, count_pronounceable_units(line)) for line in lines]
        total_weight = sum(weights)
        cursor = speech_start
        for idx, (line, weight) in enumerate(zip(lines, weights)):
            portion = speech_dur * (weight / total_weight)
            raw_end = cursor + portion
            tail = 0.18 if idx == len(lines) - 1 else 0.06
            end_sec = min(shot["timeline_end_sec"] - 0.06, max(cursor + 0.90, raw_end + tail))
            if end_sec <= cursor + 0.25:
                end_sec = min(shot["timeline_end_sec"] - 0.02, cursor + 0.90)
            cues.append({
                "shot_id": shot["id"],
                "text": line,
                "start_sec": round(cursor, 3),
                "end_sec": round(end_sec, 3),
            })
            cursor = raw_end + 0.04
    # Enforce strict non-overlap and minimum gap of 0.05s
    for i in range(len(cues) - 1):
        if cues[i]["end_sec"] > cues[i + 1]["start_sec"] - 0.05:
            cues[i]["end_sec"] = round(max(cues[i]["start_sec"] + 0.45, cues[i + 1]["start_sec"] - 0.05), 3)
    return cues


def write_srt(cues: list[dict[str, Any]], srt_path: Path) -> None:
    blocks: list[str] = []
    for index, cue in enumerate(cues, start=1):
        blocks.append(
            f"{index}\n"
            f"{format_srt_timestamp(cue['start_sec'])} --> {format_srt_timestamp(cue['end_sec'])}\n"
            f"{cue['text']}\n"
        )
    srt_path.write_text("\n".join(blocks), encoding="utf-8")


def load_shots(args: argparse.Namespace) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if args.brief:
        brief = json.loads(args.brief.read_text(encoding="utf-8"))
        if not args.hotwords and brief.get("hotwords"):
            hw = brief["hotwords"]
            args.hotwords = ", ".join(hw) if isinstance(hw, list) else str(hw)
        shots = brief.get("shots", [])
        if not shots:
            raise ValueError(f"No shots[] found in {args.brief}.")
        return brief, shots
    single_shot = {
        "id": "shot010",
        "caption_text": args.text,
        "spoken_text": args.spoken_text or args.text,
        "pad_in": 0.35,
        "pad_out": 0.55,
    }
    return {"fps": args.fps, "shots": [single_shot]}, [single_shot]


def evaluate_attempt(
    args: argparse.Namespace,
    shots: list[dict[str, Any]],
    rate_str: str,
    shots_audio_dir: Path,
    master_wav: Path,
) -> dict[str, Any]:
    shot_wavs: list[Path] = []
    shots_meta: list[dict[str, Any]] = []
    timeline_cursor_frames = 0
    fps = args.fps

    for idx, shot in enumerate(shots):
        shot_id = shot.get("id", f"shot{(idx + 1) * 10:03d}")
        caption_text = str(shot.get("caption_text") or shot.get("narration") or "").strip()
        spoken_text = str(shot.get("spoken_text") or caption_text).strip()
        if not caption_text:
            raise ValueError(f"Shot {shot_id!r} has empty caption_text / narration.")
        pad_in = float(shot.get("pad_in", 0.40 if idx == 0 else 0.28))
        pad_out = float(shot.get("pad_out", 0.85 if idx == len(shots) - 1 else 0.34))
        out_wav = shots_audio_dir / f"{shot_id}.wav"

        if args.input_wav:
            if len(shots) != 1:
                raise ValueError("--input-wav only supports single-segment mode.")
            raw_source = args.input_wav.resolve(strict=True)
            boundaries: list[dict[str, Any]] = []
            seg_info = master_broadcast_voice_segment(
                args.ffmpeg, args.ffprobe, raw_source, out_wav, pad_in, pad_out, fps
            )
        else:
            with tempfile.TemporaryDirectory(prefix=".tts-") as tmp_dir:
                raw_mp3 = Path(tmp_dir) / f"{shot_id}.mp3"
                boundaries = asyncio.run(
                    synthesize_edge_tts(spoken_text, args.voice, rate_str, args.pitch, raw_mp3)
                )
                seg_info = master_broadcast_voice_segment(
                    args.ffmpeg, args.ffprobe, raw_mp3, out_wav, pad_in, pad_out, fps
                )

        units = count_pronounceable_units(spoken_text)
        net_rate = units / max(0.2, seg_info["speech_duration_sec"])
        start_frame = timeline_cursor_frames
        end_frame = start_frame + seg_info["duration_frames"]
        shots_meta.append({
            "id": shot_id,
            "caption_text": caption_text,
            "spoken_text": spoken_text,
            "char_units": units,
            "net_speaking_rate_cps": round(net_rate, 3),
            **seg_info,
            "start_frame": start_frame + 1,
            "end_frame": end_frame,
            "timeline_start_sec": round(start_frame / float(fps), 4),
            "timeline_end_sec": round(end_frame / float(fps), 4),
            "tts_boundaries_count": len(boundaries),
        })
        timeline_cursor_frames = end_frame
        shot_wavs.append(out_wav)

    concat_shot_wavs(args.ffmpeg, shot_wavs, master_wav)
    loudness = measure_ebu_r128(args.ffmpeg, master_wav)
    hotwords = args.hotwords
    asr = transcribe_asr(master_wav, args.asr_backend, args.whisper_model, hotwords=hotwords)

    expected_spoken = "".join(s["spoken_text"] for s in shots_meta)
    expected_chars = list(clean_spoken_chars(expected_spoken))
    actual_chars = list(clean_spoken_chars(asr["text"]))
    expected_py = to_pinyin_syllables(expected_spoken, with_tone=False)
    actual_py = to_pinyin_syllables(asr["text"], with_tone=False)
    expected_py_tone = to_pinyin_syllables(expected_spoken, with_tone=True)
    actual_py_tone = to_pinyin_syllables(asr["text"], with_tone=True)

    if args.asr_backend == "none":
        char_acc = 1.0
        pinyin_acc = 1.0
        tone_acc = 1.0
    else:
        char_acc = max(0.0, 1.0 - levenshtein_distance(expected_chars, actual_chars) / max(1, len(expected_chars)))
        pinyin_acc = max(0.0, 1.0 - levenshtein_distance(expected_py, actual_py) / max(1, len(expected_py)))
        tone_acc = max(0.0, 1.0 - levenshtein_distance(expected_py_tone, actual_py_tone) / max(1, len(expected_py_tone)))

    rates = [s["net_speaking_rate_cps"] for s in shots_meta]
    total_units = sum(s["char_units"] for s in shots_meta)
    total_speech_sec = sum(s["speech_duration_sec"] for s in shots_meta)
    overall_rate = total_units / max(0.2, total_speech_sec)
    rate_cv = (statistics.pstdev(rates) / statistics.mean(rates)) if len(rates) > 1 and statistics.mean(rates) > 0 else 0.0

    checks = {
        "pronunciation_pass": pinyin_acc >= args.min_pinyin_accuracy,
        "speaking_rate_pass": args.min_rate <= overall_rate <= args.max_rate,
        "uniformity_pass": rate_cv <= args.max_cv,
        "loudness_pass": (-18.0 <= loudness["integrated_lufs"] <= -14.0) and (loudness["true_peak_dbtp"] <= -1.0),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "voice": args.voice,
        "rate_setting": rate_str,
        "pitch_setting": args.pitch,
        "fps": fps,
        "total_frames": timeline_cursor_frames,
        "total_duration_sec": round(timeline_cursor_frames / float(fps), 4),
        "metrics": {
            "overall_speaking_rate_cps": round(overall_rate, 3),
            "inter_shot_rate_cv": round(rate_cv, 4),
            "character_accuracy": round(char_acc, 4),
            "pinyin_syllable_accuracy": round(pinyin_acc, 4),
            "pinyin_tone_accuracy": round(tone_acc, 4),
            **loudness,
        },
        "asr": {
            "backend": asr["backend"],
            "expected_clean": "".join(expected_chars),
            "transcribed_clean": "".join(actual_chars),
            "word_count": len(asr["words"]),
        },
        "shots": shots_meta,
    }


def main() -> None:
    args = parse_args()
    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    shots_audio_dir = out_dir / "shots"
    master_wav = out_dir / "voiceover_master.wav"
    srt_path = out_dir / "subtitles.srt"
    report_path = out_dir / "voiceover_qc_report.json"

    brief, shots = load_shots(args)
    if "fps" in brief and args.fps == 24:
        args.fps = int(brief["fps"])

    rate_pct = parse_rate_percent(args.rate)
    ideal_mid_rate = 0.5 * (args.min_rate + args.max_rate)
    report: dict[str, Any] = {}
    history: list[dict[str, Any]] = []

    max_attempts = 1 if args.input_wav else (args.max_retries + 1)
    for attempt in range(1, max_attempts + 1):
        rate_str = format_rate_percent(rate_pct)
        report = evaluate_attempt(args, shots, rate_str, shots_audio_dir, master_wav)
        report["attempt"] = attempt
        history.append({
            "attempt": attempt,
            "rate_setting": rate_str,
            "overall_speaking_rate_cps": report["metrics"]["overall_speaking_rate_cps"],
            "pinyin_syllable_accuracy": report["metrics"]["pinyin_syllable_accuracy"],
            "passed": report["passed"],
        })
        if report["passed"]:
            break
        measured_rate = report["metrics"]["overall_speaking_rate_cps"]
        if not report["checks"]["speaking_rate_pass"] and measured_rate > 0:
            ratio = ideal_mid_rate / measured_rate
            rate_pct = int(round(((100 + rate_pct) * ratio) - 100))
        elif not report["checks"]["pronunciation_pass"]:
            rate_pct -= 5

    cues = build_shot_cues(report["shots"])
    write_srt(cues, srt_path)
    report["attempt_history"] = history
    report["master_wav"] = str(master_wav)
    report["subtitles_srt"] = str(srt_path)
    report["subtitle_cues"] = cues

    if args.brief:
        timed_brief = dict(brief)
        timed_brief["fps"] = args.fps
        timed_brief["total_frames"] = report["total_frames"]
        timed_brief["voiceover_master_wav"] = str(master_wav)
        timed_brief["subtitles_srt"] = str(srt_path)
        meta_by_id = {s["id"]: s for s in report["shots"]}
        updated_shots = []
        for shot in shots:
            sid = shot.get("id")
            merged = dict(shot)
            if sid in meta_by_id:
                m = meta_by_id[sid]
                merged["duration_frames"] = m["duration_frames"]
                merged["timeline_frames"] = [m["start_frame"], m["end_frame"]]
                merged["shot_wav"] = str(shots_audio_dir / f"{sid}.wav")
            updated_shots.append(merged)
        timed_brief["shots"] = updated_shots
        timed_brief_path = out_dir / "cinema_brief_timed.json"
        timed_brief_path.write_text(json.dumps(timed_brief, ensure_ascii=False, indent=2), encoding="utf-8")
        report["timed_brief"] = str(timed_brief_path)

    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "passed": report["passed"],
        "checks": report["checks"],
        "metrics": report["metrics"],
        "master_wav": str(master_wav),
        "subtitles_srt": str(srt_path),
        "qc_report": str(report_path),
        "total_frames": report["total_frames"],
        "total_duration_sec": report["total_duration_sec"],
    }, ensure_ascii=False))
    if not report["passed"]:
        sys.exit("Voiceover 4D QC failed threshold checks; inspect voiceover_qc_report.json.")


if __name__ == "__main__":
    main()

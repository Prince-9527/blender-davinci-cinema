"""Assemble rendered Blender EXR shots, broadcast voiceover, ducked score, 3D LUT, Resolve FCPXML, and 10-bit master."""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
import xml.etree.ElementTree as ET


DEFAULT_WINDOWS_FFMPEG_DIR = Path(r"D:\Program Files (x86)\FFmpeg\bin")


def resolve_media_tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        candidate = DEFAULT_WINDOWS_FFMPEG_DIR / f"{name}.exe"
        if candidate.is_file():
            return str(candidate)
    raise ValueError(f"Cannot find {name!r}. Add FFmpeg to PATH or pass --{name}.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", required=True, type=Path, help="Path to cinema_brief_timed.json.")
    parser.add_argument("--renders-root", required=True, type=Path, help="Directory containing <shot_id>/beauty/*.exr.")
    parser.add_argument("--output-dir", required=True, type=Path, help="Output folder for Resolve FCPXML, LUT, and audio.")
    parser.add_argument("--voiceover", type=Path, help="Override path to voiceover_master.wav.")
    parser.add_argument("--subtitles", type=Path, help="Override path to subtitles.srt.")
    parser.add_argument("--look", choices=("clean_tech_film", "teal_amber_cinema", "warm_kodak_2383", "neutral_rec709"),
                        default="clean_tech_film")
    parser.add_argument("--generate-ambience", action="store_true",
                        help="Synthesize a 48kHz/24-bit cinematic ambient underscore with shot transition pulses.")
    parser.add_argument("--live-resolve", action="store_true",
                        help="Attempt live project/timeline import into a running DaVinci Resolve Studio session.")
    parser.add_argument("--render-master", type=Path,
                        help="Optional path to render a 10-bit ProRes 422 HQ BT.709 master .mov via FFmpeg.")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args()
    args.ffmpeg = resolve_media_tool(args.ffmpeg) if args.ffmpeg in ("ffmpeg", "ffmpeg.exe") else args.ffmpeg
    args.ffprobe = resolve_media_tool(args.ffprobe) if args.ffprobe in ("ffprobe", "ffprobe.exe") else args.ffprobe
    return args


def filmic_s_curve(x: float, contrast: float = 1.08) -> float:
    x = max(0.0, min(1.0, x))
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    centered = x - 0.5
    curved = 0.5 + centered * contrast / (1.0 + abs(centered) * (contrast - 1.0) * 1.6)
    return max(0.0, min(1.0, curved))


def write_asc_cdl(cdl_path: Path, look: str) -> Path:
    presets = {
        "teal_amber_cinema": ((1.04, 1.01, 0.97), (-0.008, 0.002, 0.014), (1.06, 1.04, 0.98), 0.98),
        "clean_tech_film": ((1.02, 1.02, 1.04), (-0.005, 0.001, 0.009), (1.05, 1.05, 1.02), 0.96),
        "warm_kodak_2383": ((1.05, 1.02, 0.95), (-0.004, 0.001, 0.006), (1.08, 1.06, 1.02), 1.02),
        "neutral_rec709": ((1.00, 1.00, 1.00), (0.0, 0.0, 0.0), (1.02, 1.02, 1.02), 1.00),
    }
    slope, offset, power, sat = presets.get(look, presets["clean_tech_film"])
    cdl_path.parent.mkdir(parents=True, exist_ok=True)
    xml_text = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ColorDecisionList xmlns="urn:ASC:CDL:v1.01">\n'
        "  <ColorDecision>\n"
        f'    <ColorCorrection id="Cinema_{look}">\n'
        "      <SOPNode>\n"
        f"        <Slope>{slope[0]:.4f} {slope[1]:.4f} {slope[2]:.4f}</Slope>\n"
        f"        <Offset>{offset[0]:.4f} {offset[1]:.4f} {offset[2]:.4f}</Offset>\n"
        f"        <Power>{power[0]:.4f} {power[1]:.4f} {power[2]:.4f}</Power>\n"
        "      </SOPNode>\n"
        "      <SatNode>\n"
        f"        <Saturation>{sat:.4f}</Saturation>\n"
        "      </SatNode>\n"
        "    </ColorCorrection>\n"
        "  </ColorDecision>\n"
        "</ColorDecisionList>\n"
    )
    cdl_path.write_text(xml_text, encoding="utf-8")
    return cdl_path


def generate_cinema_cube_lut(lut_path: Path, look: str, size: int = 33) -> Path:
    lut_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f'TITLE "BlenderDaVinciCinema_{look}"',
        f"LUT_3D_SIZE {size}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
        "",
    ]
    for b_idx in range(size):
        b_in = b_idx / float(size - 1)
        for g_idx in range(size):
            g_in = g_idx / float(size - 1)
            for r_idx in range(size):
                r_in = r_idx / float(size - 1)
                luma = 0.2126 * r_in + 0.7152 * g_in + 0.0722 * b_in
                shadow_w = (1.0 - luma) ** 1.6
                high_w = luma ** 1.4

                if look == "teal_amber_cinema":
                    r = filmic_s_curve(r_in, 1.12) - 0.022 * shadow_w + 0.026 * high_w
                    g = filmic_s_curve(g_in, 1.10) + 0.006 * shadow_w + 0.008 * high_w
                    b = filmic_s_curve(b_in, 1.10) + 0.032 * shadow_w - 0.024 * high_w
                elif look == "warm_kodak_2383":
                    r = filmic_s_curve(r_in, 1.14) + 0.020 * high_w + 0.006 * shadow_w
                    g = filmic_s_curve(g_in, 1.12) + 0.008 * high_w
                    b = filmic_s_curve(b_in, 1.11) + 0.012 * shadow_w - 0.026 * high_w
                elif look == "clean_tech_film":
                    r = filmic_s_curve(r_in, 1.09) - 0.014 * shadow_w + 0.010 * high_w
                    g = filmic_s_curve(g_in, 1.09) + 0.004 * shadow_w + 0.005 * high_w
                    b = filmic_s_curve(b_in, 1.09) + 0.024 * shadow_w - 0.006 * high_w
                else:
                    r = filmic_s_curve(r_in, 1.04)
                    g = filmic_s_curve(g_in, 1.04)
                    b = filmic_s_curve(b_in, 1.04)

                # Mild cinema saturation density control
                out_luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
                sat = 0.96 if look == "clean_tech_film" else 1.02
                r = max(0.0, min(1.0, out_luma + (r - out_luma) * sat))
                g = max(0.0, min(1.0, out_luma + (g - out_luma) * sat))
                b = max(0.0, min(1.0, out_luma + (b - out_luma) * sat))
                lines.append(f"{r:.6f} {g:.6f} {b:.6f}")
    lut_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lut_path


def synthesize_cinematic_ambience(wav_path: Path, total_duration_sec: float, cut_times_sec: list[float]) -> Path:
    """Generate a subtle, warm 48kHz 16-bit stereo cinematic ambient pad with gentle low-end swells at shot cuts."""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    sr = 48000
    n_samples = max(sr, int(round(total_duration_sec * sr)))
    # D2 (73.42 Hz), A2 (110.0 Hz), E3 (164.81 Hz), F#3 (185.0 Hz) — open cinematic fifth/ninth chord
    freqs = (73.42, 110.00, 164.81, 220.00, 329.63)
    amps = (0.045, 0.038, 0.024, 0.018, 0.009)

    buf = bytearray()
    fade_in = min(1.2, total_duration_sec * 0.15)
    fade_out = min(1.6, total_duration_sec * 0.20)

    for idx in range(n_samples):
        t = idx / float(sr)
        env = 1.0
        if t < fade_in:
            env *= t / max(0.01, fade_in)
        if t > total_duration_sec - fade_out:
            env *= max(0.0, (total_duration_sec - t) / max(0.01, fade_out))

        lfo_l = 0.82 + 0.18 * math.sin(2.0 * math.pi * 0.11 * t)
        lfo_r = 0.82 + 0.18 * math.cos(2.0 * math.pi * 0.09 * t)
        val_l = 0.0
        val_r = 0.0
        for f_idx, (freq, amp) in enumerate(zip(freqs, amps)):
            detune = 1.0 + (0.0018 if f_idx % 2 == 0 else -0.0015)
            val_l += amp * math.sin(2.0 * math.pi * freq * t)
            val_r += amp * math.sin(2.0 * math.pi * (freq * detune) * t + 0.35)

        # Gentle cinematic low-end whoosh/pulse around shot transitions
        pulse = 0.0
        for cut_t in cut_times_sec:
            dt = t - cut_t
            if -0.35 <= dt <= 0.55:
                bell = math.exp(-((dt / 0.22) ** 2))
                pulse += 0.042 * bell * math.sin(2.0 * math.pi * (58.0 - 12.0 * dt) * max(0.0, t))

        left = max(-0.95, min(0.95, (val_l * lfo_l + pulse) * env))
        right = max(-0.95, min(0.95, (val_r * lfo_r + pulse) * env))
        buf += struct.pack("<hh", int(left * 32767.0), int(right * 32767.0))

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(buf))
    return wav_path


def discover_shot_sequences(renders_root: Path, shots: list[dict], fps: int) -> list[dict]:
    discovered = []
    for shot in shots:
        sid = shot["id"]
        beauty_dir = renders_root / sid / "beauty"
        exrs = sorted(beauty_dir.glob("*.exr")) if beauty_dir.is_dir() else []
        if not exrs:
            raise ValueError(f"No rendered beauty EXR frames found in {beauty_dir}.")
        m = None
        for p in exrs:
            stem = p.stem
            digits = ""
            while stem and stem[-1].isdigit():
                digits = stem[-1] + digits
                stem = stem[:-1]
            if digits:
                m = (stem, len(digits), int(digits))
                break
        if m is None:
            raise ValueError(f"Cannot parse frame numbering from {exrs[0]}.")
        prefix, pad_width, first_num = m
        discovered.append({
            "id": sid,
            "beauty_dir": beauty_dir,
            "first_exr": exrs[0],
            "pattern": str(beauty_dir / f"{prefix}%0{pad_width}d.exr"),
            "start_number": first_num,
            "frame_count": len(exrs),
            "expected_frames": int(shot.get("duration_frames", len(exrs))),
            "fps": fps,
            "caption_text": shot.get("caption_text", ""),
            "camera": shot.get("camera", {}),
        })
    return discovered


def write_fcpxml_timeline(
    fcpxml_path: Path,
    project_name: str,
    fps: int,
    width: int,
    height: int,
    shot_media: list[dict],
    voiceover_wav: Path | None,
    ambience_wav: Path | None,
) -> Path:
    fcpxml_path.parent.mkdir(parents=True, exist_ok=True)
    root = ET.Element("fcpxml", version="1.9")
    resources = ET.SubElement(root, "resources")
    fmt_id = "r_fmt"
    ET.SubElement(
        resources, "format",
        id=fmt_id,
        name=f"FFVideoFormat{height}p{fps}",
        frameDuration=f"1/{fps}s",
        width=str(width),
        height=str(height),
        colorSpace="1-1-1 (Rec. 709)",
    )

    total_frames = sum(s["frame_count"] for s in shot_media)
    for idx, s in enumerate(shot_media, start=1):
        res_path = s.get("intermediate_mov") or s["first_exr"]
        asset = ET.SubElement(
            resources, "asset",
            id=f"r_shot_{idx}",
            name=s["id"],
            start="0s",
            duration=f"{s['frame_count']}/{fps}s",
            hasVideo="1",
            hasAudio="0",
            format=fmt_id,
        )
        ET.SubElement(asset, "media-rep", kind="original-media", src=Path(res_path).resolve().as_uri())

    if voiceover_wav and voiceover_wav.is_file():
        vo_asset = ET.SubElement(
            resources, "asset",
            id="r_vo",
            name="Broadcast_Mandarin_Voiceover",
            start="0s",
            duration=f"{total_frames}/{fps}s",
            hasVideo="0",
            hasAudio="1",
            audioSources="1",
            audioChannels="2",
            audioRate="48000",
        )
        ET.SubElement(vo_asset, "media-rep", kind="original-media", src=voiceover_wav.resolve().as_uri())

    if ambience_wav and ambience_wav.is_file():
        amb_asset = ET.SubElement(
            resources, "asset",
            id="r_amb",
            name="Cinema_Ambience_Score",
            start="0s",
            duration=f"{total_frames}/{fps}s",
            hasVideo="0",
            hasAudio="1",
            audioSources="1",
            audioChannels="2",
            audioRate="48000",
        )
        ET.SubElement(amb_asset, "media-rep", kind="original-media", src=ambience_wav.resolve().as_uri())

    library = ET.SubElement(root, "library")
    event = ET.SubElement(library, "event", name=project_name)
    project = ET.SubElement(event, "project", name=f"{project_name}_Cinema_Timeline")
    sequence = ET.SubElement(
        project, "sequence",
        format=fmt_id,
        duration=f"{total_frames}/{fps}s",
        tcStart="0s",
        tcFormat="NDF",
        audioLayout="stereo",
        audioRate="48k",
    )
    spine = ET.SubElement(sequence, "spine")

    cursor_frames = 0
    for idx, s in enumerate(shot_media, start=1):
        clip = ET.SubElement(
            spine, "asset-clip",
            name=s["id"],
            ref=f"r_shot_{idx}",
            offset=f"{cursor_frames}/{fps}s",
            duration=f"{s['frame_count']}/{fps}s",
            start="0s",
            format=fmt_id,
        )
        lens = s.get("camera", {}).get("lens_mm", 50)
        move = s.get("camera", {}).get("move", "cinema")
        ET.SubElement(
            clip, "marker",
            start="0s",
            duration=f"1/{fps}s",
            value=f"{s['id']} | {lens}mm {move} | {s['caption_text'][:24]}",
        )
        if idx == 1:
            if voiceover_wav and voiceover_wav.is_file():
                ET.SubElement(
                    clip, "asset-clip",
                    name="A1_Broadcast_Mandarin",
                    lane="-1",
                    ref="r_vo",
                    offset="0s",
                    duration=f"{total_frames}/{fps}s",
                    start="0s",
                    audioRole="dialogue",
                )
            if ambience_wav and ambience_wav.is_file():
                ET.SubElement(
                    clip, "asset-clip",
                    name="A2_Ambience_Score",
                    lane="-2",
                    ref="r_amb",
                    offset="0s",
                    duration=f"{total_frames}/{fps}s",
                    start="0s",
                    audioRole="music",
                )
        cursor_frames += s["frame_count"]

    ET.indent(root, space="  ")
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    fcpxml_path.write_bytes(xml_bytes)
    return fcpxml_path


def try_live_resolve_import(fcpxml_path: Path, srt_path: Path | None, project_name: str) -> dict:
    if os.name == "nt" and not os.environ.get("RESOLVE_SCRIPT_LIB"):
        for candidate in (
            Path(r"D:\Program Files (x86)\DaVinci Resolve\fusionscript.dll"),
            Path(r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll"),
        ):
            if candidate.is_file():
                os.environ["RESOLVE_SCRIPT_LIB"] = str(candidate)
                break
    try:
        import DaVinciResolveScript as dvr  # type: ignore
    except ImportError:
        api_dir = os.environ.get(
            "RESOLVE_SCRIPT_API",
            r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting",
        )
        mod_dir = Path(api_dir) / "Modules"
        if mod_dir.is_dir():
            sys.path.insert(0, str(mod_dir))
        try:
            import DaVinciResolveScript as dvr  # type: ignore
        except Exception as exc:
            return {"connected": False, "reason": f"DaVinciResolveScript import unavailable: {exc}"}

    resolve = dvr.scriptapp("Resolve")
    if resolve is None:
        return {
            "connected": False,
            "reason": "scriptapp('Resolve') returned None (Free edition 21.1+ or External Scripting not set to Local).",
        }
    pm = resolve.GetProjectManager()
    project = pm.GetCurrentProject() or pm.CreateProject(project_name)
    mp = project.GetMediaPool()
    tl = mp.ImportTimelineFromFile(str(fcpxml_path), {"timelineName": f"{project_name}_V202612301"})
    if srt_path and srt_path.is_file():
        mp.ImportMedia([str(srt_path)])
    return {
        "connected": True,
        "resolve_version": resolve.GetVersionString(),
        "project": project.GetName(),
        "timeline_imported": bool(tl),
    }


def escape_lut_filter_path(path: Path) -> str:
    raw = str(path.resolve()).replace("\\", "/")
    return raw.replace(":", "\\:").replace("'", "\\'")


def render_prores_cinema_master(
    ffmpeg: str,
    shot_media: list[dict],
    lut_path: Path,
    voiceover_wav: Path | None,
    ambience_wav: Path | None,
    master_mov: Path,
    width: int,
    height: int,
    fps: int,
) -> Path:
    master_mov.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".cinema-master-") as tmp_dir:
        tmp = Path(tmp_dir)
        # Copy LUT into temp directory with simple filename to avoid colon/space escaping issues in lut3d
        local_lut = tmp / "grade.cube"
        shutil.copy2(lut_path, local_lut)
        lut_arg = escape_lut_filter_path(local_lut)

        shot_movs: list[Path] = []
        for idx, s in enumerate(shot_media, start=1):
            seg_mov = tmp / f"seg_{idx:03d}.mov"
            # Decode linear EXR -> highlight rolloff tonemap + bt709 transfer via zscale -> 3D cinema LUT -> subtle vignette -> 10-bit ProRes 422 HQ
            vf = (
                "zscale=pin=bt709:tin=linear:p=bt709:t=linear,tonemap=hable:desat=0:peak=2.5,"
                f"zscale=pin=bt709:tin=linear:p=bt709:t=bt709,scale={width}:{height}:flags=lanczos,"
                f"lut3d=file='{lut_arg}':interp=tetrahedral,"
                "vignette=angle=0.28,"
                "format=yuv422p10le,"
                "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
            )
            cmd = [
                ffmpeg, "-hide_banner", "-nostdin", "-y",
                "-framerate", str(fps),
                "-start_number", str(s["start_number"]),
                "-i", s["pattern"],
                "-frames:v", str(s["frame_count"]),
                "-vf", vf,
                "-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le",
                "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                str(seg_mov),
            ]
            subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8", errors="replace")
            shot_movs.append(seg_mov)

        concat_txt = tmp / "shots.txt"
        concat_txt.write_text(
            "\n".join(f"file '{str(p).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for p in shot_movs),
            encoding="utf-8",
        )
        video_only_mov = tmp / "video_concat.mov"
        subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-y", "-f", "concat", "-safe", "0",
             "-i", str(concat_txt), "-c", "copy", str(video_only_mov)],
            check=True, capture_output=True, encoding="utf-8", errors="replace",
        )

        mixed_audio = tmp / "final_mix.wav"
        total_sec = sum(s["frame_count"] for s in shot_media) / float(fps)
        if voiceover_wav and voiceover_wav.is_file() and ambience_wav and ambience_wav.is_file():
            # Sidechain duck ambience under broadcast Mandarin voiceover, then EBU R128 master to -15 LUFS / -1.5 dBTP
            fc = (
                "[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,asplit=2[vo_sc][vo_mix];"
                "[1:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,volume=0.55[bg];"
                "[bg][vo_sc]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=420[bg_duck];"
                "[vo_mix][bg_duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                f"loudnorm=I=-15.0:TP=-1.5:LRA=8.0,atrim=0:{total_sec:.6f}[aout]"
            )
            subprocess.run(
                [ffmpeg, "-hide_banner", "-nostdin", "-y",
                 "-i", str(voiceover_wav), "-i", str(ambience_wav),
                 "-filter_complex", fc, "-map", "[aout]",
                 "-ar", "48000", "-ac", "2", "-c:a", "pcm_s24le", str(mixed_audio)],
                check=True, capture_output=True, encoding="utf-8", errors="replace",
            )
        elif voiceover_wav and voiceover_wav.is_file():
            shutil.copy2(voiceover_wav, mixed_audio)
        elif ambience_wav and ambience_wav.is_file():
            shutil.copy2(ambience_wav, mixed_audio)

        mux_cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(video_only_mov)]
        if mixed_audio.is_file():
            mux_cmd += ["-i", str(mixed_audio), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "pcm_s24le"]
        else:
            mux_cmd += ["-map", "0:v:0", "-c:v", "copy"]
        mux_cmd += [
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
            "-movflags", "+write_colr", str(master_mov),
        ]
        subprocess.run(mux_cmd, check=True, capture_output=True, encoding="utf-8", errors="replace")
    return master_mov


def main() -> None:
    args = parse_args()
    brief = json.loads(args.brief.read_text(encoding="utf-8"))
    project_name = brief.get("project_name", "Cinema_Project")
    fps = int(brief.get("fps", 24))
    res = brief.get("resolution", [1920, 1080])
    width, height = int(res[0]), int(res[1])

    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    renders_root = args.renders_root.resolve(strict=True)

    shot_media = discover_shot_sequences(renders_root, brief["shots"], fps)
    total_frames = sum(s["frame_count"] for s in shot_media)
    total_duration_sec = total_frames / float(fps)

    lut_path = generate_cinema_cube_lut(out_dir / "grading" / f"{args.look}.cube", args.look)
    cdl_path = write_asc_cdl(out_dir / "grading" / f"{args.look}.cdl", args.look)

    vo_path = args.voiceover or (Path(brief["voiceover_master_wav"]) if brief.get("voiceover_master_wav") else None)
    srt_src = args.subtitles or (Path(brief["subtitles_srt"]) if brief.get("subtitles_srt") else None)

    resolve_srt = None
    if srt_src and srt_src.is_file():
        resolve_srt = out_dir / "resolve" / "resolve_subtitles.srt"
        resolve_srt.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(srt_src, resolve_srt)

    ambience_wav = None
    if args.generate_ambience:
        cut_times = []
        acc = 0
        for s in shot_media[:-1]:
            acc += s["frame_count"]
            cut_times.append(acc / float(fps))
        ambience_wav = synthesize_cinematic_ambience(
            out_dir / "audio" / "ambience_score.wav", total_duration_sec, cut_times
        )

    fcpxml_path = write_fcpxml_timeline(
        out_dir / "resolve" / "timeline.fcpxml",
        project_name, fps, width, height, shot_media, vo_path, ambience_wav,
    )

    live_status = {"connected": False, "reason": "Skipped (--live-resolve not requested)."}
    if args.live_resolve:
        live_status = try_live_resolve_import(fcpxml_path, resolve_srt, project_name)

    master_mov = None
    if args.render_master:
        master_mov = render_prores_cinema_master(
            args.ffmpeg, shot_media, lut_path, vo_path, ambience_wav,
            args.render_master.resolve(), width, height, fps,
        )

    manifest = {
        "project_name": project_name,
        "fps": fps,
        "resolution": [width, height],
        "total_frames": total_frames,
        "total_duration_sec": round(total_duration_sec, 4),
        "look_lut": str(lut_path),
        "look_cdl": str(cdl_path),
        "fcpxml_timeline": str(fcpxml_path),
        "resolve_subtitles_srt": str(resolve_srt) if resolve_srt else None,
        "voiceover_wav": str(vo_path) if vo_path else None,
        "ambience_score_wav": str(ambience_wav) if ambience_wav else None,
        "live_resolve": live_status,
        "master_mov": str(master_mov) if master_mov else None,
    }
    (out_dir / "resolve_handoff.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()

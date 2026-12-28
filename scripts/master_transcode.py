"""Encode and verify a tagged SDR BT.709 master for MP4 delivery."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
import os
import shlex
import shutil
import subprocess
import tempfile
import sys


PROFILES = {
    "hevc10": ("libx265", "hevc", "hvc1", "yuv420p10le", "slow", 18),
    "av1": ("libsvtav1", "av1", "av01", "yuv420p10le", "6", 26),
    "h264": ("libx264", "h264", "avc1", "yuv420p", "slow", 17),
}
COLOR = {"color_primaries": "bt709", "color_transfer": "bt709", "color_space": "bt709"}
UNKNOWN = {None, "unknown", "unspecified", "reserved"}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--profile", choices=PROFILES, default="hevc10")
    parser.add_argument("--preset")
    parser.add_argument("--crf", type=int)
    parser.add_argument("--ffmpeg", default="ffmpeg", help="Executable name or full path.")
    parser.add_argument("--ffprobe", default="ffprobe", help="Executable name or full path.")
    parser.add_argument("--confirm-bt709", action="store_true", help="Confirm missing BT.709 tags from the master settings.")
    parser.add_argument("--input-range", choices=("tv", "pc"), help="Confirm limited or full range when the master is untagged.")
    parser.add_argument("--audio-track", type=int, help="Zero-based audio stream index for a master with multiple mixes.")
    parser.add_argument("--dry-run", action="store_true", help="Probe input and print the planned encode command.")
    args = parser.parse_args()
    max_crf = 63 if args.profile == "av1" else 51
    if args.crf is not None and not 0 <= args.crf <= max_crf:
        parser.error(f"{args.profile} CRF must be in the range 0–{max_crf}.")
    return args


def probe(ffprobe, path):
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_streams", "-of", "json", str(path)],
        capture_output=True, encoding="utf-8", errors="replace", check=True,
    )
    streams = json.loads(result.stdout)["streams"]
    video = [stream for stream in streams if stream["codec_type"] == "video"
             and not stream.get("disposition", {}).get("attached_pic")]
    audio = [stream for stream in streams if stream["codec_type"] == "audio"]
    if len(video) != 1:
        raise ValueError(f"Expected one video stream in {path.name}, found {len(video)}.")
    return video[0], audio


def frame_rate(stream):
    try:
        rate = Fraction(stream.get("avg_frame_rate", "0"))
    except (ValueError, ZeroDivisionError):
        rate = Fraction(0)
    if rate <= 0:
        raise ValueError("The effective frame rate could not be verified.")
    return rate


def check_master(args, video, audio):
    for key, expected in COLOR.items():
        value = video.get(key)
        if value != expected and not (value in UNKNOWN and args.confirm_bt709):
            raise ValueError(f"Input {key} is {value or 'missing'}, expected {expected}. Check the Resolve export.")
    tagged_range = video.get("color_range")
    if tagged_range in UNKNOWN:
        tagged_range = args.input_range
    elif args.input_range is not None and args.input_range != tagged_range:
        raise ValueError("--input-range conflicts with the master metadata.")
    if tagged_range not in {"tv", "pc"}:
        raise ValueError("Master range is unknown. Confirm it in Resolve before passing --input-range.")
    if any(video[key] <= 0 or video[key] % 2 for key in ("width", "height")):
        raise ValueError("A 4:2:0 delivery requires positive even width and height.")
    if video.get("field_order") not in {None, "unknown", "progressive"}:
        raise ValueError("Export a progressive master before encoding.")
    frame_rate(video)
    if ((args.profile != "h264") and
        not any(token in video.get("pix_fmt", "") for token in ("10le", "12le", "14le", "16le", "10be", "12be", "14be", "16be"))):
        raise ValueError("Use a 10-bit or higher integer-pixel master for this profile.")
    if args.audio_track is None:
        if len(audio) > 1:
            raise ValueError("Master has several audio tracks. Select the intended mix with --audio-track.")
        selected = audio[0] if audio else None
    elif 0 <= args.audio_track < len(audio):
        selected = audio[args.audio_track]
    else:
        raise ValueError("--audio-track is outside the master audio streams.")
    return tagged_range, selected


def build_command(args, video, audio, input_range, destination):
    encoder, _, tag, pixel_format, preset, crf = PROFILES[args.profile]
    if args.profile == "av1":
        available = subprocess.run(
            [args.ffmpeg, "-hide_banner", "-encoders"], capture_output=True,
            encoding="utf-8", errors="replace", check=True,
        ).stdout
        encoders = {fields[1] for line in available.splitlines()
                    if len(fields := line.split()) >= 2 and fields[0].startswith("V")}
        encoder = next((name for name in ("libsvtav1", "libaom-av1") if name in encoders), None)
        if encoder is None:
            raise ValueError("AV1 requires an FFmpeg build with libsvtav1 or libaom-av1.")
    speed_option = "-cpu-used" if encoder == "libaom-av1" else "-preset"
    # Carry the verified SDR interpretation onto the frames passed to the encoder.
    video_filter = (f"scale=in_range={input_range}:out_range=tv,"
                    "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709")
    command = [
        args.ffmpeg, "-hide_banner", "-nostdin", "-n", "-i", str(args.input),
        "-map", f"0:{video['index']}", "-c:v", encoder, "-tag:v", tag,
        speed_option, args.preset or preset, "-crf", str(crf if args.crf is None else args.crf),
        "-vf", video_filter, "-pix_fmt", pixel_format,
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-color_range", "tv", "-fps_mode", "passthrough", "-movflags", "+faststart+write_colr",
    ]
    if args.profile == "hevc10":
        command += ["-x265-params", "sao=0:aq-mode=3:aq-strength=0.8"]
    if encoder == "libaom-av1":
        command += ["-b:v", "0"]
    if audio:
        command += ["-map", f"0:{audio['index']}", "-c:a", "aac", "-b:a", "256k", "-ar", "48000"]
    return command + [str(destination)]


def verify(args, destination, master, audio_input):
    video, audio = probe(args.ffprobe, destination)
    _, codec, tag, pixel_format, _, _ = PROFILES[args.profile]
    expected = {
        **COLOR, "codec_name": codec, "codec_tag_string": tag, "pix_fmt": pixel_format,
        "color_range": "tv", "width": master["width"], "height": master["height"],
    }
    for key, value in expected.items():
        if video.get(key) != value:
            raise ValueError(f"Output {key} is {video.get(key)!r}, expected {value!r}.")
    if frame_rate(video) != frame_rate(master):
        raise ValueError("Output frame rate differs from the master.")
    if str(master.get("nb_frames", "")).isdigit() and video.get("nb_frames") != master["nb_frames"]:
        raise ValueError("Output frame count differs from the master.")
    if len(audio) != int(audio_input is not None):
        raise ValueError("Unexpected number of output audio streams.")
    if audio and (audio[0].get("codec_name"), audio[0].get("sample_rate"), audio[0].get("channels")) != (
        "aac", "48000", audio_input.get("channels")
    ):
        raise ValueError("Output audio codec, sample rate or channel count differs from expected.")
    return {**expected, "frame_rate": str(frame_rate(video)), "frame_count": video.get("nb_frames"),
            "audio_channels": audio[0].get("channels") if audio else 0}


def publish_file(encoded, destination):
    if os.name == "nt":
        # Windows rename in the same volume fails if the destination already exists.
        encoded.rename(destination)
    else:
        # A same-filesystem hard link publishes atomically without replacing an existing file.
        os.link(encoded, destination)


def main():
    args = parse_args()
    args.input = args.input.resolve(strict=True)
    # Resolve the parent only, so an existing output symlink cannot be followed.
    args.output = args.output.parent.resolve() / args.output.name
    if not args.input.is_file() or args.output.suffix.lower() != ".mp4":
        raise ValueError("Provide a master file and a .mp4 destination.")
    if args.output.exists() or args.output.is_symlink():
        raise ValueError("Output already exists. Choose a new file name.")
    for executable in (args.ffmpeg, args.ffprobe):
        if not shutil.which(executable):
            raise ValueError(f"Cannot find {executable!r}. Supply its path or add it to PATH.")
    video, audio = probe(args.ffprobe, args.input)
    input_range, selected = check_master(args, video, audio)
    if args.dry_run:
        command = build_command(args, video, selected, input_range, args.output)
        print(subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command))
        return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".cinema-", dir=args.output.parent) as staging:
        candidate = Path(staging) / "encode.mp4"
        subprocess.run(build_command(args, video, selected, input_range, candidate), check=True)
        report = verify(args, candidate, video, selected)
        publish_file(candidate, args.output)
    print(json.dumps({"output": str(args.output), **report}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr.strip(), file=sys.stderr)
        sys.exit(f"Media tool failed with exit code {error.returncode}.")
    except (OSError, ValueError) as error:
        sys.exit(str(error))

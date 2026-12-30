"""Configure a Blender 5.x work copy for DaVinci Resolve single-layer EXR pass handoff."""

import argparse
import json
from pathlib import Path
import sys

import bpy


def parse_resolution(value):
    parts = value.lower().split("x")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise argparse.ArgumentTypeError("Use WIDTHxHEIGHT, e.g. 1920x1080 or 2048x858.")
    width, height = int(parts[0]), int(parts[1])
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise argparse.ArgumentTypeError("Resolution width and height must be positive even integers.")
    return width, height


def parse_args(argv=None):
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path, help="New or empty render directory.")
    parser.add_argument("--save-as", required=True, type=Path, help="New .blend work copy.")
    parser.add_argument("--color-mode", choices=("aces", "agx"), required=True)
    parser.add_argument("--view-layer", help="Defaults to the current view layer.")
    parser.add_argument("--camera", help="Optional camera object name to activate for this shot.")
    parser.add_argument("--frame-start", type=int, help="Optional shot start frame.")
    parser.add_argument("--frame-end", type=int, help="Optional shot end frame (inclusive).")
    parser.add_argument("--resolution", type=parse_resolution, help="Optional WIDTHxHEIGHT override.")
    parser.add_argument("--samples", type=int, default=256)
    parser.add_argument("--noise-threshold", type=float, default=0.015)
    parser.add_argument("--fps", type=int, help="Override with an integer frame rate.")
    parser.add_argument("--motion-blur", action="store_true", help="Enable a 180-degree shutter.")
    parser.add_argument("--beauty-codec", choices=("ZIP", "DWAB"), default="ZIP")
    parser.add_argument("--device", choices=("KEEP", "AUTO", "GPU", "CPU"), default="KEEP")
    parser.add_argument("--denoiser", choices=("OIDN", "OPTIX", "AUTO"), default="OIDN")
    parser.add_argument("--headless-cpu-comp", action="store_true")
    parser.add_argument("--replace-compositor", action="store_true",
                        help="Replace an existing scene compositor tree with the cinema EXR pass tree.")
    for group in ("hero", "mid", "bg"):
        parser.add_argument(f"--{group}-id", action="append", default=[], metavar="OBJECT")
    args = parser.parse_args(argv)
    if not 1 <= args.samples <= 4096 or not 0 < args.noise_threshold <= 1:
        parser.error("Use 1–4096 samples and a noise threshold greater than 0 and at most 1.")
    if args.fps is not None and not 1 <= args.fps <= 120:
        parser.error("--fps must be 1–120.")
    if args.frame_start is not None and args.frame_end is not None and args.frame_end < args.frame_start:
        parser.error("--frame-end must be greater than or equal to --frame-start.")
    return args


def maybe_enable_cycles_device(scene, device_mode):
    if device_mode == "KEEP":
        return scene.cycles.device
    if device_mode == "CPU":
        scene.cycles.device = "CPU"
        return "CPU"
    prefs = bpy.context.preferences.addons.get("cycles")
    if prefs is not None:
        cprefs = prefs.preferences
        for backend in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
            try:
                cprefs.compute_device_type = backend
                cprefs.get_devices()
                gpu_devs = [d for d in cprefs.devices if d.type != "CPU"]
                if gpu_devs:
                    for dev in cprefs.devices:
                        dev.use = dev.type != "CPU"
                    scene.cycles.device = "GPU"
                    return f"GPU({backend})"
            except Exception:
                continue
    if device_mode == "GPU":
        raise ValueError("No Cycles GPU compute backend was found on this machine.")
    scene.cycles.device = "CPU"
    return "CPU"


def preflight(scene, layer, args, groups, require_saved_blend=True):
    if bpy.app.version < (5, 0, 0):
        raise ValueError("The helper requires Blender 5.x. Use the manual route for 4.5.")
    if require_saved_blend and not bpy.data.filepath:
        raise ValueError("Load a saved input .blend before running this helper.")
    args.save_as = args.save_as.resolve()
    args.output_dir = args.output_dir.resolve()
    if args.save_as.suffix.lower() != ".blend" or args.save_as.exists():
        raise ValueError("--save-as must point to a new .blend file.")
    if args.save_as.is_relative_to(args.output_dir):
        raise ValueError("Keep the .blend outside the frame output directory.")
    if args.output_dir.exists() and (not args.output_dir.is_dir() or any(args.output_dir.iterdir())):
        raise ValueError("Choose a new or empty output directory.")
    if scene.compositing_node_group is not None and not args.replace_compositor:
        raise ValueError("This scene already has a compositor. Pass --replace-compositor or merge manually.")
    if args.camera:
        cam_obj = bpy.data.objects.get(args.camera)
        if cam_obj is None or cam_obj.type != "CAMERA":
            raise ValueError(f"Camera {args.camera!r} was not found or is not a CAMERA object.")
        scene.camera = cam_obj
    if scene.camera is None or not layer.use:
        raise ValueError("The active scene needs a camera and the chosen view layer must be enabled.")
    expected = {"aces": "ACEScg", "agx": "Linear Rec.709"}[args.color_mode]
    actual = bpy.data.colorspace.working_space
    if actual != expected:
        raise ValueError(f"Working space is {actual!r}. {args.color_mode} requires {expected!r}.")
    names = [name for members in groups.values() for name in members]
    if len(names) != len(set(names)):
        raise ValueError("Use each object name at most once across the matte groups.")
    for name in names:
        if not name.strip() or name != name.strip() or any(ch in name for ch in ",<>\r\n"):
            raise ValueError(f"Object name {name!r} cannot be passed to Cryptomatte unambiguously.")
        obj = layer.objects.get(name)
        if obj is None or obj.hide_render:
            raise ValueError(f"Object {name!r} is missing from {layer.name!r} or disabled for rendering.")


def configure_render(scene, layer, args, has_matte):
    render = scene.render
    render.engine = "CYCLES"
    if args.fps is not None:
        render.fps, render.fps_base = args.fps, 1.0
    if args.frame_start is not None:
        scene.frame_start = args.frame_start
    if args.frame_end is not None:
        scene.frame_end = args.frame_end
    if args.resolution is not None:
        render.resolution_x, render.resolution_y = args.resolution
        render.resolution_percentage = 100
    if args.motion_blur:
        render.use_motion_blur = True
        render.motion_blur_shutter = 0.5
    render.use_compositing = True
    if args.headless_cpu_comp:
        render.compositor_device = "CPU"

    active_device = maybe_enable_cycles_device(scene, args.device)

    cycles = scene.cycles
    cycles.use_adaptive_sampling = True
    cycles.adaptive_threshold = args.noise_threshold
    cycles.samples = args.samples
    cycles.use_animated_seed = True
    cycles.use_denoising = True
    use_optix_denoiser = (
        args.denoiser == "OPTIX"
        or (args.denoiser == "AUTO" and str(active_device).startswith("GPU(OPTIX)"))
    )
    if use_optix_denoiser:
        try:
            cycles.denoiser = "OPTIX"
            cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        except Exception:
            use_optix_denoiser = False
    if not use_optix_denoiser:
        cycles.denoiser = "OPENIMAGEDENOISE"
        cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        cycles.denoising_prefilter = "ACCURATE"
        if hasattr(cycles, "denoising_quality"):
            cycles.denoising_quality = "HIGH"

    scene.view_settings.view_transform = {"aces": "ACES 2.0", "agx": "AgX"}[args.color_mode]
    layer.use_pass_mist = True
    layer.use_pass_cryptomatte_object = has_matte

    render.use_file_extension = True
    render.use_overwrite = False
    render.filepath = str(args.output_dir / "beauty" / "beauty_")
    set_exr(render.image_settings, "RGBA", "16", args.beauty_codec)
    return active_device


def set_exr(image_settings, channels, depth, codec):
    image_settings.media_type = "IMAGE"
    image_settings.file_format = "OPEN_EXR"
    image_settings.color_mode = channels
    image_settings.color_depth = depth
    image_settings.exr_codec = codec
    image_settings.color_management = "FOLLOW_SCENE"


def auxiliary_exr(tree, args, name, source, depth, position):
    node = tree.nodes.new("CompositorNodeOutputFile")
    node.label = name
    node.location = position
    node.directory = str(args.output_dir / name)
    node.file_name = name + "_"
    node.save_as_render = False
    set_exr(node.format, "RGB", depth, "ZIP")
    node.file_output_items.clear()
    node.file_output_items.new("RGBA", name)
    tree.links.new(source, node.inputs[name])


def configure_compositor(scene, layer, args, groups):
    tree = bpy.data.node_groups.new("Cinema pass handoff", "CompositorNodeTree")
    scene.compositing_node_group = tree
    tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    layers = tree.nodes.new("CompositorNodeRLayers")
    layers.scene = scene
    layers.layer = layer.name
    layers.location = (-500, 180)
    output = tree.nodes.new("NodeGroupOutput")
    output.location = (560, 180)
    tree.links.new(layers.outputs["Image"], output.inputs["Image"])
    auxiliary_exr(tree, args, "mist", layers.outputs["Mist"], "32", (560, -50))

    if any(groups.values()):
        pack = tree.nodes.new("CompositorNodeCombineColor")
        pack.location = (300, -300)
        pack.inputs["Alpha"].default_value = 1.0
        for index, (channel, names) in enumerate(groups.items()):
            pack.inputs[channel].default_value = 0.0
            if not names:
                continue
            crypto = tree.nodes.new("CompositorNodeCryptomatteV2")
            crypto.label = f"{channel}: {', '.join(names)}"
            crypto.location = (-230, -250 - index * 190)
            crypto.source = "RENDER"
            crypto.scene = scene
            crypto.layer_name = f"{layer.name}.CryptoObject"
            crypto.matte_id = ",".join(names)
            tree.links.new(crypto.outputs["Matte"], pack.inputs[channel])
        auxiliary_exr(tree, args, "idmatte", pack.outputs["Image"], "16", (560, -320))


def configure_pipeline(args, require_saved_blend=True):
    scene = bpy.context.scene
    layer = scene.view_layers.get(args.view_layer) if args.view_layer else bpy.context.view_layer
    if layer is None:
        raise ValueError(f"View layer {args.view_layer!r} was not found.")
    groups = {"Red": args.hero_id, "Green": args.mid_id, "Blue": args.bg_id}
    has_matte = any(groups.values())
    preflight(scene, layer, args, groups, require_saved_blend=require_saved_blend)
    active_device = configure_render(scene, layer, args, has_matte)
    configure_compositor(scene, layer, args, groups)
    args.save_as.parent.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "beauty").mkdir(parents=True, exist_ok=True)
    (args.output_dir / "mist").mkdir(parents=True, exist_ok=True)
    if has_matte:
        (args.output_dir / "idmatte").mkdir(parents=True, exist_ok=True)
    if bpy.ops.wm.save_as_mainfile(filepath=str(args.save_as), copy=True, relative_remap=True) != {"FINISHED"}:
        raise RuntimeError("Blender did not save the configured work copy.")
    return {
        "blend": str(args.save_as),
        "output_directory": str(args.output_dir),
        "scene": scene.name,
        "camera": scene.camera.name if scene.camera else None,
        "view_layer": layer.name,
        "working_space": bpy.data.colorspace.working_space,
        "cycles_device": active_device,
        "frames_inclusive": [scene.frame_start, scene.frame_end],
        "frame_step": scene.frame_step,
        "fps": scene.render.fps / scene.render.fps_base,
        "resolution": [scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage],
        "matte_channels": groups if has_matte else None,
    }


def main():
    args = parse_args()
    summary = configure_pipeline(args, require_saved_blend=True)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()

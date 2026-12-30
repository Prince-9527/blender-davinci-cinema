"""Build a precision metric Blender 5.x cinema shot (collections, PBR materials, camera rig, lighting, and EXR passes)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import setup_blender_cinema_pipeline as pass_pipeline  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--brief", type=Path, help="Path to cinema_brief.json or cinema_brief_timed.json.")
    source.add_argument("--spec", type=Path, help="Standalone single-shot JSON specification.")
    parser.add_argument("--shot-id", help="Shot ID to build when --brief has multiple shots.")
    parser.add_argument("--builder-script", type=Path,
                        help="Optional Python file defining build_model(bpy, scene, collections, materials, shot, brief).")
    parser.add_argument("--output-dir", required=True, type=Path, help="Empty shot render output directory.")
    parser.add_argument("--save-as", required=True, type=Path, help="Destination .blend work copy.")
    parser.add_argument("--color-mode", choices=("agx", "aces"), default="agx")
    parser.add_argument("--samples", type=int, default=128)
    parser.add_argument("--noise-threshold", type=float, default=0.02)
    parser.add_argument("--device", choices=("KEEP", "AUTO", "GPU", "CPU"), default="AUTO")
    parser.add_argument("--denoiser", choices=("OIDN", "OPTIX", "AUTO"), default="AUTO")
    parser.add_argument("--headless-cpu-comp", action="store_true")
    parser.add_argument("--render-mode", choices=("none", "qc", "all"), default="none",
                        help="Save .blend only (none), render start/mid/end QC frames (qc), or render full shot (all).")
    return parser.parse_args(argv)


def clear_default_scene(scene):
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0


def ensure_collections(scene):
    names = ("COL_Hero", "COL_Midground", "COL_Environment", "COL_Lights", "COL_Cameras")
    cols = {}
    for name in names:
        col = bpy.data.collections.get(name)
        if col is None:
            col = bpy.data.collections.new(name)
            scene.collection.children.link(col)
        cols[name] = col
    return cols


def link_exclusively(obj, target_col):
    for col in list(obj.users_collection):
        col.objects.unlink(obj)
    target_col.objects.link(obj)


def set_bsdf_input(bsdf, name, value):
    sock = bsdf.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def build_pbr_material_library():
    presets = {
        "anodized_titanium": {"base": (0.10, 0.12, 0.15, 1.0), "metallic": 0.90, "roughness": 0.28, "noise_amp": 0.06},
        "brushed_steel": {"base": (0.52, 0.55, 0.60, 1.0), "metallic": 0.96, "roughness": 0.22, "noise_amp": 0.07},
        "copper_gold": {"base": (0.82, 0.49, 0.22, 1.0), "metallic": 0.98, "roughness": 0.18, "noise_amp": 0.04},
        "ceramic_white": {"base": (0.82, 0.83, 0.85, 1.0), "metallic": 0.0, "roughness": 0.16, "noise_amp": 0.03},
        "matte_carbon": {"base": (0.045, 0.048, 0.055, 1.0), "metallic": 0.15, "roughness": 0.44, "noise_amp": 0.08},
        "optical_glass": {"base": (0.94, 0.97, 1.0, 1.0), "metallic": 0.0, "roughness": 0.03, "transmission": 0.96},
        "emissive_cyan": {"base": (0.06, 0.55, 0.95, 1.0), "metallic": 0.0, "roughness": 0.15,
                          "emission": (0.10, 0.72, 1.0, 1.0), "emission_strength": 8.5},
        "emissive_amber": {"base": (0.95, 0.48, 0.08, 1.0), "metallic": 0.0, "roughness": 0.15,
                           "emission": (1.0, 0.52, 0.12, 1.0), "emission_strength": 7.0},
        "studio_floor": {"base": (0.025, 0.028, 0.034, 1.0), "metallic": 0.08, "roughness": 0.34, "noise_amp": 0.10},
    }
    mats = {}
    for name, cfg in presets.items():
        mat = bpy.data.materials.get(name) or bpy.data.materials.new(name=name)
        if mat.node_tree is None:
            mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (360, 0)
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.location = (40, 0)
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        set_bsdf_input(bsdf, "Base Color", cfg["base"])
        set_bsdf_input(bsdf, "Metallic", cfg["metallic"])
        set_bsdf_input(bsdf, "Roughness", cfg["roughness"])
        set_bsdf_input(bsdf, "IOR", 1.52)
        if "transmission" in cfg:
            set_bsdf_input(bsdf, "Transmission Weight", cfg["transmission"])
        if "emission" in cfg:
            set_bsdf_input(bsdf, "Emission Color", cfg["emission"])
            set_bsdf_input(bsdf, "Emission Strength", cfg["emission_strength"])

        amp = cfg.get("noise_amp", 0.0)
        if amp > 0:
            tex_coord = nt.nodes.new("ShaderNodeTexCoord")
            tex_coord.location = (-680, -140)
            noise = nt.nodes.new("ShaderNodeTexNoise")
            noise.location = (-460, -140)
            noise.inputs["Scale"].default_value = 42.0
            noise.inputs["Detail"].default_value = 8.0
            noise.inputs["Roughness"].default_value = 0.6
            ramp = nt.nodes.new("ShaderNodeMapRange")
            ramp.location = (-220, -140)
            ramp.inputs["From Min"].default_value = 0.25
            ramp.inputs["From Max"].default_value = 0.75
            ramp.inputs["To Min"].default_value = max(0.02, cfg["roughness"] - amp * 0.5)
            ramp.inputs["To Max"].default_value = min(0.95, cfg["roughness"] + amp * 0.5)
            nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])
            nt.links.new(noise.outputs["Fac"], ramp.inputs["Value"])
            nt.links.new(ramp.outputs["Result"], bsdf.inputs["Roughness"])
        mats[name] = mat
    return mats


def polish_hard_surface(obj, bevel_width=0.004, segments=3):
    if obj.type != "MESH":
        return
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.select_set(False)
    poly_count = len(obj.data.polygons)
    if poly_count:
        obj.data.polygons.foreach_set("use_smooth", [True] * poly_count)
    bevel = obj.modifiers.new("CinemaBevel", "BEVEL")
    bevel.width = bevel_width
    bevel.segments = segments
    bevel.limit_method = "ANGLE"
    bevel.angle_limit = math.radians(28.0)
    bevel.harden_normals = True
    wn = obj.modifiers.new("CinemaWeightedNormal", "WEIGHTED_NORMAL")
    wn.keep_sharp = True


def build_declarative_objects(spec_objects, collections, materials):
    role_to_col = {
        "hero": collections["COL_Hero"],
        "mid": collections["COL_Midground"],
        "bg": collections["COL_Environment"],
    }
    created = {"hero": [], "mid": [], "bg": []}
    for item in spec_objects:
        shape = item.get("shape", "box")
        name = item["name"]
        loc = tuple(item.get("location", (0.0, 0.0, 0.0)))
        rot_deg = item.get("rotation_deg", (0.0, 0.0, 0.0))
        rot = tuple(math.radians(v) for v in rot_deg)
        size = item.get("dimensions", (1.0, 1.0, 1.0))
        role = item.get("role", "hero")

        if shape == "box":
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc, rotation=rot)
            obj = bpy.context.active_object
            obj.scale = tuple(size)
        elif shape == "cylinder":
            radius = float(item.get("radius", size[0] * 0.5))
            depth = float(item.get("depth", size[2]))
            verts = int(item.get("vertices", 64))
            bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=radius, depth=depth, location=loc, rotation=rot)
            obj = bpy.context.active_object
        elif shape == "torus":
            major_r = float(item.get("major_radius", 0.5))
            minor_r = float(item.get("minor_radius", 0.06))
            bpy.ops.mesh.primitive_torus_add(
                major_segments=72, minor_segments=28, major_radius=major_r, minor_radius=minor_r,
                location=loc, rotation=rot,
            )
            obj = bpy.context.active_object
        elif shape == "plane":
            bpy.ops.mesh.primitive_plane_add(size=1.0, location=loc, rotation=rot)
            obj = bpy.context.active_object
            obj.scale = (size[0], size[1], 1.0)
        else:
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=float(item.get("radius", 0.4)), location=loc)
            obj = bpy.context.active_object

        obj.name = name
        bevel_w = float(item.get("bevel", 0.004 if shape in ("box", "cylinder") else 0.0))
        if bevel_w > 0:
            polish_hard_surface(obj, bevel_width=bevel_w)
        else:
            poly_count = len(obj.data.polygons)
            if poly_count:
                obj.data.polygons.foreach_set("use_smooth", [True] * poly_count)

        mat_name = item.get("material", "anodized_titanium")
        if mat_name in materials:
            if obj.data.materials:
                obj.data.materials[0] = materials[mat_name]
            else:
                obj.data.materials.append(materials[mat_name])

        link_exclusively(obj, role_to_col.get(role, collections["COL_Midground"]))
        if role in created:
            created[role].append(obj.name)

        anim = item.get("animation")
        if anim:
            f_start, f_end = int(anim.get("start_frame", 1)), int(anim.get("end_frame", 72))
            if "end_location" in anim:
                obj.location = loc
                obj.keyframe_insert(data_path="location", frame=f_start)
                obj.location = tuple(anim["end_location"])
                obj.keyframe_insert(data_path="location", frame=f_end)
            if "spin_deg" in anim:
                obj.rotation_euler = rot
                obj.keyframe_insert(data_path="rotation_euler", frame=f_start)
                spin = tuple(rot[i] + math.radians(anim["spin_deg"][i]) for i in range(3))
                obj.rotation_euler = spin
                obj.keyframe_insert(data_path="rotation_euler", frame=f_end)
    return created


def setup_cinematic_lighting(scene, col_lights, preset="tech_noir"):
    world = scene.world or bpy.data.worlds.new("CinemaWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        if preset == "warm_industrial":
            bg.inputs[0].default_value = (0.012, 0.011, 0.010, 1.0)
            bg.inputs[1].default_value = 0.35
        else:
            bg.inputs[0].default_value = (0.007, 0.010, 0.016, 1.0)
            bg.inputs[1].default_value = 0.30
    if hasattr(world, "mist_settings"):
        world.mist_settings.use_mist = True
        world.mist_settings.start = 1.2
        world.mist_settings.depth = 16.0
        world.mist_settings.falloff = "QUADRATIC"

    configs = {
        "tech_noir": [
            ("LIGHT_Key", (2.8, -2.4, 3.2), 2.4, 240.0, (1.0, 0.95, 0.88)),
            ("LIGHT_Fill", (-3.4, -2.2, 1.8), 3.2, 55.0, (0.68, 0.82, 1.0)),
            ("LIGHT_Rim", (-1.8, 3.0, 2.5), 1.5, 320.0, (0.35, 0.78, 1.0)),
        ],
        "warm_industrial": [
            ("LIGHT_Key", (2.6, -2.5, 3.0), 2.2, 260.0, (1.0, 0.84, 0.66)),
            ("LIGHT_Fill", (-3.2, -2.0, 1.9), 3.0, 48.0, (0.62, 0.76, 0.96)),
            ("LIGHT_Rim", (1.6, 2.8, 2.3), 1.4, 290.0, (1.0, 0.68, 0.38)),
        ],
    }
    rig = configs.get(preset, configs["tech_noir"])
    aim_origin = Vector((0.0, 0.0, 0.45))
    for lname, pos, size, energy, color in rig:
        ldata = bpy.data.lights.new(name=lname, type="AREA")
        ldata.shape = "RECTANGLE"
        ldata.size = size
        ldata.size_y = size * 0.65
        ldata.energy = energy
        ldata.color = color
        lobj = bpy.data.objects.new(name=lname, object_data=ldata)
        lobj.location = pos
        direction = aim_origin - Vector(pos)
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        link_exclusively(lobj, col_lights)


def apply_keyframe_easing(obj, interpolation="BEZIER"):
    if not obj.animation_data or not obj.animation_data.action:
        return
    action = obj.animation_data.action
    fcurves = getattr(action, "fcurves", None)
    if fcurves is None and hasattr(action, "layers"):
        for layer in action.layers:
            for strip in getattr(layer, "strips", []):
                for bag in getattr(strip, "channelbags", []):
                    for fc in getattr(bag, "fcurves", []):
                        for kp in fc.keyframe_points:
                            kp.interpolation = interpolation
                            kp.easing = "EASE_IN_OUT"
        return
    for fc in fcurves or []:
        for kp in fc.keyframe_points:
            kp.interpolation = interpolation
            kp.easing = "EASE_IN_OUT"


def setup_cinema_camera(scene, col_cameras, shot_id, cam_cfg, frame_start, frame_end):
    focus_name = f"EMPTY_Focus_{shot_id}"
    focus_obj = bpy.data.objects.new(focus_name, None)
    focus_obj.empty_display_type = "PLAIN_AXES"
    focus_obj.empty_display_size = 0.12
    link_exclusively(focus_obj, col_cameras)

    cam_name = f"CAM_{shot_id}"
    cam_data = bpy.data.cameras.new(cam_name)
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36.0
    cam_data.lens = float(cam_cfg.get("lens_mm", 50.0))
    cam_data.clip_start = 0.02
    cam_data.clip_end = 250.0
    cam_data.dof.use_dof = bool(cam_cfg.get("use_dof", True))
    cam_data.dof.focus_object = focus_obj
    cam_data.dof.aperture_fstop = float(cam_cfg.get("fstop", 2.8))

    cam_obj = bpy.data.objects.new(cam_name, cam_data)
    link_exclusively(cam_obj, col_cameras)
    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = focus_obj
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    move = cam_cfg.get("move", "dolly_in")
    focus_start = tuple(cam_cfg.get("focus_start", cam_cfg.get("target", (0.0, 0.0, 0.42))))
    focus_end = tuple(cam_cfg.get("focus_end", focus_start))

    if "start_pos" in cam_cfg and "end_pos" in cam_cfg:
        start_pos = tuple(cam_cfg["start_pos"])
        end_pos = tuple(cam_cfg["end_pos"])
    elif move == "orbit":
        radius = float(cam_cfg.get("radius", 2.8))
        height = float(cam_cfg.get("height", 1.15))
        a0 = math.radians(float(cam_cfg.get("angle_start_deg", -32.0)))
        a1 = math.radians(float(cam_cfg.get("angle_end_deg", 24.0)))
        start_pos = (focus_start[0] + radius * math.sin(a0), focus_start[1] - radius * math.cos(a0), height)
        end_pos = (focus_end[0] + radius * math.sin(a1), focus_end[1] - radius * math.cos(a1), height * 1.04)
    elif move == "crane":
        dist = float(cam_cfg.get("distance", 3.4))
        start_pos = (focus_start[0] + dist * 0.45, focus_start[1] - dist, float(cam_cfg.get("height_start", 2.1)))
        end_pos = (focus_end[0] + dist * 0.28, focus_end[1] - dist * 0.86, float(cam_cfg.get("height_end", 0.95)))
    elif move in ("push_in", "rack_focus"):
        dist = float(cam_cfg.get("distance", 1.75))
        start_pos = (focus_start[0] + 0.42, focus_start[1] - dist, focus_start[2] + 0.32)
        end_pos = (focus_end[0] + 0.26, focus_end[1] - dist * 0.76, focus_end[2] + 0.22)
    else:  # dolly_in / default
        dist = float(cam_cfg.get("distance", 2.9))
        start_pos = (focus_start[0] + 0.65, focus_start[1] - dist, focus_start[2] + 0.68)
        end_pos = (focus_end[0] + 0.45, focus_end[1] - dist * 0.78, focus_end[2] + 0.52)

    focus_obj.location = focus_start
    focus_obj.keyframe_insert(data_path="location", frame=frame_start)
    focus_obj.location = focus_end
    focus_obj.keyframe_insert(data_path="location", frame=frame_end)

    cam_obj.location = start_pos
    cam_obj.keyframe_insert(data_path="location", frame=frame_start)
    cam_obj.location = end_pos
    cam_obj.keyframe_insert(data_path="location", frame=frame_end)

    interp = cam_cfg.get("interpolation", "BEZIER")
    apply_keyframe_easing(cam_obj, interp)
    apply_keyframe_easing(focus_obj, interp)
    scene.camera = cam_obj
    return cam_obj


def load_shot_and_brief(args):
    if args.spec:
        shot = json.loads(args.spec.read_text(encoding="utf-8"))
        return {"fps": shot.get("fps", 24), "resolution": shot.get("resolution", [1920, 1080])}, shot
    brief = json.loads(args.brief.read_text(encoding="utf-8"))
    shots = brief.get("shots", [])
    if not shots:
        raise ValueError("No shots[] found in brief.")
    if args.shot_id:
        matches = [s for s in shots if s.get("id") == args.shot_id]
        if not matches:
            raise ValueError(f"Shot {args.shot_id!r} not found in brief.")
        return brief, matches[0]
    return brief, shots[0]


def main():
    args = parse_args()
    brief, shot = load_shot_and_brief(args)
    shot_id = shot.get("id", "shot010")
    fps = int(brief.get("fps", 24))
    res = shot.get("resolution") or brief.get("resolution") or [1920, 1080]
    duration_frames = int(shot.get("duration_frames", 72))
    frame_start = 1
    frame_end = max(2, duration_frames)

    scene = bpy.context.scene
    expected_ws = {"aces": "ACEScg", "agx": "Linear Rec.709"}[args.color_mode]
    if bpy.data.colorspace.working_space != expected_ws:
        if hasattr(bpy.ops.wm, "set_working_color_space"):
            bpy.ops.wm.set_working_color_space(working_space=expected_ws)
        if bpy.data.colorspace.working_space != expected_ws:
            raise ValueError(f"Working space is {bpy.data.colorspace.working_space!r}; switch blend file to {expected_ws!r}.")

    if not bpy.data.filepath:
        clear_default_scene(scene)
    collections = ensure_collections(scene)
    materials = build_pbr_material_library()

    created_roles = {"hero": [], "mid": [], "bg": []}
    builder_path = args.builder_script
    if builder_path is None and brief.get("builder_script"):
        candidate = Path(brief["builder_script"])
        if not candidate.is_absolute() and args.brief:
            candidate = (args.brief.parent / candidate).resolve()
        builder_path = candidate

    if builder_path is not None:
        builder_path = builder_path.resolve(strict=True)
        spec_mod = importlib.util.spec_from_file_location("custom_cinema_builder", str(builder_path))
        module = importlib.util.module_from_spec(spec_mod)
        spec_mod.loader.exec_module(module)
        result = module.build_model(
            bpy=bpy,
            scene=scene,
            collections=collections,
            materials=materials,
            shot=shot,
            brief=brief,
            polish_hard_surface=polish_hard_surface,
            link_exclusively=link_exclusively,
        )
        if isinstance(result, dict):
            for key in ("hero", "mid", "bg"):
                created_roles[key].extend(result.get(key, []))
    elif shot.get("objects") or brief.get("objects"):
        objs = shot.get("objects") or brief.get("objects")
        created_roles = build_declarative_objects(objs, collections, materials)

    if not any(col.objects for name, col in collections.items() if name == "COL_Lights"):
        setup_cinematic_lighting(scene, collections["COL_Lights"], preset=shot.get("lighting", brief.get("lighting", "tech_noir")))

    cam_obj = setup_cinema_camera(scene, collections["COL_Cameras"], shot_id, shot.get("camera", {}), frame_start, frame_end)

    hero_ids = shot.get("hero_ids") or created_roles["hero"] or [o.name for o in collections["COL_Hero"].objects if not o.hide_render]
    mid_ids = shot.get("mid_ids") or created_roles["mid"] or [o.name for o in collections["COL_Midground"].objects if not o.hide_render]
    bg_ids = shot.get("bg_ids") or created_roles["bg"] or [o.name for o in collections["COL_Environment"].objects if not o.hide_render]

    pipeline_argv = [
        "--output-dir", str(args.output_dir),
        "--save-as", str(args.save_as),
        "--color-mode", args.color_mode,
        "--camera", cam_obj.name,
        "--frame-start", str(frame_start),
        "--frame-end", str(frame_end),
        "--resolution", f"{int(res[0])}x{int(res[1])}",
        "--fps", str(fps),
        "--samples", str(args.samples),
        "--noise-threshold", str(args.noise_threshold),
        "--device", args.device,
        "--denoiser", args.denoiser,
        "--motion-blur",
        "--replace-compositor",
    ]
    if args.headless_cpu_comp:
        pipeline_argv.append("--headless-cpu-comp")
    for hid in hero_ids:
        pipeline_argv += ["--hero-id", hid]
    for mid in mid_ids:
        pipeline_argv += ["--mid-id", mid]
    for bid in bg_ids:
        pipeline_argv += ["--bg-id", bid]

    p_args = pass_pipeline.parse_args(pipeline_argv)
    summary = pass_pipeline.configure_pipeline(p_args, require_saved_blend=False)

    rendered_frames = []
    if args.render_mode == "qc":
        orig_start, orig_end = scene.frame_start, scene.frame_end
        mid_frame = max(frame_start, (frame_start + frame_end) // 2)
        for fnum in sorted({frame_start, mid_frame, frame_end}):
            scene.frame_start = fnum
            scene.frame_end = fnum
            bpy.ops.render.render(animation=True)
            rendered_frames.append(fnum)
        scene.frame_start, scene.frame_end = orig_start, orig_end
    elif args.render_mode == "all":
        bpy.ops.render.render(animation=True)
        rendered_frames = list(range(frame_start, frame_end + 1))

    summary["shot_id"] = shot_id
    summary["render_mode"] = args.render_mode
    summary["rendered_frames_count"] = len(rendered_frames)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()

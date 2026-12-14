# pylint: disable=c-extension-no-member
"""Headless preview render. Blender runs this with a JSON spec after --."""

import json
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector


def spec_path() -> Path:
    """The spec is the last argument Blender forwards after --."""
    for arg in reversed(sys.argv):
        if arg.endswith(".json"):
            return Path(arg)
    raise SystemExit("preview spec json was not passed")


def clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def import_mesh(path: Path, units: str) -> None:
    suffix = path.suffix.lower()
    if suffix == ".stl":
        bpy.ops.wm.stl_import(filepath=str(path))
    elif suffix == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    elif suffix == ".ply":
        bpy.ops.wm.ply_import(filepath=str(path))
    else:
        raise SystemExit(f"cannot preview {suffix}")
    if units != "mm":
        return
    for obj in list(bpy.data.objects):
        if obj.type != "MESH":
            continue
        obj.scale = (0.001, 0.001, 0.001)
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.transform_apply(scale=True)
        obj.select_set(False)


def mesh_objects():
    return [
        obj
        for obj in bpy.data.objects
        if obj.type == "MESH" and not obj.name.startswith("modelctl_")
    ]


def measure():
    """Triangle count and bounds in millimeters, excluding preview helpers."""
    triangles = 0
    lowest = Vector((1e9, 1e9, 1e9))
    highest = Vector((-1e9, -1e9, -1e9))
    for obj in mesh_objects():
        for polygon in obj.data.polygons:
            triangles += max(len(polygon.vertices) - 2, 1)
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            lowest.x = min(lowest.x, world.x)
            lowest.y = min(lowest.y, world.y)
            lowest.z = min(lowest.z, world.z)
            highest.x = max(highest.x, world.x)
            highest.y = max(highest.y, world.y)
            highest.z = max(highest.z, world.z)
    if not mesh_objects():
        return 0, None, Vector((0, 0, 0)), Vector((1, 1, 1))
    bbox_mm = [
        lowest.x * 1000,
        lowest.y * 1000,
        lowest.z * 1000,
        highest.x * 1000,
        highest.y * 1000,
        highest.z * 1000,
    ]
    return triangles, bbox_mm, lowest, highest


def add_scale_ref(lowest: Vector, highest: Vector, height_m: float) -> None:
    """A standing silhouette and a 10 cm bar, in meters."""
    center = (lowest + highest) * 0.5
    width = max(highest.x - lowest.x, 0.05)
    bpy.ops.mesh.primitive_cube_add(
        size=1, location=(highest.x + width * 0.6 + 0.2, center.y, height_m / 2)
    )
    silhouette = bpy.context.object
    silhouette.name = "modelctl_silhouette"
    silhouette.scale = (0.2, 0.08, height_m / 2)
    bpy.ops.object.transform_apply(scale=True)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(center.x, lowest.y - 0.15, 0.005))
    scale_bar = bpy.context.object
    scale_bar.name = "modelctl_scale_bar"
    scale_bar.scale = (0.05, 0.005, 0.005)
    bpy.ops.object.transform_apply(scale=True)


def look_at(camera, target: Vector) -> None:
    direction = target - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def camera_for(view: str, lowest: Vector, highest: Vector):
    center = (lowest + highest) * 0.5
    span = max(highest.x - lowest.x, highest.y - lowest.y, highest.z - lowest.z, 0.2)
    dist = span * 2.8
    offsets = {
        "front": Vector((0, -dist, span * 0.15)),
        "side": Vector((dist, 0, span * 0.15)),
        "three-quarter": Vector((dist * 0.75, -dist * 0.75, dist * 0.45)),
        "top": Vector((0, -span * 0.05, dist)),
    }
    bpy.ops.object.camera_add(location=center + offsets[view])
    camera = bpy.context.object
    look_at(camera, center)
    bpy.context.scene.camera = camera
    return camera


def choose_device(requested: str) -> str:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    if hasattr(prefs, "refresh_devices"):
        prefs.refresh_devices()
    elif hasattr(prefs, "get_devices"):
        prefs.get_devices()
    hip = [device for device in prefs.devices if device.type == "HIP"]
    if requested == "hip" or (requested == "auto" and hip):
        if not hip:
            raise SystemExit("Cycles has no HIP device")
        prefs.compute_device_type = "HIP"
        for device in prefs.devices:
            device.use = device.type == "HIP"
        bpy.context.scene.cycles.device = "GPU"
        return "HIP " + hip[0].name
    for device in prefs.devices:
        device.use = device.type == "CPU"
    bpy.context.scene.cycles.device = "CPU"
    return "CPU"


def apply_engine(engine: str, device: str) -> tuple[str, str]:
    scene = bpy.context.scene
    if engine == "workbench":
        scene.render.engine = "BLENDER_WORKBENCH"
        return "BLENDER_WORKBENCH", "CPU"
    if engine == "eevee":
        scene.render.engine = "BLENDER_EEVEE"
        return "BLENDER_EEVEE", "GPU"
    scene.render.engine = "CYCLES"
    scene.cycles.samples = int(bpy.context.scene.get("modelctl_samples", 32))
    scene.cycles.use_denoising = False
    return "CYCLES", choose_device(device)


def add_light() -> None:
    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs[1].default_value = 0.8
    bpy.ops.object.light_add(type="SUN", location=(2, -2, 4))
    bpy.context.object.data.energy = 4


def main() -> None:
    spec = json.loads(spec_path().read_text(encoding="utf-8"))
    source = Path(spec["source"])
    if source.suffix.lower() != ".blend":
        clear_scene()
        import_mesh(source, spec["units"])
    triangles, bbox_mm, lowest, highest = measure()
    if spec.get("scale_ref_m"):
        add_scale_ref(lowest, highest, float(spec["scale_ref_m"]))
        _triangles, _bbox, lowest, highest = measure()
        # The helpers are excluded by name, so remeasure the subject bounds
        # and then expand the camera frame to include the silhouette.
        lowest, highest = frame_bounds(lowest, highest)
    add_light()
    bpy.context.scene["modelctl_samples"] = spec["samples"]
    engine_name, device_name = apply_engine(spec["engine"], spec["device"])
    scene = bpy.context.scene
    scene.render.resolution_x = spec["width"]
    scene.render.resolution_y = spec["height"]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.cycles.samples = spec["samples"]
    started = time.perf_counter()
    for view, destination in spec["views"].items():
        camera_for(view, lowest, highest)
        scene.render.filepath = destination
        bpy.ops.render.render(write_still=True)
    sidecar = {
        "engine": engine_name,
        "device": device_name,
        "triangles": triangles,
        "bbox_mm": bbox_mm,
        "seconds": round(time.perf_counter() - started, 3),
        "views": spec["views"],
    }
    Path(spec["sidecar"]).write_text(json.dumps(sidecar), encoding="utf-8")


def frame_bounds(lowest: Vector, highest: Vector) -> tuple[Vector, Vector]:
    """Expand bounds so the silhouette and scale bar sit in frame."""
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            lowest.x = min(lowest.x, world.x)
            lowest.y = min(lowest.y, world.y)
            lowest.z = min(lowest.z, world.z)
            highest.x = max(highest.x, world.x)
            highest.y = max(highest.y, world.y)
            highest.z = max(highest.z, world.z)
    return lowest, highest


if __name__ == "__main__":
    main()

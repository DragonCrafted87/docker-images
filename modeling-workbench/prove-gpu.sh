#!/usr/bin/env bash
# Run on runewyrm. prove.sh stays GPU-free so CI can run it.
set -euo pipefail

cd "$(dirname "$0")"

image=ghcr.io/dragoncrafted87/modeling-workbench:edge
if ! docker image inspect "$image" > /dev/null 2>&1; then
    ./build.sh
fi

if [ ! -e /dev/kfd ] || [ ! -e /dev/dri/renderD128 ]; then
    echo "prove-gpu.sh needs /dev/kfd and /dev/dri/renderD128" >&2
    exit 1
fi

render_gid=$(getent group render | cut -d: -f3)
video_gid=$(getent group video | cut -d: -f3)
if [ -z "$render_gid" ] || [ -z "$video_gid" ]; then
    echo "the render and video groups are required" >&2
    exit 1
fi

root=$(mktemp -d)
work="$root/work"
cache="$root/cache"
mkdir -p "$work/gpu/src" "$cache"
chmod -R a+rwx "$root"
cleanup() {
    docker run --rm --user 0 --entrypoint /bin/rm \
        -v "$root:/cleanup" \
        "$image" \
        -rf /cleanup >/dev/null 2>&1 || true
    rm -rf "$root" || true
}
trap cleanup EXIT

run() {
    docker run --rm \
        --user 1001:1001 \
        --read-only \
        --network none \
        --cap-drop ALL \
        --security-opt no-new-privileges \
        --device /dev/kfd \
        --device /dev/dri/renderD128 \
        --group-add "$render_gid" \
        --group-add "$video_gid" \
        --tmpfs /tmp:exec,size=4g \
        -e HOME=/cache/home \
        -e HIP_VISIBLE_DEVICES=0 \
        -e XDG_CACHE_HOME=/cache/xdg \
        -e TMPDIR=/tmp \
        -v "$work:/work" \
        -v "$cache:/cache" \
        "$image" \
        "$@"
}

run rocminfo > "$root/rocminfo.txt"
grep -q gfx1100 "$root/rocminfo.txt"
grep -q "7900 XTX" "$root/rocminfo.txt"

doctor=$(run modelctl doctor --json)
printf '%s\n' "$doctor" > "$root/doctor.json"
python3 - "$root/doctor.json" << 'PY'
import json
import sys

payload = json.loads(open(sys.argv[1], encoding="utf-8").read())
if not payload["ok"] or not payload["gfx1100"]:
    raise SystemExit(json.dumps(payload, indent=2))
kinds = {device["type"] for device in payload["cycles_devices"]}
if "HIP" not in kinds:
    raise SystemExit("Cycles did not list a HIP device")
print("rocminfo gfx1100 ok")
PY

# A tiny scene so the render does not depend on a project file.
run blender --background --factory-startup --python-expr \
    "import bpy; bpy.ops.mesh.primitive_cube_add(); bpy.ops.wm.save_as_mainfile(filepath='/work/gpu/cube.blend')"

cycles=$(run modelctl preview /work/gpu/cube.blend \
        --json \
        --engine cycles \
        --device hip \
        --views front \
        --samples 16 \
        --resolution 320x180 \
        --units m \
    --timeout 180)
printf '%s\n' "$cycles" > "$root/cycles.json"
python3 - "$root/cycles.json" "$work" << 'PY'
import json
import pathlib
import sys

payload = json.loads(open(sys.argv[1], encoding="utf-8").read())
work = pathlib.Path(sys.argv[2])
if not payload["ok"] or not str(payload["device"]).startswith("HIP"):
    raise SystemExit(json.dumps(payload, indent=2))
png = payload["files"][0]
if png.startswith("/work/"):
    png = work / png.removeprefix("/work/")
else:
    png = pathlib.Path(png)
if png.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
    raise SystemExit("cycles preview is not a png")
print("cycles hip ok", payload["render_seconds"])
PY

eevee=$(run modelctl preview /work/gpu/cube.blend \
        --json \
        --engine eevee \
        --views front \
        --resolution 320x180 \
        --units m \
        --gpu-backend vulkan \
        --no-gpu-fallback \
    --timeout 180)
printf '%s\n' "$eevee" > "$root/eevee.json"
python3 - "$root/eevee.json" "$work" << 'PY'
import json
import pathlib
import sys

payload = json.loads(open(sys.argv[1], encoding="utf-8").read())
work = pathlib.Path(sys.argv[2])
if not payload["ok"] or payload["engine"] != "BLENDER_EEVEE":
    raise SystemExit(json.dumps(payload, indent=2))
png = payload["files"][0]
if png.startswith("/work/"):
    png = work / png.removeprefix("/work/")
else:
    png = pathlib.Path(png)
if png.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
    raise SystemExit("eevee preview is not a png")
print("eevee ok", payload["render_seconds"])
PY

printf 'modeling-workbench gpu prove ok\n'

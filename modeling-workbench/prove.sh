#!/usr/bin/env bash
# GPU-free checks. Cycles runs on the CPU, build123d writes the four exports,
# and both MCP servers answer a startup handshake.
set -euo pipefail

cd "$(dirname "$0")"

image=ghcr.io/dragoncrafted87/modeling-workbench:edge
./build.sh

user=$(docker inspect --format '{{.Config.User}}' "$image")
if [ "$user" != "1001:1001" ]; then
    printf 'user is %s\n' "$user" >&2
    exit 1
fi

entrypoint=$(docker inspect --format '{{json .Config.Entrypoint}}' "$image")
if [ "$entrypoint" != '["/usr/bin/tini","--"]' ]; then
    printf 'entrypoint is %s\n' "$entrypoint" >&2
    exit 1
fi

ports=$(docker inspect --format '{{json .Config.ExposedPorts}}' "$image")
if [ "$ports" != "null" ]; then
    printf 'exposed ports %s\n' "$ports" >&2
    exit 1
fi

root=$(mktemp -d)
work="$root/work"
cache="$root/cache"
mkdir -p "$work/prove/src" "$cache"
cp examples/box_export.py "$work/prove/src/box_export.py"
cp examples/leaf_blade.py "$work/prove/src/leaf_blade.py"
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
        --tmpfs /tmp:exec,size=2g \
        -e HOME=/cache/home \
        -e HIP_VISIBLE_DEVICES=0 \
        -e XDG_CACHE_HOME=/cache/xdg \
        -e TMPDIR=/tmp \
        -v "$work:/work" \
        -v "$cache:/cache" \
        "$image" \
        "$@"
}

doctor=$(run modelctl doctor --json)
printf '%s\n' "$doctor" > "$root/doctor.json"
python3 - "$root/doctor.json" << 'PY'
import json
import sys

payload = json.loads(open(sys.argv[1], encoding="utf-8").read())
if not payload["ok"]:
    raise SystemExit(json.dumps(payload, indent=2))
versions = payload["versions"]
expected = {
    "blender": "5.3.1",
    "build123d": "0.13.0",
    "build123d_mcp": "0.3.92",
    "trimesh": "5.2.5",
    "vrm": "4.10.5",
    "mcp_addon": "1.0.3",
}
for key, value in expected.items():
    if versions.get(key) != value:
        raise SystemExit(f"{key} is {versions.get(key)}")
if payload["gfx1100"]:
    raise SystemExit("doctor reported a GPU in the CPU prove")
print("doctor ok")
PY

cad=$(run modelctl cad run /work/prove/src/box_export.py \
        --json \
        --engine cycles \
        --device cpu \
        --samples 1 \
        --resolution 64 \
    --timeout 300)
printf '%s\n' "$cad" > "$root/cad.json"
python3 - "$root/cad.json" "$work" << 'PY'
import json
import pathlib
import sys

payload = json.loads(open(sys.argv[1], encoding="utf-8").read())
work = pathlib.Path(sys.argv[2])
if not payload["ok"]:
    raise SystemExit(json.dumps(payload, indent=2))
exports = work / "prove" / "exports"
for name in ("box.step", "box.stl", "plate.dxf", "plate.svg"):
    path = exports / name
    if not path.is_file() or path.stat().st_size < 20:
        raise SystemExit(f"missing {path}")
step = payload["measurements"]["steps"][0]
if abs(step["volume_mm3"] - 6000) > 0.1:
    raise SystemExit(f"volume {step['volume_mm3']}")
units = payload["measurements"]["dxf_units"][0]["units"]
if units != 4:
    raise SystemExit(f"dxf units {units}")
sheet = payload["preview"]["sheet"]
if sheet.startswith("/work/"):
    sheet = work / sheet.removeprefix("/work/")
else:
    sheet = pathlib.Path(sheet)
if sheet.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
    raise SystemExit("contact sheet is not a png")
if payload["preview"]["device"] != "CPU":
    raise SystemExit(payload["preview"]["device"])
print("cad and cpu cycles ok")
PY

leaf=$(run modelctl cad run /work/prove/src/leaf_blade.py \
        --json \
        --no-preview \
    --timeout 180)
printf '%s\n' "$leaf" > "$root/leaf.json"
python3 - "$root/leaf.json" "$work" << 'PY'
import json
import pathlib
import sys

payload = json.loads(open(sys.argv[1], encoding="utf-8").read())
if not payload["ok"]:
    raise SystemExit(json.dumps(payload, indent=2))
exports = pathlib.Path(sys.argv[2]) / "prove" / "exports"
for name in ("blade.step", "blade.stl", "blade-outline.dxf", "blade-outline.svg"):
    path = exports / name
    if not path.is_file() or path.stat().st_size < 20:
        raise SystemExit(f"missing {path}")
print("leaf blade ok")
PY

for server in build123d blender; do
    check=$(run modelctl mcp check "$server" --json)
    printf '%s\n' "$check" > "$root/mcp-$server.json"
    python3 - "$root/mcp-$server.json" "$server" << 'PY'
import json
import sys

payload = json.loads(open(sys.argv[1], encoding="utf-8").read())
server = sys.argv[2]
if not payload["ok"] or not payload["tools"]:
    raise SystemExit(json.dumps(payload, indent=2))
if server == "blender" and "get_objects_summary" not in payload["tools"]:
    raise SystemExit("blender mcp tools missing get_objects_summary")
print(server, "mcp", len(payload["tools"]), "tools")
PY
done

run bash -c 'mkdir -p /tmp/blender_prove/blender_mcp && printf x >/tmp/blender_prove/blender_mcp/shot.png && modelctl mcp collect --dest /work/prove/previews --json' \
    > "$root/collect.json"
python3 - "$root/collect.json" "$work/prove/previews/shot.png" << 'PY'
import json
import pathlib
import sys

payload = json.loads(open(sys.argv[1], encoding="utf-8").read())
copied = pathlib.Path(sys.argv[2])
if not payload["ok"] or not copied.is_file():
    raise SystemExit(json.dumps(payload))
print("mcp collect ok")
PY

printf 'modeling-workbench prove ok\n'

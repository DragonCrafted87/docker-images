#!/usr/bin/env bash
# Build the Blender MCP add-on from the pinned tree and install both extensions
# into the seed home. Blender reads that seed at runtime from a writable copy.
set -euo pipefail

export HOME=/opt/model-seed
mkdir -p "$HOME"

blender --background --command extension build \
    --source-dir /tmp/src/blender_mcp/addon/blender_mcp_addon \
    --output-filepath /tmp/mcp-1.0.3.zip \
    --valid-tags ""

blender --background --python-expr "import bpy; print('preferences-ready')"

install_zip() {
    local zip=$1
    if blender --background --command extension install-file -e "$zip"; then
        return 0
    fi
    blender --background --command extension repo-list
    local repo
    repo=$(blender --background --command extension repo-list | awk '/^Repository:/{gsub(/"/, "", $2); print $2; exit}')
    if [ -z "$repo" ]; then
        repo=$(blender --background --command extension repo-list | awk 'NF && $1 !~ /^Repository/ && $1 ~ /:$/ {sub(/:$/, "", $1); print $1; exit}')
    fi
    if [ -z "$repo" ]; then
        echo "no blender extension repository" >&2
        exit 1
    fi
    blender --background --command extension install-file -r "$repo" -e "$zip"
}

install_zip /tmp/mcp-1.0.3.zip
install_zip /tmp/vrm.zip

python3 - << 'PY'
import pathlib
import sys

root = pathlib.Path("/opt/model-seed")
manifests = list(root.glob("**/blender_manifest.toml"))
ids = set()
for path in manifests:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith('id = "'):
            ids.add(line.split('"')[1])
missing = {"mcp", "vrm"} - ids
if missing:
    sys.exit(f"extensions missing from seed: {sorted(missing)}")
print("extensions", sorted(ids))
PY

blender --background --python-expr "import bpy; bpy.ops.wm.save_as_mainfile(filepath='/tmp/empty.blend')"
# Blender block-buffers its startup print when stdout is a pipe. A pty
# makes "MCP server started" visible, and the port shows the socket is up.
script -q -f -e -c \
    "blender --background --online-mode /tmp/empty.blend --command blender_mcp --host 127.0.0.1 --port 9876" \
    /dev/null > /tmp/mcp-install.log 2>&1 &
server=$!
ready=0
for _ in $(seq 1 40); do
    if python3 -c 'import socket; s = socket.create_connection(("127.0.0.1", 9876), 1); s.close()' \
        2> /dev/null \
        && grep -q "MCP server started" /tmp/mcp-install.log \
        && kill -0 "$server" 2> /dev/null; then
        ready=1
        break
    fi
    if ! kill -0 "$server" 2> /dev/null; then
        break
    fi
    sleep 1
done
kill "$server" 2> /dev/null || true
wait "$server" 2> /dev/null || true
if [ "$ready" != 1 ]; then
    cat /tmp/mcp-install.log >&2
    echo "blender mcp did not start during the image build" >&2
    exit 1
fi

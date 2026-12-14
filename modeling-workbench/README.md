# modeling-workbench

`build.sh` tags `ghcr.io/dragoncrafted87/modeling-workbench:edge`. The image is an amd64 GPU workbench for headless Blender and build123d. Agents drive it with `modelctl` and with MCP over stdio. It does not publish `latest`.

A tag `modeling-workbench-v1.0.0` publishes the image as `1.0.0`. Pushes to `main` publish `edge`.

## What the image contains

The base SHALL be `rocm/dev-ubuntu-24.04:7.2.4` pinned by digest. Blender SHALL be 5.3.1. The official Blender MCP add-on and client SHALL be tag v1.0.3. The VRM add-on SHALL be 4.10.5. build123d SHALL be 0.13.0 and build123d-mcp SHALL be 0.3.92. trimesh SHALL be 5.2.5. resvg SHALL be 0.51.0. ImageMagick, ffmpeg, and OpenImageIO SHALL be the Ubuntu package versions pinned in the Dockerfile.

The Blender MCP client SHALL live in its own venv with `mcp` below 2. build123d-mcp SHALL live in a separate venv with `mcp` 2 or newer. build123d is the only CAD tool.

Every file downloaded from outside Ubuntu SHALL be checked with SHA-256. Apt packages SHALL be version-pinned; apt checks the Ubuntu archive signature.

## Run

The container SHALL run as uid 1001, with a read-only root filesystem, with no network, and with no published ports. The image SHALL NOT contain secrets. Writable volumes are `/work` and `/cache`.

On runewyrm the render node is `/dev/dri/renderD128` and the `render` and `video` groups are 105 and 82. `HIP_VISIBLE_DEVICES=0` keeps the container on the 7900 XTX.

```bash
docker run -d --name modeling --restart unless-stopped \
  --device /dev/kfd --device /dev/dri/renderD128 \
  --group-add 105 --group-add 82 \
  --network none --cap-drop ALL --security-opt no-new-privileges \
  --user 1001:1006 --read-only --tmpfs /tmp:exec,size=4g \
  -e HIP_VISIBLE_DEVICES=0 -e HOME=/cache/home \
  -v /home/dragon/modeling/work:/work \
  -v /home/dragon/modeling/cache:/cache \
  ghcr.io/dragoncrafted87/modeling-workbench:edge sleep infinity
```

`/work/<project>/src` holds scripts. Exports land in `exports/` (or in `cad/` when the script already lives there). Previews land in `previews/`.

## modelctl

`modelctl` prints JSON when given `--json`, and a non-zero status when the command fails. Preview names use a Central Time stamp: `previews/<stamp>-<name>-<view>.png`, plus a contact sheet and `run.json`.

```bash
docker exec modeling modelctl doctor --json
docker exec modeling modelctl blender run /work/swords/src/scene.py --blend /work/swords/blend/scene.blend --save
docker exec modeling modelctl preview /work/swords/exports/blade.stl --engine cycles --scale-ref 176cm
docker exec modeling modelctl cad run /work/swords/src/blade.py --json
docker exec modeling modelctl mcp collect --dest /work/swords/previews
```

`cad run` executes the script with `MODEL_OUT` set and `MODEL_UNIT=mm`. The script SHALL write STEP, STL, DXF, and SVG. `modelctl` re-imports the STEP file for volume and bounds, then renders a preview. `--engine cycles --device cpu` forces the CPU. `--device hip` requires the GPU. The default is Cycles on HIP when a HIP device is present, and Cycles on the CPU otherwise.

`modelctl vrm export BLEND OUT.vrm --spec 1.0` calls the VRM add-on. That export path is not part of `prove.sh`.

A preview SHALL stop at `--timeout` seconds (the default is 600) so a long Cycles job does not run without a bound.

## MCP

Both servers speak MCP on stdio, one JSON object per line. Nothing in the image listens on a published port. An agent connects with `docker exec -i`.

```bash
docker exec -i modeling modelctl mcp blender --blend /work/swords/blend/scene.blend
docker exec -i modeling modelctl mcp build123d
```

Blender's server is started with `--online-mode`. That flag satisfies Blender's own gate for the add-on. It does not open a network connection. The container's network is still none.

The add-on's render tools ignore the requested path and write under `/tmp/blender_<id>/blender_mcp/`. When the stdio client exits, `modelctl` copies those files into the project's `previews/` directory. A second exec can copy them while the session is still up:

```bash
docker exec modeling modelctl mcp collect --dest /work/swords/previews
```

## Checks

`prove.sh` builds the image and runs without a GPU: `modelctl doctor`, a build123d box exported to STEP, STL, DXF, and SVG, a CPU Cycles contact sheet, the leaf-blade example, and a startup handshake for both MCP servers. `prove-gpu.sh` is for runewyrm. It passes `/dev/kfd` and `/dev/dri/renderD128`, adds the `render` and `video` groups, and checks `rocminfo` for gfx1100, a Cycles HIP preview, and an EEVEE preview on Vulkan.

The image build is large. The workflow runs `prove.sh` when a pull request changes `modeling-workbench/`, and publishes from a separate job on `main` and on `modeling-workbench-v*` tags, so a long ROCm build does not block the other images.

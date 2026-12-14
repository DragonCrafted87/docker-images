#!/usr/bin/env python3
# pylint: disable=too-many-lines
"""Thin command line for the modeling workbench."""

import argparse
import io
import json
import os
import select
import shutil
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from datetime import timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BLENDER = os.environ.get("BLENDER_BIN", "/opt/blender/blender")
B123D_PYTHON = os.environ.get("B123D_PYTHON", "/opt/venv/b123d/bin/python")
MESH_PYTHON = os.environ.get("MESH_PYTHON", "/opt/venv/mesh/bin/python")
BLENDER_MCP = os.environ.get("BLENDER_MCP_BIN", "/opt/venv/blender-mcp/bin/blender-mcp")
B123D_MCP = os.environ.get("B123D_MCP_BIN", "/opt/venv/b123d/bin/build123d-mcp")
MODEL_LIB = Path(os.environ.get("MODEL_LIB", "/opt/model"))
MODEL_SEED = Path(os.environ.get("MODEL_SEED", "/opt/model-seed"))
CT = ZoneInfo("America/Chicago")
VIEWS = ("front", "side", "three-quarter", "top")
ENGINES = ("auto", "workbench", "eevee", "cycles")
TIMEOUT_EXIT = 124
EXPECTED = {
    "blender": "5.3.1",
    "build123d": "0.13.0",
    "build123d_mcp": "0.3.92",
    "trimesh": "5.2.5",
    "vrm": "4.10.5",
    "mcp_addon": "1.0.3",
}


@dataclass
class PreviewSpec:  # pylint: disable=too-many-instance-attributes
    """Inputs for one preview render."""

    source: Path
    views: tuple[str, ...]
    engine: str
    device: str
    samples: int
    width: int
    height: int
    scale_ref_m: float | None
    units: str
    timeout: int
    gpu_backend: str | None
    no_gpu_fallback: bool


@dataclass
class Completed:
    """One finished child process."""

    code: int
    stdout: str
    stderr: str


def prepare_runtime() -> None:
    """Make the writable home and copy the seeded Blender config once."""
    home = Path(os.environ.get("HOME", "/cache/home"))
    home.mkdir(parents=True, exist_ok=True)
    Path(os.environ.get("XDG_CACHE_HOME", "/cache/xdg")).mkdir(
        parents=True, exist_ok=True
    )
    Path(os.environ.get("TMPDIR", "/tmp")).mkdir(parents=True, exist_ok=True)
    dest = home / ".config" / "blender"
    if dest.exists():
        return
    src = MODEL_SEED / ".config" / "blender"
    if src.is_dir():
        shutil.copytree(src, dest)


def ct_stamp(moment: datetime) -> str:
    """Format a Central Time stamp for preview file names."""
    return moment.astimezone(CT).strftime("%Y%m%dT%H%M%S")


def work_project(path: Path) -> Path | None:
    """Return /work/<project> when the path lives there."""
    try:
        relative = path.resolve().relative_to("/work")
    except ValueError:
        return None
    if not relative.parts:
        return None
    return Path("/work") / relative.parts[0]


def previews_dir(path: Path) -> Path:
    """Preview directory for a project file."""
    project = work_project(path)
    if project is not None:
        return project / "previews"
    return path.resolve().parent / "previews"


def cad_out_dir(script: Path) -> Path:
    """Export directory for a build123d script."""
    resolved = script.resolve()
    project = work_project(resolved)
    if project is None:
        return resolved.parent / "exports"
    if resolved.parent.name == "cad":
        return resolved.parent
    return project / "exports"


def parse_resolution(text: str) -> tuple[int, int]:
    """Parse 64 or 1280x720."""
    lowered = text.lower()
    if "x" in lowered:
        width, height = lowered.split("x", 1)
        return int(width), int(height)
    side = int(lowered)
    return side, side


def parse_scale_ref(text: str) -> float:
    """Parse 176cm, 1.76m, or 1760mm into meters."""
    raw = text.strip().lower()
    if raw.endswith("cm"):
        return float(raw[:-2]) / 100
    if raw.endswith("mm"):
        return float(raw[:-2]) / 1000
    if raw.endswith("m"):
        return float(raw[:-1])
    raise ValueError(f"scale ref {text!r} needs a cm, mm, or m suffix")


def parse_views(text: str) -> tuple[str, ...]:
    """Split a view list and reject unknown names."""
    views = tuple(part.strip() for part in text.split(",") if part.strip())
    unknown = [view for view in views if view not in VIEWS]
    if unknown or not views:
        raise ValueError(f"views must be among {', '.join(VIEWS)}")
    return views


def collect_mcp_renders(tmp: Path, dest: Path) -> list[Path]:
    """Copy Blender MCP renders out of the per-session temp directory."""
    dest.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    for session in sorted(tmp.glob("blender_*/blender_mcp")):
        if not session.is_dir():
            continue
        for src in sorted(session.iterdir()):
            if not src.is_file():
                continue
            target = dest / src.name
            if target.exists():
                target = dest / f"{session.parent.name}-{src.name}"
            shutil.copy2(src, target)
            copied.append(target)
    return copied


def encode_frame(payload: dict) -> bytes:
    """Encode one MCP message with a Content-Length header."""
    body = json.dumps(payload).encode("utf-8")
    header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
    return header + body


def encode_line(payload: dict) -> bytes:
    """Encode one MCP message as a single JSON line."""
    return json.dumps(payload).encode("utf-8") + b"\n"


def read_frame(stream, timeout: float) -> dict:
    """Read one MCP message from a binary stream."""
    deadline = time.monotonic() + timeout
    header = bytearray()
    while b"\r\n\r\n" not in header and b"\n\n" not in header:
        if time.monotonic() > deadline:
            raise TimeoutError("mcp header")
        chunk = _read_some(stream, 1)
        if chunk is None:
            time.sleep(0.05)
            continue
        if chunk == b"":
            raise EOFError("mcp header")
        header.extend(chunk)
    raw = bytes(header)
    if b"\r\n\r\n" in raw:
        head, rest = raw.split(b"\r\n\r\n", 1)
    else:
        head, rest = raw.split(b"\n\n", 1)
    length = None
    for line in head.splitlines():
        if line.lower().startswith(b"content-length:"):
            length = int(line.split(b":", 1)[1].strip())
    if length is None:
        raise ValueError("mcp frame has no content-length")
    body = bytearray(rest)
    while len(body) < length:
        if time.monotonic() > deadline:
            raise TimeoutError("mcp body")
        chunk = _read_some(stream, length - len(body))
        if chunk is None:
            time.sleep(0.05)
            continue
        if chunk == b"":
            raise EOFError("mcp body")
        body.extend(chunk)
    return json.loads(bytes(body[:length]))


def read_line(stream, timeout: float) -> dict:
    """Read one newline-delimited MCP message."""
    deadline = time.monotonic() + timeout
    buf = bytearray()
    while b"\n" not in buf:
        if time.monotonic() > deadline:
            raise TimeoutError("mcp line")
        chunk = _read_some(stream, 4096)
        if chunk is None:
            time.sleep(0.05)
            continue
        if chunk == b"":
            raise EOFError("mcp line")
        buf.extend(chunk)
    line, _, rest = bytes(buf).partition(b"\n")
    if rest:
        _pending[id(stream)] = rest + _pending.get(id(stream), b"")
    return json.loads(line)


_pending: dict[int, bytes] = {}


def _read_some(stream, size: int) -> bytes | None:
    """Read from a pipe without blocking, or from an in-memory stream."""
    key = id(stream)
    pending = _pending.get(key, b"")
    if pending:
        take, rest = pending[:size], pending[size:]
        if rest:
            _pending[key] = rest
        else:
            _pending.pop(key, None)
        return take
    try:
        fd = stream.fileno()
    except (AttributeError, OSError, io.UnsupportedOperation):
        return stream.read(size)
    ready, _, _ = select.select([fd], [], [], 0)
    if not ready:
        return None
    try:
        return os.read(fd, size)
    except BlockingIOError:
        return None


def toml_string(text: str, key: str) -> str:
    """Read one quoted string from a small TOML manifest."""
    prefix = f'{key} = "'
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(prefix) and stripped.endswith('"'):
            return stripped[len(prefix) : -1]
    return ""


def extension_versions(root: Path) -> dict[str, str]:
    """Map Blender extension ids to versions under a config tree."""
    found: dict[str, str] = {}
    if not root.exists():
        return found
    for manifest in root.glob("**/blender_manifest.toml"):
        text = manifest.read_text(encoding="utf-8")
        ident = toml_string(text, "id")
        version = toml_string(text, "version")
        if ident and version:
            found[ident] = version
    return found


def parse_blender_version(text: str) -> str:
    """Return the version from `blender --version`."""
    for line in text.splitlines():
        parts = line.split()
        if parts and parts[0] == "Blender" and len(parts) > 1:
            return parts[1]
    return ""


def parse_devices(text: str) -> list[dict[str, str]]:
    """Parse DEVICE lines printed by the Cycles probe."""
    devices = []
    for line in text.splitlines():
        if not line.startswith("DEVICE "):
            continue
        _tag, kind, name = line.split(" ", 2)
        devices.append({"type": kind, "name": name})
    return devices


def units_for(path: Path, requested: str) -> str:
    """Choose millimeters for mesh files and meters for blend files."""
    if requested != "auto":
        return requested
    if path.suffix.lower() == ".blend":
        return "m"
    return "mm"


def run_process(
    argv: list[str],
    timeout: int,
    env: dict | None = None,
    stdin: bytes | None = None,
) -> Completed:
    """Run a process and keep its output."""
    try:
        completed = subprocess.run(
            argv,
            input=stdin,
            capture_output=True,
            timeout=timeout,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = _text(exc.stdout)
        stderr = _text(exc.stderr)
        return Completed(TIMEOUT_EXIT, stdout, stderr or f"timed out after {timeout}s")
    return Completed(
        completed.returncode, _text(completed.stdout), _text(completed.stderr)
    )


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def pkg_version(python: str, dist_name: str) -> str:
    """Read an installed distribution version from a venv."""
    code = f"from importlib.metadata import version; print(version({dist_name!r}))"
    completed = run_process([python, "-c", code], timeout=60)
    if completed.code != 0:
        return ""
    return completed.stdout.strip()


def which(name: str) -> bool:
    return shutil.which(name) is not None


def cycles_devices() -> tuple[list[dict[str, str]], str]:
    """Ask Blender which Cycles devices it can see."""
    code = (
        "import bpy\n"
        "prefs = bpy.context.preferences.addons['cycles'].preferences\n"
        "if hasattr(prefs, 'refresh_devices'):\n"
        "    prefs.refresh_devices()\n"
        "elif hasattr(prefs, 'get_devices'):\n"
        "    prefs.get_devices()\n"
        "for device in prefs.devices:\n"
        "    print('DEVICE %s %s' % (device.type, device.name))\n"
    )
    completed = run_process(
        [
            BLENDER,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python-expr",
            code,
        ],
        timeout=120,
    )
    if completed.code != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        return [], detail[-500:]
    return parse_devices(completed.stdout + "\n" + completed.stderr), ""


def gfx1100_present() -> bool:
    """True when rocminfo lists the 7900 XTX compute target."""
    if not which("rocminfo"):
        return False
    completed = run_process(["rocminfo"], timeout=30)
    return "gfx1100" in completed.stdout


def disk_free() -> dict[str, int | None]:
    """Free bytes on the mounted work and cache volumes."""
    found: dict[str, int | None] = {}
    for name in ("/work", "/cache"):
        path = Path(name)
        if path.is_dir():
            found[name] = shutil.disk_usage(path).free
        else:
            found[name] = None
    return found


def doctor_ok(payload: dict) -> bool:
    """True when the pinned tools and extensions are present."""
    versions = payload["versions"]
    pins_ok = all(versions.get(key) == value for key, value in EXPECTED.items())
    tool_names = ("ffmpeg", "montage", "oiiotool", "resvg", "tini")
    tools_ok = all(payload["tools"].get(name) for name in tool_names)
    return pins_ok and tools_ok and payload["cycles_error"] == ""


def command_doctor(args: argparse.Namespace) -> int:
    prepare_runtime()
    blender = run_process([BLENDER, "--version"], timeout=60)
    extensions = extension_versions(MODEL_SEED)
    devices, cycles_error = cycles_devices()
    payload = {
        "versions": {
            "blender": parse_blender_version(blender.stdout),
            "build123d": pkg_version(B123D_PYTHON, "build123d"),
            "build123d_mcp": pkg_version(B123D_PYTHON, "build123d-mcp"),
            "trimesh": pkg_version(MESH_PYTHON, "trimesh"),
            "vrm": extensions.get("vrm", ""),
            "mcp_addon": extensions.get("mcp", ""),
            "mcp_blender_client": pkg_version(
                str(Path(BLENDER_MCP).with_name("python")),
                "mcp",
            ),
            "mcp_cad": pkg_version(B123D_PYTHON, "mcp"),
        },
        "cycles_devices": devices,
        "cycles_error": cycles_error,
        "gfx1100": gfx1100_present(),
        "disk_free_bytes": disk_free(),
        "tools": {
            "ffmpeg": which("ffmpeg"),
            "montage": which("montage"),
            "oiiotool": which("oiiotool"),
            "resvg": which("resvg"),
            "tini": which("tini"),
            "rocminfo": which("rocminfo"),
        },
    }
    payload["ok"] = doctor_ok(payload)
    return emit(payload, args.json, 0 if payload["ok"] else 1)


def command_blender_run(args: argparse.Namespace) -> int:
    prepare_runtime()
    script = Path(args.script)
    argv = [BLENDER, "--background", "--python-exit-code", "1"]
    if args.blend:
        argv.append(args.blend)
    else:
        argv.append("--factory-startup")
    argv.extend(["--python", str(script)])
    if args.save:
        if not args.blend:
            return emit({"ok": False, "error": "--save needs --blend"}, args.json, 1)
        argv.extend(
            [
                "--python-expr",
                "import bpy; bpy.ops.wm.save_mainfile()",
            ]
        )
    started = time.monotonic()
    completed = run_process(argv, timeout=args.timeout)
    payload = {
        "ok": completed.code == 0,
        "command": argv,
        "seconds": round(time.monotonic() - started, 3),
        "exit_code": completed.code,
        "stdout": completed.stdout[-4000:],
        "stderr": completed.stderr[-4000:],
    }
    return emit(payload, args.json, completed.code)


def command_preview(args: argparse.Namespace) -> int:
    source = Path(args.source)
    try:
        views = parse_views(args.views)
        width, height = parse_resolution(args.resolution)
        scale_ref = None if args.scale_ref is None else parse_scale_ref(args.scale_ref)
    except ValueError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, 1)
    code, payload = render_preview(
        PreviewSpec(
            source=source,
            views=views,
            engine=args.engine,
            device=args.device,
            samples=args.samples,
            width=width,
            height=height,
            scale_ref_m=scale_ref,
            units=units_for(source, args.units),
            timeout=args.timeout,
            gpu_backend=args.gpu_backend,
            no_gpu_fallback=args.no_gpu_fallback,
        )
    )
    return emit(payload, args.json, code)


def render_preview(spec: PreviewSpec) -> tuple[int, dict]:
    """Render preview PNGs and a contact sheet."""
    prepare_runtime()
    source = spec.source
    views = spec.views
    stamp = ct_stamp(datetime.now(timezone.utc))
    destination = previews_dir(source)
    destination.mkdir(parents=True, exist_ok=True)
    stem = source.stem
    view_paths = {
        view: str(destination / f"{stamp}-{stem}-{view}.png") for view in views
    }
    sheet = destination / f"{stamp}-{stem}-sheet.png"
    sidecar = destination / f"{stamp}-{stem}-sidecar.json"
    document = {
        "source": str(source),
        "units": spec.units,
        "views": view_paths,
        "engine": spec.engine,
        "device": spec.device,
        "samples": spec.samples,
        "width": spec.width,
        "height": spec.height,
        "scale_ref_m": spec.scale_ref_m,
        "sidecar": str(sidecar),
    }
    spec_path = (
        Path(os.environ.get("TMPDIR", "/tmp")) / f"modelctl-preview-{stamp}.json"
    )
    spec_path.write_text(json.dumps(document), encoding="utf-8")
    argv = [BLENDER, "--background", "--factory-startup", "--python-exit-code", "1"]
    if spec.gpu_backend:
        argv.extend(["--gpu-backend", spec.gpu_backend])
    if spec.no_gpu_fallback:
        argv.append("--debug-gpu-backend-no-fallback")
    argv.extend(
        ["--python", str(MODEL_LIB / "blender_preview.py"), "--", str(spec_path)]
    )
    started = time.monotonic()
    completed = run_process(argv, timeout=spec.timeout)
    if completed.code == TIMEOUT_EXIT:
        return TIMEOUT_EXIT, {
            "ok": False,
            "error": "timeout",
            "timeout_seconds": spec.timeout,
            "command": argv,
        }
    if completed.code != 0:
        return completed.code or 1, {
            "ok": False,
            "error": "preview failed",
            "exit_code": completed.code,
            "stderr": completed.stderr[-4000:],
            "stdout": completed.stdout[-2000:],
            "command": argv,
        }
    montage = run_process(
        [
            "montage",
            *view_paths.values(),
            "-tile",
            "2x2",
            "-geometry",
            "+4+4",
            "-background",
            "black",
            str(sheet),
        ],
        timeout=60,
    )
    if montage.code != 0:
        return montage.code or 1, {
            "ok": False,
            "error": "contact sheet failed",
            "stderr": montage.stderr[-2000:],
        }
    details = {}
    if sidecar.is_file():
        details = json.loads(sidecar.read_text(encoding="utf-8"))
    record = {
        "ok": True,
        "command": argv,
        "seconds": round(time.monotonic() - started, 3),
        "render_seconds": details.get("seconds"),
        "engine": details.get("engine", spec.engine),
        "device": details.get("device", spec.device),
        "triangles": details.get("triangles"),
        "bbox_mm": details.get("bbox_mm"),
        "files": list(view_paths.values()) + [str(sheet)],
        "sheet": str(sheet),
    }
    run_json = destination / f"{stamp}-{stem}-run.json"
    run_json.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    record["run_json"] = str(run_json)
    return 0, record


def snapshot(directory: Path) -> dict[str, int]:
    """Map files under a directory to their sizes."""
    found: dict[str, int] = {}
    if not directory.exists():
        return found
    for path in directory.rglob("*"):
        if path.is_file():
            found[str(path)] = path.stat().st_size
    return found


def command_cad_run(args: argparse.Namespace) -> int:
    script = Path(args.script)
    try:
        width, height = parse_resolution(args.resolution)
        scale_ref = None if args.scale_ref is None else parse_scale_ref(args.scale_ref)
    except ValueError as exc:
        return emit({"ok": False, "error": str(exc)}, args.json, 1)
    out = Path(args.out) if args.out else cad_out_dir(script)
    out.mkdir(parents=True, exist_ok=True)
    before = snapshot(out)
    env = os.environ.copy()
    env["MODEL_OUT"] = str(out)
    env["MODEL_UNIT"] = "mm"
    started = time.monotonic()
    completed = run_process([B123D_PYTHON, str(script)], timeout=args.timeout, env=env)
    if completed.code == TIMEOUT_EXIT:
        return emit(
            {"ok": False, "error": "timeout", "timeout_seconds": args.timeout},
            args.json,
            TIMEOUT_EXIT,
        )
    if completed.code != 0:
        return emit(
            {
                "ok": False,
                "error": "cad script failed",
                "exit_code": completed.code,
                "stdout": completed.stdout[-4000:],
                "stderr": completed.stderr[-4000:],
            },
            args.json,
            completed.code or 1,
        )
    after = snapshot(out)
    new_files = [
        path
        for path, size in after.items()
        if path not in before or size != before[path]
    ]
    measurements = measure_exports(new_files)
    preview_record = None
    stl_files = [path for path in new_files if path.lower().endswith(".stl")]
    if stl_files and not args.no_preview:
        code, preview_record = render_preview(
            PreviewSpec(
                source=Path(stl_files[0]),
                views=VIEWS,
                engine=args.engine,
                device=args.device,
                samples=args.samples,
                width=width,
                height=height,
                scale_ref_m=scale_ref,
                units="mm",
                timeout=args.timeout,
                gpu_backend=args.gpu_backend,
                no_gpu_fallback=args.no_gpu_fallback,
            )
        )
        if code != 0:
            return emit(preview_record, args.json, code)
    record = {
        "ok": True,
        "command": [B123D_PYTHON, str(script)],
        "seconds": round(time.monotonic() - started, 3),
        "out": str(out),
        "files": new_files,
        "measurements": measurements,
        "preview": preview_record,
    }
    run_json = out / "run.json"
    run_json.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    record["run_json"] = str(run_json)
    return emit(record, args.json, 0)


def measure_exports(files: list[str]) -> dict:
    """Measure STEP volume and DXF units for files a cad script wrote."""
    measured: dict = {"steps": [], "dxf_units": []}
    for path in files:
        if path.lower().endswith(".step") or path.lower().endswith(".stp"):
            measured["steps"].append(measure_step(Path(path)))
        elif path.lower().endswith(".dxf"):
            measured["dxf_units"].append({"path": path, "units": dxf_units(Path(path))})
    return measured


def measure_step(path: Path) -> dict:
    """Re-import a STEP file and report volume and bounds in millimeters."""
    code = f"""import json
from build123d import import_step
shape = import_step({str(path)!r})
box = shape.bounding_box()
print(json.dumps({{
  'volume_mm3': shape.volume,
  'bbox_mm': [box.min.X, box.min.Y, box.min.Z, box.max.X, box.max.Y, box.max.Z],
}}))
"""
    completed = run_process([B123D_PYTHON, "-c", code], timeout=120)
    if completed.code != 0:
        return {"path": str(path), "error": completed.stderr[-1000:]}
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    payload["path"] = str(path)
    return payload


def dxf_units(path: Path) -> int | None:
    """Return the DXF $INSUNITS code."""
    code = f"""import ezdxf
doc = ezdxf.readfile({str(path)!r})
print(int(doc.header['$INSUNITS']))
"""
    completed = run_process([B123D_PYTHON, "-c", code], timeout=60)
    if completed.code != 0:
        return None
    return int(completed.stdout.strip().splitlines()[-1])


def command_mcp_blender(args: argparse.Namespace) -> int:
    """Run the official Blender MCP client on stdio against a background Blender."""
    prepare_runtime()
    blend = Path(args.blend) if args.blend else empty_blend()
    log_path = Path(os.environ.get("TMPDIR", "/tmp")) / "blender-mcp-server.log"
    code = 1
    with log_path.open("w", encoding="utf-8") as log_file, subprocess.Popen(
        [
            BLENDER,
            "--background",
            "--online-mode",
            str(blend),
            "--command",
            "blender_mcp",
            "--host",
            "127.0.0.1",
            "--port",
            str(args.port),
        ],
        stdout=log_file,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    ) as server:
        try:
            wait_port("127.0.0.1", args.port, 90)
            with subprocess.Popen([BLENDER_MCP], start_new_session=True) as client:
                code = client.wait()
        except TimeoutError:
            print("blender mcp server did not open its port", file=sys.stderr)
            code = 1
        finally:
            _stop_process(server)
    dest = Path(args.dest) if args.dest else previews_dir(blend)
    copied = collect_mcp_renders(Path(os.environ.get("TMPDIR", "/tmp")), dest)
    if copied:
        print("\n".join(str(path) for path in copied), file=sys.stderr)
    return code


def command_mcp_build123d(_args: argparse.Namespace) -> int:
    """Replace this process with the build123d MCP server."""
    os.execv(B123D_MCP, [B123D_MCP])
    return 1


def command_mcp_check(args: argparse.Namespace) -> int:
    prepare_runtime()
    if args.server == "build123d":
        return _check_stdio(
            [B123D_MCP], tool_name=None, as_json=args.json, framing="lines"
        )
    blend = empty_blend()
    log_path = Path(os.environ.get("TMPDIR", "/tmp")) / "blender-mcp-check.log"
    with log_path.open("w", encoding="utf-8") as log_file, subprocess.Popen(
        [
            BLENDER,
            "--background",
            "--online-mode",
            str(blend),
            "--command",
            "blender_mcp",
            "--host",
            "127.0.0.1",
            "--port",
            "9876",
        ],
        stdout=log_file,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    ) as server:
        try:
            wait_port("127.0.0.1", 9876, 90)
            return _check_stdio(
                [BLENDER_MCP],
                tool_name="get_objects_summary",
                as_json=args.json,
                framing="lines",
            )
        except (TimeoutError, OSError) as exc:
            detail = (
                log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
                if log_path.exists()
                else ""
            )
            return emit(
                {"ok": False, "server": "blender", "error": str(exc), "log": detail},
                args.json,
                1,
            )
        finally:
            _stop_process(server)


def command_mcp_collect(args: argparse.Namespace) -> int:
    copied = collect_mcp_renders(
        Path(os.environ.get("TMPDIR", "/tmp")), Path(args.dest)
    )
    payload = {"ok": True, "files": [str(path) for path in copied]}
    return emit(payload, args.json, 0)


def command_vrm_export(args: argparse.Namespace) -> int:
    """Export a blend file with the VRM add-on. This path is not proved here."""
    if args.spec != "1.0":
        return emit(
            {"ok": False, "error": "only VRM spec 1.0 is accepted"}, args.json, 1
        )
    prepare_runtime()
    destination = Path(args.destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["MODEL_VRM_OUT"] = str(destination)
    argv = [
        BLENDER,
        "--background",
        "--online-mode",
        args.blend,
        "--python-exit-code",
        "1",
        "--python",
        str(MODEL_LIB / "vrm_export.py"),
    ]
    completed = run_process(argv, timeout=args.timeout, env=env)
    payload = {
        "ok": completed.code == 0 and destination.is_file(),
        "command": argv,
        "spec": args.spec,
        "file": str(destination),
        "stderr": completed.stderr[-2000:],
        "tested": False,
    }
    return emit(payload, args.json, 0 if payload["ok"] else completed.code or 1)


def empty_blend() -> Path:
    """Create a factory blend the MCP server can open."""
    cache = Path("/cache")
    dest = (
        cache / "empty.blend"
        if cache.is_dir() and os.access(cache, os.W_OK)
        else Path("/tmp/empty.blend")
    )
    if dest.exists():
        return dest
    code = f"import bpy; bpy.ops.wm.save_as_mainfile(filepath={str(dest)!r})"
    completed = run_process(
        [
            BLENDER,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python-expr",
            code,
        ],
        timeout=120,
    )
    if completed.code != 0 or not dest.exists():
        raise RuntimeError(completed.stderr[-1000:] or "could not write an empty blend")
    return dest


def wait_port(host: str, port: int, timeout: float) -> None:
    """Wait until a TCP port accepts a connection."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket() as sock:
            sock.settimeout(0.2)
            try:
                sock.connect((host, port))
            except OSError:
                time.sleep(0.2)
                continue
            return
    raise TimeoutError(f"{host}:{port} did not open")


def _stop_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=5)


def _check_stdio(
    argv: list[str], tool_name: str | None, as_json: bool, framing: str
) -> int:
    with subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        start_new_session=True,
    ) as proc:
        return _finish_stdio_check(proc, tool_name, as_json, framing)


def _stderr_text(proc: subprocess.Popen) -> str:
    if proc.stderr is None:
        return ""
    _stop_process(proc)
    os.set_blocking(proc.stderr.fileno(), False)
    chunks: list[bytes] = []
    while True:
        try:
            chunk = os.read(proc.stderr.fileno(), 4096)
        except BlockingIOError:
            break
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks).decode("utf-8", "replace")


def _finish_stdio_check(
    proc: subprocess.Popen, tool_name: str | None, as_json: bool, framing: str
) -> int:
    assert proc.stdin is not None
    assert proc.stdout is not None
    try:
        replies = _mcp_exchange(proc, tool_name, framing)
    except (TimeoutError, EOFError, ValueError, json.JSONDecodeError) as exc:
        detail = _stderr_text(proc)
        return emit(
            {"ok": False, "error": str(exc), "stderr": detail[-2000:]}, as_json, 1
        )
    _stop_process(proc)
    names = [
        tool.get("name", "")
        for tool in replies["tools"].get("result", {}).get("tools", [])
    ]
    called = replies.get("call")
    ok = True
    if not names:
        ok = False
    if tool_name is not None:
        if (
            called is None
            or called.get("error")
            or called.get("result", {}).get("isError")
        ):
            ok = False
    payload = {"ok": ok, "tools": names, "call": called}
    return emit(payload, as_json, 0 if ok else 1)


def _mcp_exchange(proc: subprocess.Popen, tool_name: str | None, framing: str) -> dict:
    assert proc.stdin is not None
    assert proc.stdout is not None
    encode = encode_line if framing == "lines" else encode_frame
    read = read_line if framing == "lines" else read_frame
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "modelctl", "version": "1"},
        },
    }
    proc.stdin.write(encode(initialize))
    proc.stdin.flush()
    init_reply = read(proc.stdout, 90)
    proc.stdin.write(encode({"jsonrpc": "2.0", "method": "notifications/initialized"}))
    proc.stdin.flush()
    proc.stdin.write(
        encode({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    )
    proc.stdin.flush()
    tools_reply = read(proc.stdout, 90)
    call_reply = None
    if tool_name is not None:
        proc.stdin.write(
            encode(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": {}},
                }
            )
        )
        proc.stdin.flush()
        call_reply = read(proc.stdout, 90)
    return {"init": init_reply, "tools": tools_reply, "call": call_reply}


def emit(payload: dict, as_json: bool, code: int) -> int:
    """Print a JSON document or a short text summary."""
    if as_json:
        json.dump(payload, sys.stdout)
        sys.stdout.write("\n")
        return code
    if payload.get("ok"):
        files = payload.get("files") or []
        for path in files:
            print(path)
        if payload.get("sheet"):
            print(payload["sheet"])
        if payload.get("file"):
            print(json.dumps({"ok": True, "file": payload["file"]}))
        if "versions" in payload:
            print(json.dumps(payload["versions"]))
        return code
    print(payload.get("error") or payload, file=sys.stderr)
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="modelctl")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor")
    doctor.add_argument("--json", action="store_true")
    doctor.set_defaults(func=command_doctor)

    blender = sub.add_parser("blender")
    blender_sub = blender.add_subparsers(dest="blender_command", required=True)
    run = blender_sub.add_parser("run")
    run.add_argument("script")
    run.add_argument("--blend")
    run.add_argument("--save", action="store_true")
    run.add_argument("--json", action="store_true")
    run.add_argument("--timeout", type=int, default=600)
    run.set_defaults(func=command_blender_run)

    preview = sub.add_parser("preview")
    preview.add_argument("source")
    preview.add_argument("--views", default="front,side,three-quarter,top")
    preview.add_argument("--engine", default="auto", choices=ENGINES)
    preview.add_argument("--device", default="auto", choices=("auto", "cpu", "hip"))
    preview.add_argument("--scale-ref", default=None)
    preview.add_argument("--samples", type=int, default=32)
    preview.add_argument("--resolution", default="1280x720")
    preview.add_argument("--units", default="auto", choices=("auto", "mm", "m"))
    preview.add_argument("--gpu-backend", choices=("vulkan", "opengl"))
    preview.add_argument("--no-gpu-fallback", action="store_true")
    preview.add_argument("--timeout", type=int, default=600)
    preview.add_argument("--json", action="store_true")
    preview.set_defaults(func=command_preview)

    cad = sub.add_parser("cad")
    cad_sub = cad.add_subparsers(dest="cad_command", required=True)
    cad_run = cad_sub.add_parser("run")
    cad_run.add_argument("script")
    cad_run.add_argument("--out")
    cad_run.add_argument("--engine", default="auto", choices=ENGINES)
    cad_run.add_argument("--device", default="auto", choices=("auto", "cpu", "hip"))
    cad_run.add_argument("--scale-ref", default=None)
    cad_run.add_argument("--samples", type=int, default=16)
    cad_run.add_argument("--resolution", default="640x360")
    cad_run.add_argument("--gpu-backend", choices=("vulkan", "opengl"))
    cad_run.add_argument("--no-gpu-fallback", action="store_true")
    cad_run.add_argument("--no-preview", action="store_true")
    cad_run.add_argument("--timeout", type=int, default=600)
    cad_run.add_argument("--json", action="store_true")
    cad_run.set_defaults(func=command_cad_run)

    mcp = sub.add_parser("mcp")
    mcp_sub = mcp.add_subparsers(dest="mcp_command", required=True)
    mcp_blender = mcp_sub.add_parser("blender")
    mcp_blender.add_argument("--blend")
    mcp_blender.add_argument("--port", type=int, default=9876)
    mcp_blender.add_argument("--dest")
    mcp_blender.set_defaults(func=command_mcp_blender)
    mcp_cad = mcp_sub.add_parser("build123d")
    mcp_cad.set_defaults(func=command_mcp_build123d)
    check = mcp_sub.add_parser("check")
    check.add_argument("server", choices=("blender", "build123d"))
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=command_mcp_check)
    collect = mcp_sub.add_parser("collect")
    collect.add_argument("--dest", required=True)
    collect.add_argument("--json", action="store_true")
    collect.set_defaults(func=command_mcp_collect)

    vrm = sub.add_parser("vrm")
    vrm_sub = vrm.add_subparsers(dest="vrm_command", required=True)
    export = vrm_sub.add_parser("export")
    export.add_argument("blend")
    export.add_argument("destination")
    export.add_argument("--spec", default="1.0")
    export.add_argument("--json", action="store_true")
    export.add_argument("--timeout", type=int, default=600)
    export.set_defaults(func=command_vrm_export)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

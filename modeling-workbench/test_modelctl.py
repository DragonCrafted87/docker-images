"""Checks for the modelctl helpers that do not need Blender or a GPU."""

import io
import os
import tempfile
import unittest
from datetime import datetime
from datetime import timezone
from pathlib import Path

import modelctl


class StampTests(unittest.TestCase):
    def test_winter_is_standard_time(self):
        moment = datetime(2026, 12, 14, 22, 30, tzinfo=timezone.utc)
        self.assertEqual(modelctl.ct_stamp(moment), "20261214T163000")

    def test_summer_is_daylight_time(self):
        moment = datetime(2026, 6, 14, 18, 0, tzinfo=timezone.utc)
        self.assertEqual(modelctl.ct_stamp(moment), "20260614T130000")


class PathTests(unittest.TestCase):
    def test_project_previews_and_cad_dirs(self):
        script = Path("/work/swords/src/blade.py")
        self.assertEqual(modelctl.work_project(script), Path("/work/swords"))
        self.assertEqual(modelctl.cad_out_dir(script), Path("/work/swords/exports"))
        self.assertEqual(
            modelctl.previews_dir(Path("/work/swords/exports/blade.stl")),
            Path("/work/swords/previews"),
        )
        self.assertEqual(
            modelctl.cad_out_dir(Path("/work/swords/cad/blade.py")),
            Path("/work/swords/cad"),
        )

    def test_outside_work(self):
        script = Path("/tmp/part.py")
        self.assertIsNone(modelctl.work_project(script))
        self.assertEqual(modelctl.cad_out_dir(script), Path("/tmp/exports"))
        self.assertEqual(modelctl.previews_dir(script), Path("/tmp/previews"))


class ParseTests(unittest.TestCase):
    def test_resolution_and_scale(self):
        self.assertEqual(modelctl.parse_resolution("64"), (64, 64))
        self.assertEqual(modelctl.parse_resolution("320x180"), (320, 180))
        self.assertAlmostEqual(modelctl.parse_scale_ref("176cm"), 1.76)
        self.assertAlmostEqual(modelctl.parse_scale_ref("1.76m"), 1.76)
        self.assertAlmostEqual(modelctl.parse_scale_ref("1760mm"), 1.76)

    def test_bad_scale_and_views(self):
        with self.assertRaises(ValueError):
            modelctl.parse_scale_ref("176")
        with self.assertRaises(ValueError):
            modelctl.parse_views("front,under")
        self.assertEqual(modelctl.parse_views("front,side"), ("front", "side"))

    def test_units(self):
        self.assertEqual(modelctl.units_for(Path("a.stl"), "auto"), "mm")
        self.assertEqual(modelctl.units_for(Path("a.blend"), "auto"), "m")
        self.assertEqual(modelctl.units_for(Path("a.stl"), "m"), "m")


class CollectTests(unittest.TestCase):
    def test_copies_and_disambiguates(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            first = root / "tmp" / "blender_a" / "blender_mcp"
            second = root / "tmp" / "blender_b" / "blender_mcp"
            first.mkdir(parents=True)
            second.mkdir(parents=True)
            (first / "shot.png").write_bytes(b"one")
            (second / "shot.png").write_bytes(b"two")
            (first / "notes").mkdir()
            dest = root / "previews"
            copied = modelctl.collect_mcp_renders(root / "tmp", dest)
            names = sorted(path.name for path in copied)
            self.assertEqual(names, ["blender_b-shot.png", "shot.png"])
            self.assertEqual((dest / "shot.png").read_bytes(), b"one")
            self.assertEqual((dest / "blender_b-shot.png").read_bytes(), b"two")

    def test_empty(self):
        with tempfile.TemporaryDirectory() as raw:
            dest = Path(raw) / "out"
            self.assertEqual(modelctl.collect_mcp_renders(Path(raw), dest), [])


class FrameTests(unittest.TestCase):
    def test_round_trip(self):
        payload = {"jsonrpc": "2.0", "id": 1, "method": "initialize"}
        stream = io.BytesIO(modelctl.encode_frame(payload))
        self.assertEqual(modelctl.read_frame(stream, 1), payload)

    def test_line_round_trip(self):
        payload = {"jsonrpc": "2.0", "id": 1}
        stream = io.BytesIO(
            modelctl.encode_line(payload) + modelctl.encode_line({"id": 2})
        )
        self.assertEqual(modelctl.read_line(stream, 1), payload)
        self.assertEqual(modelctl.read_line(stream, 1)["id"], 2)


class ManifestTests(unittest.TestCase):
    def test_extension_version(self):
        with tempfile.TemporaryDirectory() as raw:
            manifest = Path(raw) / "vrm" / "blender_manifest.toml"
            manifest.parent.mkdir()
            manifest.write_text('id = "vrm"\nversion = "4.10.5"\n', encoding="utf-8")
            self.assertEqual(modelctl.extension_versions(Path(raw)), {"vrm": "4.10.5"})


class DoctorTests(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(modelctl.parse_blender_version("Blender 5.3.1\n"), "5.3.1")
        devices = modelctl.parse_devices(
            "noise\nDEVICE CPU AMD Ryzen\nDEVICE HIP AMD Radeon RX 7900 XTX\n"
        )
        self.assertEqual(devices[1]["type"], "HIP")
        payload = {
            "versions": dict(modelctl.EXPECTED),
            "tools": {
                "ffmpeg": True,
                "montage": True,
                "oiiotool": True,
                "resvg": True,
                "tini": True,
            },
            "cycles_error": "",
        }
        self.assertTrue(modelctl.doctor_ok(payload))
        payload["versions"]["vrm"] = ""
        self.assertFalse(modelctl.doctor_ok(payload))


class RuntimeTests(unittest.TestCase):
    def test_seed_copies_once(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            seed = root / "seed" / ".config" / "blender" / "5.3"
            seed.mkdir(parents=True)
            (seed / "marker").write_text("ok", encoding="utf-8")
            home = root / "home"
            previous_seed = modelctl.MODEL_SEED
            previous_home = os.environ.get("HOME")
            os.environ["HOME"] = str(home)
            os.environ["XDG_CACHE_HOME"] = str(root / "xdg")
            os.environ["TMPDIR"] = str(root / "tmp")
            modelctl.MODEL_SEED = root / "seed"
            try:
                modelctl.prepare_runtime()
                modelctl.prepare_runtime()
            finally:
                modelctl.MODEL_SEED = previous_seed
                if previous_home is None:
                    os.environ.pop("HOME", None)
                else:
                    os.environ["HOME"] = previous_home
            self.assertEqual(
                (home / ".config" / "blender" / "5.3" / "marker").read_text(
                    encoding="utf-8"
                ),
                "ok",
            )


class ParserTests(unittest.TestCase):
    def test_preview_defaults(self):
        args = modelctl.build_parser().parse_args(["preview", "part.stl"])
        self.assertEqual(args.engine, "auto")
        self.assertEqual(args.resolution, "1280x720")

    def test_vrm_spec_rejected_by_command(self):
        code = modelctl.main(
            ["vrm", "export", "in.blend", "out.vrm", "--spec", "0.0", "--json"]
        )
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()

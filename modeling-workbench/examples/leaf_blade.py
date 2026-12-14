"""A 250 x 44 mm leaf outline, 4 mm thick, in millimeters."""

import os
from pathlib import Path

from build123d import BuildLine
from build123d import ExportDXF
from build123d import ExportSVG
from build123d import ThreePointArc
from build123d import Unit
from build123d import export_step
from build123d import export_stl
from build123d import extrude
from build123d import make_face


def main() -> None:
    out = Path(os.environ["MODEL_OUT"])
    out.mkdir(parents=True, exist_ok=True)
    with BuildLine() as outline:
        ThreePointArc((0, 0), (125, 22), (250, 0))
        ThreePointArc((250, 0), (125, -22), (0, 0))
    face = make_face(outline.line)
    dxf = ExportDXF(unit=Unit.MM)
    dxf.add_layer("blade")
    dxf.add_shape(outline.line, layer="blade")
    dxf.write(out / "blade-outline.dxf")
    svg = ExportSVG(unit=Unit.MM)
    svg.add_layer("blade")
    svg.add_shape(outline.line, layer="blade")
    svg.write(out / "blade-outline.svg")
    solid = extrude(face, amount=4)
    export_step(solid, out / "blade.step")
    export_stl(solid, out / "blade.stl")


if __name__ == "__main__":
    main()

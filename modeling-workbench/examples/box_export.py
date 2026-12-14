"""A 10 x 20 x 30 mm box plus a 60 x 40 mm drawing, all in millimeters."""

import os
from pathlib import Path

from build123d import Box
from build123d import ExportDXF
from build123d import ExportSVG
from build123d import Rectangle
from build123d import Unit
from build123d import export_step
from build123d import export_stl


def main() -> None:
    out = Path(os.environ["MODEL_OUT"])
    out.mkdir(parents=True, exist_ok=True)
    box = Box(10, 20, 30)
    export_step(box, out / "box.step")
    export_stl(box, out / "box.stl")
    plate = Rectangle(60, 40)
    dxf = ExportDXF(unit=Unit.MM)
    dxf.add_layer("plate")
    dxf.add_shape(plate, layer="plate")
    dxf.write(out / "plate.dxf")
    svg = ExportSVG(unit=Unit.MM)
    svg.add_layer("plate")
    svg.add_shape(plate, layer="plate")
    svg.write(out / "plate.svg")


if __name__ == "__main__":
    main()

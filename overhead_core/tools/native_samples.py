"""Cut the four painted profiles out of the offline livery chart.

Run with the Tesserae server on PYTHONPATH and an output directory as
the sole argument. No photograph, collection or painting service is used.
"""

from pathlib import Path
import sys

from PIL import Image, ImageChops

from app.native_matte import cutout


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    chart = Image.open(
        Path(__file__).resolve().parents[2] / "screenshots/livery-chart.png"
    )
    for i, bounds in enumerate(
        [
            (126, 51, 706, 225),
            (105, 232, 735, 406),
            (252, 412, 756, 586),
            (106, 592, 732, 766),
        ]
    ):
        plane = cutout(chart.crop(bounds), threshold=10, trim=(1.0, 3.35, 0.85, 0.95)[i])
        if i == 1:
            # This scan has a narrow light seam below the belly and tail.
            # Pull just the lower contour in, leaving the white roof alone.
            alpha = plane.getchannel("A")
            above = Image.new("L", plane.size)
            above.paste(alpha, (0, -2))
            plane.putalpha(ImageChops.darker(alpha, above))
        plane.save(folder / f"a{i}.png")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

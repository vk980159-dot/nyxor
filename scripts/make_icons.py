"""
Generates the PNG icons referenced by manifest.json.
Usage (from project root):  python scripts/make_icons.py
Requires:                   pip install pillow
"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).resolve().parent.parent / "static" / "icons"
BG = (11, 16, 32, 255)
FG = (62, 240, 255, 255)
N_SHAPE = [
    (0.32, 0.28), (0.42, 0.28), (0.58, 0.56), (0.58, 0.28), (0.68, 0.28),
    (0.68, 0.72), (0.58, 0.72), (0.42, 0.44), (0.42, 0.72), (0.32, 0.72),
]
SUPERSAMPLE = 4


def render(size: int, maskable: bool = False) -> Image.Image:
    big = size * SUPERSAMPLE
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    if maskable:
        draw.rectangle([0, 0, big, big], fill=BG)
    else:
        draw.rounded_rectangle([0, 0, big - 1, big - 1], radius=int(big * 0.22), fill=BG)

    draw.polygon([(x * big, y * big) for x, y in N_SHAPE], fill=FG)
    return image.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    render(192).save(OUT_DIR / "icon-192.png")
    render(512).save(OUT_DIR / "icon-512.png")
    render(512, maskable=True).save(OUT_DIR / "icon-512-maskable.png")
    print(f"Icons written to {OUT_DIR}")


if __name__ == "__main__":
    main()
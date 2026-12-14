"""Make the sample files in samples/.

Most of the sample is painted by the browser app itself when it opens (seeded, so it
comes out the same each time) and saved here by driving that page in headless Chrome,
at 40% of the width and height so the repository stays light.
Two files a browser cannot make are drawn here with Pillow first: an iPhone-style HEIC
photo (needs the optional pillow-heif package) and an animated GIF.

    python tools/make_samples.py            # HEIC + GIF, rebuild the app, then the rest
    python tools/make_samples.py --embedded # only the HEIC and GIF

Every person, place, camera and shop in the sample is invented. The locations are
public parks and playing fields.
"""

import argparse
import asyncio
import base64
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
# The page paints the sample at full phone and camera sizes (about 50 MB in all); the
# copies kept in the repository are the same scenes at 40% of the width and height.
SCALE = 0.4


def scene(size, seed):
    from PIL import Image, ImageDraw
    import random

    rnd = random.Random(seed)
    w, h = size
    im = Image.new("RGB", size, (156, 194, 220))
    d = ImageDraw.Draw(im)
    for y in range(h // 2):
        t = y / (h / 2)
        d.line([(0, y), (w, y)], fill=(int(156 + 70 * t), int(194 + 44 * t), int(220 + 24 * t)))
    for _ in range(30):
        x, y, r = rnd.randint(0, w), rnd.randint(int(h * 0.2), int(h * 0.45)), rnd.randint(30, 80)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(55 + rnd.randint(0, 20), 100 + rnd.randint(0, 25), 55))
    d.rectangle([0, int(h * 0.55), w, h], fill=(96, 140, 72))
    d.polygon([(w * 0.15, h * 0.28), (w * 0.85, h * 0.28), (w * 0.75, h * 0.12), (w * 0.25, h * 0.12)], fill=(200, 50, 62))
    d.rectangle([w * 0.18, h * 0.56, w * 0.82, h * 0.74], fill=(44, 94, 160))
    for i in range(6):
        x = w * (0.24 + i * 0.1)
        d.rectangle([x - 18, h * 0.48, x + 18, h * 0.56], fill=[(122, 74, 43), (243, 215, 224), (233, 196, 106)][i % 3])
    return im


def make_heic():
    try:
        import pillow_heif
    except ImportError:
        print("pillow-heif is not installed; keeping the existing HEIC sample")
        return
    from PIL import Image

    pillow_heif.register_heif_opener()
    im = scene((1024, 768), 4188)
    exif = Image.Exif()
    exif[0x010F] = "Arden"
    exif[0x0110] = "Arden 15"
    exif[0x0131] = "18.1"
    exif[0x0132] = "2026:11:28 10:58:31"
    exif[0x8769] = {0x9003: "2026:11:28 10:58:31", 0x9011: "+00:00"}
    lat, lon = 50.84126, -0.14548
    def dms(v):
        v = abs(v)
        d = int(v)
        m = int((v - d) * 60)
        s = round(((v - d) * 60 - m) * 60, 2)
        return (float(d), float(m), s)
    exif[0x8825] = {1: "N", 2: dms(lat), 3: "W", 4: dms(lon), 5: b"\x00", 6: 40.9}
    heif = pillow_heif.from_pillow(im)
    heif.save(str(SAMPLES / "IMG_4188.HEIC"), quality=70, exif=exif.tobytes())
    print("wrote samples/IMG_4188.HEIC")


def make_gif():
    from PIL import ImageDraw

    frames = []
    for i in range(3):
        im = scene((480, 360), 900 + i).convert("RGB")
        d = ImageDraw.Draw(im)
        for k in range(12):
            x = (k * 47 + i * 19) % 480
            y = (k * 31 + i * 23) % 200
            d.rectangle([x, y, x + 8, y + 4], fill=[(226, 61, 93), (246, 200, 68), (61, 143, 214)][(k + i) % 3])
        frames.append(im.convert("P", palette=1, colors=64))
    frames[0].save(
        SAMPLES / "celebration.gif", save_all=True, append_images=frames[1:], duration=300, loop=0,
        comment=b"Made with GifMaker 2.3 on Sam's laptop", optimize=False,
    )
    print("wrote samples/celebration.gif")


async def dump_from_app():
    from playwright.async_api import async_playwright

    page_url = (ROOT / "app" / "index.html").resolve().as_uri()
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        await page.goto(page_url)
        await page.wait_for_function(
            "window.TravelLightApp && window.TravelLightApp.state.sampleReady", timeout=120000
        )
        files = await page.evaluate("s => window.TravelLightApp.sampleFiles(s)", SCALE)
        for f in files:
            data = base64.b64decode(f["b64"])
            (SAMPLES / f["name"]).write_bytes(data)
            print("wrote samples/%s (%d bytes)" % (f["name"], len(data)))
        await browser.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--embedded", action="store_true", help="only make the HEIC and GIF")
    args = ap.parse_args()
    SAMPLES.mkdir(exist_ok=True)
    make_heic()
    make_gif()
    if args.embedded:
        return 0
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_app.py")], check=True)
    asyncio.run(dump_from_app())
    return 0


if __name__ == "__main__":
    sys.exit(main())

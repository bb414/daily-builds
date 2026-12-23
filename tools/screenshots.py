"""Take the README screenshots (docs/) and print the worked example's figures.

Needs Playwright for Python with its Chromium. Motion is turned off (reduced motion) so
nothing is caught mid-animation.   python tools/screenshots.py
"""

import asyncio
import io
import json
import pathlib
import subprocess
import sys

from PIL import Image
from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
APP = (ROOT / "app" / "index.html").resolve().as_uri()
PACKED = ("window.TravelLightApp.state.sampleReady && !window.TravelLightApp.state.running && "
          "window.TravelLightApp.state.files.every(f => f.rec && !['working', 'waiting', 'reading'].includes(f.status))")


async def shot(page, name, full=False):
    png = await page.screenshot(full_page=full)
    Image.open(io.BytesIO(png)).convert("RGB").save(DOCS / name, quality=84, optimize=True)
    print("docs/" + name)


async def settle(page):
    await page.wait_for_timeout(300)
    await page.wait_for_function(PACKED, timeout=180000)
    await page.wait_for_timeout(300)


async def main():
    DOCS.mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        ctx = await browser.new_context(viewport={"width": 1280, "height": 860}, device_scale_factor=2,
                                        reduced_motion="reduce", accept_downloads=True)
        page = await ctx.new_page()
        await page.goto(APP)
        await settle(page)
        figures = await page.evaluate("""() => {
            const A = window.TravelLightApp, S = A.state, TL = window.TravelLight;
            const recs = S.files.map(f => f.rec);
            const b = TL.batchSummary(recs), sum = A.packSummary();
            const big = S.files[0];
            return { files: S.files.length, before: TL.humanBytes(b.bytes), after: TL.humanBytes(sum.after), packed: sum.items.length,
                     withLocation: b.withLocation, places: b.places.map(p => [p.count, p.spread, p.fromFirst]), serials: b.serials,
                     big: [big.name, TL.humanBytes(big.size), TL.humanBytes(big.out.size), big.out.width + 'x' + big.out.height],
                     alike: S.alike.map(g => [g.ids.map(id => S.files.find(f => f.id === id).name + ' ' + S.files.find(f => f.id === id).sharp), S.files.find(f => f.id === g.best).name]),
                     cannot: S.files.filter(f => !f.out).map(f => f.name), hidden: TL.humanBytes(b.hiddenBytes) };
        }""")
        # 1. Compare, with the loupe held over the ball.
        stage = await page.locator("#stage").bounding_box()
        await page.mouse.move(stage["x"] + stage["width"] * 0.47, stage["y"] + stage["height"] * 0.62)
        await page.wait_for_timeout(200)
        await shot(page, "01-compare.jpg")
        await page.mouse.move(5, 5)
        # 2. Contact sheet with the look-alikes.
        await page.click("#tab-sheet")
        await shot(page, "02-contact-sheet.jpg")
        # 3. Hidden details, then the edited photo whose preview shows the uncropped frame.
        await page.click("#tab-hidden")
        await shot(page, "03-hidden-details.jpg")
        await page.evaluate("window.TravelLightApp.selectItem(window.TravelLightApp.state.files.find(f => f.name === 'DSC_0090-edit.jpg').id)")
        await page.wait_for_timeout(300)
        await page.evaluate("document.querySelector('.back-of-print').scrollIntoView()")
        await page.wait_for_timeout(200)
        await shot(page, "04-inside-one-photo.jpg")
        # 4. Framing a 4:5 post.
        await page.select_option("#bar-preset", "social")
        await settle(page)
        await page.click("#tab-compare")
        await page.evaluate("window.TravelLightApp.selectItem(window.TravelLightApp.state.files.find(f => f.name === 'IMG_4127.JPG').id)")
        await page.wait_for_timeout(300)
        await page.click("#frame-toggle")
        await page.wait_for_timeout(300)
        await page.evaluate("document.querySelector('#desk').scrollTop = 0; scrollTo(0, 0)")
        await page.wait_for_timeout(200)
        await shot(page, "05-framing.jpg")
        await page.click("#frame-toggle")
        # 5. The out tray: one email, split into zips of 2 MB, packed.
        await page.select_option("#bar-preset", "portal")
        await settle(page)
        portal = await page.evaluate("[window.TravelLightApp.packSummary().after, Math.max(...window.TravelLightApp.state.files.filter(f => f.out).map(f => f.out.size))]")
        await page.click("#tab-tray")
        await page.fill("#w-mb", "6")
        await page.check("input[name=whole][value=split]")
        await page.dispatch_event("#w-mb", "change")
        await settle(page)
        page.on("download", lambda d: None)
        await page.click("#pack-zip")
        await page.wait_for_timeout(1500)
        await page.evaluate("document.querySelector('#done').scrollIntoView({block: 'center'})")
        await shot(page, "06-out-tray.jpg")
        figures["portal"] = portal
        figures["parts"] = await page.evaluate("window.TravelLightApp.state.lastPack.zips.map(z => [z.name, z.count, z.size])")
        await ctx.close()
        # 6. Phone width.
        ctx = await browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, reduced_motion="reduce")
        page = await ctx.new_page()
        await page.goto(APP)
        await settle(page)
        await shot(page, "07-phone.jpg")
        await ctx.close()
        # 7. The companion's contact sheet report.
        report = ROOT / "out" / "contact-sheet.html"
        subprocess.run([sys.executable, "-m", "travel_light", "sheet", str(ROOT / "samples"), "--out", str(report)],
                       cwd=ROOT / "companion", check=True, capture_output=True)
        ctx = await browser.new_context(viewport={"width": 1280, "height": 860}, device_scale_factor=2)
        page = await ctx.new_page()
        await page.goto(report.resolve().as_uri())
        await shot(page, "08-companion-sheet.jpg")
        await browser.close()
    print(json.dumps(figures, indent=1))


if __name__ == "__main__":
    asyncio.run(main())

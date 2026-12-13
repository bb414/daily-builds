"""Take the README screenshots of the app with headless Chromium.

    python tools/screenshots.py

Motion is switched off (as a visitor who asks for reduced motion sees it),
so nothing is caught part-way through an animation. Also prints the worked
example's figures, so the README can quote them exactly.
"""
import json
import os

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "file://" + os.path.join(ROOT, "app", "index.html")
DOCS = os.path.join(ROOT, "docs")


def shoot(page, name):
    """Screenshot the viewport, without any passing message, then shrink it
    to a 256-colour PNG so the repository stays small."""
    path = os.path.join(DOCS, name)
    page.evaluate("document.getElementById('toast').classList.remove('show')")
    page.screenshot(path=path)
    im = Image.open(path).convert("RGB")
    im.quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(path, optimize=True)
    print("wrote docs/%s (%d KB)" % (name, os.path.getsize(path) // 1024))


def go(page, view, wait=1200):
    page.click("#tab-" + view)
    page.wait_for_timeout(wait)


def main():
    os.makedirs(DOCS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2,
                                  reduced_motion="reduce", accept_downloads=True)
        page = ctx.new_page()
        page.goto(APP)
        page.wait_for_selector("html[data-ready=yes]", timeout=60000)
        page.wait_for_timeout(800)
        shoot(page, "1-first-screen.png")

        go(page, "docs")
        page.click("[data-act=awkward]")
        page.wait_for_function("document.querySelectorAll('.doc').length === 7 && !document.querySelector('.doc .reading')", timeout=60000)
        page.fill("[data-pw] input", "sample")
        page.click("[data-pw] button")
        page.wait_for_function("!document.querySelector('[data-pw]') && !document.querySelector('.doc .reading')", timeout=60000)
        page.wait_for_timeout(800)
        page.evaluate("document.querySelector('.doc:nth-child(4)').scrollIntoView({block: 'start'}); window.scrollBy(0, -90)")
        page.wait_for_timeout(500)
        shoot(page, "2-documents-awkward-files.png")

        go(page, "marks")
        page.click(".pad-block[data-art=signature] [data-mode=photo]")
        page.click("[data-photo=sample]")
        page.wait_for_selector("[data-ph=after] img")
        page.wait_for_timeout(600)
        page.evaluate("document.querySelector('#view-marks .marks-grid').scrollIntoView({block: 'start'}); window.scrollBy(0, -215)")
        page.wait_for_timeout(400)
        shoot(page, "3-your-marks-photo.png")
        # Back to the drawn sample signature for the rest.
        page.reload()
        page.wait_for_selector("html[data-ready=yes]", timeout=60000)

        go(page, "place", 2000)
        page.evaluate("document.querySelector('#view-place .place-bar').scrollIntoView({block: 'start'}); window.scrollBy(0, -80)")
        page.wait_for_timeout(600)
        shoot(page, "4-place-marks.png")

        go(page, "save")
        page.wait_for_selector("text=3 signed copies ready", timeout=60000)
        with page.expect_download():
            page.click("[data-act=zip]")
        page.wait_for_selector(".done-note")
        page.wait_for_timeout(500)
        shoot(page, "5-save-signed-copies.png")

        go(page, "check", 1500)
        page.evaluate("document.querySelector('#verdict').scrollIntoView({block: 'start'}); window.scrollBy(0, -90)")
        page.wait_for_timeout(500)
        shoot(page, "6-check-returned-copy.png")
        page.evaluate("document.querySelector('.pair-head').scrollIntoView({block: 'start'}); window.scrollBy(0, -80)")
        page.wait_for_timeout(800)
        shoot(page, "7-check-side-by-side.png")

        facts = page.evaluate("""() => {
          const S = window.DottedLine.state, DL = window.DL;
          const docs = S.docs.map(d => ({ name: d.name, pages: d.pages.length, size: d.size,
            progress: DL.progress(d.spots, d.marks, d.role), role: d.role, spots: d.spots.length,
            out: S.outputs[d.id] && !S.outputs[d.id].error ? { name: S.outputs[d.id].name, size: S.outputs[d.id].bytes.length, mode: S.outputs[d.id].saveMode, prefix: S.outputs[d.id].prefix } : null }));
          const r = S.check.result;
          return { docs, hero: S.heroFacts, check: r && { level: r.verdict.level, headline: r.verdict.headline, filled: r.verdict.filled,
            flagged: r.verdict.flagged.map(f => ({ page: f.page + 1, kind: f.kind, before: f.change && f.change.before, after: f.change && f.change.after, lead: f.change && f.change.lead })) } };
        }""")
        print(json.dumps(facts, indent=1))

        phone = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                    reduced_motion="reduce", is_mobile=True, has_touch=True)
        mp = phone.new_page()
        mp.goto(APP)
        mp.wait_for_selector("html[data-ready=yes]", timeout=60000)
        mp.wait_for_timeout(800)
        shoot(mp, "8-phone-first-screen.png")
        go(mp, "place", 2000)
        mp.evaluate("document.querySelector('#view-place .view-head').scrollIntoView({block: 'start'}); window.scrollBy(0, -70)")
        mp.wait_for_timeout(600)
        shoot(mp, "9-phone-place.png")
        browser.close()


if __name__ == "__main__":
    main()

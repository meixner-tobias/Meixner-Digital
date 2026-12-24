"""Screenshots der Demo-Website Maserwerk neu aufnehmen.

    python scripts/capture_demo.py            -> alle Bilder
    python scripts/capture_demo.py kurse shop -> nur diese

Schreibt nach assets/img/demo/maserwerk-projekt-<name>-<breite>.webp (Bilder
der Projektseiten) und, fuer die Namen mit "start-", die drei Bilder im
Demo-Abschnitt der Startseite (maserwerk-tisch, -start, -shop.webp). Der Name
"og" schreibt assets/img/og/og-maserwerk.jpg, das Vorschaubild der
Projektseite fuer geteilte Links. Immer
mit denselben Dateinamen und Seitenverhaeltnissen. Nach einem Redesign der
Demo genuegt deshalb ein neuer Lauf; am HTML muss nichts geaendert werden.
Aendert sich die Hoehe eines Bildes, stehen die neuen Masse am Ende in der
Ausgabe und gehoeren in die width/height-Attribute der Projektseiten.

Braucht nur fuer diesen Lauf: pip install playwright pillow, dazu Chromium.
Liegt der Browser woanders: PLAYWRIGHT_CHROMIUM_EXECUTABLE setzen.
Die Demo wird nur gelesen. Es wird "Nur notwendige" Cookies gewaehlt, nichts
bestellt und kein Formular abgeschickt.
"""

import asyncio
import io
import os
import sys
from pathlib import Path

from PIL import Image
from playwright.async_api import async_playwright

BASE = "https://demo.meixner-tobias.com"
OUT = Path(__file__).resolve().parents[1] / "assets" / "img" / "demo"
VIEW = (1440, 900)
WIDTHS = (1600, 800)
START_VIEW = (1440, 800)  # 9:5 wie die Bilder im Demo-Abschnitt der Startseite
# Eigene Fenstergroesse fuer einzelne Bilder, im selben Seitenverhaeltnis. Beim
# Tisch legt die Kopfzeile den oberen Rand fest (siehe scroll_to); die Hoehe
# sorgt dafuer, dass unten keine Zeile des Bedienfelds angeschnitten wird: auf
# der Projektseite endet das Bild nach der Zeile unter dem Richtpreis, auf der
# Startseite nach dem Richtpreis.
VIEWS = {"tisch": (1424, 890), "start-tisch": (1530, 850)}

# Die schwebenden Hinweise der Demo (Beispielseiten-Leiste, Werkstatt-Blick,
# Tracking-Knopf) verdecken sonst den Inhalt. KEEP nennt, was stehen bleibt.
HIDE = """(keep) => {
  for (const el of document.querySelectorAll('body *')) {
    if (getComputedStyle(el).position !== 'fixed' || el.offsetHeight > 500) continue;
    const text = (el.innerText || '').trim();
    const mini = el.matches('.mwd-mini, .mwd-toggle-mini');
    if (!mini && !/^(Beispielseite|Was ist selbst|Tracking live|−$)/.test(text) && text !== '') continue;
    if (el.querySelector('nav, header, [role=menubar]') || el.closest('header, nav')) continue;
    if (keep && /^Tracking live/.test(text)) continue;
    el.style.setProperty('visibility', 'hidden', 'important');
  }
}"""


# Die Kopfzeile der Demo schwebt als Glas-Kapsel ueber dem Inhalt: 11 bis 69 px
# unter dem oberen Rand, mit 23 px Luft an den Seiten. Was dahinter liegt,
# scheint weichgezeichnet durch; was im schmalen Streifen darueber liegt, steht
# scharf und angeschnitten im Bild. Die Abstaende unten sind deshalb so
# gewaehlt, dass dieser Streifen leer bleibt. Aendert die Demo Kopfzeile oder
# Seitenaufbau, hier nachmessen.
async def scroll_to(page, selector, offset):
    target = page.locator(selector).first
    await target.wait_for(state="attached", timeout=10000)
    top = await target.evaluate("el => el.getBoundingClientRect().top + scrollY")
    for _ in range(3):  # die Demo scrollt weich (Lenis); mehrfach setzen
        await page.evaluate(
            "y => (window.lenis && lenis.scrollTo) ? lenis.scrollTo(y, {immediate: true}) : scrollTo(0, y)",
            top - offset,
        )
        await page.wait_for_timeout(700)


async def tisch(page):
    # 103: die Zeile ueber dem Tisch (Ueberschrift, Einleitung) liegt ganz
    # hinter der Kapsel. Zum unteren Bildrand siehe VIEWS.
    await scroll_to(page, "canvas", 103)
    await page.wait_for_timeout(11000)  # 3D-Szene und Texturen laden


async def oben(page):
    await page.wait_for_timeout(2500)  # Kopfbild und Schrift laden


async def shop(page):
    # 163: das dunkle Kopfbild endet genau am oberen Rand, der Demo-Hinweis
    # steht direkt unter der Kapsel.
    await scroll_to(page, ".woocommerce-ordering", 163)


async def gravur(page):
    await page.get_by_text("Mit Gravur").first.click()
    await page.wait_for_timeout(500)
    await page.locator("form.cart input[type=text]:visible").first.fill("Für Oma Hilde, 2026")


async def kurse(page):
    await scroll_to(page, "text=Die nächsten Kurse", 150)


async def termin(page):
    # 120: die Demo-Zeile ueber den beiden Karten ist ganz aus dem Bild.
    await scroll_to(page, "text=Komm in die Werkstatt", 120)
    await page.wait_for_timeout(1500)


async def tracking(page):
    await page.wait_for_timeout(2500)
    await page.evaluate(
        "() => [...document.querySelectorAll('button')]"
        ".filter(b => /Tracking live/.test(b.innerText) && b.offsetHeight)[0].click()"
    )
    await page.wait_for_timeout(1200)


SHOTS = {
    "tisch": ("/tischkonfigurator/", tisch, False),
    "shop": ("/shop/", shop, False),
    "gravur": ("/produkt/brotbrett/", gravur, False),
    "kurse": ("/kurse/", kurse, False),
    "termin": ("/kontakt/", termin, False),
    "tracking": ("/produkt/brotbrett/", tracking, True),
}

# Demo-Abschnitt der Startseite: Name -> (Pfad, Vorbereitung, Datei, Breite).
START_SHOTS = {
    "start-tisch": ("/tischkonfigurator/", tisch, "maserwerk-tisch.webp", 1200),
    "start-start": ("/", oben, "maserwerk-start.webp", 720),
    "start-shop": ("/shop/", shop, "maserwerk-shop.webp", 720),
}


# Vorschaubild der Projektseite fuer geteilte Links (og:image, 1200 x 630):
# der Tisch-Konfigurator ohne Kopfzeile. Der Ausschnitt steht in CSS-Pixeln des
# Fensters, beginnt unter der Kapsel und endet nach dem Richtpreis.
OG_FILE = OUT.parent / "og" / "og-maserwerk.jpg"
OG_SIZE = (1200, 630)
OG_CLIP = {"x": 0, "y": 90, "width": 1440, "height": 756}


async def capture(browser, name):
    clip = None
    if name == "og":
        path, prepare, keep_tracking, view, targets, clip = "/tischkonfigurator/", tisch, False, VIEW, [], OG_CLIP
    elif name in START_SHOTS:
        path, prepare, filename, width = START_SHOTS[name]
        keep_tracking, view, targets = False, START_VIEW, [(filename, width)]
    else:
        path, prepare, keep_tracking = SHOTS[name]
        view = VIEW
        targets = [(f"maserwerk-projekt-{name}-{width}.webp", width) for width in WIDTHS]
    view = VIEWS.get(name, view)
    context = await browser.new_context(
        viewport={"width": view[0], "height": view[1]},
        device_scale_factor=2, locale="de-DE", timezone_id="Europe/Berlin",
    )
    page = await context.new_page()
    try:
        await page.goto(BASE + path, wait_until="load", timeout=45000)
        await page.wait_for_timeout(2000)
        try:
            await page.get_by_role("button", name="Nur notwendige").first.click(timeout=3000)
        except Exception:
            pass  # Banner schon beantwortet oder nicht vorhanden
        await page.wait_for_timeout(600)
        await prepare(page)
        await page.wait_for_timeout(900)
        await page.evaluate(HIDE, keep_tracking)
        await page.wait_for_timeout(300)
        image = Image.open(io.BytesIO(await page.screenshot(clip=clip))).convert("RGB")
    finally:
        await context.close()
    sizes = []
    if name == "og":
        image.resize(OG_SIZE, Image.LANCZOS).save(OG_FILE, "JPEG", quality=86, optimize=True, progressive=True)
        sizes.append(f"{OG_FILE.name} {OG_SIZE[0]}x{OG_SIZE[1]} {OG_FILE.stat().st_size // 1024} KB")
    for filename, width in targets:
        height = round(image.height * width / image.width)
        target = OUT / filename
        image.resize((width, height), Image.LANCZOS).save(target, "WEBP", quality=82, method=6)
        sizes.append(f"{target.name} {width}x{height} {target.stat().st_size // 1024} KB")
    return name, sizes


async def main(names):
    known = [*SHOTS, *START_SHOTS, "og"]
    unknown = [name for name in names if name not in known]
    if unknown:
        raise SystemExit(f"Unbekannt: {', '.join(unknown)}. Moeglich: {', '.join(known)}")
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None,
            # Software-WebGL, damit der 3D-Tisch auch ohne Grafikkarte rendert.
            args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
        )
        limit = asyncio.Semaphore(3)

        async def one(name):
            async with limit:
                return await capture(browser, name)

        for name, sizes in await asyncio.gather(*(one(name) for name in names)):
            print(name)
            for line in sizes:
                print("  " + line)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or [*SHOTS, *START_SHOTS, "og"]))

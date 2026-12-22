"""Vorschaubilder fuer geteilte Links (Open Graph) neu erzeugen.

    python scripts/make_og.py              -> alle Bilder
    python scripts/make_og.py home-de blog -> nur Bilder, deren Name so beginnt

Schreibt nach assets/img/og/<name>.jpg, 1200 x 630 px, immer mit denselben
Dateinamen. Am HTML muss deshalb nichts geaendert werden. Die Bilder folgen
dem Designsystem der Website (Ink, Archivo, Newsreader, Signalfarbe).

Die Texte stehen unten in PAGES. Dort stehen auch die Ab-Preise der
Leistungsseite: aendern sich Preise oder Kundenliste, PAGES anpassen und das
Skript neu laufen lassen.

Braucht nur fuer diesen Lauf: pip install playwright pillow, dazu Chromium.
Liegt der Browser woanders: PLAYWRIGHT_CHROMIUM_EXECUTABLE setzen.
"""

import asyncio
import html
import io
import os
import sys
from pathlib import Path

from PIL import Image
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "img" / "og"
SIZE = (1200, 630)
PORTRAIT = ROOT / "assets" / "img" / "about" / "tobias-meixner-portrait-kueste.jpg"

# name -> (Zeile oben, Ueberschrift, Unterzeile, Fusszeile links, Portraet?)
PAGES = {
    "og-home-de": ("Freelancer aus Würzburg",
                   "WordPress-Websites und Google Ads aus einer Hand.",
                   "Website, Kampagnen, Tracking und Betreuung. Einzeln buchbar oder als Komplettpaket.",
                   "Tobias Meixner", True),
    "og-home-en": ("Freelancer from Würzburg, Germany",
                   "WordPress websites and Google Ads from a single source.",
                   "Website, campaigns, tracking and care. Book one service or the complete package.",
                   "Tobias Meixner", True),
    "og-image": ("Freelancer aus Würzburg",
                 "Tobias Meixner",
                 "WordPress-Websites, Google-Ads-Kampagnen, Tracking und Betreuung für kleine Unternehmen.",
                 "Direkt erreichbar, ohne Agentur dazwischen", True),
    "og-leistungen-de": ("Leistungen & Preise",
                         "Vier Leistungen. Klare Preise.",
                         "Website ab 890 € · Google Ads ab 390 € · Tracking ab 390 € · Betreuung ab 49 € im Monat",
                         "Einzeln buchbar oder als Komplettpaket", False),
    "og-services-en": ("Services & Pricing",
                       "Four services. Clear prices.",
                       "Website from €890 · Google Ads from €390 · Tracking from €390 · Care from €49 per month",
                       "Book one service or the complete package", False),
    "og-projekte-de": ("Praxis & Projekte",
                       "Echte Projekte, echte Verantwortung.",
                       "Christine Vinzent · Main Erfolg · Gumb AG",
                       "Dazu ANNETTE § HAMBURG, HERZVOLLGOLD, Stefanie Mischka und BikeCare", False),
    "og-projects-en": ("Work & Projects",
                       "Real projects, real responsibility.",
                       "Christine Vinzent · Main Erfolg · Gumb AG",
                       "Plus ANNETTE § HAMBURG, HERZVOLLGOLD, Stefanie Mischka and BikeCare", False),
    "og-ueber-mich-de": ("Über mich",
                         "Hi, ich bin Tobias.",
                         "22, Freelancer aus Würzburg. Websites mit WordPress, Google-Ads-Kampagnen und Tracking.",
                         "Direkt erreichbar, ohne Agentur dazwischen", True),
    "og-about-en": ("About",
                    "Hi, I'm Tobias.",
                    "22, freelancer from Würzburg, Germany. WordPress websites, Google Ads campaigns and tracking.",
                    "Directly reachable, no agency in between", True),
    "og-kontakt-de": ("Kontakt",
                      "Schreib mir, was du brauchst.",
                      "Unverbindlich und kostenlos. Antwort innerhalb von 24 Stunden.",
                      "Website · Google Ads · Tracking · Betreuung", False),
    "og-contact-en": ("Contact",
                      "Tell me what you need.",
                      "No obligation, free of charge. Reply within 24 hours.",
                      "Website · Google Ads · Tracking · Care", False),
    "og-blog-de": ("Blog",
                   "Faktenbasierte Artikel.",
                   "Server-Side Tracking · Answer Engine Optimization · Performance Max",
                   "Praxiswissen von einem Freelancer, der es selbst umsetzt", False),
    "og-blog-en": ("Blog",
                   "Fact-based articles.",
                   "Server-side tracking · Answer Engine Optimization · Performance Max",
                   "Hands-on knowledge from a freelancer who builds it himself", False),
}

MARK = ('<svg viewBox="32 11 171 171" aria-hidden="true"><circle cx="58" cy="114" r="18" fill="#72C5E8"/>'
        '<line x1="76" y1="68" x2="106" y2="124" stroke="#0C147A" stroke-width="42" stroke-linecap="round"/>'
        '<line x1="144" y1="68" x2="174" y2="124" stroke="#0C147A" stroke-width="42" stroke-linecap="round"/></svg>')

CSS = """
@font-face { font-family: "Archivo"; font-weight: 100 900; src: url("%(fonts)s/archivo-latin.woff2") format("woff2"); }
@font-face { font-family: "Newsreader"; font-weight: 200 800; src: url("%(fonts)s/newsreader-latin.woff2") format("woff2"); }
* { box-sizing: border-box; margin: 0; }
html, body { width: 1200px; height: 630px; }
body {
  background: #0c1315; color: #f2efe9; font-family: "Archivo", sans-serif;
  display: grid; grid-template-columns: minmax(0, 1fr) auto;
}
.text { padding: 64px 72px 56px; display: flex; flex-direction: column; min-width: 0; }
.brand { display: flex; align-items: center; gap: 16px; font-size: 26px; font-weight: 620; letter-spacing: -0.02em; }
.brand span.tile { width: 52px; height: 52px; background: #fff; border-radius: 10px; display: grid; place-items: center; }
.brand svg { width: 38px; height: 38px; }
.kicker { margin-top: 62px; font-size: 22px; color: #b4b6b2; display: flex; align-items: center; gap: 14px; }
.kicker::before { content: ""; width: 22px; height: 2px; background: #e2a33c; }
h1 { margin-top: 18px; font-size: %(h1)spx; line-height: 1.04; font-weight: 600; letter-spacing: -0.035em; max-width: 15.5em; text-wrap: balance; }
.sub { margin-top: 22px; font-family: "Newsreader", serif; font-size: 29px; line-height: 1.34; color: #b4b6b2; max-width: 30em; text-wrap: pretty; }
.foot { margin-top: auto; padding-top: 22px; border-top: 2px solid #334347; display: flex; justify-content: space-between; gap: 24px; font-size: 21px; color: #b4b6b2; }
.foot b { color: #e2a33c; font-weight: 600; white-space: nowrap; }
.photo { width: 420px; height: 630px; overflow: hidden; }
.photo img { width: 100%%; height: 100%%; object-fit: cover; object-position: 50%% 18%%; display: block;
  transform: scale(1.22); transform-origin: 50%% 34%%; }
"""


def page_html(kicker, title, sub, foot, portrait):
    fonts = (ROOT / "assets" / "fonts").as_uri()
    size = 62 if portrait else (78 if len(title) <= 34 else 68)
    photo = f'<div class="photo"><img src="{PORTRAIT.as_uri()}" alt=""></div>' if portrait else ""
    e = html.escape
    return (
        f'<!doctype html><html lang="de"><meta charset="utf-8"><style>{CSS % {"fonts": fonts, "h1": size}}</style>'
        f'<body><div class="text"><div class="brand"><span class="tile">{MARK}</span>Meixner</div>'
        f'<div class="kicker">{e(kicker)}</div><h1>{e(title)}</h1><p class="sub">{e(sub)}</p>'
        f'<div class="foot"><span>{e(foot)}</span><b>meixner-tobias.com</b></div></div>{photo}</body></html>'
    )


async def main(wanted):
    names = [n for n in PAGES if not wanted or any(n.startswith(w) or n.startswith("og-" + w) for w in wanted)]
    if not names:
        sys.exit("Kein Bild passt zu: " + ", ".join(wanted))
    tmp = OUT / "_og.html"
    async with async_playwright() as pw:
        opts = {}
        if os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"):
            opts["executable_path"] = os.environ["PLAYWRIGHT_CHROMIUM_EXECUTABLE"]
        browser = await pw.chromium.launch(**opts)
        page = await browser.new_page(viewport={"width": SIZE[0], "height": SIZE[1]}, device_scale_factor=1)
        try:
            for name in names:
                tmp.write_text(page_html(*PAGES[name]), encoding="utf-8")
                await page.goto(tmp.as_uri())
                await page.evaluate("document.fonts.ready")
                overflow = await page.evaluate(
                    "[...document.querySelectorAll('.text > *')].some(el => el.scrollWidth > el.clientWidth + 1)"
                    " || document.querySelector('.text').scrollHeight > 631")
                png = await page.screenshot(type="png")
                img = Image.open(io.BytesIO(png)).convert("RGB")
                assert img.size == SIZE, img.size
                img.save(OUT / f"{name}.jpg", "JPEG", quality=88, optimize=True, progressive=True)
                print(f"{name}.jpg", (OUT / f"{name}.jpg").stat().st_size, "Bytes", "UEBERLAUF!" if overflow else "")
        finally:
            await browser.close()
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))

"""Local browser regressions. External requests are mocked; no leads are sent.

Run: python -m unittest discover -s tests -p test_browser.py -v
Requires the development-only Python playwright package and Chromium.
Set PLAYWRIGHT_CHROMIUM_EXECUTABLE if the browser is installed elsewhere.
"""

import functools
import http.server
import http.client
import json
import mimetypes
import os
from pathlib import Path
import threading
import unittest
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def site_pages():
    """Auslieferbare Seiten. Jekyll-Quellen zaehlen nicht dazu: Verzeichnisse
    mit Unterstrich werden nicht veroeffentlicht, und die Stubs mit reinem
    Front Matter erhalten ihr Markup erst aus dem Layout."""
    out = []
    for path in sorted(ROOT.rglob("*.html")):
        parts = path.relative_to(ROOT).parts
        if any(part.startswith((".", "_")) or part in {"node_modules", "tests"} for part in parts):
            continue
        if path.read_text(encoding="utf-8").lstrip().startswith("---"):
            continue
        out.append(path)
    return out


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class TestServer(http.server.ThreadingHTTPServer):
    # Allow bursts of independent static-resource requests in the HTTP smoke test.
    request_queue_size = 128
    daemon_threads = True


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = functools.partial(QuietHandler, directory=str(ROOT))
        cls.server = TestServer(("127.0.0.1", 0), handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        cls.pw = sync_playwright().start()
        executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
        if not executable and not Path(cls.pw.chromium.executable_path).exists():
            cache = Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright"
            candidates = sorted(cache.glob("chromium-*/chrome-win64/chrome.exe"))
            if candidates:
                executable = str(candidates[-1])
        cls.browser = cls.pw.chromium.launch(
            headless=True, **({"executable_path": executable} if executable else {})
        )
        print(f"\nBrowser: Chromium {cls.browser.version}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.context = self.browser.new_context(viewport={"width": 1280, "height": 900})
        # Der Testbrowser ist ferngesteuert und gaelte der Website damit als
        # automatische Pruefung (window.mwIntern). mw_pruefung=1 stellt ihn
        # einem gewoehnlichen Besucher gleich; siehe test_own_devices_are_not_counted.
        self.context.add_cookies([{"name": "mw_pruefung", "value": "1", "url": self.base}])
        self.requests = []
        self.context.route("**/*", self.route)
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("console", lambda msg: self.errors.append(msg.text + " " + msg.location.get("url", "")) if msg.type == "error" else None)
        self.local_failures = []
        self.page.on("response", lambda response: self.local_failures.append(response.url)
                     if response.url.startswith(self.base) and response.status >= 400 else None)
        self.form_status = 200
        self.form_abort = False

    def tearDown(self):
        self.context.close()
        self.assertEqual([], self.errors, "Browser errors")
        self.assertEqual([], self.local_failures, "Missing local resources")

    def route(self, route):
        request = route.request
        url = urlsplit(request.url)
        if request.url.startswith(self.base + "/"):
            # Serve exact checkout bytes to the browser. The separate HTTP smoke
            # test covers hosting; UI tests do not depend on loopback/proxy timing.
            local = (ROOT / unquote(url.path).lstrip("/")).resolve()
            if local.is_dir():
                local /= "index.html"
            if local.is_relative_to(ROOT) and local.is_file():
                route.fulfill(status=200, content_type=mimetypes.guess_type(local.name)[0] or "application/octet-stream",
                              body=local.read_bytes())
            else:
                self.local_failures.append(request.url)
                route.fulfill(status=404, body="Missing local file")
        elif url.hostname in {"meixner-tobias.com", "www.meixner-tobias.com"} and url.path.startswith("/assets/"):
            asset = (ROOT / unquote(url.path).lstrip("/")).resolve()
            if asset.is_relative_to(ROOT) and asset.is_file():
                route.fulfill(status=200, content_type=mimetypes.guess_type(asset.name)[0] or "application/octet-stream",
                              body=asset.read_bytes())
            else:
                self.local_failures.append(request.url)
                route.fulfill(status=404, body="Missing local asset")
        elif url.hostname == "kontakt-form.small-grass-e8fa.workers.dev":
            self.requests.append(json.loads(request.post_data))
            if self.form_abort:
                route.abort("timedout")
            else:
                route.fulfill(status=self.form_status, content_type="application/json", body="{}")
        else:
            # GTM/CMP requests never leave the test process.
            route.fulfill(status=200, content_type="application/javascript", body="")

    def goto(self, path):
        self.page.goto(self.base + path)
        self.page.wait_for_function("document.documentElement.hasAttribute('data-ui-ready')")

    def test_static_http_delivery(self):
        files = sorted(p for p in ROOT.rglob("*.html")
                       if not any(part.startswith(".") or part in {"node_modules", "tests"}
                                  for part in p.relative_to(ROOT).parts))
        files += [ROOT / "css/style.css", ROOT / "js/main.js"]
        transport_retries = 0
        for path in files:
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                # Das Stylesheet ist mit dem Designsystem deutlich groesser
                # geworden; 5 s reichten dem lokalen Testserver unter Last nicht.
                for attempt in range(4):
                    try:
                        with urlopen(self.base + "/" + path.relative_to(ROOT).as_posix(), timeout=20) as response:
                            self.assertEqual(200, response.status)
                            self.assertEqual(path.read_bytes(), response.read())
                        break
                    except (TimeoutError, ConnectionError, http.client.IncompleteRead):
                        if attempt == 3:
                            raise
                        transport_retries += 1
        print(f"HTTP: {len(files)} exact file responses; {transport_retries} transient transport retries")

    def test_all_pages_responsive_and_content_reachable(self):
        files = site_pages()
        sizes = [(320, 740), (768, 1024), (1024, 768), (1440, 900), (2560, 1440), (812, 375)]
        for width, height in sizes:
            self.page.set_viewport_size({"width": width, "height": height})
            for path in files:
                url = "/" + path.relative_to(ROOT).as_posix()
                with self.subTest(path=url, viewport=(width, height)):
                    self.goto(url)
                    # Finish lazy image requests before the next navigation;
                    # otherwise rapid test navigation can cancel them mid-read.
                    self.page.evaluate("document.querySelectorAll('img').forEach(img => img.loading = 'eager')")
                    self.page.wait_for_function("[...document.images].every(img => img.complete)")
                    broken = self.page.evaluate("[...document.images].filter(img => !img.naturalWidth).map(img => img.src)")
                    self.assertEqual([], broken)
                    self.assertEqual(1, self.page.locator("main").count())
                    self.assertEqual(1, self.page.locator("h1").count())
                    # Die Seite blendet Abschnitte beim Hereinscrollen ein.
                    # Geprueft wird deshalb, dass beim Durchscrollen *jeder*
                    # Traeger auch wirklich erscheint - kein Abschnitt darf
                    # uebersprungen werden und dauerhaft verborgen bleiben.
                    # Die 120 ms je Schritt entsprechen rund 5000 px/s; wer
                    # schneller springt, wird vom Nachlauf in initReveal
                    # aufgefangen, was `test_reveal_survives_a_jump` prueft.
                    # `behavior: instant` ist Pflicht: mit dem geerbten
                    # `scroll-behavior: smooth` animiert scrollTo, die Schleife
                    # erreicht das Seitenende nie und meldet Abschnitte als
                    # verborgen, die nur noch nicht erreicht waren.
                    self.page.evaluate("""async () => {
                      for (let y = 0; y < document.documentElement.scrollHeight; y += 600) {
                        window.scrollTo({top: y, behavior: 'instant'});
                        await new Promise(r => setTimeout(r, 120));
                      }
                      window.scrollTo({top: document.documentElement.scrollHeight,
                                       behavior: 'instant'});
                    }""")
                    self.page.wait_for_timeout(250)
                    state = self.page.evaluate("""() => ({
                      overflow: document.documentElement.scrollWidth - innerWidth,
                      styled: !!getComputedStyle(document.documentElement)
                                 .getPropertyValue('--signal').trim(),
                      // Ein Traeger mit `is-in` blendet gerade ein - seine
                      // Deckkraft ist waehrend Verzoegerung und Ablauf noch 0.
                      // Uebrig bleiben darf nur, was nie ausgeloest wurde.
                      invisible: [...document.querySelectorAll('.reveal, [data-intro]')]
                        .filter(el => {
                          const s = getComputedStyle(el);
                          if (el.classList.contains('is-in')) return false;
                          return s.opacity === '0' || s.visibility === 'hidden';
                        })
                        .map(el => el.tagName + '.' + el.className)
                    })""")
                    self.assertTrue(state["styled"], "Stylesheet did not apply")
                    self.assertEqual([], state["invisible"],
                                     "Content stayed hidden after scrolling past it")
                    self.assertLessEqual(state["overflow"], 1)
        print(f"Validated {len(files)} pages at {len(sizes)} viewport sizes")

    def test_navigation_keyboard_and_resize(self):
        for path in ["/", "/en/"]:
            with self.subTest(path=path):
                self.goto(path)
                lang = self.page.locator("#langBtn")
                menu = self.page.locator("#langDropdown")
                self.assertFalse(menu.is_visible())
                lang.focus()
                self.page.keyboard.press("Enter")
                self.assertTrue(menu.is_visible())
                self.page.keyboard.press("Tab")
                self.assertTrue(self.page.evaluate("document.querySelector('#langDropdown').contains(document.activeElement)"))
                self.page.keyboard.press("Escape")
                self.assertFalse(menu.is_visible())
                self.assertTrue(menu.evaluate("el => el.inert"))
                self.assertTrue(lang.evaluate("el => el === document.activeElement"))
                lang.click()
                self.page.locator("h1").click()
                self.assertFalse(menu.is_visible())

                blog = self.page.locator(".nav-dropdown > details > summary")
                blog.focus()
                self.page.keyboard.press("Enter")
                self.assertTrue(self.page.locator(".nav-drop-menu").is_visible())

                self.page.set_viewport_size({"width": 390, "height": 844})
                burger = self.page.locator("#burger")
                drawer = self.page.locator("#drawer")
                self.assertTrue(burger.is_visible())
                self.assertFalse(self.page.locator(".nav-links").is_visible())
                burger.click()
                self.assertTrue(drawer.is_visible())
                self.assertEqual("true", burger.get_attribute("aria-expanded"))
                self.assertTrue(drawer.evaluate("el => el.contains(document.activeElement)"))
                self.page.keyboard.press("Escape")
                self.assertFalse(drawer.is_visible())
                self.assertTrue(burger.evaluate("el => el === document.activeElement"))
                burger.click()
                self.page.set_viewport_size({"width": 1280, "height": 900})
                self.assertFalse(drawer.is_visible())
                self.assertFalse(burger.is_visible())
                self.assertNotEqual("hidden", self.page.evaluate("getComputedStyle(document.body).overflow"))
                self.page.locator(".skip-link").focus()
                self.page.keyboard.press("Enter")
                self.assertEqual("#main-content", urlsplit(self.page.url).fragment and "#" + urlsplit(self.page.url).fragment)
                self.assertEqual("main-content", self.page.evaluate("document.activeElement.id"))
                self.page.locator(".footer-cookie-btn").click()

    def test_faq_and_case_details(self):
        for path in ["/leistungen/", "/en/services/"]:
            self.goto(path)
            questions = self.page.locator(".faq-q")
            answers = self.page.locator(".faq-a")
            self.assertFalse(answers.first.is_visible())
            questions.first.focus()
            self.page.keyboard.press("Enter")
            # Der semantische Zustand gilt sofort — er haengt nicht an der
            # 350-ms-Hoehenanimation, die bei 0 px startet.
            self.assertEqual("true", questions.first.get_attribute("aria-expanded"))
            self.assertFalse(answers.first.evaluate("el => el.hidden"))
            self.page.wait_for_timeout(450)
            self.assertTrue(answers.first.is_visible())
            questions.nth(1).click()
            # Beim Schliessen gilt hidden sofort: es bleibt keine unsichtbare,
            # weiter fokussierbare Flaeche stehen.
            self.assertFalse(answers.first.is_visible())
            self.assertEqual("false", questions.first.get_attribute("aria-expanded"))
            self.page.wait_for_timeout(450)
            self.assertTrue(answers.nth(1).is_visible())
            questions.nth(1).click()
            self.assertFalse(answers.nth(1).is_visible())
        for path in ["/projekte/", "/en/projects/"]:
            self.goto(path)
            cards = self.page.locator("details.case-card-collapsible")
            self.assertGreater(cards.count(), 0)
            # Projekte sind auf jeder Breite zugeklappt und werden auf Wunsch
            # geoeffnet - vorher riss der lange Inhalt die Seite auf.
            for width, height in ((1280, 900), (390, 844)):
                self.page.set_viewport_size({"width": width, "height": height})
                self.assertFalse(cards.first.evaluate("el => el.open"),
                                 f"Projekt ist bei {width}px nicht zugeklappt")
                self.assertTrue(cards.first.locator("summary").is_visible())
                cards.first.locator("summary").click()
                self.assertTrue(cards.first.evaluate("el => el.open"))
                cards.first.locator("summary").click()
                self.assertFalse(cards.first.evaluate("el => el.open"))
            self.page.set_viewport_size({"width": 1280, "height": 900})

    def fill_valid_form(self):
        self.page.locator("#name").fill("Local regression test")
        self.page.locator("#email").fill("test@example.invalid")
        self.page.locator("input[name=topic][value=website]").check()
        self.page.locator("#message").fill("Mocked local request; never sent externally.")
        self.page.locator("#privacy").check()

    def test_form_validation_addons_success_and_restore(self):
        for path in ["/kontakt/", "/en/contact/"]:
            with self.subTest(path=path):
                self.goto(path)
                self.assertFalse(self.page.locator("#formSuccess").is_visible())
                self.assertFalse(self.page.locator("#formErrorMsg").is_visible())
                self.page.locator("#submitBtn").click()
                for field in ["nameErr", "emailErr", "topicErr", "messageErr"]:
                    self.assertTrue(self.page.locator("#" + field).is_visible())
                self.assertEqual("name", self.page.evaluate("document.activeElement.id"))
                self.page.locator("input[name=topic][value=website]").check()
                self.assertTrue(self.page.locator("#addonBox").is_visible())
                self.page.locator("#addon_tracking").check()
                self.assertNotIn(self.page.locator("#addon_tracking_val").input_value(), ["Nein", "No"])
                for topic, panel in [("tracking", "addonBoxTracking"), ("betreuung", "addonBoxBetreuung")]:
                    self.page.locator(f"input[name=topic][value={topic}]").check()
                    self.assertTrue(self.page.locator("#" + panel).is_visible())
                # Tracking ist jetzt eigene Leistung: das Zusatzfeld zur Website waere doppelt.
                self.assertFalse(self.page.locator("#addonBox").is_visible())
                self.assertIn(self.page.locator("#addon_tracking_val").input_value(), ["Nein", "No"])
                self.page.locator("input[name=topic][value=tracking]").uncheck()
                self.assertTrue(self.page.locator("#addonBox").is_visible())
                self.assertFalse(self.page.locator("#addon_tracking").is_checked())
                self.page.locator("input[name=topic][value=other]").check()
                self.assertEqual(1, self.page.locator("input[name=topic]:checked").count())
                for panel in ["addonBox", "addonBoxTracking", "addonBoxBetreuung"]:
                    self.assertFalse(self.page.locator("#" + panel).is_visible())
                self.assertIn(self.page.locator("#addon_tracking_val").input_value(), ["Nein", "No"])
                self.fill_valid_form()
                self.page.locator("#submitBtn").click()
                self.page.locator("#formSuccess").wait_for(state="visible")
                self.assertFalse(self.page.locator("#formContent").is_visible())
                self.assertEqual("website", self.requests[-1]["topic"])
                self.assertEqual({"name", "email", "phone", "company", "topic", "message", "addon_tracking",
                                  "tracking_tier", "tracking_extensions", "addon_tier"}, set(self.requests[-1]))
                # Ohne Zustimmung zur Analyse meldet der Browser nichts, dann zaehlt
                # der Worker die Anfrage; siehe test_lead_is_counted_once.
                self.assertEqual([], self.page.evaluate("window.dataLayer.filter(e => e.event === 'generate_lead')"))
                self.page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")
                self.assertTrue(self.page.locator("#formContent").is_visible())
                self.assertFalse(self.page.locator("#formSuccess").is_visible())
                self.assertTrue(self.page.locator("#submitBtn").is_enabled())

    def test_form_failure_retry_and_timeout(self):
        self.goto("/kontakt/")
        self.fill_valid_form()
        self.form_status = 503
        self.page.locator("#submitBtn").click()
        self.page.locator("#formErrorMsg").wait_for(state="visible")
        self.assertTrue(self.page.locator("#submitBtn").is_enabled())
        self.assertTrue(self.page.locator("#formContent").is_visible())
        self.assertEqual([], self.page.evaluate("window.dataLayer.filter(e => e.event === 'generate_lead')"))
        # Chromium logs the expected mocked HTTP error separately from JS errors.
        self.errors = [e for e in self.errors if "503" not in e]
        self.form_status = 200
        self.page.locator("#submitBtn").click()
        self.page.locator("#formSuccess").wait_for(state="visible")
        self.goto("/en/contact/")
        self.fill_valid_form()
        self.page.evaluate("""() => {
          window.fetch = (_, options) => new Promise((resolve, reject) => {
            options.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')));
          });
        }""")
        self.page.clock.install()
        self.page.locator("#submitBtn").click()
        self.assertTrue(self.page.locator("#submitBtn").is_disabled())
        self.page.clock.fast_forward(20001)
        self.page.locator("#formErrorMsg").wait_for(state="visible")
        self.assertIn("too long", self.page.locator("#formErrorMsg").inner_text())
        self.assertTrue(self.page.locator("#submitBtn").is_enabled())

    def test_reveal_survives_a_jump(self):
        """Springt der Leser ueber einen Abschnitt, muss er trotzdem erscheinen.

        Der IntersectionObserver meldet nichts, wenn ein Element den Sichtbereich
        nie schneidet - etwa beim Sprung ans Seitenende oder ueber eine
        Sprungmarke. Ohne den Nachlauf in initReveal blieben solche Abschnitte
        dauerhaft unsichtbar.
        """
        for path in ["/", "/leistungen/", "/ueber-mich/", "/projekte/"]:
            with self.subTest(path=path):
                self.goto(path)
                self.page.wait_for_timeout(300)
                # In einem Satz ans Ende - kein Zwischenschritt.
                self.page.evaluate("window.scrollTo({top: document.documentElement.scrollHeight, behavior: 'instant'})")
                self.page.wait_for_timeout(600)
                hidden = self.page.evaluate("""() => [...document.querySelectorAll('.reveal')]
                    .filter(el => {
                      const r = el.getBoundingClientRect();
                      // Nur was der Sprung bereits passiert hat. Geprueft wird
                      // der ausgeloeste Zustand, nicht die Deckkraft: die
                      // Bewegung selbst laeuft danach noch bis zu 1,1 s.
                      return r.top < innerHeight && !el.classList.contains('is-in');
                    })
                    .map(el => el.tagName + '.' + el.className)""")
                self.assertEqual([], hidden, "A section stayed hidden after jumping past it")

    def test_tap_feedback_on_touch(self):
        """Am Handy: kein Browser-Schleier beim Tippen, dafuer eine eigene Rueckmeldung.

        Der Schleier ist fuer jedes Element abgeschaltet. Stattdessen antwortet
        das angetippte Element selbst (initTapFeedback in js/main.js): Knoepfe
        mit ihrer Fuellung, alles andere gibt kurz nach - bei einem Tipp, nicht
        bei einem Wisch und nicht bei der Maus.
        """
        helpers = """
          const TAPPABLE = 'a[href], button, summary, [role="button"], input[type="submit"], ' +
            'input[type="checkbox"], input[type="radio"], .topic-check, .addon-option, .form-check-label';
          const ROW = '.topic-check, .addon-option, .form-check';
          const FILL = '.btn, .form-submit, .nav-demo, .drawer-demo';
          const name = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
            (typeof el.className === 'string' && el.className ? '.' + el.className.trim().split(/\\s+/).join('.') : '');
          const fire = (el, type, extra) => el.dispatchEvent(new PointerEvent(type, Object.assign(
            {bubbles: true, pointerType: 'touch', isPrimary: true, clientX: 40, clientY: 40}, extra)));
          const pulses = el => el.getAnimations().filter(a => a.id === 'tap');
          const pressed = el => pulses(el)[0].effect.getKeyframes().find(k => k.offset > 0 && k.offset < 1);
          const tapped = el => el.classList.contains('is-tapped');
          // Laufende Uebergaenge ans Ende stellen und den sichtbaren Zustand lesen.
          const look = el => {
            el.getAnimations({subtree: true}).forEach(a => { if (a.id !== 'tap') { try { a.finish(); } catch (endless) {} } });
            const own = getComputedStyle(el), fill = getComputedStyle(el, '::before');
            return {fill: fill.content === 'none' ? own.backgroundSize + ' ' + own.backgroundColor : fill.scale,
                    color: own.color, opacity: own.opacity, scale: own.scale};
          };
        """
        touch = self.browser.new_context(viewport={"width": 390, "height": 844},
                                         has_touch=True, is_mobile=True)
        touch.route("**/*", self.route)
        page = touch.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def goto(target, path):
            target.goto(self.base + path)
            target.wait_for_function("document.documentElement.hasAttribute('data-ui-ready')")

        for path in ["/", "/en/", "/leistungen/", "/kontakt/", "/en/contact/", "/blog/",
                     "/blog/server-side-tracking/", "/projekte/", "/projekte/maserwerk/", "/404.html"]:
            with self.subTest(path=path):
                goto(page, path)
                state = page.evaluate("() => {" + helpers + """
                  const out = {highlighted: [], silent: [], dimmed: [], tappable: 0, buttons: 0};
                  for (const el of document.querySelectorAll('*')) {
                    if (getComputedStyle(el).webkitTapHighlightColor !== 'rgba(0, 0, 0, 0)') out.highlighted.push(name(el));
                  }
                  for (const el of document.querySelectorAll(TAPPABLE)) {
                    if (el.disabled) continue;
                    out.tappable++;
                    const carrier = el.matches('input, label') ? (el.closest(ROW) || el) : el;
                    if (el.matches(FILL)) {
                      // Knopf: die Fuellung wechselt, der Knopf wird weder kleiner noch blasser.
                      out.buttons++;
                      const rest = look(el);
                      fire(el, 'pointerdown'); fire(el, 'pointerup');
                      const now = look(el);
                      if (!tapped(el) || now.fill === rest.fill || now.color === rest.color) out.silent.push(name(el));
                      if (pulses(el).length || now.opacity !== rest.opacity || now.scale !== rest.scale) out.dimmed.push(name(el));
                      continue;
                    }
                    fire(el, 'pointerdown'); fire(el, 'pointerup');
                    const found = pulses(carrier);
                    if (found.length !== 1 || tapped(el)) out.silent.push(name(el));
                    found.forEach(a => a.cancel());
                  }
                  return out;
                }""")
                self.assertEqual([], state["highlighted"], "Browser tap highlight is still on")
                self.assertGreater(state["tappable"], 20)
                self.assertGreater(state["buttons"], 1, "The phone menu and the header each carry a button")
                self.assertEqual([], state["silent"], "Tappable element without tap feedback")
                self.assertEqual([], state["dimmed"], "A button must answer with its fill, not by fading")

        # Wann die Rueckmeldung kommt - und wann nicht.
        goto(page, "/")
        state = page.evaluate("() => {" + helpers + """
          const out = {};
          // Alles ausser Knoepfen gibt kurz nach.
          const el = document.querySelector('#burger');
          fire(el, 'pointerdown'); fire(el, 'pointermove', {clientY: 80}); fire(el, 'pointerup');
          out.swipe = pulses(el).length;
          fire(el, 'pointerdown'); fire(el, 'pointercancel');
          out.cancel = pulses(el).length;
          fire(el, 'pointerdown', {pointerType: 'mouse'}); fire(el, 'pointerup', {pointerType: 'mouse'});
          out.mouse = pulses(el).length;
          fire(el, 'pointerdown'); fire(el, 'pointerup');
          const frame = pressed(el);
          out.scale = parseFloat(frame.scale);
          out.opacity = parseFloat(frame.opacity);
          pulses(el).forEach(a => a.cancel());
          // Ein Schalter mit eigener Deckkraft wird im Verhaeltnis blasser.
          const toggle = document.querySelector('.motion-toggle');
          const base = parseFloat(getComputedStyle(toggle).opacity);
          fire(toggle, 'pointerdown'); fire(toggle, 'pointerup');
          out.relative = Math.abs(parseFloat(pressed(toggle).opacity) - base * 0.72) < 0.005;
          pulses(toggle).forEach(a => a.cancel());

          // Knoepfe antworten mit ihrer Fuellung.
          const primary = document.querySelector('.hero-btns .btn-primary');
          const outline = document.querySelector('.hero-btns .btn-outline');
          fire(primary, 'pointerdown'); fire(primary, 'pointermove', {clientY: 80}); fire(primary, 'pointerup');
          out.fillSwipe = tapped(primary);
          fire(primary, 'pointerdown'); fire(primary, 'pointercancel');
          out.fillCancel = tapped(primary);
          fire(primary, 'pointerdown', {pointerType: 'mouse'}); fire(primary, 'pointerup', {pointerType: 'mouse'});
          out.fillMouse = tapped(primary);
          out.primaryRest = look(primary).fill;
          fire(primary, 'pointerdown'); fire(primary, 'pointerup');
          out.primaryTapped = look(primary).fill;
          out.outlineRest = look(outline).fill;
          fire(outline, 'pointerdown'); fire(outline, 'pointerup');
          out.outlineTapped = look(outline).fill;
          out.onlyOne = document.querySelectorAll('.is-tapped').length;
          return out;
        }""")
        self.assertEqual(0, state["swipe"], "A swipe must not trigger tap feedback")
        self.assertEqual(0, state["cancel"], "A cancelled touch must not trigger tap feedback")
        self.assertEqual(0, state["mouse"], "Tap feedback is for touch and pen, not for the mouse")
        self.assertTrue(0.9 < state["scale"] < 1, state)
        self.assertTrue(0.5 < state["opacity"] < 1, state)
        self.assertTrue(state["relative"], "Pressed opacity must follow the element's own opacity")
        self.assertFalse(state["fillSwipe"], "A swipe must not fill a button")
        self.assertFalse(state["fillCancel"], "A cancelled touch must not fill a button")
        self.assertFalse(state["fillMouse"], "The mouse has :hover, it must not set the tap state")
        # `scale: 1 1` liest der Browser als "1" zurueck, `scale: 1 0` als "1 0".
        self.assertEqual(["1", "1 0"], [state["primaryRest"], state["primaryTapped"]],
                         "A filled button must run empty on tap")
        self.assertEqual(["1 0", "1"], [state["outlineRest"], state["outlineTapped"]],
                         "An outlined button must fill on tap")
        self.assertEqual(1, state["onlyOne"], "Only the button tapped last keeps the tap state")
        # Die Fuellung geht von allein zurueck.
        page.wait_for_timeout(700)
        self.assertEqual(0, page.locator(".is-tapped").count(), "The tap state must end on its own")

        # Finger bleibt liegen: Rueckmeldung nach kurzer Wartezeit, beim
        # Abheben kein zweites Mal.
        page.evaluate("() => {" + helpers + """
          fire(document.querySelector('#burger'), 'pointerdown');
        }""")
        page.wait_for_timeout(250)
        held = page.evaluate("() => {" + helpers + """
          const el = document.querySelector('#burger');
          const before = pulses(el);
          fire(el, 'pointerup');
          const after = pulses(el);
          return {before: before.length, same: after.length === 1 && after[0] === before[0]};
        }""")
        self.assertEqual(1, held["before"], "Holding a finger down must show the feedback")
        self.assertTrue(held["same"], "Lifting the finger must not replay the feedback")

        # Dasselbe am Knopf: die Fuellung kommt unter dem Finger und bleibt,
        # solange er liegt. Beginnt danach ein Wisch, laeuft sie sofort zurueck.
        page.wait_for_timeout(500)
        page.evaluate("() => {" + helpers + """
          fire(document.querySelector('.hero-btns .btn-primary'), 'pointerdown');
        }""")
        page.wait_for_timeout(900)
        held = page.evaluate("() => {" + helpers + """
          const el = document.querySelector('.hero-btns .btn-primary');
          const out = {down: tapped(el)};
          fire(el, 'pointercancel');
          out.cancelled = tapped(el);
          return out;
        }""")
        self.assertTrue(held["down"], "A button must stay filled while the finger rests on it")
        self.assertFalse(held["cancelled"], "A swipe that follows must take the fill back at once")

        # Echte Touch-Eingabe statt nachgebauter Ereignisse.
        page.evaluate("""() => {
          window.__pulsed = [];
          const animate = Element.prototype.animate;
          Element.prototype.animate = function (frames, options) {
            if (Array.isArray(frames) && frames.length === 1) window.__pulsed.push(this.id || this.className);
            return animate.call(this, frames, options);
          };
          window.__filled = [];
          new MutationObserver(records => records.forEach(record => {
            if (record.target.classList.contains('is-tapped')) window.__filled.push(record.target.className);
          })).observe(document.body, {subtree: true, attributes: true, attributeFilter: ['class']});
          // Der Tipp soll hier nicht wegfuehren.
          document.addEventListener('click', event => {
            if (event.target.closest('.hero-btns')) event.preventDefault();
          }, true);
        }""")
        page.tap(".hero-btns .btn-outline")
        page.wait_for_timeout(200)
        self.assertEqual([], page.evaluate("window.__pulsed"), "A real tap on a button must not fade it")
        self.assertEqual(1, page.evaluate("window.__filled.length"), page.evaluate("window.__filled"))
        self.assertIn("btn-outline", page.evaluate("window.__filled[0]"))
        page.tap("#burger")
        page.wait_for_timeout(200)
        self.assertEqual(["burger"], page.evaluate("window.__pulsed"))
        self.assertEqual("true", page.get_attribute("#burger", "aria-expanded"))
        self.assertEqual([], errors, "Browser errors on touch")
        touch.close()

        # Reduzierte Bewegung: die Rueckmeldung bleibt, aber ohne Groessenwechsel.
        # Der Knopf wechselt seine Fuellung weiter, nur ohne Uebergang.
        calm = self.browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True,
                                        is_mobile=True, reduced_motion="reduce")
        calm.route("**/*", self.route)
        page = calm.new_page()
        goto(page, "/")
        frame = page.evaluate("() => {" + helpers + """
          const el = document.querySelector('#burger');
          fire(el, 'pointerdown'); fire(el, 'pointerup');
          const frame = pressed(el);
          const button = document.querySelector('.hero-btns .btn-primary');
          fire(button, 'pointerdown'); fire(button, 'pointerup');
          return {scale: 'scale' in frame, opacity: parseFloat(frame.opacity),
                  fill: look(button).fill, pulses: pulses(button).length};
        }""")
        self.assertFalse(frame["scale"], "Reduced motion must not resize the tapped element")
        self.assertTrue(0.5 < frame["opacity"] < 1, frame)
        self.assertEqual("1 0", frame["fill"], "Reduced motion keeps the button's tap state")
        self.assertEqual(0, frame["pulses"])
        calm.close()

    def test_phone_button_rows(self):
        """Am Handy: zwei Knoepfe einer Reihe stehen nebeneinander und sind gleich gross.

        Vorher standen sie je nach Textlaenge mal neben-, mal untereinander und
        waren verschieden breit. Ein einzelner Knopf im Hero ist so gross wie
        einer aus einem Paar und steht mittig. Kein Knopf ist niedriger als die
        44 px, die fuer Finger empfohlen sind (.btn-sm ausgenommen).
        """
        measure = """() => {
          document.querySelectorAll('details').forEach(d => d.open = true);
          const shown = el => el.getBoundingClientRect().width > 0;
          const box = el => { const r = el.getBoundingClientRect();
            return {top: r.top, left: r.left, right: innerWidth - r.right, width: r.width, height: r.height}; };
          const rows = [...document.querySelectorAll(
              '.hero-btns, .about-hero-btns, .mw-hero-btns, .demo-btns, .cta-btns, .case-actions, .error-page > div')]
            .map(row => [...row.children].filter(c => c.matches('.btn') && shown(c)).map(box))
            .filter(row => row.length);
          const single = document.querySelector('.page-hero-inner > .btn');
          const paired = document.querySelector('.cta-btns > .btn');
          return {
            rows,
            single: single && box(single),
            paired: paired && box(paired),
            low: [...document.querySelectorAll('.btn:not(.btn-sm), .form-submit')].filter(shown)
              .filter(b => b.getBoundingClientRect().height < 43.5).map(b => b.textContent.trim()),
            cut: [...document.querySelectorAll('.btn, .form-submit')].filter(shown)
              .filter(b => b.scrollWidth > b.clientWidth + 1).map(b => b.textContent.trim()),
            overflow: document.documentElement.scrollWidth - innerWidth,
          };
        }"""
        files = site_pages()
        pairs = singles = 0
        for width in (360, 430):
            phone = self.browser.new_context(viewport={"width": width, "height": 844},
                                             has_touch=True, is_mobile=True)
            phone.route("**/*", self.route)
            page = phone.new_page()
            for path in files:
                url = "/" + path.relative_to(ROOT).as_posix()
                with self.subTest(path=url, width=width):
                    page.goto(self.base + url)
                    page.wait_for_function("document.documentElement.hasAttribute('data-ui-ready')")
                    state = page.evaluate(measure)
                    self.assertEqual([], state["low"], "Button below the 44 px touch size")
                    self.assertEqual([], state["cut"], "Button label does not fit")
                    self.assertLessEqual(state["overflow"], 1)
                    for row in state["rows"]:
                        self.assertEqual(2, len(row), "A phone button row holds a pair")
                        first, second = row
                        pairs += 1
                        self.assertAlmostEqual(first["top"], second["top"], delta=0.6,
                                               msg="Two buttons must sit side by side")
                        self.assertAlmostEqual(first["width"], second["width"], delta=0.6,
                                               msg="Two buttons must be equally wide")
                        self.assertAlmostEqual(first["height"], second["height"], delta=0.6,
                                               msg="Two buttons must be equally high")
                        self.assertAlmostEqual(first["left"], second["right"], delta=0.6,
                                               msg="A button pair must be centred")
                    if state["single"]:
                        singles += 1
                        self.assertAlmostEqual(state["single"]["left"], state["single"]["right"], delta=0.6,
                                               msg="A single hero button must be centred")
                        self.assertAlmostEqual(state["single"]["width"], state["paired"]["width"], delta=0.6,
                                               msg="A single hero button is as wide as a paired one")
                        self.assertAlmostEqual(state["single"]["height"], state["paired"]["height"], delta=0.6)
            phone.close()
        self.assertGreater(pairs, 30)
        self.assertEqual(4, singles, "Leistungen and Services at two widths")

        # Auch auf dem Tablet bleiben die beiden Hero-Knoepfe nebeneinander.
        self.page.set_viewport_size({"width": 700, "height": 900})
        self.goto("/")
        tops = self.page.evaluate(
            "[...document.querySelectorAll('.hero-btns > .btn')].map(b => b.getBoundingClientRect().top)")
        self.assertEqual(2, len(tops))
        self.assertAlmostEqual(tops[0], tops[1], delta=0.6)

    def test_demo_links_open_in_a_new_tab(self):
        """Ein Demo-Link oeffnet einen neuen Tab, die Website bleibt in ihrem stehen."""
        def follow(locator):
            before = self.page.url
            with self.context.expect_page() as opened:
                locator.click()
            tab = opened.value
            tab.wait_for_load_state()
            url = tab.url
            tab.close()
            self.assertEqual(before, self.page.url, "The site must stay open in its own tab")
            return url

        # Hinweis-Kasten zuerst: nach einem Klick auf einen Demo-Link erscheint er nicht mehr.
        self.goto("/")
        self.page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight * 0.7)")
        self.page.wait_for_selector(".demo-pop")
        self.assertEqual("https://demo.meixner-tobias.com/", follow(self.page.locator(".demo-pop a[data-demo]")))
        # Wer zurueckkommt, hat den Kasten nicht noch einmal vor sich.
        self.page.wait_for_selector(".demo-pop", state="detached")

        self.goto("/")
        self.assertEqual("https://demo.meixner-tobias.com/", follow(self.page.locator(".nav-links a.nav-demo")))
        self.assertEqual("https://demo.meixner-tobias.com/",
                         follow(self.page.locator('footer a[data-demo="footer"]')))
        self.goto("/leistungen/")
        link = self.page.locator('a[data-demo="leistung"]').first
        self.assertEqual(link.get_attribute("href"), follow(link))

    def test_own_devices_are_not_counted(self):
        """Eigene Geraete und automatische Pruefungen zaehlen nicht mit.

        Der Seitenkopf setzt Googles Ausschalter fuer Analytics, sobald das
        Cookie mw_intern=1 gesetzt ist oder der Browser ferngesteuert wird.
        Pruefungen, die Treffer sehen muessen, setzen mw_pruefung=1. Das
        Kontaktformular gibt das Kennzeichen an den Worker weiter, damit er die
        Anfrage nicht als Lead meldet.
        """
        def state(cookies, path="/"):
            self.context.clear_cookies()
            if cookies:
                self.context.add_cookies([{"name": name, "value": value, "url": self.base}
                                          for name, value in cookies.items()])
            self.goto(path)
            return self.page.evaluate("[window.mwIntern, window['ga-disable-G-MCDXZPNZVS'] === true]")

        self.assertEqual([True, True], state({}), "A remote-controlled browser must not be counted")
        self.assertTrue(self.page.evaluate("navigator.webdriver"))
        self.assertEqual([False, False], state({"mw_pruefung": "1"}), "mw_pruefung=1 counts like a visitor")
        self.assertEqual([True, True], state({"mw_pruefung": "1", "mw_intern": "1"}), "Own device")
        self.assertEqual([False, False], state({"mw_pruefung": "1", "mw_intern": "0"}), "Counted again on purpose")
        self.assertEqual([True, True], state({"mw_pruefung": "1", "mw_intern": "1"}, "/en/services/"))

        def submit(cookies):
            state(cookies, "/kontakt/")
            self.fill_valid_form()
            self.page.locator("#submitBtn").click()
            self.page.locator("#formSuccess").wait_for(state="visible")
            return self.requests[-1]

        self.assertIs(True, submit({"mw_pruefung": "1", "mw_intern": "1"}).get("intern"))
        self.assertNotIn("intern", submit({"mw_pruefung": "1"}))

    def test_lead_is_counted_once(self):
        """Jede Anfrage zaehlt in Google Analytics genau einmal.

        Mit Zustimmung zur Analyse und geladenem Tag Manager meldet der Browser
        generate_lead und sagt dem Worker mit analytics_browser, dass er die
        Anfrage nicht noch einmal melden soll. In jedem anderen Fall meldet der
        Browser nichts und der Worker zaehlt. Eigene Geraete melden gar nichts.
        """
        accepted = json.dumps({"action": "accept", "categories": json.dumps(["performance", "targeting"])})
        rejected = json.dumps({"action": "reject", "categories": "[]"})
        tag_manager = "{'GTM-TEST': {}, 'G-TEST': {}}"

        def submit(consent, loaded=tag_manager, own_device=False, path="/kontakt/"):
            self.context.clear_cookies()
            self.context.add_cookies([{"name": name, "value": "1", "url": self.base}
                                      for name in ["mw_pruefung"] + (["mw_intern"] if own_device else [])])
            self.goto(path)
            # Auf 127.0.0.1 traegt der Seitenkopf selbst eine Zustimmung ein. Die
            # Auswahl wird deshalb nach dem Laden gesetzt, wie CookieScript es tut.
            self.page.evaluate(
                "value => { document.cookie = 'CookieScriptConsent=' + (value === null ? '; max-age=0' :"
                " encodeURIComponent(value)) + '; path=/'; }", consent)
            if loaded:
                self.page.evaluate("window.google_tag_manager = " + loaded)
            self.fill_valid_form()
            self.page.locator("#submitBtn").click()
            self.page.locator("#formSuccess").wait_for(state="visible")
            return self.requests[-1], self.page.evaluate("window.dataLayer.filter(e => e.event === 'generate_lead')")

        for path, label in [("/kontakt/", "Website erstellen"), ("/en/contact/", "Website build")]:
            with self.subTest(path=path):
                payload, events = submit(accepted, path=path)
                self.assertIs(True, payload.get("analytics_browser"))
                self.assertNotIn("intern", payload)
                self.assertEqual(1, len(events), "Browser reports the lead exactly once")
                self.assertEqual(label, events[0]["lead_topic"])

        cases = {
            "Tag Manager blocked": dict(consent=accepted, loaded=None),
            "Only the Google tag loaded": dict(consent=accepted, loaded="{'G-TEST': {}}"),
            "Rejected": dict(consent=rejected),
            "No choice yet": dict(consent=None),
            "Own device": dict(consent=accepted, own_device=True),
        }
        for name, case in cases.items():
            with self.subTest(case=name):
                payload, events = submit(**case)
                self.assertNotIn("analytics_browser", payload, "Worker decides, browser is silent")
                self.assertEqual([], events)
                self.assertEqual(name == "Own device", payload.get("intern", False))

    def test_without_javascript_and_reduced_motion(self):
        no_js = self.browser.new_context(java_script_enabled=False, viewport={"width": 320, "height": 740})
        no_js.route("**/*", self.route)
        page = no_js.new_page()
        for path in ["/", "/en/", "/leistungen/", "/en/services/", "/kontakt/", "/en/contact/"]:
            page.goto(self.base + path)
            self.assertTrue(page.locator(".nav-links").is_visible())
            self.assertTrue(page.locator("#langDropdown").is_visible())
            self.assertFalse(page.locator("#burger").is_visible())
            for answer in page.locator(".faq-a").all():
                self.assertTrue(answer.is_visible())
            if page.locator("#submitBtn").count():
                self.assertTrue(page.locator("#submitBtn").is_disabled())
        no_js.close()

        # Ohne JavaScript ist trotzdem jeder Reveal-Inhalt sichtbar: Der
        # vorbereitete Zustand haengt an html.js-motion, das nur JS setzt.
        no_js2 = self.browser.new_context(java_script_enabled=False,
                                          viewport={"width": 1440, "height": 900})
        no_js2.route("**/*", self.route)
        bare = no_js2.new_page()
        bare.goto(self.base + "/")
        hidden = bare.evaluate("""() => [...document.querySelectorAll('.reveal')]
            .filter(el => getComputedStyle(el).opacity === '0').length""")
        self.assertEqual(0, hidden, "Reveals stay hidden when JavaScript is unavailable")
        no_js2.close()

        # Reduzierte Bewegung: keine laufende dekorative Animation, Inhalt sichtbar.
        reduced = self.browser.new_context(reduced_motion="reduce",
                                           viewport={"width": 1440, "height": 900})
        reduced.route("**/*", self.route)
        page = reduced.new_page()
        page.goto(self.base + "/")
        page.wait_for_timeout(900)
        state = page.evaluate("""() => ({
          running: document.getAnimations().filter(a => a.playState === 'running').length,
          hidden: [...document.querySelectorAll('.reveal')]
                    .filter(el => getComputedStyle(el).opacity === '0').length,
          toggle: !!document.querySelector('.motion-toggle')
        })""")
        self.assertEqual(0, state["running"], "Decorative motion keeps running under reduced motion")
        self.assertEqual(0, state["hidden"], "Content stays hidden under reduced motion")
        self.assertFalse(state["toggle"], "Pause control is redundant when the system already asks for less motion")
        reduced.close()

        # Ausdrueckliche Pause: wirkt unabhaengig von der Systemangabe und
        # laesst jeden Inhalt in seinem sichtbaren Endzustand stehen.
        paused = self.browser.new_context(viewport={"width": 1440, "height": 900})
        paused.route("**/*", self.route)
        page = paused.new_page()
        page.goto(self.base + "/")
        page.wait_for_timeout(600)
        page.click(".motion-toggle")
        page.wait_for_timeout(400)
        state = page.evaluate("""() => ({
          running: document.getAnimations().filter(a => a.playState === 'running').length,
          hidden: [...document.querySelectorAll('.reveal')]
                    .filter(el => getComputedStyle(el).opacity === '0').length,
          pressed: document.querySelector('.motion-toggle').getAttribute('aria-pressed')
        })""")
        self.assertEqual(0, state["running"], "Pause did not stop decorative motion")
        self.assertEqual(0, state["hidden"], "Pause left content invisible")
        self.assertEqual("true", state["pressed"])

        # Die Entscheidung ueberlebt eine Navigation.
        page.goto(self.base + "/leistungen/")
        page.wait_for_timeout(600)
        self.assertEqual("true", page.evaluate(
            "document.querySelector('.motion-toggle').getAttribute('aria-pressed')"),
            "Explicit pause was forgotten on the next page")
        paused.close()


if __name__ == "__main__":
    unittest.main()

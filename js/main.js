/* Functional UI only. Visual reset contract: docs/VISUAL_RESET_AUDIT.md. */
(function () {
  "use strict";

  if (
    window.location.hostname !== "localhost" &&
    window.location.hostname !== "127.0.0.1"
  ) {
    var cookieScript = document.createElement("script");
    cookieScript.type = "text/javascript";
    cookieScript.charset = "UTF-8";
    cookieScript.src =
      "//cdn.cookie-script.com/s/d261fb8134670358b6795a49b5d04574.js";
    document.head.appendChild(cookieScript);
  }

  function safeQueryAll(selector, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(selector));
  }

  function onDocumentReady(callback) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", callback);
    } else {
      callback();
    }
  }

  // One shared boundary for the CSS fallback, drawer and project details.
  // Must stay in sync with the @media (max-width: 1000px) nav rule in style.css:
  // the desktop nav links alone need roughly 750px.
  var mobileViewport = window.matchMedia("(max-width: 1000px)");

  function initDrawer() {
    var burger = document.getElementById("burger");
    var drawer = document.getElementById("drawer");
    if (!burger || !drawer) return;

    function setOpen(open, restoreFocus) {
      var wasOpen = !drawer.hidden;
      // Das Schubfach darf die Leseposition nicht verlieren. Ausloeser dafuer
      // gibt es mehrere - ein Fokuswechsel, das Verstecken des fokussierten
      // Elements, ein Reflow beim Umschalten. Statt jeden einzeln zu jagen,
      // wird die Position gemerkt und zurueckgesetzt, falls sie sich
      // verschoben hat. Zweimal, weil der Sprung auch erst im naechsten
      // Einzelbild kommen kann.
      var y = window.scrollY;
      function halten() {
        if (Math.abs(window.scrollY - y) > 1) {
          window.scrollTo({ top: y, behavior: "instant" });
        }
      }

      drawer.hidden = !open;
      drawer.toggleAttribute("inert", !open);
      drawer.classList.toggle("is-open", open);
      burger.classList.toggle("is-open", open);
      burger.setAttribute("aria-expanded", String(open));
      if (open) {
        var firstLink = drawer.querySelector("a");
        // preventScroll: sonst holt der Browser den Verweis in den
        // Sichtbereich und die Seite springt beim Oeffnen nach oben.
        if (firstLink) firstLink.focus({ preventScroll: true });
      } else if (wasOpen && restoreFocus && !burger.hidden) {
        burger.focus({ preventScroll: true });
      }

      halten();
      window.requestAnimationFrame(halten);
    }

    function syncViewport() {
      var focusInDrawer = drawer.contains(document.activeElement);
      var desktopLinks = document.querySelector(".nav-links");
      var focusInDesktopLinks = desktopLinks && desktopLinks.contains(document.activeElement);
      burger.hidden = !mobileViewport.matches;
      if (mobileViewport.matches && focusInDesktopLinks) burger.focus();
      if (!mobileViewport.matches) {
        setOpen(false, false);
        if (focusInDrawer) {
          var firstDesktopLink = document.querySelector(".nav-links a");
          if (firstDesktopLink) firstDesktopLink.focus();
        }
      }
    }

    setOpen(false, false);
    syncViewport();
    mobileViewport.addEventListener("change", syncViewport);
    burger.addEventListener("click", function () {
      setOpen(drawer.hidden, true);
    });
    safeQueryAll("a", drawer).forEach(function (link) {
      link.addEventListener("click", function (event) {
        // Tippt jemand im Menue auf die Seite, auf der er ohnehin steht, laedt
        // der Browser sie neu und wirft ihn an den Seitenanfang zurueck. Hier
        // wird nur das Menue geschlossen.
        var istAktuell = link.getAttribute("aria-current") === "page"
                      || link.classList.contains("active");
        if (istAktuell) event.preventDefault();
        setOpen(false, false);
      });
    });
    document.addEventListener("click", function (event) {
      if (!drawer.contains(event.target) && !burger.contains(event.target)) {
        setOpen(false, false);
      }
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !drawer.hidden) {
        setOpen(false, true);
      }
    });
  }

  function initLanguageSwitcher() {
    var button = document.getElementById("langBtn");
    var menu = document.getElementById("langDropdown");
    if (!button || !menu) return;

    function setOpen(open, restoreFocus) {
      menu.hidden = !open;
      menu.toggleAttribute("inert", !open);
      menu.classList.toggle("is-open", open);
      button.classList.toggle("is-open", open);
      button.setAttribute("aria-expanded", String(open));
      if (restoreFocus) button.focus();
    }

    setOpen(false, false);
    button.hidden = false;
    button.addEventListener("click", function () { setOpen(menu.hidden, false); });
    document.addEventListener("click", function (event) {
      if (!menu.contains(event.target) && !button.contains(event.target)) {
        setOpen(false, false);
      }
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !menu.hidden) setOpen(false, true);
    });
  }

  function initCaseAccordion() {
    var cards = safeQueryAll("details.case-card-collapsible");
    if (!cards.length) return;
    // Projekte sind zugeklappt und werden auf Wunsch geoeffnet - auf jeder
    // Bildschirmbreite gleich. Vorher riss der lange Inhalt die Seite auf.
    cards.forEach(function (card) { card.open = false; });
    // Ein Link wie /projekte/#christine-vinzent zeigt genau dieses Projekt:
    // die angesprungene Karte klappt auf, alle anderen bleiben zu.
    function openFromHash() {
      var id = window.location.hash.slice(1);
      if (!id) return;
      var target = document.getElementById(id);
      if (target && target.matches("details.case-card-collapsible")) target.open = true;
    }
    openFromHash();
    window.addEventListener("hashchange", openFromHash);
  }

  function initFaqAccordion() {
    var items = safeQueryAll(".faq-item");

    // Referenz M09: 350 ms auf die natuerliche Hoehe. Der semantische Zustand
    // (hidden, aria-expanded, Klasse) wird immer sofort gesetzt; die Animation
    // ist reine Dekoration und darf abbrechen, ohne etwas zu hinterlassen.
    function animateHeight(answer, open) {
      var canAnimate =
        typeof answer.animate === "function" &&
        !window.matchMedia("(prefers-reduced-motion: reduce)").matches &&
        !document.documentElement.classList.contains("motion-paused");
      if (answer.__faqAnim) answer.__faqAnim.cancel();
      if (!canAnimate) {
        answer.style.height = "";
        return;
      }
      var full = answer.scrollHeight;
      var anim = answer.animate(
        open
          ? [{ height: "0px" }, { height: full + "px" }]
          : [{ height: full + "px" }, { height: "0px" }],
        { duration: 350, easing: "ease" }
      );
      answer.__faqAnim = anim;
      function clear() {
        if (answer.__faqAnim === anim) answer.__faqAnim = null;
        answer.style.height = "";
      }
      anim.addEventListener("finish", clear);
      anim.addEventListener("cancel", clear);
    }

    function setOpen(item, open, animate) {
      var button = item.querySelector(".faq-q");
      var answer = item.querySelector(".faq-a");
      if (!button || !answer) return;
      var changed = answer.hidden === open;
      item.classList.toggle("open", open);
      answer.hidden = !open;
      button.setAttribute("aria-expanded", String(open));
      // Beim Schliessen bleibt nichts unsichtbar Fokussierbares stehen:
      // hidden gilt sofort, die Hoehenanimation laeuft nur beim Oeffnen.
      if (animate && changed && open) animateHeight(answer, true);
    }
    items.forEach(function (item, index) {
      var button = item.querySelector(".faq-q");
      var answer = item.querySelector(".faq-a");
      if (!button || !answer) return;
      if (!answer.id) answer.id = "faq-answer-" + (index + 1);
      button.setAttribute("aria-controls", answer.id);
      setOpen(item, false);
      button.addEventListener("click", function () {
        var open = answer.hidden;
        items.forEach(function (other) { setOpen(other, false); });
        setOpen(item, open, true);
      });
    });
  }

  /* ==========================================================================
     Bewegung. Vertrag je Effekt: docs/MOTION_SYSTEM.md
     Die Seite versteckt keine Inhalte mehr, um sie spaeter einzublenden - die
     Bewegung liegt vollstaendig in CSS und haengt am Scroll. JavaScript steuert
     hier nur noch die ausdrueckliche Pause.
     ========================================================================== */
  var MOTION_KEY = "motion-preference";
  var reduceMotionMQL = window.matchMedia("(prefers-reduced-motion: reduce)");
  var root = document.documentElement;

  function motionPausedByUser() {
    try {
      return window.localStorage.getItem(MOTION_KEY) === "paused";
    } catch (err) {
      return false; // Fehlender Speicherzugriff darf nichts beschaedigen.
    }
  }

  function storeMotionPreference(paused) {
    try {
      window.localStorage.setItem(MOTION_KEY, paused ? "paused" : "playing");
    } catch (err) {
      /* Private-Mode o. ae. — die Entscheidung gilt dann nur fuer diese Seite. */
    }
  }

  function decorativeMotionOff() {
    return reduceMotionMQL.matches || motionPausedByUser();
  }

  function initMotion() {
    initReveal();
    initCounters();
    initMotionToggle();
  }

  // Rueckmeldung beim Antippen (Finger und Stift, nicht Maus).
  //
  // Den Browser-Schleier beim Tippen schaltet css/style.css ab
  // (-webkit-tap-highlight-color). Damit trotzdem zu sehen ist, dass der Tipp
  // angekommen ist, antwortet das angetippte Element selbst:
  //   - Knoepfe mit ihrer Fuellung (tapFill): der gefuellte laeuft leer, der
  //     mit Rahmen fuellt sich - derselbe Zustand wie beim Ueberfahren;
  //   - alles andere gibt kurz nach (tapPulse): einen Moment kleiner und
  //     blasser, dann zurueck.
  //
  // Ausgeloest wird wie beim Schleier des Browsers:
  //   - bleibt der Finger liegen, nach SHOW_PRESS_MS;
  //   - hebt er vorher ab (kurzer Tipp), sofort beim Abheben;
  //   - beginnt er zu scrollen, gar nicht.
  // Ohne die Wartezeit wuerde jede Karte aufblitzen, auf der ein Wisch beginnt.
  //
  // Bewusst Web Animations statt einer Klasse mit @keyframes: eine eigene
  // `animation` am Element wuerde die Auftritts-Animation (.reveal) ersetzen
  // und sie danach erneut abspielen.
  var TAPPABLE = 'a[href], button, summary, [role="button"], input[type="submit"], ' +
    'input[type="checkbox"], input[type="radio"], ' +
    ".topic-check, .addon-option, .form-check-label, #cookiescript_badge";
  // Bei Auswahlzeilen gibt die ganze Zeile nach, nicht nur das Kaestchen.
  var TAP_ROW = ".topic-check, .addon-option, .form-check";
  // Diese Knoepfe haben eine Fuellung, die css/style.css ueber .is-tapped steuert.
  var TAP_FILL = ".btn, .form-submit, .nav-demo, .drawer-demo";
  var TAP_FILL_MS = 520;
  var SHOW_PRESS_MS = 90;
  var TAP_SLOP_PX = 10;
  var TAP_EASE = "cubic-bezier(0.22, 0.61, 0.36, 1)";

  // Die Fuellung bleibt, solange der Finger liegt, und mindestens
  // TAP_FILL_MS - sonst waere sie bei einem kurzen Tipp nicht zu sehen.
  function tapFill(el) {
    if (tapFill.el && tapFill.el !== el) tapFill.el.classList.remove("is-tapped");
    window.clearTimeout(tapFill.timer);
    tapFill.el = el;
    tapFill.since = Date.now();
    el.classList.add("is-tapped");
    // Netz, falls weder pointerup noch pointercancel ankommt.
    tapFill.timer = window.setTimeout(tapFillEnd, 4000);
  }

  function tapFillEnd() {
    if (!tapFill.el) return;
    tapFill.el.classList.remove("is-tapped");
    tapFill.el = null;
  }

  function tapFillRelease() {
    if (!tapFill.el) return;
    window.clearTimeout(tapFill.timer);
    tapFill.timer = window.setTimeout(
      tapFillEnd, Math.max(0, TAP_FILL_MS - (Date.now() - tapFill.since)));
  }

  function tapPulse(el) {
    var calm = decorativeMotionOff();
    var opacity = parseFloat(window.getComputedStyle(el).opacity);
    if (isNaN(opacity)) opacity = 1;
    var pressed = { opacity: opacity * 0.72, offset: 0.34 };
    if (!calm) {
      // Rund 7 px Hub, egal wie breit das Element ist: ein kleiner Knopf
      // gibt deutlich nach, eine Zeile ueber die ganze Breite nur leicht.
      var width = el.getBoundingClientRect().width || 1;
      pressed.scale = String(1 - Math.min(0.05, Math.max(0.014, 7 / width)));
    }
    try {
      if (tapPulse.last) tapPulse.last.cancel();
      // Nur der gedrueckte Zustand ist benannt; Anfang und Ende nimmt der
      // Browser aus dem aktuellen Stil, auch waehrend ein Hover-Uebergang laeuft.
      tapPulse.last = el.animate([pressed], { duration: calm ? 260 : 420, easing: TAP_EASE });
      tapPulse.last.id = "tap";
    } catch (err) {
      /* Aeltere Browser ohne implizite Keyframes: keine Rueckmeldung, kein Fehler. */
    }
  }

  function initTapFeedback() {
    if (!window.PointerEvent || !Element.prototype.closest) return;
    var press = null;

    function show(el) {
      if (el.matches(TAP_FILL)) tapFill(el); else tapPulse(el);
    }

    function settle(fire) {
      if (!press) return;
      var current = press;
      press = null;
      window.clearTimeout(current.timer);
      if (fire && !current.shown) show(current.el);
    }

    document.addEventListener("pointerdown", function (event) {
      settle(false);
      if (event.pointerType === "mouse" || event.isPrimary === false) return;
      var el = event.target && event.target.closest ? event.target.closest(TAPPABLE) : null;
      if (!el || el.disabled || el.getAttribute("aria-disabled") === "true") return;
      if (el.matches("input, label")) el = el.closest(TAP_ROW) || el;
      var current = { el: el, x: event.clientX, y: event.clientY, shown: false, timer: 0 };
      current.timer = window.setTimeout(function () {
        if (press !== current) return;
        current.shown = true;
        show(el);
      }, SHOW_PRESS_MS);
      press = current;
    }, { passive: true });

    document.addEventListener("pointermove", function (event) {
      if (!press || press.shown) return;
      if (Math.abs(event.clientX - press.x) > TAP_SLOP_PX ||
          Math.abs(event.clientY - press.y) > TAP_SLOP_PX) settle(false);
    }, { passive: true });

    document.addEventListener("pointerup", function () {
      settle(true);
      tapFillRelease();
    }, { passive: true });
    // Der Browser hat die Beruehrung uebernommen (Scrollen, Zoomen): das war
    // kein Tipp, eine schon gezeigte Fuellung laeuft sofort zurueck.
    document.addEventListener("pointercancel", function () {
      settle(false);
      window.clearTimeout(tapFill.timer);
      tapFillEnd();
    }, { passive: true });
  }

  // Kennzahlen zaehlen beim Erscheinen hoch.
  //
  // Die Werte sind sehr unterschiedlich geschrieben: "30-40 %", ">2,5 Mrd.",
  // "700.000+", "100<em>/100</em>", aber auch "v2", "3 Modelle" oder
  // "Token fuer Token". Deshalb wird nicht der Text ersetzt, sondern es werden
  // nur die Ziffernfolgen in den Textknoten hochgezaehlt - Markup, Vorzeichen,
  // Einheiten und Trennzeichen bleiben unberuehrt. Einstellige Zahlen bleiben
  // stehen: bei "v2" oder "4+" waere Hochzaehlen sinnlos.
  //
  // Am Ende wird immer der Originaltext zurueckgeschrieben, damit keine
  // Rundung und keine Zahlenformatierung stehen bleibt.
  function initCounters() {
    if (decorativeMotionOff()) return;
    if (!("IntersectionObserver" in window)) return;

    var cells = document.querySelectorAll(".stat-card-val, .metric-n");
    if (!cells.length) return;

    var ZAHL = /\d[\d.,]*/g;

    function zerlegen(el) {
      // Textknoten einsammeln, in denen mindestens eine mehrstellige Zahl steht.
      var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      var teile = [];
      var node;
      while ((node = walker.nextNode())) {
        var text = node.nodeValue;
        var treffer = text.match(ZAHL);
        if (!treffer) continue;
        var zahlen = [];
        treffer.forEach(function (roh) {
          var sauber = roh.replace(/[.,]+$/, "");
          var ziffern = sauber.replace(/[^\d]/g, "");
          if (ziffern.length < 2) return;            // "v2", "4+" bleiben stehen
          var gruppiert = /\d\.\d{3}/.test(sauber);
          var dezimal = sauber.indexOf(",") > -1 ? sauber.split(",")[1].length : 0;
          var wert = parseFloat(sauber.replace(/\./g, "").replace(",", "."));
          if (!isFinite(wert)) return;
          zahlen.push({ roh: sauber, wert: wert, dezimal: dezimal, gruppiert: gruppiert });
        });
        if (zahlen.length) teile.push({ node: node, text: text, zahlen: zahlen });
      }
      return teile;
    }

    function formatieren(wert, dezimal, gruppiert) {
      return wert.toLocaleString("de-DE", {
        minimumFractionDigits: dezimal,
        maximumFractionDigits: dezimal,
        useGrouping: gruppiert
      });
    }

    function zaehlen(el) {
      var teile = zerlegen(el);
      if (!teile.length) return;

      // Breite festhalten, damit die Zeile beim Zaehlen nicht springt.
      var breite = el.getBoundingClientRect().width;
      if (breite) el.style.minWidth = Math.ceil(breite) + "px";

      var DAUER = 900;
      var start = 0;

      function schritt(zeit) {
        if (!start) start = zeit;
        var p = Math.min(1, (zeit - start) / DAUER);
        var e = 1 - Math.pow(1 - p, 3);         // weich auslaufend
        teile.forEach(function (teil) {
          var i = 0;
          teil.node.nodeValue = teil.text.replace(ZAHL, function (roh) {
            var z = teil.zahlen[i];
            var passt = z && roh.replace(/[.,]+$/, "") === z.roh;
            if (!passt) return roh;
            i++;
            return formatieren(z.wert * e, z.dezimal, z.gruppiert)
                 + roh.slice(z.roh.length);
          });
        });
        if (p < 1) {
          window.requestAnimationFrame(schritt);
        } else {
          // Originaltext zuruecksetzen - nichts Gerundetes bleibt stehen.
          teile.forEach(function (teil) { teil.node.nodeValue = teil.text; });
          el.style.minWidth = "";
        }
      }
      window.requestAnimationFrame(schritt);
    }

    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        observer.unobserve(entry.target);
        zaehlen(entry.target);
      });
    }, { rootMargin: "0px 0px -15% 0px", threshold: 0 });

    Array.prototype.forEach.call(cells, function (el) { observer.observe(el); });
  }

  // Auftritt beim Hereinscrollen. Nach dem Vorbild der Referenz: ein Wrapper
  // bekommt eine Klasse, sobald er weit genug im Bild steht; die Bewegung
  // selbst liegt vollstaendig in CSS.
  //
  // Der versteckte Ausgangszustand haengt an html[data-ui-ready] - faellt
  // JavaScript aus, ist alles sofort sichtbar. Ohne diese Kopplung bliebe die
  // Seite leer, und genau das ist der Fallstrick der Vorlage.
  function initReveal() {
    if (decorativeMotionOff()) return;

    var items = document.querySelectorAll(".reveal");
    if (!items.length || !("IntersectionObserver" in window)) return;

    var pending = [];

    function show(el) {
      el.classList.add("is-in");
      observer.unobserve(el);
      var i = pending.indexOf(el);
      if (i > -1) pending.splice(i, 1);
    }

    // Gemessen an der Referenz: der Auftritt startet, sobald rund ein Viertel
    // der Fensterhoehe des Elements hereinragt.
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) show(entry.target);
      });
    }, { rootMargin: "0px 0px -22% 0px", threshold: 0 });

    Array.prototype.forEach.call(items, function (el) {
      // Traeger, die weitere Traeger enthalten, bewegen sich nicht selbst -
      // sonst laeuft dieselbe Flaeche zweimal ein.
      if (el.querySelector(".reveal")) {
        el.classList.add("is-in");
        return;
      }
      // Was beim Aufbau schon im Bild steht, erscheint ohne Verzoegerung.
      if (el.getBoundingClientRect().top < window.innerHeight * 0.78) {
        el.classList.add("is-in");
        return;
      }
      pending.push(el);
      observer.observe(el);
    });

    if (!pending.length) return;

    // Sicherheitsnetz. Springt der Leser ueber einen Abschnitt hinweg - per
    // Sprungmarke, Ende-Taste oder schnellem Rad - aendert sich der
    // Schnittzustand nie und der Beobachter meldet nichts. Ohne diese Nachlese
    // blieben solche Abschnitte dauerhaft unsichtbar. Gemessen trat das beim
    // Durchscrollen in 600-px-Spruengen auf.
    var ticking = false;
    var settle = 0;
    function sweep() {
      ticking = false;
      for (var i = pending.length - 1; i >= 0; i--) {
        var el = pending[i];
        if (el.getBoundingClientRect().top < window.innerHeight * 0.78) show(el);
      }
      if (!pending.length) {
        window.removeEventListener("scroll", onScroll);
        window.removeEventListener("resize", onScroll);
        window.clearTimeout(settle);
      }
    }
    function onScroll() {
      // Sehr schnelles Scrollen kann die Einzelbilder ueberholen; der Nachlauf
      // nach dem Anhalten holt nach, was dabei liegen geblieben ist.
      window.clearTimeout(settle);
      settle = window.setTimeout(sweep, 120);
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(sweep);
    }
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
  }

  // Pause-/Fortsetzen-Schalter fuer dekorative Bewegung (WCAG 2.2 Pause, Stop,
  // Hide). Liegt bewusst ausserhalb von <main> und wird hier erzeugt, damit
  // kein Seitenmarkup dafuer geaendert werden muss.
  function initMotionToggle() {
    if (reduceMotionMQL.matches) return; // Systemangabe genuegt bereits.
    if (!document.querySelector(".why-box, .reveal")) return;

    var isEN = (root.getAttribute("lang") || "").toLowerCase().indexOf("en") === 0;
    var LABEL = isEN
      ? { pause: "Pause animations", play: "Play animations" }
      : { pause: "Animationen pausieren", play: "Animationen abspielen" };

    var button = document.createElement("button");
    button.type = "button";
    button.className = "motion-toggle";

    function render() {
      var paused = root.classList.contains("motion-paused");
      button.textContent = paused ? LABEL.play : LABEL.pause;
      button.setAttribute("aria-pressed", String(paused));
    }

    root.classList.toggle("motion-paused", motionPausedByUser());
    render();

    button.addEventListener("click", function () {
      var paused = !root.classList.contains("motion-paused");
      root.classList.toggle("motion-paused", paused);
      storeMotionPreference(paused);
      if (paused) {
      }
      render();
    });

    document.body.appendChild(button);
  }

  // Wechsel der Bewegungspraeferenz mitten in der Sitzung: dekorative Bewegung
  // sofort beenden und jeden Inhalt in seinem sichtbaren Endzustand lassen.
  function handleReduceMotionChange(event) {
    if (!event.matches) return;
    var toggle = document.querySelector(".motion-toggle");
    if (toggle) toggle.remove();
  }

  if (reduceMotionMQL.addEventListener) {
    reduceMotionMQL.addEventListener("change", handleReduceMotionChange);
  } else if (reduceMotionMQL.addListener) {
    reduceMotionMQL.addListener(handleReduceMotionChange); // Safari < 14
  }

  onDocumentReady(function () {
    initDrawer();
    initLanguageSwitcher();
    initFaqAccordion();
    initCaseAccordion();
    initAddonBox();
    initContactForm();
    initDemoTracking();
    initDemoPopup();
    initTapFeedback();
    document.documentElement.setAttribute("data-ui-ready", "");
    initMotion();
  });

  /* ---- Demo Maserwerk: Klick-Ereignis und einmaliger Hinweis ---------------- */

  var DEMO_SEEN_KEY = "demoHinweis";
  var DEMO_SEEN_MS = 30 * 24 * 60 * 60 * 1000;

  // CookieScript legt die Auswahl im Cookie ab; "categories" ist je nach
  // Fassung eine Liste oder ein JSON-Text, deshalb wird als Text gesucht.
  function analyticsAllowed() {
    var match = document.cookie.match(/(?:^|;\s*)CookieScriptConsent=([^;]*)/);
    if (!match) return false;
    try {
      var consent = JSON.parse(decodeURIComponent(match[1]));
      return consent.action !== "reject" &&
        String(JSON.stringify(consent.categories || "")).indexOf("performance") !== -1;
    } catch (error) {
      return false;
    }
  }

  // Der Tag Manager traegt sich unter seiner Container-Kennung ein, sobald
  // sein Skript gelaufen ist. Fehlt der Eintrag (etwa wegen eines
  // Werbeblockers), kommt ein Ereignis aus dem dataLayer nirgends an.
  function tagManagerLoaded() {
    var loaded = window.google_tag_manager;
    if (!loaded) return false;
    return Object.keys(loaded).some(function (key) { return key.indexOf("GTM-") === 0; });
  }

  function demoSeenRecently() {
    // Ohne Speicher laesst sich "nur einmal" nicht halten: dann gar nicht zeigen.
    try {
      var seen = Number(window.localStorage.getItem(DEMO_SEEN_KEY));
      return Date.now() - seen < DEMO_SEEN_MS;
    } catch (error) {
      return true;
    }
  }

  function rememberDemoSeen() {
    try {
      window.localStorage.setItem(DEMO_SEEN_KEY, String(Date.now()));
    } catch (error) { /* Speicher gesperrt */ }
  }

  function initDemoTracking() {
    function track(event) {
      if (event.type === "auxclick" && event.button !== 1) return;
      var link = event.target.closest && event.target.closest("a[data-demo]");
      if (!link) return;
      // Wer schon auf dem Weg zur Demo ist, braucht den Hinweis nicht mehr.
      rememberDemoSeen();
      if (!analyticsAllowed()) return;
      window.dataLayer = window.dataLayer || [];
      window.dataLayer.push({
        event: "demo_click",
        demo_position: link.getAttribute("data-demo"),
        demo_url: link.href
      });
    }
    document.addEventListener("click", track);
    document.addEventListener("auxclick", track);
  }

  function initDemoPopup() {
    var excluded = /\/(kontakt|contact|impressum|legal|datenschutz|policy-privacy)\/(index\.html)?$/;
    if (excluded.test(location.pathname) || document.getElementById("contactForm")) return;
    if (demoSeenRecently()) return;

    var en = (document.documentElement.lang || "").toLowerCase().indexOf("en") === 0;
    var due = false;

    // Nie ueber Cookie-Banner, offenes Menue oder ein gerade benutztes Feld.
    function blocked() {
      var banner = document.getElementById("cookiescript_injected");
      var drawer = document.getElementById("drawer");
      var active = document.activeElement;
      return document.hidden ||
        (banner && banner.getClientRects().length > 0 &&
          window.getComputedStyle(banner).visibility !== "hidden") ||
        (drawer && !drawer.hidden) ||
        (active && active.matches("input, textarea, select"));
    }

    function show() {
      if (demoSeenRecently()) return;
      if (blocked()) {
        window.setTimeout(show, 2000);
        return;
      }
      rememberDemoSeen();

      var box = document.createElement("aside");
      box.className = "demo-pop";
      box.setAttribute("role", "dialog");
      box.setAttribute("aria-labelledby", "demo-pop-title");
      box.innerHTML =
        '<button type="button" class="demo-pop-close" aria-label="' +
        (en ? "Close notice" : "Hinweis schließen") + '">&times;</button>' +
        '<h2 id="demo-pop-title">' +
        (en ? "Curious what your website could look like?" : "Neugierig, wie deine Website aussehen könnte?") +
        "</h2><p>" +
        (en ? "Click through my demo joinery (in German): shop, 3D configurator, booking."
            : "Klick dich durch meine Demo-Schreinerei: Shop, 3D-Konfigurator, Buchung.") +
        '</p><a class="btn btn-primary btn-sm" href="https://demo.meixner-tobias.com/" target="_blank" rel="noopener" data-demo="popup">' +
        (en ? "View demo" : "Demo ansehen") + "</a>";

      var returnTo = null;
      box.addEventListener("focusin", function (event) {
        if (event.relatedTarget && !box.contains(event.relatedTarget)) returnTo = event.relatedTarget;
      });

      function close() {
        var hadFocus = box.contains(document.activeElement);
        document.removeEventListener("keydown", onKey);
        box.remove();
        if (!hadFocus) return;
        var target = returnTo && returnTo.isConnected ? returnTo : document.getElementById("main-content");
        if (target) target.focus({ preventScroll: true });
      }
      function onKey(event) {
        if (event.key === "Escape") close();
      }
      box.querySelector(".demo-pop-close").addEventListener("click", close);
      // Die Demo oeffnet in einem neuen Tab. Wer danach zurueckkommt, soll den
      // Hinweis nicht noch einmal vor sich haben. Geschlossen wird erst nach
      // dem Klick, damit der Klick selbst unveraendert durchlaeuft.
      box.querySelector("a[data-demo]").addEventListener("click", function () {
        window.setTimeout(close, 0);
      });
      document.addEventListener("keydown", onKey);
      // Der Fokus bleibt beim Leser: der Hinweis erscheint von selbst.
      document.body.appendChild(box);
    }

    function arm() {
      if (due) return;
      due = true;
      window.clearTimeout(timer);
      window.removeEventListener("scroll", onScroll);
      show();
    }
    function onScroll() {
      var range = document.documentElement.scrollHeight - window.innerHeight;
      if (range > 0 && window.scrollY / range >= 0.5) arm();
    }

    var timer = window.setTimeout(arm, 20000);
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  function initAddonBox() {
    var topicBoxes = document.querySelectorAll('input[name="topic"]');
    var addonBox = document.getElementById("addonBox");
    var addonBoxTracking = document.getElementById("addonBoxTracking");
    var addonBoxBetreuung = document.getElementById("addonBoxBetreuung");
    var tierVal = document.getElementById("addon_tier_val");
    if (!topicBoxes.length) return;

    // Preserve the localized default from the markup.
    var addonTrackingValEl = document.getElementById("addon_tracking_val");
    var addonTrackingDefault = addonTrackingValEl ? addonTrackingValEl.value : "";

    function getCheckedTopics() {
      var arr = [];
      topicBoxes.forEach(function (cb) {
        if (cb.checked) arr.push(cb.value);
      });
      return arr;
    }

    function updateAddonBox() {
      var topics = getCheckedTopics();
      // Das Zusatzfeld bietet Tracking zur Website an. Ist Tracking schon als
      // eigene Leistung gewaehlt, waere das Feld doppelt und bleibt zu.
      var offerTrackingAddon =
        topics.indexOf("website") !== -1 && topics.indexOf("tracking") === -1;
      if (addonBox) addonBox.hidden = !offerTrackingAddon;
      if (addonBoxTracking)
        addonBoxTracking.hidden = topics.indexOf("tracking") === -1;
      if (addonBoxBetreuung)
        addonBoxBetreuung.hidden = topics.indexOf("betreuung") === -1;

      // Sorglos-Tier synchronisieren bzw. zurücksetzen
      if (tierVal) {
        if (topics.indexOf("betreuung") !== -1) {
          var checkedTier = document.querySelector(
            'input[name="tier"]:checked',
          );
          tierVal.value = checkedTier ? checkedTier.value : "unsure";
        } else {
          tierVal.value = "";
          var unsureRadio = document.querySelector(
            'input[name="tier"][value="unsure"]',
          );
          if (unsureRadio) unsureRadio.checked = true;
        }
      }

      // Tracking-Add-on (Website-Karte) zurücksetzen, sobald das Zusatzfeld zu ist
      if (!offerTrackingAddon) {
        var addonTrackingCb = document.getElementById("addon_tracking");
        if (addonTrackingCb) addonTrackingCb.checked = false;
        if (addonTrackingValEl) addonTrackingValEl.value = addonTrackingDefault;
      }
    }

    // Sorglos-Tier-Radios synchron in Hidden-Field schreiben
    if (tierVal) {
      document.querySelectorAll('input[name="tier"]').forEach(function (r) {
        r.addEventListener("change", function () {
          if (this.checked) tierVal.value = this.value;
        });
      });
    }

    // Topic-Checkboxen: Mutual Exclusion für "other" + Update-Trigger
    topicBoxes.forEach(function (cb) {
      cb.addEventListener("change", function () {
        if (this.checked) {
          if (this.value === "other") {
            // "Noch unklar" alleine → andere unchecken
            topicBoxes.forEach(function (other) {
              if (other.value !== "other") other.checked = false;
            });
          } else {
            // Konkrete Leistung gewählt → "Noch unklar" unchecken
            var otherCb = document.querySelector(
              'input[name="topic"][value="other"]',
            );
            if (otherCb) otherCb.checked = false;
          }
        }
        updateAddonBox();
      });
    });

    window.addEventListener("pageshow", updateAddonBox);
    updateAddonBox();
  }

  function initContactForm() {
    var form = document.getElementById("contactForm");
    if (!form) return;

    var htmlLang = (document.documentElement.getAttribute("lang") || "").toLowerCase();
    var isEN = htmlLang === "en" || htmlLang.indexOf("en-") === 0 || location.pathname.indexOf("/en/") === 0;
    var STRINGS = isEN
      ? { sending: "Sending …", submit: "Send message", error: "Something went wrong. Please try again.", timeout: "The request took too long. Please try again." }
      : { sending: "Wird gesendet …", submit: "Nachricht abschicken", error: "Etwas ist schiefgelaufen. Bitte versuche es erneut.", timeout: "Die Anfrage hat zu lange gedauert. Bitte versuche es erneut." };

    var submitBtn = document.getElementById("submitBtn");
    var formErrorMsg = document.getElementById("formErrorMsg");
    var submitting = false;
    var initialErrorText = formErrorMsg ? formErrorMsg.textContent : "";
    if (submitBtn) submitBtn.disabled = false;
    var submitBtnHTML = submitBtn ? submitBtn.innerHTML : ""; // Preserve inner SVG arrow across state changes

    function showErr(id) {
      var el = document.getElementById(id);
      if (el) el.hidden = false;
      safeQueryAll('[aria-describedby~="' + id + '"]').forEach(function (field) {
        field.setAttribute("aria-invalid", "true");
      });
    }
    function hideErr(id) {
      var el = document.getElementById(id);
      if (el) el.hidden = true;
      safeQueryAll('[aria-describedby~="' + id + '"]').forEach(function (field) {
        field.removeAttribute("aria-invalid");
      });
    }
    function getVal(id) { var el = document.getElementById(id); return el ? (el.value || "").trim() : ""; }
    function getRaw(id) { var el = document.getElementById(id); return el ? el.value : ""; }

    // Reset form display state on page show (handles bfcache restore
    // when user navigates back to /kontakt/ after successful submit).
    window.addEventListener("pageshow", function () {
      submitting = false;
      form.removeAttribute("aria-busy");
      var fc = document.getElementById("formContent");
      var fs = document.getElementById("formSuccess");
      if (fc) fc.hidden = false;
      if (fs) fs.hidden = true;
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = submitBtnHTML;
      }
    });

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      if (submitting) return;

      var name = document.getElementById("name");
      var email = document.getElementById("email");
      var message = document.getElementById("message");
      var privacy = document.getElementById("privacy");
      var topicBoxes = document.querySelectorAll('input[name="topic"]');

      ["nameErr", "emailErr", "topicErr", "messageErr"].forEach(hideErr);
      if (formErrorMsg) {
        formErrorMsg.hidden = true;
        formErrorMsg.textContent = initialErrorText;
      }
      if (privacy) privacy.removeAttribute("aria-invalid");

      var checkedTopics = [];
      topicBoxes.forEach(function (cb) {
        if (cb.checked) checkedTopics.push(cb.value);
      });

      var valid = true;
      if (!name || !name.value.trim())       { showErr("nameErr");    valid = false; }
      if (!email || !email.value.match(/^[^\s@]+@[^\s@]+\.[^\s@]+$/)) { showErr("emailErr"); valid = false; }
      if (checkedTopics.length === 0)        { showErr("topicErr");   valid = false; }
      if (!message || !message.value.trim()) { showErr("messageErr"); valid = false; }
      if (!privacy || !privacy.checked) {
        if (privacy) privacy.setAttribute("aria-invalid", "true");
        if (formErrorMsg) formErrorMsg.hidden = false;
        valid = false;
      }
      if (!valid) {
        var firstInvalid = form.querySelector('[aria-invalid="true"]');
        if (firstInvalid) {
          var focusTarget = firstInvalid.matches("input, textarea, select")
            ? firstInvalid : firstInvalid.querySelector("input, textarea, select");
          if (focusTarget) focusTarget.focus();
        }
        return;
      }

      var topicValue = checkedTopics.join(",");
      var companyValue = getVal("company");
      var phoneValue = getVal("phone");
      var addonValue = getRaw("addon_tracking_val");
      var tierValue = getRaw("addon_tier_val");

      var trackingTierEl = document.querySelector('input[name="tracking_tier"]:checked');
      var trackingTierValue = trackingTierEl ? trackingTierEl.value : "";
      var trackingTierShortValue = trackingTierValue ? trackingTierValue.split(" (")[0] : (isEN ? "Not sure yet" : "Noch unsicher");

      var extensionsValue = getVal("tracking_extensions");
      var extensionsTextFilled = extensionsValue.length > 0;

      var topicMap = isEN
        ? { tracking: "GTM & GA4 Setup", website: "Website build", "Google Ads": "Google Ads campaigns", betreuung: "Care package", other: "Not sure yet" }
        : { tracking: "GTM & GA4 Setup", website: "Website erstellen", "Google Ads": "Google-Ads-Kampagnen", betreuung: "Sorglos-Betreuung", other: "Noch unklar" };
      var topicLabel = checkedTopics.map(function (t) { return topicMap[t] || t; }).join(", ");

      submitting = true;
      form.setAttribute("aria-busy", "true");
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = STRINGS.sending;
      }

      function failWith(msgText) {
        submitting = false;
        form.removeAttribute("aria-busy");
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.innerHTML = submitBtnHTML;
        }
        if (formErrorMsg) { formErrorMsg.textContent = msgText; formErrorMsg.hidden = false; }
      }

      var controller = typeof AbortController !== "undefined" ? new AbortController() : null;
      var timeoutId = controller ? setTimeout(function () { controller.abort(); }, 20000) : null;

      var payload = {
        name: name.value.trim(),
        email: email.value.trim(),
        phone: phoneValue,
        company: companyValue,
        topic: topicValue,
        message: message.value.trim(),
        addon_tracking: addonValue,
        tracking_tier: trackingTierValue,
        tracking_extensions: extensionsValue,
        addon_tier: tierValue,
      };
      // Eigene Geraete und automatische Pruefungen (window.mwIntern, gesetzt
      // im Seitenkopf): Die Anfrage geht normal raus, der Worker soll sie aber
      // nicht als Lead an Google Analytics melden.
      if (window.mwIntern === true) payload.intern = true;
      // Jede Anfrage soll in Google Analytics genau einmal zaehlen. Mit
      // Zustimmung zur Analyse und laufendem Tag Manager meldet sie der Browser
      // (generate_lead, siehe unten) und sagt dem Worker, dass er sie nicht
      // noch einmal melden soll. Sonst meldet sie der Worker ohne Bezug zum
      // Besuch. Eigene Geraete melden gar nichts.
      var browserReportsLead = window.mwIntern !== true && analyticsAllowed() && tagManagerLoaded();
      if (browserReportsLead) payload.analytics_browser = true;

      fetch("https://kontakt-form.small-grass-e8fa.workers.dev", {
        method: "POST",
        body: JSON.stringify(payload),
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        signal: controller ? controller.signal : undefined,
      })
        .then(function (res) {
          if (timeoutId) clearTimeout(timeoutId);
          if (!res.ok) throw new Error("Server error");
          var fc = document.getElementById("formContent");
          var fs = document.getElementById("formSuccess");
          if (fc) fc.hidden = true;
          if (fs) {
            fs.hidden = false;
            fs.setAttribute("tabindex", "-1");
            fs.focus();
          }
          submitting = false;
          form.removeAttribute("aria-busy");

          if (!browserReportsLead) return;
          window.dataLayer = window.dataLayer || [];
          window.dataLayer.push({
            event: "generate_lead",
            lead_topic: topicLabel,
            lead_addon: addonValue,
            lead_tier: tierValue,
            lead_has_company: companyValue !== "" ? "yes" : "no",
            lead_has_phone: phoneValue !== "" ? "yes" : "no",
            lead_tracking_tier: trackingTierShortValue,
            lead_has_extensions: extensionsTextFilled ? "yes" : "no",
          });
        })
        .catch(function (err) {
          if (timeoutId) clearTimeout(timeoutId);
          failWith(err && err.name === "AbortError" ? STRINGS.timeout : STRINGS.error);
        });
    });
  }
})();

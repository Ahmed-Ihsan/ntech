// NTech — page behaviour: theme, momentum lines, PDF export, share, newsletter.
(function () {
  "use strict";

  const root = document.documentElement;

  // ---------- Theme ----------
  function readTheme() {
    try { return localStorage.getItem("ntech-theme"); } catch (e) { return null; }
  }
  function saveTheme(value) {
    try { localStorage.setItem("ntech-theme", value); } catch (e) { /* storage unavailable */ }
  }
  const stored = readTheme();
  if (stored === "light" || stored === "dark") root.dataset.theme = stored;

  function currentTheme() {
    if (root.dataset.theme) return root.dataset.theme;
    return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
    const sync = () => btn.setAttribute("aria-label", currentTheme() === "dark" ? "تفعيل الوضع النهاري" : "تفعيل الوضع الليلي");
    sync();
    btn.addEventListener("click", () => {
      const next = currentTheme() === "dark" ? "light" : "dark";
      root.dataset.theme = next;
      saveTheme(next);
      sync();
    });
  });

  // ---------- Momentum lines ----------
  // Time runs left to right even in RTL, so a rising line reads as rising.
  function points(values, w, h, pad) {
    const min = Math.min(...values), max = Math.max(...values);
    const span = max - min || 1;
    return values.map((v, i) => {
      const x = (i / (values.length - 1)) * w;
      const y = pad + (1 - (v - min) / span) * (h - pad * 2);
      return [x, y];
    });
  }
  const toPath = (pts) => pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
  const NS = "http://www.w3.org/2000/svg";

  document.querySelectorAll(".mo[data-spark]").forEach((el) => {
    const values = el.dataset.spark.split(",").map(Number);
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 56 18");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", toPath(points(values, 56, 18, 2)));
    svg.appendChild(path);
    el.prepend(svg);
  });

  // ---------- Video channel filter ----------
  // The bar ships hidden so the page stays complete without scripts.
  document.querySelectorAll("[data-channel-filter]").forEach((bar) => {
    const buttons = bar.querySelectorAll("button");
    const cards = document.querySelectorAll(".video-card");
    const days = document.querySelectorAll(".video-day");
    bar.hidden = false;
    bar.addEventListener("click", (event) => {
      const chosen = event.target.closest("button");
      if (!chosen) return;
      const channel = chosen.dataset.channel;
      buttons.forEach((btn) => btn.setAttribute("aria-pressed", String(btn === chosen)));
      cards.forEach((card) => { card.hidden = Boolean(channel) && card.dataset.channel !== channel; });
      days.forEach((day) => { day.hidden = !day.querySelector(".video-card:not([hidden])"); });
    });
  });

  // ---------- Labs timeline ----------
  // The controls ship hidden so the timeline stays complete without scripts.
  document.querySelectorAll("[data-lab-controls]").forEach((controls) => {
    const entries = [...document.querySelectorAll(".lab-entry")];
    const days = document.querySelectorAll(".lab-day");
    const empty = document.querySelector("[data-lab-empty]");
    const search = controls.querySelector("[data-lab-search]");
    const chosen = { company: "", kind: "" };

    function apply() {
      const query = search.value.trim().toLowerCase();
      entries.forEach((entry) => {
        entry.hidden = !(
          (!chosen.company || entry.dataset.company === chosen.company) &&
          (!chosen.kind || entry.dataset.kind === chosen.kind) &&
          entry.dataset.search.includes(query)
        );
      });
      days.forEach((day) => { day.hidden = !day.querySelector(".lab-entry:not([hidden])"); });
      empty.hidden = entries.some((entry) => !entry.hidden);
    }
    controls.addEventListener("click", (event) => {
      const button = event.target.closest("button");
      if (!button) return;
      const facet = "company" in button.dataset ? "company" : "kind";
      chosen[facet] = button.dataset[facet];
      button.parentElement.querySelectorAll("button").forEach((other) => {
        other.setAttribute("aria-pressed", String(other === button));
      });
      apply();
    });
    search.addEventListener("input", apply);
    // Going back to the page restores the typed search without an input event.
    window.addEventListener("pageshow", apply);
    controls.hidden = false;

    // Compared with the newest post seen, not the time of the visit, so that a post
    // collected after an earlier visit is still marked.
    let seen = NaN;
    try { seen = Date.parse(localStorage.getItem("ntech-labs-seen")); } catch (e) { /* storage unavailable */ }
    const times = entries.map((entry) => Date.parse(entry.dataset.published));
    entries.forEach((entry, index) => {
      if (times[index] > seen) entry.querySelector(".lab-new").hidden = false;
    });
    const newest = Math.max(seen || 0, ...times);
    try { localStorage.setItem("ntech-labs-seen", new Date(newest).toISOString()); } catch (e) { /* storage unavailable */ }
  });

  // ---------- Reader's sources ----------
  // Only the stopped names are kept, so a source added later starts switched on.
  const STOPPED_KEY = "ntech-stopped-sources";
  function readStopped() {
    try {
      const saved = JSON.parse(localStorage.getItem(STOPPED_KEY));
      if (Array.isArray(saved)) return new Set(saved.filter((name) => typeof name === "string"));
    } catch (e) { /* storage unavailable, or the value is not ours */ }
    return new Set();
  }
  function saveStopped(stopped) {
    try { localStorage.setItem(STOPPED_KEY, JSON.stringify([...stopped])); } catch (e) { /* storage unavailable */ }
  }

  // Another open tab changed the choice; without this, saving here would undo it.
  function onChoiceElsewhere(callback) {
    window.addEventListener("storage", (event) => {
      // The key is null when the whole storage was cleared.
      if (event.key === STOPPED_KEY || event.key === null) callback();
    });
  }

  // The picker ships hidden so the feed stays complete without scripts.
  document.querySelectorAll("[data-source-picker]").forEach((picker) => {
    const boxes = [...picker.querySelectorAll("input[type=checkbox]")];
    const items = [...document.querySelectorAll(".feed-list > li")];
    const empty = document.querySelector("[data-source-empty]");
    const count = picker.querySelector("[data-source-count]");
    let stopped = readStopped();

    function apply() {
      // A restored form can disagree with the set, so the boxes are set from it too.
      boxes.forEach((box) => { box.checked = !stopped.has(box.value); });
      items.forEach((item) => { item.hidden = stopped.has(item.dataset.source); });
      empty.hidden = items.some((item) => !item.hidden);
      const running = boxes.filter((box) => box.checked).length;
      count.textContent = `${running} من ${boxes.length} مصدرًا مشغّلة`;
    }
    function keep(changed) {
      changed.forEach((box) => {
        if (box.checked) stopped.delete(box.value);
        else stopped.add(box.value);
      });
      saveStopped(stopped);
      apply();
    }
    picker.addEventListener("change", (event) => keep([event.target]));
    picker.addEventListener("click", (event) => {
      const button = event.target.closest("[data-group-all]");
      if (!button) return;
      const changed = [...button.closest("fieldset").querySelectorAll("input")];
      changed.forEach((box) => { box.checked = button.dataset.groupAll === "on"; });
      keep(changed);
    });
    // Also fires after the browser restores form values, which apply() then overrides.
    window.addEventListener("pageshow", (event) => {
      if (event.persisted) stopped = readStopped();
      apply();
    });
    onChoiceElsewhere(() => { stopped = readStopped(); apply(); });
    apply();
    picker.hidden = false;
  });

  function hiddenSentence(n) {
    if (n === 1) return "أُخفيت قصة واحدة من مصادر أوقفتها";
    if (n === 2) return "أُخفيت قصتان من مصادر أوقفتها";
    const few = n % 100 >= 3 && n % 100 <= 10;
    return `أُخفيت ${n} ${few ? "قصص" : "قصة"} من مصادر أوقفتها`;
  }

  // Section pages keep their layout; the stopped stories just drop out of it.
  document.querySelectorAll("[data-source-note]").forEach((note) => {
    const stories = [...document.querySelectorAll("main [data-source]")];
    const link = note.querySelector("a");
    // Stories shown on request stay shown for the visit, or until the choice changes.
    const shownKey = `ntech-shown:${location.pathname}`;
    let applied = "";

    function shownFor(choice) {
      try { return sessionStorage.getItem(shownKey) === choice; } catch (e) { return false; }
    }
    function apply() {
      const stopped = readStopped();
      applied = JSON.stringify([...stopped]);
      const shown = shownFor(applied);
      stories.forEach((story) => { story.hidden = !shown && stopped.has(story.dataset.source); });
      const gone = stories.filter((story) => story.hidden).length;
      note.hidden = gone === 0;
      note.querySelector("span").textContent = hiddenSentence(gone);
      if (link) link.hidden = gone < stories.length;
    }
    note.querySelector("button").addEventListener("click", () => {
      stories.forEach((story) => { story.hidden = false; });
      note.hidden = true;
      try { sessionStorage.setItem(shownKey, applied); } catch (e) { /* storage unavailable */ }
    });
    function refresh() {
      if (JSON.stringify([...readStopped()]) !== applied) apply();
    }
    // A return through history restores the page as it was left, with an older choice.
    window.addEventListener("pageshow", (event) => { if (event.persisted) refresh(); });
    onChoiceElsewhere(refresh);
    apply();
  });

  // ---------- PDF export (browser print → Save as PDF) ----------
  const originalTitle = document.title;
  document.querySelectorAll(".print-source").forEach((el) => {
    const when = new Date().toLocaleDateString("ar", { year: "numeric", month: "long", day: "numeric" });
    const url = document.createElement("bdi");
    url.textContent = location.href.split("#")[0];
    el.replaceChildren("المصدر: ", url, `، طُبع في ${when}`);
  });
  window.addEventListener("beforeprint", () => {
    if (document.body.dataset.pdfName) document.title = document.body.dataset.pdfName;
  });
  window.addEventListener("afterprint", () => { document.title = originalTitle; });

  // ---------- Toast ----------
  let toastTimer;
  function toast(msg) {
    let t = document.querySelector(".toast");
    if (!t) {
      t = document.createElement("div");
      t.className = "toast";
      t.setAttribute("role", "status");
      document.body.appendChild(t);
    }
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("show"), 2200);
  }

  // ---------- Share ----------
  document.querySelectorAll("[data-copy-link]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(location.href);
        toast("تم نسخ رابط المقال");
      } catch (e) {
        toast("تعذّر النسخ. انسخ الرابط من شريط العنوان");
      }
    });
  });
  document.querySelectorAll("[data-share]").forEach((btn) => {
    if (!navigator.share) { btn.hidden = true; return; }
    btn.addEventListener("click", () => {
      navigator.share({ title: document.title, url: location.href }).catch(() => {});
    });
  });

  // ---------- Newsletter ----------
  document.querySelectorAll("form.signup").forEach((form) => {
    const msg = form.parentElement.querySelector(".form-msg");
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const input = form.querySelector("input[type=email]");
      if (!input.checkValidity() || !input.value) {
        msg.className = "form-msg err";
        msg.textContent = "اكتب بريداً إلكترونياً صحيحاً، مثل name@example.com";
        input.focus();
        return;
      }
      msg.className = "form-msg ok";
      msg.textContent = "تم الاشتراك. تصلك النشرة صباح كل أحد.";
      form.reset();
    });
  });
})();

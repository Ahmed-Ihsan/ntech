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

  document.querySelectorAll(".lead-momentum[data-spark]").forEach((el) => {
    const values = el.dataset.spark.split(",").map(Number);
    const W = 800, H = 96;
    const pts = points(values, W, H, 6);
    const line = toPath(pts);
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", el.dataset.label || "");
    svg.innerHTML =
      `<line class="base" x1="0" y1="${H}" x2="${W}" y2="${H}"/>` +
      `<path class="area" d="${line} L${W} ${H} L0 ${H} Z"/>` +
      `<path class="line" d="${line}"/>`;
    el.prepend(svg);
    const path = svg.querySelector(".line");
    path.style.setProperty("--len", Math.ceil(path.getTotalLength()));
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
  document.querySelectorAll("[data-export-pdf]").forEach((btn) => {
    btn.addEventListener("click", () => window.print());
  });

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

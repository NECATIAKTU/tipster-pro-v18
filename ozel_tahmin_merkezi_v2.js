"use strict";

(() => {
  const titles = {
    star: "★ Yıldız V2 – Eski Sistem",
    opp: "⚡ Fırsat Tahminleri",
    discover: "Gol Keşif"
  };

  const lines = [
    "1.5", "2.5", "3.5",
    "4.5", "5.5", "6.5"
  ];

  let archive = [];
  let results = new Map();
  let loaded = false;
  let error = "";
  let period = "day";
  let view = "current";

  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined)
      node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };

  function mode() {
    return location.hash.slice(1);
  }

  function grade(row) {
    const start = Date.parse(row.tarih);
    const lock = Date.parse(row.kilit);
    const line = String(row.cizgi);
    if (!Number.isFinite(start) || !Number.isFinite(lock) || lock >= start ||
        !lines.includes(line) || !Number.isFinite(row.yuzde) || row.yuzde < 0 || row.yuzde > 100)
      return "review";
    const result = results.get(row.id);
    if (!result) return "pending";
    if (result.conflict || Date.parse(result.mac?.tarih) !== start) return "review";
    if (result.durum !== "DOGRULANDI") return "pending";
    const goals = result.sonuc?.toplam_gol;
    const home = result.sonuc?.ev_gol;
    const away = result.sonuc?.dep_gol;
    const verified = Date.parse(result.sonuc_dogrulama_zamani_utc);
    if (![goals, home, away].every(x => Number.isInteger(x) && x >= 0) ||
        goals !== home + away || result.sonuc?.skor !== `${home}-${away}` ||
        !Number.isFinite(verified) || verified < start)
      return "review";
    return goals > Number(line) ? "win" : "loss";
  }

  function stats(rows) {
    const s = {
      win: 0, loss: 0,
      pending: 0, review: 0
    };

    rows.forEach(row => s[grade(row)]++);

    s.rate = s.win + s.loss
      ? (100 * s.win /
        (s.win + s.loss)).toFixed(1) + "%"
      : "—";

    return s;
  }

  function filterPeriod(rows) {
    const now = new Date();
    const day = now.toISOString().slice(0, 10);

    const week = new Date(now);
    week.setUTCHours(0, 0, 0, 0);
    week.setUTCDate(
      week.getUTCDate() -
      (week.getUTCDay() + 6) % 7
    );

    return rows.filter(row => {
      const t = String(row.tarih || "");

      if (period === "day")
        return t.slice(0, 10) === day;

      if (period === "week")
        return Date.parse(t) >= week.getTime()
          && Date.parse(t) <= now.getTime();

      if (period === "month")
        return t.slice(0, 7) === day.slice(0, 7)
          && Date.parse(t) <= now.getTime();

      return true;
    });
  }

  function render() {
    const box = document.getElementById(
      "ozel-v2-panel"
    );

    if (!box) return;

    const key = mode();

    box.hidden = !titles[key];

    if (box.hidden) return;

    box.replaceChildren();
    box.append(el("h2", titles[key]));

    if (!loaded) {
      box.append(el("p",
        error || "Veriler yükleniyor..."));
      return;
    }

    const all = archive.filter(
      row => row.bolum === key
    );

    const rows = filterPeriod(all);
    const s = stats(rows);

    const grid = el("div", undefined, "ov2-grid");

    for (const [label, value, cls] of [
      ["Doğru", s.win, "green"],
      ["Yanlış", s.loss, "red"],
      ["Başarı", s.rate, "green"],
      ["Bekleyen", s.pending, ""]
    ]) {
      const tile = el(
        "div", undefined, "ov2-tile"
      );

      tile.append(
        el("small", label),
        el("strong", value, cls)
      );

      grid.append(tile);
    }

    box.append(grid);

    box.append(el("p",
      "Toplam: " + rows.length +
      " · İnceleme: " + s.review));

    const controls = el(
      "div", undefined, "ov2-buttons"
    );

    for (const [value, label] of [
      ["day", "Günlük"],
      ["week", "Haftalık"],
      ["month", "Aylık"],
      ["all", "Tüm zamanlar"]
    ]) {
      const b = el("button", label);

      b.type = "button";
      b.classList.toggle(
        "active", period === value
      );

      b.onclick = () => {
        period = value;
        render();
      };

      controls.append(b);
    }

    box.append(controls);

    const menu = el(
      "div", undefined, "ov2-menu"
    );

    for (const [value, label] of [
      ["current", "Güncel tahminler"],
      ["goals", "Gol çizgisi performansı"],
      ["history", "Geçmiş maç sonuçları"],
      ["archive", "Kalıcı tahmin arşivi"]
    ]) {
      const b = el("button", label);

      b.type = "button";
      b.classList.toggle(
        "active", view === value
      );

      b.onclick = () => {
        view = value;
        render();
      };

      menu.append(b);
    }

    box.append(menu);

    if (view === "goals") {
      for (const line of lines) {
        const subset = rows.filter(
          r => String(r.cizgi) === line
        );

        const x = stats(subset);

        const card = el(
          "div", undefined, "ov2-card"
        );

        card.append(
          el("strong", line + " ÜST"),
          el("p",
            x.win + " doğru · " +
            x.loss + " yanlış"),
          el("p", "Başarı: " + x.rate)
        );

        box.append(card);
      }

      return;
    }

    let shown = rows;

    if (view === "current") {
      shown = all.filter(r =>
        Date.parse(r.tarih) > Date.now()
      );
    }

    if (view === "history") {
      shown = rows.filter(r =>
        ["win", "loss"].includes(grade(r))
      );
    }

    if (view === "archive") {
      shown = all;
    }

    if (!shown.length) {
      box.append(el("p",
        "Henüz kayıt bulunmuyor."));
      return;
    }

    shown = [...shown].sort(
      (a, b) =>
        view === "current"
          ? Date.parse(a.tarih) - Date.parse(b.tarih)
          : Date.parse(b.tarih) - Date.parse(a.tarih)
    );

    for (const row of shown) {
      const g = grade(row);

      const card = el(
        "div", undefined, "ov2-card"
      );

      const status = {
        win: "✅ Doğru",
        loss: "❌ Yanlış",
        pending: "⏳ Bekliyor",
        review: "İnceleme gerekli"
      }[g];

      card.append(
        el("small", row.lig),
        el("h3", row.mac),
        el("p", row.tarih),
        el("strong",
          row.cizgi + " ÜST · %" +
          row.yuzde, "green"),
        el("p", status,
          g === "win" ? "green" :
          g === "loss" ? "red" : ""),
        el("p", "Skor: " +
          (results.get(row.id)
            ?.sonuc?.skor ?? "—"))
      );

      box.append(card);
    }
  }

  async function load() {
    try {
      const files = [
        "ozel_tahmin_arsivi_v2.json",
        "v18_dogrulanan_sonuclar.json"
      ];

      const [a, b] = await Promise.all(
        files.map(async file => {
          const response = await fetch(
            "./" + file,
            { cache: "no-store" }
          );

          if (!response.ok)
            throw new Error(file);

          return response.json();
        })
      );

      if (!Array.isArray(a.kayitlar) ||
          !Array.isArray(b.kayitlar))
        throw new Error("Arşiv biçimi");

      const unique = new Map();
      for (const r of a.kayitlar) {
        const key = JSON.stringify([r.bolum, r.id]);
        if (!unique.has(key)) unique.set(key, r);
        else if (JSON.stringify(unique.get(key)) !== JSON.stringify(r))
          unique.set(key, {...unique.get(key), kilit: null});
      }
      archive = [...unique.values()];
      results = new Map();
      for (const r of b.kayitlar) {
        const old = results.get(r.kimlik);
        if (!old) results.set(r.kimlik, r);
        else if (JSON.stringify(old) !== JSON.stringify(r))
          results.set(r.kimlik, {conflict: true});
      }

      loaded = true;
      error = "";
    } catch (e) {
      loaded = false;
      error = "Özel tahmin arşivi henüz hazır değil.";
    }

    render();
  }

  function init() {
    const target = document.getElementById(
      "tp-custom"
    );

    if (!target) return;

    const style = el("style");

    style.textContent = `
      #ozel-v2-panel {
        background:#100909;
        border:1px solid #92202a;
        border-radius:18px;
        padding:14px;
        margin:12px 0;
        color:#fff;
      }
      #ozel-v2-panel h2 {
        color:#ff4555;
      }
      .ov2-grid {
        display:grid;
        grid-template-columns:repeat(2,1fr);
        gap:10px;
      }
      .ov2-tile,.ov2-card {
        background:#1d1012;
        border:1px solid #702027;
        border-radius:12px;
        padding:14px;
        margin-bottom:8px;
        overflow-wrap:anywhere;
      }
      .ov2-tile strong {
        display:block;
        font-size:26px;
        margin-top:8px;
      }
      #ozel-v2-panel .green {
        color:#39ff14;
      }
      #ozel-v2-panel .red {
        color:#ff4555;
      }
      .ov2-buttons,.ov2-menu {
        display:grid;
        grid-template-columns:repeat(2,1fr);
        gap:8px;
        margin:12px 0;
      }
      #ozel-v2-panel button {
        background:#211012;
        border:1px solid #92202a;
        color:#fff;
        border-radius:9px;
        padding:12px 6px;
        font-weight:bold;
      }
      #ozel-v2-panel button.active {
        border-color:#39ff14;
        color:#39ff14;
      }
    `;

    document.head.append(style);

    const box = el("section");

    box.id = "ozel-v2-panel";
    box.hidden = true;

    target.prepend(box);

    const sync = () => {
      view = "current";
      render();
    };

    window.addEventListener(
      "popstate", sync
    );

    window.addEventListener(
      "hashchange", sync
    );

    document.addEventListener(
      "click", () => {
        setTimeout(render, 0);
      }
    );

    document.getElementById("refresh")
      ?.addEventListener("click", load);

    load();
  }

  document.addEventListener(
    "DOMContentLoaded", init
  );
})();

"use strict";

(() => {
  const modes = {
    top5: 5,
    top10: 10
  };

  let publications = [];
  let results = new Map();
  let ready = false;
  let error = "";

  const el = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined)
      node.textContent = text;
    return node;
  };

  function day(value) {
    return new Date(value)
      .toISOString()
      .slice(0, 10);
  }

  function dailyList(date, limit) {
    const publication = publications
      .filter(p => day(p.zaman) === date)
      .sort((a, b) =>
        Date.parse(a.zaman) -
        Date.parse(b.zaman)
      )[0];

    if (!publication) return [];

    return publication.adaylar
      .filter(r =>
        day(r.tarih) === date &&
        Date.parse(r.tarih) >
        Date.parse(publication.zaman)
      )
.sort((a, b) => b.yuzde - a.yuzde)
.slice(0, limit)
.sort((a, b) =>
  Date.parse(a.tarih) - Date.parse(b.tarih)
);
  }

  function grade(row) {
    const record = results.get(row.id);

    if (record?.durum !== "DOGRULANDI")
      return "pending";

    const goals = record.sonuc?.toplam_gol;

    if (!Number.isFinite(goals))
      return "review";

    const line = Number(
      row.secim.split(" ")[0]
    );

    return goals > line
      ? "win" : "loss";
  }

  function render() {
    const box = document.getElementById(
      "gunluk-top-panel"
    );

    if (!box) return;

    const mode = location.hash.slice(1);
    const limit = modes[mode];
    const active = Boolean(limit);

    box.hidden = !active;

    for (const id of [
      "tp-note", "tp-list"
    ]) {
      const node = document.getElementById(id);

      if (node) {
        if (active)
          node.style.display = "none";
        else
          node.style.removeProperty("display");
      }
    }

    if (!active) return;

    box.replaceChildren();

    const today = day(new Date());

    box.append(
      el("h2", "GÜNLÜK TOP " + limit),
      el("p", today + " · UTC")
    );

    if (!ready) {
      box.append(el("p",
        error || "Veriler yükleniyor..."
      ));
      return;
    }

    const select = el("select");

    const dates = [...new Set([
      today,
      ...publications.map(p => day(p.zaman))
    ])].sort().reverse();

    for (const date of dates) {
      const option = el("option", date);
      option.value = date;
      select.append(option);
    }

    const content = el("div");

    box.append(select, content);

    function show() {
      content.replaceChildren();

      const rows = dailyList(
        select.value, limit
      );

      let win = 0;
      let loss = 0;
      let pending = 0;
      let review = 0;

      for (const row of rows) {
        const status = grade(row);

        if (status === "win") win++;
        else if (status === "loss") loss++;
        else if (status === "review") review++;
        else pending++;
      }

      const rate = win + loss
        ? (100 * win / (win + loss))
          .toFixed(1) + "%"
        : "—";

      const summary = el("div");

      summary.className = "daily-top-card";

      summary.append(
        el("p", "Toplam: " + rows.length),
        el("p", "✅ Doğru: " + win),
        el("p", "❌ Yanlış: " + loss),
        el("p", "⏳ Bekleyen: " + pending),
        el("p", "İnceleme: " + review),
        el("strong", "Başarı: " + rate)
      );

      content.append(summary);

      if (!rows.length) {
        content.append(el("p",
          "Bu tarihte kayıtlı günlük liste yok."
        ));
        return;
      }

      rows.forEach((row, index) => {
        const card = el("article");

        card.className = "daily-top-card";

        const prediction = el(
          "strong",
          row.secim.replace("UST", "ÜST") +
          " · %" + row.yuzde
        );

        prediction.style.color = "#39ff14";

        const status = {
          win: "✅ Doğru",
          loss: "❌ Yanlış",
          pending: "⏳ Bekliyor",
          review: "İnceleme gerekli"
        }[grade(row)];

        card.append(
          el("small", row.lig),
          el("h3", (index + 1) + ". " + row.mac),
          el("p", row.tarih),
          prediction,
          el("p", status),
          el("p", "Skor: " +
            (results.get(row.id)
              ?.sonuc?.skor ?? "—"))
        );

        content.append(card);
      });
    }

    select.onchange = show;
    show();
  }

  async function load() {
    try {
      const [archive, scores] =
        await Promise.all(
          [
            "v18_top_arsivi.json",
            "v18_dogrulanan_sonuclar.json"
          ].map(async file => {
            const response = await fetch(
              "./" + file,
              { cache: "no-store" }
            );

            if (!response.ok)
              throw new Error(file);

            return response.json();
          })
        );

      publications = archive.yayinlar;

      results = new Map(
        scores.kayitlar.map(
          r => [r.kimlik, r]
        )
      );

      ready = true;
      error = "";

    } catch (e) {
      ready = false;
      error = "Günlük TOP verisi okunamadı.";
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
      #gunluk-top-panel {
        padding:12px;
        color:#fff;
      }

      #gunluk-top-panel h2 {
        color:#ff4555;
      }

      #gunluk-top-panel select {
        width:100%;
        background:#160c0d;
        color:#fff;
        border:1px solid #92202a;
        border-radius:10px;
        padding:12px;
        margin-bottom:12px;
      }

      .daily-top-card {
        background:#180e10;
        border:1px solid #92202a;
        border-radius:12px;
        padding:14px;
        margin-bottom:10px;
        overflow-wrap:anywhere;
      }

      .daily-top-card h3 {
        font-size:16px;
      }

      .daily-top-card p {
        margin:8px 0;
      }
    `;

    document.head.append(style);

    const box = el("section");

    box.id = "gunluk-top-panel";
    box.hidden = true;

    target.prepend(box);

    window.addEventListener(
      "popstate", render
    );

    window.addEventListener(
      "hashchange", render
    );

    document.addEventListener(
      "click", event => {
        if (!box.contains(event.target))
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

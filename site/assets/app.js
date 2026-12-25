/* Sweden Power Forecast dashboard.
   Reads site/data/*.json (built by `spf site build`) and draws it with uPlot.
   Plain JavaScript, no build step. */
(() => {
  "use strict";

  const REPO = "https://github.com/EmilDavidzzon/sweden-power-forecast";
  const ZONES = ["SE1", "SE2", "SE3", "SE4"];
  const INK = "#18202b";
  const MUTED = "#5b6470";
  const GRID = "#e3e7e1";
  const FONT = '12px "Schibsted Grotesk", system-ui, sans-serif';
  const STATUS_TEXT = {
    ok: "On time",
    failed: "Failed",
    skipped_no_key: "Skipped (no API key)",
    skipped_budget: "Skipped (monthly budget reached)",
    missing_source: "Missing input data",
  };
  const state = { zone: "SE3", period: "since_launch", boardZone: "all", sort: { key: "mae", dir: 1 }, hidden: new Set() };
  let data = {};

  // ---------- small helpers ----------
  const $ = (selector) => document.querySelector(selector);
  const fmt = (value, digits = 1) => (value == null || Number.isNaN(value) ? "-" : value.toFixed(digits));
  const mean = (values) => values.reduce((a, b) => a + b, 0) / values.length;
  const stockholm = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Stockholm", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value);
    }
    for (const child of children) node.append(child);
    return node;
  }

  function empty(container, message) {
    container.replaceChildren(el("p", { class: "empty", text: message }));
  }

  async function load(name) {
    const response = await fetch(`data/${name}.json`, { cache: "no-cache" });
    if (!response.ok) throw new Error(`${name}.json: HTTP ${response.status}`);
    return response.json();
  }

  const model = (id) => data.registry.find((m) => m.id === id) || { id, label: id, color: MUTED, dash: [] };

  function swatch(m) {
    const s = el("span", { class: "swatch" + (m.dash && m.dash.length ? " dashed" : ""), "aria-hidden": "true" });
    s.style.color = m.color;
    return s;
  }

  // ---------- uPlot plumbing ----------
  function axes(xValues, yLabel = "EUR/MWh") {
    const common = { stroke: MUTED, font: FONT, labelFont: FONT, ticks: { show: false }, grid: { stroke: GRID, width: 1 } };
    return [{ ...common, values: xValues, grid: { show: false } }, { ...common, size: 48, label: yLabel, labelSize: 18 }];
  }

  /** Crosshair tooltip listing every visible series at the hovered point. */
  function tooltipPlugin(formatX) {
    let tip;
    return {
      hooks: {
        init: (u) => {
          tip = el("div", { class: "tooltip", role: "presentation" });
          tip.hidden = true;
          u.over.append(tip);
        },
        setCursor: (u) => {
          const i = u.cursor.idx;
          if (i == null) { tip.hidden = true; return; }
          const rows = u.series.slice(1)
            .filter((s) => s.show && s.label && !s.label.startsWith("_") && u.data[u.series.indexOf(s)][i] != null)
            .map((s) => {
              const value = u.data[u.series.indexOf(s)][i];
              const dot = el("span", { class: "dot" }); dot.style.background = s._color;
              return el("div", { class: "row" }, el("span", { class: "key" }, dot, s.label), el("b", { text: fmt(value) }));
            });
          tip.replaceChildren(el("div", {}, el("b", { text: formatX(u.data[0][i]) })), ...rows);
          tip.hidden = rows.length === 0;
          const left = u.cursor.left + 14;
          const width = tip.offsetWidth;
          tip.style.left = `${left + width > u.over.clientWidth ? u.cursor.left - width - 14 : left}px`;
          tip.style.top = `${Math.max(0, u.cursor.top - tip.offsetHeight / 2)}px`;
        },
      },
    };
  }

  /** Direct labels at the end of each visible line, nudged apart so they never overlap. */
  function endLabelsPlugin() {
    return {
      hooks: {
        draw: (u) => {
          const ctx = u.ctx;
          const labels = [];
          u.series.forEach((s, idx) => {
            if (idx === 0 || !s.show || !s.label || s.label.startsWith("_")) return;
            const values = u.data[idx];
            let last = values.length - 1;
            while (last >= 0 && values[last] == null) last--;
            if (last < 0) return;
            labels.push({ s, x: u.valToPos(u.data[0][last], "x", true), y: u.valToPos(values[last], "y", true) });
          });
          labels.sort((a, b) => a.y - b.y);
          const gap = 15 * devicePixelRatio;
          for (let i = 1; i < labels.length; i++) labels[i].y = Math.max(labels[i].y, labels[i - 1].y + gap);
          const bottom = u.bbox.top + u.bbox.height;
          for (let i = labels.length - 1; i >= 0; i--) {  // keep the stack inside the plot
            const limit = i === labels.length - 1 ? bottom : labels[i + 1].y - gap;
            labels[i].y = Math.min(labels[i].y, limit);
          }
          ctx.save();
          ctx.font = FONT.replace("12px", `${12 * devicePixelRatio}px`);
          ctx.textAlign = "left"; // uPlot leaves the canvas right-aligned after drawing axes
          ctx.textBaseline = "middle";
          for (const { s, x, y } of labels) {
            ctx.strokeStyle = s._color;
            ctx.lineWidth = 2 * devicePixelRatio;
            ctx.beginPath(); ctx.moveTo(x + 6 * devicePixelRatio, y); ctx.lineTo(x + 14 * devicePixelRatio, y); ctx.stroke();
            ctx.fillStyle = INK;
            ctx.fillText(s.label, x + 18 * devicePixelRatio, y);
          }
          ctx.restore();
        },
      },
    };
  }

  /** Vertical markers (e.g. a new model version going live). */
  function markersPlugin(markers) {
    return {
      hooks: {
        draw: (u) => {
          const ctx = u.ctx;
          ctx.save();
          ctx.strokeStyle = MUTED; ctx.fillStyle = MUTED; ctx.lineWidth = devicePixelRatio;
          ctx.font = FONT.replace("12px", `${11 * devicePixelRatio}px`);
          ctx.textAlign = "left";
          ctx.textBaseline = "alphabetic";
          for (const { x, label } of markers) {
            const px = u.valToPos(x, "x", true);
            ctx.beginPath(); ctx.moveTo(px, u.bbox.top); ctx.lineTo(px, u.bbox.top + u.bbox.height); ctx.stroke();
            ctx.fillText(label, px + 4 * devicePixelRatio, u.bbox.top + 12 * devicePixelRatio);
          }
          ctx.restore();
        },
      },
    };
  }

  /** Make a responsive uPlot chart inside `container`. */
  function chart(container, options, plotData, height = 320) {
    container.replaceChildren();
    const width = () => Math.max(280, container.clientWidth);
    const plot = new uPlot({ width: width(), height, legend: { show: false }, ...options }, plotData, container);
    new ResizeObserver(() => plot.setSize({ width: width(), height })).observe(container);
    return plot;
  }

  /** Direct end labels need room on the right; on narrow screens the legend chips carry identity. */
  function labelled(container) {
    const wide = container.clientWidth >= 520;
    return { padding: [12, wide ? 130 : 12, 0, 0], plugins: wide ? [endLabelsPlugin()] : [] };
  }

  function lineSeries(m, extra = {}) {
    return { label: m.label, stroke: m.color, width: 2, dash: m.dash, points: { show: false }, spanGaps: false, _color: m.color, ...extra };
  }

  // ---------- 1. header ----------
  function renderStatus() {
    const s = data.status;
    const pill = $("#status-pill");
    $("#dry-run-banner").hidden = !s.dry_run;
    if (s.health_problems.length) {
      pill.dataset.state = "issue";
      pill.textContent = "Issue open";
      pill.title = s.health_problems.join("\n");
    } else if (s.launch_date) {
      pill.dataset.state = "ok";
      pill.textContent = "On track";
    } else {
      pill.dataset.state = "pending";
      pill.textContent = "Not launched yet";
    }
    $("#day-number").textContent = s.day_number
      ? `Day ${s.day_number} of the experiment`
      : s.launch_date ? `Day 1 is delivery day ${s.launch_date}` : "Starts after the pre-registration is published";
    const lastRun = s.last_runs.at(-1);
    $("#last-run").textContent = lastRun ? `Last run ${stockholm.format(new Date(lastRun.run_at_utc))}` : "";
    $("#updated").textContent = `Updated ${stockholm.format(new Date(s.generated_at_utc))} (Swedish time).`;
  }

  // ---------- 2. tomorrow ----------
  function renderZoneTabs() {
    const tabs = $("#zone-tabs");
    tabs.replaceChildren(...ZONES.map((zone) => el("button", {
      type: "button", role: "tab", "aria-selected": String(zone === state.zone), text: zone,
      onclick: () => { state.zone = zone; renderZoneTabs(); renderTomorrow(); },
    })));
  }

  function renderTomorrow() {
    const latest = data.latest;
    const content = $("#tomorrow-content");
    if (!latest) {
      $("#target-date").textContent = "tomorrow";
      empty(content, "No forecasts yet. The first forecasts appear the morning after launch.");
      return;
    }
    const day = new Date(`${latest.target_date}T12:00:00Z`);
    $("#target-date").textContent = day.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    const zone = state.zone;
    const hours = latest.hours;
    const xs = hours.map((_, i) => i);
    const series = [{}];
    const columns = [xs];
    const legend = [];
    const gbm = latest.models.gbm_v1;
    const bands = [];
    if (gbm && gbm.status === "ok" && gbm.zones[zone] && gbm.zones[zone].p10[0] != null) {
      const color = model("gbm_v1").color;
      series.push({ label: "_p90", stroke: "transparent", points: { show: false }, show: !state.hidden.has("band") });
      series.push({ label: "_p10", stroke: "transparent", points: { show: false }, show: !state.hidden.has("band") });
      columns.push(gbm.zones[zone].p90, gbm.zones[zone].p10);
      bands.push({ series: [1, 2], fill: color + "1f" });
      legend.push({ key: "band", label: "GBM 80% interval", color, band: true });
    }
    const calibration = gbm && gbm.calibration;
    const warming = calibration && calibration.zones[zone] && calibration.zones[zone].q == null;
    const note = $("#calibration-note");
    note.hidden = !warming;
    if (warming) {
      const day = Math.min(calibration.zones[zone].days + 1, calibration.min_days);
      note.textContent = `Interval calibration warming up, day ${day} of ${calibration.min_days}: until it ends, the GBM band is the model's own uncalibrated interval.`;
    }
    const forecasts = data.registry.filter((m) => latest.models[m.id] && latest.models[m.id].status === "ok" && latest.models[m.id].zones[zone]);
    for (const m of forecasts) {
      series.push(lineSeries(m, { show: !state.hidden.has(m.id) }));
      columns.push(latest.models[m.id].zones[zone].p50);
      legend.push({ key: m.id, label: m.label, color: m.color, dash: m.dash });
    }
    const truth = latest.truth && latest.truth[zone];
    if (truth) {
      series.push(lineSeries({ label: "Actual", color: INK, dash: [] }, { width: 3, show: !state.hidden.has("actual") }));
      columns.push(truth);
      legend.push({ key: "actual", label: "Actual price", color: INK });
    }
    const box = $("#tomorrow-chart");
    box.setAttribute("aria-label", `${zone}: hourly median forecasts of ${forecasts.length} models for ${latest.target_date}` + (truth ? ", with the actual price." : ". The actual price is not published yet."));
    const layout = labelled(box);
    const plot = chart(box, {
      padding: layout.padding,
      scales: { x: { time: false } },
      axes: axes((u, ticks) => ticks.map((t) => (t % 3 === 0 ? hours[t] : ""))),
      series, bands,
      cursor: { points: { size: 8 } },
      plugins: [tooltipPlugin((x) => `${latest.target_date} ${hours[x]}`), ...layout.plugins],
    }, columns);

    $("#tomorrow-legend").replaceChildren(...legend.map((item) => {
      const mark = item.band ? el("span", { class: "swatch band", "aria-hidden": "true" }) : swatch(item);
      if (item.band) mark.style.background = item.color + "33";
      return el("li", {}, el("button", {
        type: "button", "aria-pressed": String(!state.hidden.has(item.key)),
        onclick: () => {
          state.hidden.has(item.key) ? state.hidden.delete(item.key) : state.hidden.add(item.key);
          renderTomorrow();
        },
      }, mark, item.label));
    }));

    const tbody = $("#tomorrow-table tbody");
    const actual = truth ? mean(truth) : null;
    tbody.replaceChildren(...data.registry.filter((m) => latest.models[m.id]).map((m) => {
      const result = latest.models[m.id];
      const values = result.zones[zone] ? result.zones[zone].p50 : null;
      const status = result.status === "ok" && !result.on_time ? "Late (not scored)" : STATUS_TEXT[result.status] || result.status;
      return el("tr", {},
        el("td", {}, el("span", { class: "model" }, swatch(m), m.label)),
        el("td", { class: "num", text: values ? fmt(mean(values)) : "-" }),
        el("td", { class: "num", text: fmt(actual) }),
        el("td", { text: status }));
    }));

    const header = el("tr", {}, el("th", { scope: "col", text: "Hour" }), ...forecasts.map((m) => el("th", { scope: "col", class: "num", text: m.label })), ...(truth ? [el("th", { scope: "col", class: "num", text: "Actual" })] : []));
    const rows = hours.map((h, i) => el("tr", {}, el("td", { text: h }), ...forecasts.map((m) => el("td", { class: "num", text: fmt(latest.models[m.id].zones[zone].p50[i]) })), ...(truth ? [el("td", { class: "num", text: fmt(truth[i]) })] : [])));
    $("#tomorrow-hours").replaceChildren(el("thead", {}, header), el("tbody", {}, ...rows));
    return plot;
  }

  // ---------- 3. leaderboard ----------
  const BOARD_COLUMNS = [
    { key: "mae", label: "MAE", digits: 2 },
    { key: "rmae", label: "rMAE", digits: 2 },
    { key: "coverage", label: "80% coverage", percent: true },
    { key: "direction_correct", label: "Direction", percent: true },
    { key: "cheapest_window_regret", label: "Cheapest-3h regret", digits: 2 },
    { key: "n", label: "n days", digits: 0 },
  ];

  function renderLeaderboard() {
    const board = data.leaderboard;
    $("#phase-note").textContent = board.phase_note || "";
    $("#interim-badge").hidden = !["start", "descriptive", "interim"].includes(board.phase);
    const missed = data.status.missed_days;
    $("#missed-days").hidden = !missed.length;
    $("#missed-days").textContent = `Missed days, without any forecast that counts: ${missed.map(longDate).join(", ")}.`;
    document.querySelectorAll("#period-buttons button").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.dataset.period === state.period));
      b.onclick = () => { state.period = b.dataset.period; renderLeaderboard(); };
    });
    $("#board-zone-buttons").replaceChildren(...["all", ...ZONES].map((zone) => el("button", {
      type: "button", "aria-pressed": String(zone === state.boardZone), text: zone === "all" ? "All zones" : zone,
      onclick: () => { state.boardZone = zone; renderLeaderboard(); },
    })));
    const table = $("#board-table");
    if (!board.n_days) {
      table.querySelector("thead").replaceChildren();
      table.querySelector("tbody").replaceChildren(el("tr", {}, el("td", { text: "No scored days yet. Scores appear the afternoon after the first forecasts." })));
      return;
    }
    // the naive models copy earlier prices: their direction is set by the rule (footnote)
    const value = (r, k) => (k === "direction_correct" && model(r.model_id).family === "naive" ? null : r[k]);
    const rows = board[state.period].filter((r) => r.zone === state.boardZone);
    const { key, dir } = state.sort;
    rows.sort((a, b) => {
      const x = value(a, key), y = value(b, key);
      if (x == null || y == null) return (x == null) - (y == null);  // n/a and blanks last
      return (x - y) * dir;
    });
    const head = el("tr", {}, el("th", { scope: "col", text: "Model" }), ...BOARD_COLUMNS.map((c) => {
      const th = el("th", { scope: "col", class: "num" }, el("button", {
        type: "button", text: c.label,
        onclick: () => { state.sort = { key: c.key, dir: state.sort.key === c.key ? -state.sort.dir : 1 }; renderLeaderboard(); },
      }));
      if (c.key === key) th.setAttribute("aria-sort", dir > 0 ? "ascending" : "descending");
      return th;
    }));
    table.querySelector("thead").replaceChildren(head);
    table.querySelector("tbody").replaceChildren(...rows.map((r) => el("tr", {},
      el("td", {}, el("span", { class: "model" }, swatch(model(r.model_id)), model(r.model_id).label)),
      ...BOARD_COLUMNS.map((c) => {
        const v = value(r, c.key);
        const text = c.key === "direction_correct" && model(r.model_id).family === "naive" ? "n/a"
          : c.percent ? (v == null ? "-" : `${Math.round(v * 100)}%`) : fmt(v, c.digits);
        return el("td", { class: "num", text });
      }))));
  }

  // ---------- 4. error over time ----------
  function renderErrors() {
    const content = $("#errors-content");
    const rolling = data.timeseries.rolling_mae;
    const ids = data.registry.map((m) => m.id).filter((id) => rolling[id] && rolling[id].length);
    if (!ids.length) {
      empty(content, "Appears once models have at least 7 scored days.");
      return;
    }
    const dates = [...new Set(ids.flatMap((id) => rolling[id].map(([d]) => d)))].sort();
    const toX = (d) => Date.parse(`${d}T00:00:00Z`) / 1000;
    const columns = [dates.map(toX), ...ids.map((id) => {
      const byDate = Object.fromEntries(rolling[id]);
      return dates.map((d) => byDate[d] ?? null);
    })];
    const markers = data.timeseries.version_markers.map((m) => ({ x: toX(m.date), label: model(m.model_id).label }));
    const box = el("div", { class: "chart", role: "img", "aria-label": `Rolling 30-day mean absolute error of ${ids.length} models` });
    const legend = el("ul", { class: "legend" }, ...ids.map((id) => el("li", {}, el("span", { class: "model" }, swatch(model(id)), model(id).label))));
    content.replaceChildren(el("div", { class: "card" }, box, legend));
    const layout = labelled(box);
    chart(box, {
      padding: layout.padding,
      axes: axes(),
      series: [{}, ...ids.map((id) => lineSeries(model(id)))],
      plugins: [tooltipPlugin((x) => new Date(x * 1000).toISOString().slice(0, 10)), ...layout.plugins, markersPlugin(markers)],
    }, columns, 300);
  }

  // ---------- 5. tests at the three checkpoints ----------
  const CHECKPOINTS = { interim: "Day 90: interim look", primary: "Primary analysis", final: "Day 365: final analysis" };
  const longDate = (iso) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  const pValue = (p) => (p == null ? "-" : p < 0.001 ? "<0.001" : p.toFixed(3));
  const percent = (v) => (v == null ? "-" : `${(100 * v).toFixed(1)}%`);

  function conclusion(h) {
    if (h.supported == null) return "No conclusion";
    return (h.supported ? "Supported" : "Not supported") + (h.robust ? "" : " (not robust)");
  }

  function renderCheckpoint(result, range) {
    const box = el("div", { class: "checkpoint" }, el("h3", { text: CHECKPOINTS[result.checkpoint] || result.checkpoint }));
    if (result.waiting_for) {
      box.append(el("p", { text: `Waits until these delivery days have been scored: ${result.waiting_for.join(", ")}.` }));
      return box;
    }
    box.append(el("p", {}, el("span", { class: "badge", text: result.checkpoint }), ` Covers delivery days ${longDate(data.checkpoints.launch_day)} to ${longDate(result.last_day)}. ${result.label}`));
    const primary = result.checkpoint === "primary";
    const heads = ["", "Hypothesis", "n days", "MAE by model", "p (Holm)", "p, HAC (Holm)", ...(primary ? ["Conclusion"] : [])];
    const rows = result.hypotheses.filter((h) => h.id !== "H6").map((h) => el("tr", {},
      el("td", { text: h.id }),
      el("td", { text: h.statement + (h.confirmatory ? "" : " (exploratory, not corrected)") }),
      el("td", { class: "num", text: String(h.n) }),
      el("td", {}, `${h.model_a} ${fmt(h.mae_a, 2)}`, el("br"), `${h.model_b} ${fmt(h.mae_b, 2)}`),
      el("td", { class: "num", text: pValue(h.confirmatory ? h.p_value_holm : h.p_value) }),
      el("td", { class: "num", text: pValue(h.confirmatory ? h.p_value_hac_holm : h.p_value_hac) }),
      ...(primary ? [el("td", { text: h.confirmatory ? conclusion(h) : "-" })] : [])));
    box.append(el("div", { class: "table-wrap" }, el("table", { class: "data" },
      el("caption", { class: "sr-only", text: `Registered hypotheses, ${CHECKPOINTS[result.checkpoint]}` }),
      el("thead", {}, el("tr", {}, ...heads.map((text, i) => el("th", { scope: "col", text, ...([2, 4, 5].includes(i) ? { class: "num" } : {}) })))),
      el("tbody", {}, ...rows))));
    const h6 = result.hypotheses.find((h) => h.id === "H6");
    if (h6 && h6.coverage != null) {
      const interval = h6.bootstrap_interval ? ` (95% bootstrap interval over days: ${percent(h6.bootstrap_interval[0])} to ${percent(h6.bootstrap_interval[1])})` : "";
      box.append(el("p", { class: "footnote", text: `H6: ${h6.statement}. Coverage ${percent(h6.coverage)} over ${h6.n} days${interval}. The registered range is ${percent(range[0])} to ${percent(range[1])}; the coverage is ${h6.in_range ? "inside" : "outside"} it.` }));
    }
    return box;
  }

  function renderTests() {
    const content = $("#tests-content");
    const { first_look, results, h6_range } = data.checkpoints;
    if (!results.length) {
      empty(content, first_look.date
        ? `The first look comes when delivery day ${first_look.day} (${longDate(first_look.date)}) has been scored. No test is computed before then.`
        : `The first look comes at delivery day ${first_look.day}.`);
      return;
    }
    content.replaceChildren(...results.map((r) => renderCheckpoint(r, h6_range)));
  }

  // ---------- 6. the report ----------
  /** The PDF is built by its own workflow. If it is not there, the page simply has no link. */
  async function renderReport() {
    try {
      const response = await fetch("report.json", { cache: "no-cache" });
      if (!response.ok) return;
      const report = await response.json();
      const box = $("#report-link");
      box.replaceChildren(el("a", { href: "report.pdf", text: "Read the full report (PDF)" }),
        ` ${report.pages} pages, results through delivery day ${report.day}. `,
        ...(report.draft_label ? [el("span", { class: "badge", text: report.draft_label })] : []));
      box.hidden = false;
    } catch { /* no report yet */ }
  }

  // ---------- 7. the four zones ----------
  function renderZones() {
    const content = $("#zones-content");
    const prices = data.timeseries.daily_average_price;
    if (!ZONES.some((z) => prices[z] && prices[z].length)) {
      empty(content, "Appears after the first scored day.");
      return;
    }
    const all = ZONES.flatMap((z) => prices[z].map(([, v]) => v));
    const range = [Math.min(0, ...all), Math.max(...all) * 1.05];
    const grid = el("div", { class: "small-multiples" });
    content.replaceChildren(grid);
    for (const zone of ZONES) {
      const box = el("div", { class: "chart", role: "img", "aria-label": `${zone} daily average price` });
      grid.append(el("div", { class: "card" }, el("h3", { text: zone }), box));
      const xs = prices[zone].map(([d]) => Date.parse(`${d}T00:00:00Z`) / 1000);
      chart(box, {
        padding: [8, 8, 0, 0],
        scales: { y: { range: () => range } },
        axes: axes(),
        series: [{}, lineSeries({ label: "Daily average", color: INK, dash: [] })],
        plugins: [tooltipPlugin((x) => new Date(x * 1000).toISOString().slice(0, 10))],
      }, [xs, prices[zone].map(([, v]) => v)], 180);
    }
  }

  // ---------- 8. Claude's note ----------
  function renderClaude() {
    const content = $("#claude-content");
    const note = data.status.claude_note;
    if (!note) {
      empty(content, "Claude's first note appears with the first live forecast.");
      return;
    }
    content.replaceChildren(el("figure", { class: "note" },
      el("p", { class: "label", text: `Model output · forecast for ${note.target_date}` }),
      el("blockquote", { text: note.text })));
  }

  function renderLinks() {
    const links = [
      ["Pre-registration", `${REPO}/blob/main/PREREGISTRATION.md`],
      ["Methodology", `${REPO}/blob/main/METHODOLOGY.md`],
      ["Forecast ledger", `${REPO}/blob/main/ledger/forecasts.csv`],
      ["Changelog", `${REPO}/blob/main/CHANGELOG.md`],
      ["Every run on GitHub Actions", `${REPO}/actions`],
      ["Code", REPO],
    ];
    $("#read-more").replaceChildren(...links.map(([text, href]) => el("li", {}, el("a", { href, text }))));
  }

  /** Before launch: title and "Launching soon" only, no data. */
  function renderPrelaunch() {
    document.body.classList.add("prelaunch");
    document.querySelectorAll(".prelaunch-only").forEach((node) => { node.hidden = false; });
    $("#updated").textContent = "";
  }

  async function main() {
    try {
      const [registry, latest, leaderboard, checkpoints, timeseries, status] = await Promise.all(
        ["registry", "latest", "leaderboard", "checkpoints", "timeseries", "status"].map(load));
      data = { registry, latest, leaderboard, checkpoints, timeseries, status };
    } catch (error) {
      $("#status-pill").textContent = "Data unavailable";
      empty($("#tomorrow-content"), `The data files could not be loaded (${error.message}).`);
      return;
    }
    // data.status, not a bare `status`: out here that is the browser's window.status ("").
    if (!data.status.launch_date && !data.status.dry_run) {
      renderPrelaunch();
      return;
    }
    renderStatus();
    renderZoneTabs();
    renderTomorrow();
    renderLeaderboard();
    renderErrors();
    renderTests();
    renderZones();
    renderClaude();
    renderLinks();
    renderReport();
  }

  main();
})();

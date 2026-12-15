"use strict";
/* League Predictor dashboard: reads data/index.json and data/<league>.json written by scripts/refresh_all.py. */
(() => {
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pct = (p, dp = 1) => {
    if (p == null) return "–";
    if (p === 0) return "0%";
    if (p < 0.001) return "<0.1%";
    if (p > 0.999 && p < 1) return ">99.9%";
    if (dp === 0) return (p < 0.01 ? "<1" : Math.round(p * 100)) + "%";
    return (p * 100).toFixed(dp) + "%";
  };
  const num = (x, dp = 1) => (x == null ? "–" : Number(x).toFixed(dp));
  const fmtDate = (s) => (s ? new Date(s + (s.length === 10 ? "T12:00:00Z" : "")).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }) : "");
  const LABELS = { frequency: "Home/draw/away frequency", elo: "Elo ratings", poisson_v1: "Poisson, first version", poisson_tuned: "Tuned Poisson alone", blend: "This model (Poisson + Elo blend)", market_closing_hindsight: "Bookmaker closing odds*" };

  let index = null, current = null, sortKey = "expected_points", sortDir = "descending";

  /* ---------- tooltip ---------- */
  const tip = $("#tip");
  document.addEventListener("pointermove", (e) => {
    const t = e.target.closest("[data-tip]");
    if (!t) { tip.hidden = true; return; }
    tip.textContent = t.getAttribute("data-tip");
    tip.hidden = false;
    const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
    const y = Math.min(e.clientY + 14, window.innerHeight - tip.offsetHeight - 8);
    tip.style.left = x + "px"; tip.style.top = y + "px";
  });
  document.addEventListener("pointerleave", () => (tip.hidden = true));

  /* ---------- loading ---------- */
  async function getJSON(url) {
    const r = await fetch(url, { cache: "no-store" });
    if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
    return r.json();
  }

  function skeletons() {
    const sk = '<div class="skeleton"></div><div class="skeleton" style="width:80%"></div><div class="skeleton" style="width:60%"></div>';
    ["#title-bars", "#fixtures", "#perf", "#cal-chart", "#notes", "#panel-scorers", "#panel-leaders", "#panel-injuries"].forEach((s) => ($(s).innerHTML = sk));
    $("#players-hint").textContent = "";
    $("#proj").innerHTML = ""; $("#heat").innerHTML = ""; $("#tiles").innerHTML = "";
  }

  function status(html, kind) {
    $("#status").innerHTML = html ? `<div class="banner ${kind}">${html}</div>` : "";
  }

  async function init() {
    try {
      index = await getJSON("data/index.json");
    } catch (e) {
      status(`<strong>The forecast index could not be loaded.</strong> ${esc(e.message)}. Run <code>python -m scripts.refresh_all</code> and serve the <code>app</code> folder over http.`, "err");
      $("#league-meta").textContent = "No data";
      return;
    }
    renderTabs();
    window.addEventListener("hashchange", route);
    route();
    lastUpdate = index.updated_at;
    setInterval(checkForUpdates, 10 * 60 * 1000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) checkForUpdates(); });
  }

  /* ---------- live updates: pick up a scheduled refresh without reloading the page ---------- */
  let lastUpdate = null, checking = false;
  async function checkForUpdates() {
    if (checking || !index) return;
    checking = true;
    try {
      const ix = await getJSON("data/index.json");
      if (!ix.updated_at || ix.updated_at === lastUpdate) return;
      lastUpdate = ix.updated_at;
      index = ix;
      const id = current?.league?.id;
      renderTabs();
      document.querySelectorAll("#league-tabs a").forEach((a) => (a.dataset.id === id ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
      if (id) {
        current = await getJSON(`data/${id}.json`);
        render();                                  // keeps sort order, player tab and scroll position
      }
    } catch (e) {
      /* keep showing what is on screen; the next check will try again */
    } finally {
      checking = false;
    }
  }

  function renderTabs() {
    const order = index.order || Object.keys(index.leagues);
    $("#league-tabs").innerHTML = order.map((id) => {
      const l = index.leagues[id] || { name: id, status: "missing" };
      const dot = l.status === "ok" ? "" : `<span class="dot ${esc(l.status)}" aria-hidden="true"></span>`;
      const sr = l.status === "ok" ? "" : ` <span class="sr">(${esc(l.status)})</span>`;
      return `<li><a href="#${esc(id)}" data-id="${esc(id)}">${dot}${esc(l.name)}${sr}</a></li>`;
    }).join("");
    requestAnimationFrame(updateArrows);
  }

  async function route() {
    const order = index.order || Object.keys(index.leagues);
    let id = location.hash.slice(1);
    if (!order.includes(id)) id = order.find((k) => index.leagues[k]?.status === "ok") || order[0];
    document.querySelectorAll("#league-tabs a").forEach((a) => {
      if (a.dataset.id === id) { a.setAttribute("aria-current", "page"); a.scrollIntoView({ block: "nearest", inline: "center" }); }
      else a.removeAttribute("aria-current");
    });
    skeletons();
    status("", "");
    $("#league-meta").textContent = "Loading forecast…";
    const entry = index.leagues[id];
    try {
      current = await getJSON(`data/${id}.json`);
    } catch (e) {
      $("#league-title").textContent = entry?.name || id;
      $("#league-meta").textContent = "Forecast unavailable";
      status(`<strong>No forecast is available for this league yet.</strong> ${esc(entry?.error || e.message)}`, "err");
      ["#title-bars", "#fixtures", "#perf", "#cal-chart", "#notes", "#panel-scorers", "#panel-leaders", "#panel-injuries"].forEach((s) => ($(s).innerHTML = '<p class="empty">Unavailable.</p>'));
      return;
    }
    sortKey = "expected_points"; sortDir = "descending";
    render();
  }

  /* ---------- render ---------- */
  function render() {
    const f = current, L = f.league;
    document.title = `${L.name} ${L.season_label} forecast — League Predictor`;
    $("#league-title").textContent = `${L.name} ${L.season_label}`;
    const checked = index?.leagues?.[L.id]?.checked_at;
    $("#league-meta").textContent = `${L.country} · data to ${fmtDate(f.as_of.slice(0, 10))}` +
      (checked ? ` · checked ${new Date(checked).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}` : "");
    const lr = f.last_confirmed_result;
    const pre = f.matches_played === 0;
    $("#league-sub").textContent = pre
      ? `Preseason forecast: no ${L.season_label} matches have been played. Last result in the data: ${lr.home} ${lr.score} ${lr.away} (${fmtDate(lr.date)}, previous season).`
      : `Includes results up to ${lr.home} ${lr.score} ${lr.away} on ${fmtDate(lr.date)}. ${f.simulation_count.toLocaleString()} simulated seasons.`;
    const banners = [];
    if (f.status === "stale") banners.push(`<div class="banner warn"><strong>This forecast is out of date.</strong> The last refresh failed (${esc(f.stale_reason || "unknown error")}) at ${esc(f.stale_since || "")}. Showing the last verified forecast, with data to ${fmtDate(f.as_of.slice(0, 10))}.</div>`);
    const ageDays = (Date.now() - Date.parse(f.as_of)) / 864e5;
    if (f.status !== "stale" && ageDays > 10 && !pre) banners.push(`<div class="banner warn"><strong>No new results for ${Math.floor(ageDays)} days.</strong> The source may be behind, or the league is on a break.</div>`);
    $("#status").innerHTML = banners.join("");

    renderTiles();
    renderTitle();
    renderFixtures();
    renderTable();
    renderHeat();
    renderPlayers();
    renderPerf();
    renderCal();
    renderNotes();
  }

  function sortedTeams(key = "expected_points") {
    return [...current.teams].sort((a, b) => b[key] - a[key] || b.points_now - a.points_now || a.name.localeCompare(b.name));
  }

  function renderTiles() {
    const f = current, ev = f.league.events;
    const fav = sortedTeams("title")[0];
    const tiles = [[`${ev.title} favourite`, `${esc(fav.name)}<small>${pct(fav.title)} chance</small>`, "t-title"]];
    if (ev.relegation) {
      const rel = sortedTeams("relegation")[0];
      tiles.push(["Most at risk", `${esc(rel.name)}<small>${pct(rel.relegation)} relegation</small>`, "t-rel"]);
    }
    tiles.push(["Matches played", `${f.matches_played}<small>${f.matches_remaining} to play · ${(f.simulation_count / 1000).toFixed(0)}k sims</small>`, ""]);
    $("#tiles").innerHTML = tiles.map(([k, v, c]) => `<div class="tile ${c}"><dt>${k}</dt><dd>${v}</dd></div>`).join("");
  }

  function renderTitle() {
    const ev = current.league.events;
    $("#h-title").textContent = `${ev.title} odds`;
    const teams = sortedTeams("title");
    const shown = teams.filter((t) => t.title >= 0.001).slice(0, 10);
    const rest = teams.length - shown.length;
    const max = Math.max(...shown.map((t) => t.title), 0.01);
    $("#title-hint").textContent = rest ? `${rest} other clubs under 0.1% or outside the top 10` : "";
    $("#title-bars").innerHTML = shown.map((t) =>
      `<div class="bar-row" data-tip="${esc(t.name)}: ${pct(t.title)} (${ev.title.toLowerCase()})">
        <span class="bar-name" translate="no">${esc(t.name)}</span>
        <span class="bar-track" aria-hidden="true"><span class="bar-fill" style="display:block;width:${(t.title / max) * 100}%"></span></span>
        <span class="bar-val">${pct(t.title)}</span></div>`).join("") || '<p class="empty">No club above 0.1%.</p>';
  }

  function renderFixtures() {
    const fx = current.fixtures.slice(0, 8);
    if (!fx.length) { $("#fixtures").innerHTML = '<li class="empty">The season is complete.</li>'; return; }
    const noDates = fx.every((x) => !x.date);
    $("#fixtures").innerHTML = (noDates ? '<li class="empty">This source gives no fixture dates; showing remaining fixtures alphabetically.</li>' : "") + fx.map((x) => {
      const h = x.home_win, d = x.draw, a = x.away_win;
      return `<li class="fx">
        <div class="fx-top"><span><strong>${esc(x.home_id)}</strong> v ${esc(x.away_id)}</span><span class="fx-date">${x.date ? fmtDate(x.date) : ""}</span></div>
        <div class="wdl" aria-hidden="true" data-tip="${esc(x.home_id)} win ${pct(h, 0)} · draw ${pct(d, 0)} · ${esc(x.away_id)} win ${pct(a, 0)}">
          <span class="h" style="width:${h * 100}%"></span><span class="d" style="width:${d * 100}%"></span><span class="a" style="width:${a * 100}%"></span></div>
        <div class="fx-nums"><span><i class="k" style="background:var(--home)"></i>Home ${pct(h, 0)}</span><span><i class="k" style="background:var(--neutral)"></i>Draw ${pct(d, 0)}</span><span><i class="k" style="background:var(--away)"></i>Away ${pct(a, 0)}</span></div>
      </li>`;
    }).join("");
  }

  function columns() {
    const ev = current.league.events;
    const cols = [
      { key: "rank", label: "#", sortable: false },
      { key: "name", label: "Club", cls: "club" },
      { key: "played", label: "P" },
      { key: "points_now", label: "Pts" },
      { key: "gd_now", label: "GD" },
      { key: "expected_points", label: "Exp. pts" },
      { key: "p90", label: "80% range" },
      { key: "title", label: ev.title },
    ];
    if (ev.top) cols.push({ key: "top_four", label: ev.top });
    if (ev.relegation) cols.push({ key: "relegation", label: "Relegation" });
    return cols;
  }

  function renderTable() {
    const cols = columns();
    const teams = [...current.teams].sort((a, b) => {
      const k = sortKey, s = sortDir === "ascending" ? 1 : -1;
      if (k === "name") return s * a.name.localeCompare(b.name);
      return s * ((a[k] ?? -1) - (b[k] ?? -1)) || b.expected_points - a.expected_points;
    });
    const lo = Math.min(...current.teams.map((t) => t.p10)), hi = Math.max(...current.teams.map((t) => t.p90));
    const W = 120, sx = (v) => 4 + ((v - lo) / Math.max(hi - lo, 1)) * (W - 8);
    const top = current.league.events.top ? +current.league.events.top.split(" ")[1] : 0;
    const nRel = current.league.events.relegation ? current.teams.filter((t) => t.relegation != null).length && +current.league.events.relegation.match(/\d+/)[0] : 0;
    const byExp = sortedTeams("expected_points").map((t) => t.team_id);
    const head = `<thead><tr>${cols.map((c) => {
      if (c.sortable === false) return `<th scope="col">${c.label}</th>`;
      const aria = sortKey === c.key ? ` aria-sort="${sortDir}"` : "";
      return `<th scope="col" class="${c.cls || ""}"${aria}><button class="sort" type="button" data-key="${c.key}">${esc(c.label)}</button></th>`;
    }).join("")}</tr></thead>`;
    const body = teams.map((t, i) => {
      const r = byExp.indexOf(t.team_id);
      const zone = r === 0 ? "zone-title" : top && r < top ? "zone-top" : nRel && r >= byExp.length - nRel ? "zone-rel" : "";
      const range = `<span class="range"><svg width="${W}" height="14" aria-hidden="true">
          <line x1="${sx(t.p10)}" x2="${sx(t.p90)}" y1="7" y2="7" stroke="var(--line)" stroke-width="6" stroke-linecap="round"/>
          <circle cx="${sx(t.expected_points)}" cy="7" r="4.5" fill="${zoneVar(zone)}" stroke="var(--surface-1)" stroke-width="2"/></svg>
          <span class="range-txt">${num(t.p10, 0)}–${num(t.p90, 0)}</span></span>`;
      const cells = {
        rank: i + 1, name: esc(t.name), played: t.played, points_now: t.points_now, gd_now: (t.gd_now > 0 ? "+" : "") + t.gd_now,
        expected_points: num(t.expected_points), p90: range,
        title: pill(t.title, "--zone-title"), top_four: pill(t.top_four, "--zone-top"), relegation: pill(t.relegation, "--zone-rel"),
      };
      return `<tr class="${zone}">${cols.map((c) => c.key === "name" ? `<th scope="row" class="club" translate="no">${cells.name}</th>` : `<td>${cells[c.key]}</td>`).join("")}</tr>`;
    }).join("");
    const cap = `<caption class="sr">Projected final table, sorted by ${esc(cols.find((c) => c.key === sortKey)?.label || sortKey)} ${sortDir}. Coloured edge by expected points: gold for first, blue for the top ${top || "places"}, red for the relegation places.</caption>`;
    $("#proj").innerHTML = cap + head + `<tbody>${body}</tbody>`;
    const ev = current.league.events;
    $("#proj-legend").innerHTML = [["--zone-title", `${ev.title} (projected 1st)`], ev.top ? ["--zone-top", ev.top] : null, ev.relegation ? ["--zone-rel", ev.relegation] : null]
      .filter(Boolean).map(([v, l]) => `<li><span class="sw" style="background:var(${v})" aria-hidden="true"></span>${esc(l)}</li>`).join("") +
      "<li>Shaded cells: the deeper the colour, the likelier</li>";
    $("#proj").querySelectorAll("button.sort").forEach((b) => b.addEventListener("click", () => {
      const k = b.dataset.key;
      if (sortKey === k) sortDir = sortDir === "descending" ? "ascending" : "descending";
      else { sortKey = k; sortDir = k === "name" ? "ascending" : "descending"; }
      renderTable();
      $(`#proj button.sort[data-key="${k}"]`).focus();
    }));
  }

  function zoneVar(zone) {
    return { "zone-title": "var(--zone-title)", "zone-top": "var(--zone-top)", "zone-rel": "var(--zone-rel)" }[zone] || "var(--text-secondary)";
  }

  /* Probability pill: tint strength follows the probability (capped so text stays readable). */
  function pill(p, v) {
    if (p == null) return "–";
    const a = p < 0.001 ? 0 : Math.round(12 + Math.min(p, 1) * 48);
    const bg = a ? `background:color-mix(in srgb, var(${v}) ${a}%, transparent)` : "";
    return `<span class="pill" style="${bg}">${pct(p)}</span>`;
  }

  function seqColour(p, max) {
    if (p < 0.005) return null;
    const steps = ["--h0", "--h1", "--h2", "--h3", "--h4", "--h5", "--h6"];
    const i = Math.min(steps.length - 1, Math.max(0, Math.round(Math.sqrt(p / max) * (steps.length - 1))));
    return { bg: `var(${steps[i]})`, i };
  }

  function renderHeat() {
    const teams = sortedTeams("expected_points");
    const n = teams.length;
    const max = Math.max(...teams.flatMap((t) => t.position_probabilities));
    $("#scale-max").textContent = pct(max, 0);
    const darkScheme = document.documentElement.dataset.theme !== "light";
    const ev = current.league.events;
    const topN = ev.top ? +ev.top.split(" ")[1] : 0, relN = ev.relegation ? +ev.relegation.match(/\d+/)[0] : 0;
    const zc = (i) => (i === 0 ? "z-title" : i < topN ? "z-top" : relN && i >= n - relN ? "z-rel" : "");
    const head = `<thead><tr><th scope="col" class="club">Club</th>${Array.from({ length: n }, (_, i) => `<th scope="col" class="${zc(i)}">${i + 1}</th>`).join("")}</tr></thead>`;
    const body = teams.map((t) => `<tr><th scope="row" class="club" translate="no">${esc(t.name)}</th>${t.position_probabilities.map((p, i) => {
      const c = seqColour(p, max);
      const label = `${esc(t.name)} finishes ${i + 1}${["st", "nd", "rd"][((i + 1) % 100 - 20) % 10 - 1] || (i < 3 ? ["st", "nd", "rd"][i] : "th")}: ${pct(p)}`;
      if (!c) return `<td class="cell" data-tip="${label}"><span class="sr">${p > 0 ? "under 0.5%" : "0%"}</span></td>`;
      // light mode: dark steps (h4+) take white text; dark mode: bright steps (h4+) take near-black text
      const ink = c.i >= 4 ? "var(--heat-ink-dark)" : "var(--text-primary)";
      return `<td class="cell" style="background:${c.bg};color:${ink}" data-tip="${label}">${Math.round(p * 100) || "<1"}</td>`;
    }).join("")}</tr>`).join("");
    $("#heat").innerHTML = `<caption class="sr">Probability of each finishing position, percent. Rows sorted by expected points.</caption>` + head + `<tbody>${body}</tbody>`;
  }

  function availLabel(a) {
    if (a.status === "doubtful") return a.chance != null ? `${a.chance}% to play` : "Doubtful";
    if (a.status === "out") return a.kind && a.kind !== "Injured" ? a.kind : "Out";
    return "Listed";
  }

  function renderPlayers() {
    const P = current.players;
    if (!P || P.status !== "ok") {
      const why = P?.reason ? ` (${esc(P.reason)})` : "";
      $("#players-hint").textContent = "";
      $("#panel-scorers").innerHTML = $("#panel-leaders").innerHTML = $("#panel-injuries").innerHTML = `<p class="empty">Player statistics are unavailable for this league right now${why}.</p>`;
      return;
    }
    $("#players-hint").textContent = `${P.season_label} · player data fetched ${fmtDate(P.fetched)}`;
    const callout = `<p class="callout"><strong>Not included:</strong> ${esc(P.not_available)}</p>`;
    /* top-scorer race */
    const S = P.scorers;
    if (S && S.rows.length) {
      const lo = 0, hi = Math.max(...S.rows.map((r) => r.p90));
      const W = 120, sx = (v) => 4 + ((v - lo) / Math.max(hi - lo, 1)) * (W - 8);
      const rows = S.rows.map((r, i) => `<tr>
          <td>${i + 1}</td>
          <th scope="row" class="player" translate="no"><strong>${esc(r.name)}<span class="pos">${esc(r.position)}</span>${r.availability ? `<span class="avail ${esc(r.availability.status)}" data-tip="${esc(r.availability.reason)}">${availLabel(r.availability)}<span class="sr">: ${esc(r.availability.reason)}</span></span>` : ""}</strong><span>${esc(r.team)}</span></th>
          <td class="opt">${r.apps}</td><td>${r.goals}</td><td class="opt">${r.assists}</td><td class="opt">${r.sot}/${r.shots}</td>
          <td>${num(r.expected)}</td>
          <td class="opt"><span class="range"><svg width="${W}" height="14" aria-hidden="true">
            <line x1="${sx(r.p10)}" x2="${sx(r.p90)}" y1="7" y2="7" stroke="var(--line)" stroke-width="6" stroke-linecap="round"/>
            <line x1="${sx(lo)}" x2="${sx(r.goals)}" y1="7" y2="7" stroke="var(--home)" stroke-width="2"/>
            <circle cx="${sx(r.expected)}" cy="7" r="4.5" fill="${i === 0 ? "var(--zone-title)" : "var(--zone-top)"}" stroke="var(--surface-1)" stroke-width="2"/></svg>
            <span class="range-txt">${num(r.p10, 0)}–${num(r.p90, 0)}</span></span></td>
          <td>${pill(r.p_top, "--zone-title")}</td></tr>`).join("");
      const bt = S.backtest;
      const btLine = bt ? `Held-out check (${esc((S.backtest_seasons || []).join(", "))} season, at 25/50/75% of the season): final-goal error for the top 20 was ${num(bt.model.mae_top20, 1)} goals, against ${num(bt.pace.mae_top20, 1)} for "current pace continues"; the 80% range held the real tally ${pct(bt.model.coverage80_top20, 0)} of the time (pace: ${pct(bt.pace.coverage80_top20, 0)}). One test season, so the top-scorer odds themselves are not yet proven.` : "Not yet backtested.";
      $("#panel-scorers").innerHTML = `<ul class="legend"><li><span class="sw" style="background:var(--home)" aria-hidden="true"></span>Goals so far</li><li><span class="sw" style="background:var(--zone-top)" aria-hidden="true"></span>Projected final tally, with 80% range</li><li><span class="sw" style="background:var(--zone-title)" aria-hidden="true"></span>Top-scorer chance</li></ul>
        <div class="table-scroll"><table class="proj scorers"><caption class="sr">Projected top scorers: goals so far, projected final goals with an 80% range, and chance of finishing as the league's top scorer.</caption>
        <thead><tr><th scope="col">#</th><th scope="col" class="club">Player</th><th scope="col" class="opt">Apps</th><th scope="col">Goals</th><th scope="col" class="opt">Assists</th><th scope="col" class="opt" data-tip="Shots on target / total shots">On target</th><th scope="col">Proj. goals</th><th scope="col" class="opt">80% range</th><th scope="col">Top-scorer chance</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
        <p class="method"><strong>Method:</strong> ${esc(S.method)} ${S.simulation_count.toLocaleString()} simulations.</p>
        <p class="method"><strong>Accuracy:</strong> ${btLine}</p>${callout}`;
    } else {
      $("#panel-scorers").innerHTML = `<p class="empty">${esc((P.notes || ["No projection for this league yet."]).join(" "))}</p>${callout}`;
    }
    /* injuries */
    const I = P.injuries || { status: "unavailable", reason: "not in this forecast" };
    const injTab = $("#tab-injuries"), off = I.status === "off";   // "off": shared-site build, no injury data at all
    injTab.hidden = off;
    if (off && injTab.getAttribute("aria-selected") === "true") selectPlayerTab($("#tab-scorers"));
    if (off) {
      $("#panel-injuries").innerHTML = "";
    } else if (I.status !== "ok") {
      $("#panel-injuries").innerHTML = `<p class="empty">No injury feed is connected: ${esc(I.reason)}.</p>
        <p class="method">Outside the Premier League, injury reports come from API-Football, which needs a personal key; its free plan covers only past seasons (2022–2024). Its terms grant no licence to publish the data, so it is meant for running this dashboard on your own computer only.</p>`;
    } else if (!I.rows.length) {
      $("#panel-injuries").innerHTML = `<p class="empty">The provider lists no injured or doubtful players for the current round (data fetched ${fmtDate(I.fetched)}).</p><p class="method">${esc(I.note)}</p>`;
    } else {
      const byClub = {};
      I.rows.forEach((r) => (byClub[r.club] = byClub[r.club] || []).push(r));
      const clubs = Object.keys(byClub).sort((a, b) => byClub[b].filter((r) => r.status === "out").length - byClub[a].filter((r) => r.status === "out").length || a.localeCompare(b));
      const nOut = I.rows.filter((r) => r.status === "out").length, nD = I.rows.length - nOut;
      $("#panel-injuries").innerHTML = `<ul class="legend"><li><span class="avail out">Out</span>Injured, suspended or ineligible</li><li><span class="avail doubtful">Doubtful</span>Chance of playing, where given</li><li>${nOut} out, ${nD} doubtful across ${clubs.length} clubs · fetched ${fmtDate(I.fetched)}</li></ul>
        <div class="leaders">${clubs.map((c) => `<section class="leader" style="--c:var(--zone-rel)" aria-label="${esc(c)}">
          <h3 translate="no">${esc(c)}</h3><p class="lnote">${byClub[c][0].fixture_date ? `For the match on ${fmtDate(byClub[c][0].fixture_date)}` : `${byClub[c].length} listed`}</p>
          <ol>${byClub[c].map((r) => `<li><span class="rk"></span><span class="who" translate="no"><b>${esc(r.name)}</b><small>${esc(r.reason || "No reason given")}${r.updated ? ` · updated ${fmtDate(r.updated)}` : ""}</small></span>
            <span class="avail ${esc(r.status)}">${availLabel(r)}</span></li>`).join("")}</ol></section>`).join("")}</div>
        <p class="method">${esc(I.note)} Source: ${esc(I.source)}.</p>`;
    }
    /* stat leaders */
    const COL = { goals: "--zone-title", assists: "--zone-top", ga: "--home", sot: "--away", gpa: "--zone-title", acc: "--home", saves: "--zone-top", yc: "--zone-rel" };
    const fmtV = (k, v) => (k === "acc" ? pct(v, 0) : k === "gpa" ? num(v, 2) : String(Math.round(v)));
    $("#panel-leaders").innerHTML = (P.notes ? `<p class="method">${esc(P.notes.join(" "))}</p>` : "") +
      `<div class="leaders">${Object.entries(P.leaders).filter(([, c]) => c.rows.length).map(([k, c]) => `
        <section class="leader" style="--c:var(${COL[k] || "--line"})" aria-label="${esc(c.label)}">
          <h3>${esc(c.label)}</h3>${c.note ? `<p class="lnote">${esc(c.note)}</p>` : ""}
          <ol>${c.rows.slice(0, 5).map((r, i) => `<li><span class="rk">${i + 1}</span>
            <span class="who" translate="no"><b>${esc(r.name)}</b><small>${esc(r.team)}${r.detail ? " · " + esc(r.detail) : ""}</small></span>
            <span class="val">${fmtV(k, r.value)}</span></li>`).join("")}</ol>
        </section>`).join("")}</div>${callout}`;
  }

  function renderPerf() {
    const b = current.backtest || {};
    const m = b.match;
    if (!m) { $("#perf").innerHTML = '<p class="empty">No backtest has been run for this league.</p>'; $("#perf-hint").textContent = ""; return; }
    $("#perf-hint").textContent = `Held-out season ${(m.season_labels || m.seasons).join(", ")}, predicted match by match without seeing later results. Lower is better.`;
    const order = ["blend", "poisson_tuned", "elo", "frequency", "market_closing_hindsight"];
    const rows = order.filter((k) => m.metrics[k]).map((k) => {
      const r = m.metrics[k];
      return `<tr class="${k === "blend" ? "ours" : ""}"><th scope="row">${LABELS[k]}</th><td>${r.log_loss.toFixed(3)}</td><td>${r.brier.toFixed(3)}</td><td>${r.n}</td></tr>`;
    }).join("");
    const d = m.log_loss_diff, line = (k, who) => {
      if (!d[k]) return "";
      const [mean, lo, hi] = d[k];
      const verdict = hi < 0 ? "better" : lo > 0 ? "worse" : "no clear difference";
      return `<li>Against ${who}: <strong>${verdict}</strong> (difference ${mean >= 0 ? "+" : ""}${mean.toFixed(3)}, 95% interval ${lo.toFixed(3)} to ${hi.toFixed(3)})</li>`;
    };
    let season = "";
    if (b.season) {
      const s = b.season.summary, val = s.find((r) => r.split === "val"), test = s.find((r) => r.split === "test");
      season = `<p class="perf-note"><strong>Season forecasts:</strong> the 80% points range contained the real final total for ${pct(val?.covered, 0)} of clubs in ${b.season.n_val_seasons} tuning season${b.season.n_val_seasons > 1 ? "s" : ""} and ${pct(test?.covered, 0)} in the held-out season (target 80%), averaged over four checkpoints. Average error in final points: ${num(test?.abs_err)}. Few seasons were available, so these figures are rough.</p>`;
    }
    $("#perf").innerHTML = `<div class="table-scroll"><table class="perf-table"><thead><tr><th scope="col">Model</th><th scope="col">Log loss</th><th scope="col">Brier</th><th scope="col">Matches</th></tr></thead><tbody>${rows}</tbody></table></div>
      <ul class="perf-note">${line("blend_vs_frequency", "the frequency baseline")}${line("blend_vs_elo", "Elo ratings alone")}${line("blend_vs_poisson_tuned", "tuned Poisson alone")}${line("blend_vs_market_same_matches", "bookmaker closing odds")}</ul>
      ${m.metrics.market_closing_hindsight ? '<p class="perf-note">*Closing odds are set just before kick-off, so they are a hindsight benchmark, compared on the matches where they exist.</p>' : ""}
      ${season}`;
  }

  function renderCal() {
    const cal = current.backtest?.match?.calibration || [];
    if (!cal.length) { $("#cal-chart").innerHTML = '<p class="empty">No calibration data.</p>'; $("#cal-table").innerHTML = ""; return; }
    const W = 320, H = 260, P = { l: 40, r: 12, t: 10, b: 36 };
    const x = (v) => P.l + v * (W - P.l - P.r), y = (v) => H - P.b - v * (H - P.t - P.b);
    const ticks = [0, 0.25, 0.5, 0.75, 1];
    const grid = ticks.map((t) => `<line x1="${x(0)}" x2="${x(1)}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)"/><text x="${P.l - 6}" y="${y(t) + 4}" text-anchor="end">${t * 100}%</text><text x="${x(t)}" y="${H - P.b + 16}" text-anchor="middle">${t * 100}%</text>`).join("");
    const pts = cal.filter((c) => c.n >= 5).map((c) => `<circle cx="${x(c.mean_pred)}" cy="${y(c.observed)}" r="5" fill="var(--series-1)" stroke="var(--surface-1)" stroke-width="2" data-tip="Predicted ${pct(c.mean_pred)} → happened ${pct(c.observed)} (${c.n} outcomes)"><title>Predicted ${pct(c.mean_pred)}, happened ${pct(c.observed)}, ${c.n} outcomes</title></circle>`).join("");
    $("#cal-chart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Calibration: predicted probability against how often the outcome happened. Points near the diagonal mean the probabilities were reliable.">
      ${grid}<line x1="${x(0)}" y1="${y(0)}" x2="${x(1)}" y2="${y(1)}" stroke="var(--text-secondary)" stroke-dasharray="4 4"/>
      <text x="${x(0.5)}" y="${H - 4}" text-anchor="middle">Predicted probability</text>
      <text transform="translate(11 ${y(0.5)}) rotate(-90)" text-anchor="middle">Happened</text>${pts}</svg>
      <p class="perf-note">Home wins, draws and away wins pooled. On the dashed line, an outcome given 40% happened 40% of the time.</p>`;
    $("#cal-table").innerHTML = `<div class="table-scroll"><table class="perf-table"><thead><tr><th scope="col">Predicted range</th><th scope="col">Mean predicted</th><th scope="col">Happened</th><th scope="col">Outcomes</th></tr></thead><tbody>${cal.map((c) => `<tr><th scope="row">${Math.round(c.lo * 100)}–${Math.round(c.hi * 100)}%</th><td>${pct(c.mean_pred)}</td><td>${pct(c.observed)}</td><td>${c.n}</td></tr>`).join("")}</tbody></table>`;
  }

  function renderNotes() {
    const f = current;
    const hp = f.hyperparameters || {};
    $("#notes").innerHTML = `<ul>${f.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>
      <dl>
        <dt>Results source</dt><dd>${esc(f.data_source)}</dd>
        <dt>Last result included</dt><dd>${esc(f.last_confirmed_result.home)} ${esc(f.last_confirmed_result.score)} ${esc(f.last_confirmed_result.away)}, ${fmtDate(f.last_confirmed_result.date)}</dd>
        <dt>Forecast generated</dt><dd>${new Date(f.generated_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</dd>
        <dt>Model</dt><dd>${esc(f.model_version)}: Poisson goals (time decay ${hp.xi}, shrinkage ${hp.lam}, promoted-club prior ${hp.newcomer}${hp.shots_b ? `, shots-on-target weight ${hp.shots_b}` : ""}) blended with Elo ratings, weight ${Math.round((hp.blend_w_poisson ?? 1) * 100)}% Poisson</dd>
        <dt>Simulation</dt><dd>${f.simulation_count.toLocaleString()} seasons, seed ${f.seed}, team-strength uncertainty ${f.strength_sd}</dd>
      </dl>`;
  }

  $("#cal-toggle").addEventListener("click", (e) => {
    const t = $("#cal-table"), open = t.hidden;
    t.hidden = !open; $("#cal-chart").hidden = open;
    e.currentTarget.setAttribute("aria-expanded", String(open));
    e.currentTarget.textContent = open ? "Show as chart" : "Show as table";
  });

  /* ---------- theme ---------- */
  const THEME_BG = { light: "#f6f6f4", dark: "#101010", night: "#0b1222" };
  function applyTheme(t) {
    document.documentElement.dataset.theme = t;
    $("#theme-color").setAttribute("content", THEME_BG[t]);
    document.querySelectorAll("[data-theme-set]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.themeSet === t)));
  }
  document.querySelectorAll("[data-theme-set]").forEach((b) => b.addEventListener("click", () => {
    const t = b.dataset.themeSet;
    try { localStorage.setItem("lp-theme", t); } catch (e) { /* private mode: theme lasts for this visit */ }
    applyTheme(t);
    if (current) renderHeat();   // heatmap text colour depends on the theme
  }));
  applyTheme(document.documentElement.dataset.theme || "light");

  /* ---------- league tab slider ---------- */
  const tabs = $("#league-tabs"), nav = $("#league-nav"), left = $("#tabs-left"), right = $("#tabs-right");
  function updateArrows() {
    const max = tabs.scrollWidth - tabs.clientWidth;
    const atStart = tabs.scrollLeft <= 2, atEnd = tabs.scrollLeft >= max - 2;
    left.hidden = max <= 2 || atStart; right.hidden = max <= 2 || atEnd;
    nav.classList.toggle("fade-l", !left.hidden); nav.classList.toggle("fade-r", !right.hidden);
  }
  left.addEventListener("click", () => tabs.scrollBy({ left: -tabs.clientWidth * 0.7 }));
  right.addEventListener("click", () => tabs.scrollBy({ left: tabs.clientWidth * 0.7 }));
  tabs.addEventListener("scroll", updateArrows, { passive: true });
  new ResizeObserver(updateArrows).observe(tabs);
  tabs.addEventListener("wheel", (e) => {          // vertical mouse wheel scrolls the tab strip sideways
    if (Math.abs(e.deltaY) > Math.abs(e.deltaX) && tabs.scrollWidth > tabs.clientWidth) { tabs.scrollLeft += e.deltaY; e.preventDefault(); }
  }, { passive: false });

  /* ---------- player view tabs ---------- */
  const ptabs = [$("#tab-scorers"), $("#tab-leaders"), $("#tab-injuries")];
  function selectPlayerTab(btn, focus) {
    ptabs.forEach((b) => {
      const on = b === btn;
      b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1;
      $("#" + b.getAttribute("aria-controls")).hidden = !on;
    });
    if (focus) btn.focus();
  }
  ptabs.forEach((b, i) => {
    b.addEventListener("click", () => selectPlayerTab(b));
    b.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        const vis = ptabs.filter((t) => !t.hidden), j = vis.indexOf(b);
        selectPlayerTab(vis[(j + (e.key === "ArrowRight" ? 1 : vis.length - 1)) % vis.length], true);
      }
    });
  });

  init();
})();

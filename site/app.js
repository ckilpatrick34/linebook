const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const get = (f) => fetch(`data/${f}.json`, { cache: "no-cache" }).then((r) => { if (!r.ok) throw new Error(f); return r.json(); });
const BREAK_EVEN = 52.4;
const LEAGUE = { nfl: "NFL", cfb: "College football", nba: "NBA", ncaab: "College basketball", wcbb: "Women’s college basketball", nhl: "NHL", mlb: "MLB", wnba: "WNBA" };
const NAME = { spread: "Spread", moneyline: "Moneyline", total: "Total" };
const MANY = { spread: "spreads", moneyline: "moneylines", total: "totals" };
const UNIT = { nfl: 12, cfb: 12, nba: 12, ncaab: 12, wcbb: 12, wnba: 12, nhl: 2, mlb: 3 }; // width of the comparison track
const num = (v) => (Number.isInteger(v) ? v : v.toFixed(1));
const signed = (v) => (v === 0 ? "PK" : (v > 0 ? "+" : "−") + num(Math.abs(v)));
const plus = (v, d = 1) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d);
const price = (p) => (p > 0 ? `+${p}` : `−${-p}`);
const time = (d, o) => new Date(d).toLocaleString([], o);

// Lines are stored from the home side: positive means the home team is favoured.
const favourite = (v, home, away) => (v === 0 ? "PK" : v > 0 ? `${home} ${signed(-v)}` : `${away} ${signed(v)}`);
const winnerPercent = (v) => v >= 99.5 ? ">99%" : `${Math.round(v)}%`;
const chance = (v, home, away) => (v >= 50 ? `${home} ${Math.round(v)}%` : `${away} ${Math.round(100 - v)}%`);
const number = (m, v, home, away) => (m === "total" ? num(v) : m === "moneyline" ? chance(v, home, away) : favourite(v, home, away));
const ticket = (m, side, v, home, away) =>
  m === "moneyline" ? `${side === "home" ? home : away} to win` :
  m === "total" ? `${side === "over" ? "Over" : "Under"} ${num(v)}` : side === "home" ? `${home} ${signed(-v)}` : `${away} ${signed(v)}`;

function market(m, x, g, flags) {
  const h = esc(g.home.abbr), a = esc(g.away.abbr), l = x.locked;
  if (l) x = { ...x, ...l };
  const say = (v) => number(m, v, h, a);
  const mid = (x.ours + x.vegas) / 2, at = (v) => 50 + Math.max(-50, Math.min(50, ((v - mid) / (m === "moneyline" ? 40 : UNIT[g.league])) * 100));
  const [u, v] = [at(x.ours), at(x.vegas)];
  const moved = x.open == null ? 0 : Math.abs(x.vegas - x.open);
  return `<div class="mk">
    <div class="nums"><span>${NAME[m]}</span><span class="us">Us <b>${say(x.ours)}</b></span><span>Vegas <b>${say(x.vegas)}</b></span></div>
    <div class="track" aria-hidden="true"><span style="left:${Math.min(u, v)}%;width:${Math.abs(u - v)}%"></span><i class="v" style="left:${v}%"></i><i class="u" style="left:${u}%"></i></div>
    <div class="gap">${x.flag ? `<span class="flag">⚑ ${ticket(m, x.side, x.vegas, h, a)}</span>` : ""}${x.gap ? `${num(Math.abs(x.gap))}${m === "moneyline" ? " points" : ""} apart` : "We agree"}${l ? (l.early ? " · locked at open" : " · locked") : ""}${
      x.flag && !(x.early ? flags[g.league][m].worksEarly : flags[g.league][m].works) ? " · no proven edge" : ""}${moved >= (m === "moneyline" ? 5 : UNIT[g.league] / 4) ? ` · opened ${say(x.open)}` : ""}</div></div>`;
}

function renderBoard(b, filter) {
  const now = Date.now();
  const games = b.games.filter((g) => new Date(g.kickoff) > now && (filter === "all" || g.league === filter || (filter === "flag" && Object.values(g.markets).some((x) => (x.locked ?? x).flag))));
  const days = Map.groupBy ? Map.groupBy(games, (g) => time(g.kickoff, { weekday: "long", month: "long", day: "numeric" }))
    : games.reduce((m, g) => { const k = time(g.kickoff, { weekday: "long", month: "long", day: "numeric" }); return m.set(k, [...(m.get(k) ?? []), g]); }, new Map());
  const missing = (b.unpriced ?? []).filter((g) => new Date(g.kickoff) > now && (filter === "all" || filter === g.league));
  const priced = [...days].map(([d, gs]) => `<h2 class="day">${d}</h2><div class="grid">${gs.map((g) => `<article class="game">
    <div class="top"><span>${g.tbd ? "Time to be set" : time(g.kickoff, { hour: "numeric", minute: "2-digit", timeZoneName: "short" })}</span><span>${LEAGUE[g.league]}${g.note ? ` · ${esc(g.note)}` : ""}</span></div>
    <div class="teams">${esc(g.away.name)} ${g.neutral ? "vs." : "at"} ${esc(g.home.name)}</div>
    ${g.winner ? `<div class="call">Our winner: <b>${esc(g[g.winner.side].name)}, ${winnerPercent(g.winner.chance)}</b></div>` : ""}
    ${g.league === "cfb" && /bowl|playoff/i.test(g.note ?? "") ? `<div class="qbs">Our line can’t see players sitting out or coaches leaving. It misses bowl spreads by more than Vegas does.</div>` : ""}
    ${g.qbs ? `<div class="qbs">Assumes ${esc(g.qbs[0] ?? "unknown QB")} and ${esc(g.qbs[1] ?? "unknown QB")}</div>` : ""}
    ${Object.keys(b.flags[g.league]).map((m) => (g.markets[m] ? market(m, g.markets[m], g, b.flags) : `<div class="mk"><div class="nums"><span>${NAME[m]}</span><span class="us">Us <b>${number(m, g.ours[m], esc(g.home.abbr), esc(g.away.abbr))}</b></span><span>No Vegas line yet</span></div></div>`)).join("")}
  </article>`).join("")}</div>`).join("") || (missing.length ? "" : `<p class="empty">${filter === "flag" ? "No flagged games right now." : "No games here right now."}</p>`);
  const gaps = missing.map((g) => {
    const start = time(g.kickoff, g.tbd ? {month: "short", day: "numeric"} :
      {month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short"});
    return `<li>${esc(LEAGUE[g.league])} · ${start}${g.reason ? " · " + esc(g.reason) : g.tbd ? " (time TBD)" : ""} · ${esc(g.away_name)} ${g.neutral ? "vs." : "at"} ${esc(g.home_name)}</li>`;
  });
  $("#games").innerHTML = priced + (gaps.length ? `<details><summary>Model lines unavailable (${gaps.length})</summary><ul>${gaps.join("")}</ul></details>` : "");
}

const bet = (p) => ticket(p.market, p.side, p.vegas, esc(p.home), esc(p.away));
function renderDeep(r) {
  const s = r.deep, tile = (v, l) => `<div class="tile"><b>${v}</b><span>${l}</span></div>`, open = r.picks.filter((p) => p.rule === "deep" && !p.result && new Date(p.kickoff) > Date.now()).reverse();
  $("#deeptiles").innerHTML = tile(wlp(s), "Wins, losses, pushes") + tile(s.roi == null ? "–" : `${plus(s.roi)}%`, `Return on stakes (${plus(s.units, 2) || 0} units)`) +
    tile(s.value == null ? "–" : `${plus(s.value)}%`, `Average worth at the closing line. ${s.passed ? "Passed its check" : s.stopped ? "Stopped: losing" : `Next check at ${s.next} bets`}`) + tile(s.pending, "Locked, waiting on a result");
  $("#deep").innerHTML = `<h2 class="day">Deep model picks</h2><p class="sub">College basketball lines our newest model thought were off when they were first posted. It made money on past seasons, but this is its first live test. The edge was only in the first number, so do not chase a line that has moved.</p>` + (open.length ? `<div class="scroll"><table><thead><tr><th>Pick</th><th class="n">Price</th><th class="n">Our number</th><th class="n">Edge</th><th>Starts</th></tr></thead><tbody>${open.map((p) => `<tr><td><span class="flag">⚑ ${bet(p)}</span><br><small>${esc(p.away)} at ${esc(p.home)}, ${p.league === "wcbb" ? "women" : "men"}</small></td><td class="n">${price(p.price)}</td><td class="n">${number(p.market, p.ours, esc(p.home), esc(p.away))}</td><td class="n">${plus(p.edge * 100)}%</td><td>${time(p.kickoff, { weekday: "short", hour: "numeric", minute: "2-digit" })}</td></tr>`).join("")}</tbody></table></div>` : `<p class="empty">Nothing yet. Picks appear within about 15 minutes of a new line being posted.</p>`);
}

function renderShop(r) {
  const s = r.shop, tile = (v, l) => `<div class="tile"><b>${v}</b><span>${l}</span></div>`, open = r.picks.filter((p) => (p.rule === "learned" || (p.rule === "shop" && !r.shop_stopped)) && !p.result && new Date(p.kickoff) > Date.now()).reverse();
  $("#shop").innerHTML = tile(wlp(s), "Wins, losses, pushes") + tile(s.roi == null ? "–" : `${plus(s.roi)}%`, `Return on stakes (${plus(s.units, 2) || 0} units)`) +
    tile(s.value == null ? "–" : `${plus(s.value, 1)}%`, `Average worth at Pinnacle’s last price${r.shop_stopped ? ". Stopped at its first check: losing" : ""}`) + tile(s.pending, "Locked, waiting on a result");
  const rows = (ps) => ps.map((p) => `<tr><td><span class="flag">⚑ ${bet(p)}</span><br><small>${esc(p.away)} at ${esc(p.home)}</small></td><td>${esc(p.book)}</td><td class="n">${price(p.price)}</td><td class="n">${plus(p.gap * 100)}%</td><td class="n">${Math.round(p.ours * 100)}%</td><td>${time(p.kickoff, { weekday: "short", hour: "numeric", minute: "2-digit" })}</td></tr>`).join("");
  if (!r.shop_stopped || open.length) $("#buys").innerHTML = `<h2 class="day">Price picks</h2><p class="sub">Bets on sale for less than Pinnacle says they are worth. New and unproven, and Pinnacle has moved against several since we locked them. Treat these as a test, not advice.</p>` + (open.length ? `<div class="scroll"><table><thead><tr><th>Bet</th><th>Where</th><th class="n">Price</th><th class="n">Edge</th><th class="n">Chance</th><th>Starts</th></tr></thead><tbody>${rows(open.slice(0, 5))}</tbody></table></div>${open.length > 5 ? `<details><summary>${open.length - 5} more</summary><div class="scroll"><table><tbody>${rows(open.slice(5))}</tbody></table></div></details>` : ""}` : `<p class="empty">Nothing is priced wrong right now.</p>`);
}

function renderWinners(r, test) {
  const w = r.winners, a = w.all, tile = (v, l) => `<div class="tile"><b>${v}</b><span>${l}</span></div>`, pc = (v) => (v == null ? "–" : `${v}%`);
  $("#calls").innerHTML = tile(`${a.right}-${a.wrong}`, "Winners called right and wrong, live") + tile(pc(a.pct), `Right so far${a.expected == null ? "" : ` (we expected ${a.expected}%)`}`) +
    tile(pc(a.favorite), a.both ? `Vegas favorite on ${a.both} of the same games (us ${pc(a.us)})` : "Vegas favorite on the same games") + tile(a.pending, "Locked, waiting on a result");
  const all = LEAGUE, no = test.filter((t) => t.over_home[0] <= 0).map((t) => all[t.league]);
  $("#tested").innerHTML = `<h3>Tested on games it had never seen</h3><p class="sub">It picks winners far better than guessing in most sports, but in most of them the Vegas favorite is a little better still. So use it to call games, not to beat the odds: backing every pick at the closing price lost money in every sport we could check.${no.length ? ` In ${no.join(" and ")}, it was not clearly better than always picking the home team.` : ""}</p>
  <div class="scroll"><table><thead><tr><th>Sport</th><th class="n">Games</th><th class="n">We got right</th><th class="n">Always home</th><th class="n">Same games: us</th><th class="n">Vegas favorite</th><th class="n">Return on every pick</th><th class="n">Live so far</th></tr></thead><tbody>${test.map((t) => { const l = w.leagues[t.league]; return `<tr><td>${all[t.league]}</td><td class="n">${t.games.toLocaleString()}</td><td class="n"><b>${t.right}%</b></td><td class="n">${t.home}%</td><td class="n">${t.vs.us}%</td><td class="n">${t.vs.favorite}%</td><td class="n">${t.every ? `${plus(t.every.roi)}%` : "–"}</td><td class="n">${l ? `${l.right}-${l.wrong}` : "–"}</td></tr>`; }).join("")}</tbody></table></div>`;
  $("#called").innerHTML = w.recent.length ? `<details><summary>Latest calls</summary><div class="scroll"><table><thead><tr><th>Game</th><th>We called</th><th class="n">Chance</th><th>Final</th><th>Result</th></tr></thead><tbody>${w.recent.map((p) => `<tr><td>${esc(p.away)} at ${esc(p.home)}</td><td title="${esc(p.hash)}">${esc(p[p.side])}</td><td class="n">${winnerPercent(p.ours)}</td><td>${p.home_score == null ? "–" : `${p.away_score}–${p.home_score}`}</td><td class="${p.result}">${{ W: "Right", L: "Wrong", P: "Tie", V: "Void" }[p.result]}</td></tr>`).join("")}</tbody></table></div></details>` : "";
}

const wlp = (r) => `${r.w}-${r.l}-${r.p}`;
function renderRecord(r) {
  const f = r.flagged, tile = (v, l) => `<div class="tile"><b>${v}</b><span>${l}</span></div>`;
  $("#tiles").innerHTML = tile(wlp(f), "Wins, losses, pushes") + tile(f.roi == null ? "–" : `${plus(f.roi)}%`, `Return on stakes (${plus(f.units, 2) || 0} units)`) +
    tile(f.clv == null ? "–" : plus(f.clv, 2), "Average closing line value, points") + tile(f.beat_close == null ? "–" : `${f.beat_close}%`, "Picks that beat the closing line") + tile(f.pending, "Locked, waiting on a result");
  const cell = (x) => `<td class="n">${wlp(x)}</td><td class="n">${x.roi == null ? "–" : plus(x.roi) + "%"}</td><td class="n">${x.clv == null ? "–" : plus(x.clv, 2)}</td>`;
  $("#groups").innerHTML = `<table><thead><tr><th>Market</th><th class="n">Flagged W-L-P</th><th class="n">ROI</th><th class="n">CLV</th><th class="n">Every game W-L-P</th><th class="n">ROI</th><th class="n">CLV</th></tr></thead><tbody>${r.groups.filter((g) => g.all.w + g.all.l + g.all.p + g.all.pending).map((g) => `<tr><td>${LEAGUE[g.league]} ${MANY[g.market]}</td>${cell(g.flagged)}${cell(g.all)}</tr>`).join("")}</tbody></table>`;
  curve(r.picks.filter((p) => p.flag && ["W", "L", "P"].includes(p.result)).reverse());
  picks(r);
}

function picks(r) {
  const rows = r.picks.filter((p) => $("#every").checked || p.flag);
  const word = { W: "Win", L: "Loss", P: "Push", V: "Void" };
  $("#picks").innerHTML = rows.length ? `<table><thead><tr><th>Kickoff</th><th>Game</th><th>Pick</th><th class="n">Our line</th><th>Final</th><th>Result</th><th class="n">Units</th><th class="n">CLV</th><th>Locked</th></tr></thead><tbody>${rows.map((p) => {
    const h = esc(p.home), a = esc(p.away);
    return `<tr><td>${time(p.kickoff, { month: "short", day: "numeric" })}</td><td>${a} at ${h}</td><td>${p.flag ? "⚑ " : ""}${ticket(p.market, p.side, p.vegas, h, a)} (${price(p.price)})</td><td class="n">${["shop", "learned"].includes(p.rule) ? `${Math.round(p.ours * 100)}% chance` : number(p.market, p.ours, h, a)}</td>
    <td>${p.home_score == null ? "–" : `${p.away_score}–${p.home_score}`}</td><td class="${p.result ?? ""}">${word[p.result] ?? "Pending"}</td><td class="n">${p.units == null ? "–" : plus(p.units, 2) || "0"}</td><td class="n">${p.value != null ? `${plus(p.value)}% worth` : p.clv == null ? "–" : plus(p.clv) || "0"}</td><td title="${esc(p.hash)}">${time(p.at, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</td></tr>`;
  }).join("")}</tbody></table>` : `<p class="empty">No picks locked yet. The first ones lock within six hours of kickoff.</p>`;
}

function curve(p) {
  if (p.length < 5) return;
  let t = 0; const y = [0, ...p.map((x) => (t += x.units))], W = 900, H = 240, lo = Math.min(...y) - 1, hi = Math.max(...y) + 1;
  const X = (i) => 46 + (i / p.length) * (W - 100), Y = (v) => 16 + ((hi - v) / (hi - lo)) * (H - 40);
  $("#curve").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Running total of flagged picks: ${plus(t, 2)} units after ${p.length} picks">
    <line x1="46" x2="${W - 54}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--line)"/><text x="8" y="${Y(0) + 4}">Even</text>
    <polyline fill="none" stroke="var(--us)" stroke-width="2" points="${y.map((v, i) => `${X(i)},${Y(v)}`).join(" ")}"/>
    <circle cx="${X(p.length)}" cy="${Y(t)}" r="4" fill="var(--us)"/><text class="s" x="${X(p.length) + 8}" y="${Y(t) + 4}">${plus(t, 1)}u</text>
    ${p.map((x, i) => `<rect x="${X(i + .5)}" y="0" width="${(W - 100) / p.length}" height="${H}" fill="transparent"><title>${esc(x.away)} at ${esc(x.home)}: ${x.result}, total ${plus(y[i + 1], 2)} units</title></rect>`).join("")}</svg>`;
}

// A market only counts as promising if it cleared break-even on the old seasons and again on the new ones.
const promising = (x) => x.edge && x.flagged.pct > BREAK_EVEN && !(x.flagged.value <= 0);
const status = (x) => (x.flagged.pct <= BREAK_EVEN ? "Did not beat the vig" : x.flagged.value <= 0 ? "Won, but at poor prices" : !x.edge ? "Ahead now, behind on old seasons" : x.flagged.lo > BREAK_EVEN ? "Beat the vig" : "Ahead twice, could be luck");
function renderTest([t, early, sports]) {
  const rows = Object.entries(t).flatMap(([lg, o]) => [["spread", o.margin], ["total", o.total]].map(([m, x]) => ({ lg, m, x, name: `${lg.toUpperCase()} ${MANY[m]}` })));
  const e = early.total;
  rows.push({ lg: "cfb", m: "early", name: "CFB totals at open", x: { flag: e.flag, edge: true, years: [2021, 2025], flagged: e.new, dev: { flagged: e.dev } } });
  const W = Math.min(900, $("#verdict").clientWidth), left = W < 600 ? 150 : 190; // drawn at real size so text stays readable on phones
  const X = (v) => left + ((v - 40) / 25) * (W - left - 24), H = 50 + rows.length * 52;
  const mark = (r, y, solid) => `<g><title>${r.w}-${r.l}-${r.p}, ${r.pct}% (likely range ${r.lo}–${r.hi}%), ROI ${plus(r.roi)}%</title><rect x="${X(r.lo)}" y="${y - 9}" width="${X(r.hi) - X(r.lo)}" height="18" fill="transparent"/>
    <line x1="${X(r.lo)}" x2="${X(r.hi)}" y1="${y}" y2="${y}" stroke="${solid ? "var(--us)" : "var(--vegas)"}" stroke-width="2"/><circle cx="${X(r.pct)}" cy="${y}" r="5.5" fill="${solid ? "var(--us)" : "var(--card)"}" stroke="${solid ? "var(--us)" : "var(--vegas)"}" stroke-width="2"/></g>`;
  const good = rows.filter((r) => promising(r.x)), sure = good.filter((r) => r.x.flagged.lo > BREAK_EVEN);
  const names = (l) => l.map((r) => r.name).join(", ").replace(/, ([^,]*)$/, " and $1");
  $("#verdict").innerHTML = `<p class="lead">${good.length ? `Two honest maybes so far: ${names(good)}.`.replace("Two", { 1: "One", 2: "Two", 3: "Three", 4: "Four" }[good.length] ?? good.length).replace("maybes", good.length === 1 ? "maybe" : "maybes") : "Not on the evidence so far."} No market in any sport has passed our full test yet. We set the rules on older seasons, then tried them on newer ones. ${good.map((r) => `${r.name} went <span class="nb">${wlp(r.x.flagged)}</span> (${r.x.flagged.pct}%, ${plus(r.x.flagged.roi)}% ROI).`).join(" ")} You need ${BREAK_EVEN}% to break even.${good.length && !sure.length ? " That sample is too small to rule out luck." : ""} ${names(rows.filter((r) => !good.includes(r)))} showed no steady edge, so treat those flags as talking points.</p>
  <p class="legend"><i class="dot us"></i>New seasons <i class="dot vegas"></i>Old seasons</p><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Win rate of flagged picks by market, with likely range, against the ${BREAK_EVEN}% break-even mark. Values are in the table below.">
    ${(W < 600 ? [40, 50, 60] : [40, 45, 50, 55, 60, 65]).map((v) => `<line x1="${X(v)}" x2="${X(v)}" y1="30" y2="${H - 22}" stroke="var(--line)"/><text x="${X(v)}" y="${H - 6}" text-anchor="middle">${v}%</text>`).join("")}
    <line x1="${X(BREAK_EVEN)}" x2="${X(BREAK_EVEN)}" y1="24" y2="${H - 22}" stroke="var(--ink)" stroke-dasharray="4 3"/><text class="s" x="${X(BREAK_EVEN)}" y="17" text-anchor="middle">Break even</text>
    
    ${rows.map((r, i) => `<text class="s" x="16" y="${62 + i * 52}">${r.name}</text>${mark(r.x.flagged, 50 + i * 52, true)}${mark(r.x.dev.flagged, 68 + i * 52, false)}`).join("")}</svg>
  <div class="scroll"><table><thead><tr><th>Flagged picks</th><th>Seasons</th><th class="n">W-L-P</th><th class="n">Win rate</th><th class="n">ROI</th><th class="n">Our miss</th><th class="n">Vegas miss</th><th>Verdict</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${r.name}, ${num(r.x.flag)}+ apart</td><td>${r.x.years.join("–")}</td><td class="n">${wlp(r.x.flagged)}</td><td class="n">${r.x.flagged.pct}%</td><td class="n">${plus(r.x.flagged.roi)}%</td><td class="n">${r.x.candidates?.find((c) => c.id === r.x.model).holdout.toFixed(2) ?? "–"}</td><td class="n">${r.x.vegas?.toFixed(2) ?? "–"}</td><td>${status(r.x)}</td></tr>`).join("")}</tbody></table></div>
  <p class="fine">“Miss” is the average number of points a line was off by. Vegas is closer in every market. Tests are graded at closing lines, except “at open”, which uses the first line posted. NFL tests use the quarterbacks who actually started. The “at open” rule was found after we had looked at the new seasons, and at the closing price those bets were worth −0.8% each, so trust its live record more than its test. College had no price history, so those bets use −110.</p>
  <h3>Other sports, betting the first line posted</h3>
  <p class="sub">“Worth” is what each bet would earn if the closing line were exactly right. Luck cannot move it, so we trust it more than wins and losses. A market has to win on both.</p>
  <div class="scroll"><table><thead><tr><th>Flagged picks, new seasons</th><th class="n">W-L-P</th><th class="n">ROI</th><th class="n">Worth</th><th class="n">Old seasons ROI</th><th>Verdict</th></tr></thead><tbody>${sports.map((x) => `<tr><td>${LEAGUE[x.league]} ${MANY[x.market]}</td><td class="n">${x.new ? wlp(x.new) : "–"}</td><td class="n">${x.new ? plus(x.new.roi) + "%" : "–"}</td><td class="n">${x.new?.value == null ? "–" : plus(x.new.value) + "%"}</td><td class="n">${x.old ? plus(x.old.roi) + "%" : "Lost"}</td><td>${x.live && x.league === "ncaab" ? "Good prices, no profit. Newer model testing live" : x.live ? "Good prices, no profit yet. Testing live" : !x.new ? "Failed on old seasons" : x.new.value < 0 && x.new.roi > 0 ? "Won, but at poor prices" : x.new.roi > 0 ? "Too few bets to say" : "Lost money"}</td></tr>`).join("")}</tbody></table></div>
  <details><summary>Every football model we tried</summary>${rows.filter((r) => r.x.candidates).map((r) => `<div class="scroll"><table><thead><tr><th>${r.name}</th><th class="n">Miss, old seasons</th><th class="n">Miss, new seasons</th><th class="n">Flagged, new seasons</th><th class="n">ROI</th></tr></thead><tbody>${r.x.candidates.map((c) => `<tr class="${c.id === r.x.model ? "pick" : ""}"><td>${c.name}${c.id === r.x.model ? " (used)" : ""}</td><td class="n">${c.dev.toFixed(3)}</td><td class="n">${c.holdout.toFixed(3)}</td><td class="n">${wlp(c.flagged)}</td><td class="n">${plus(c.flagged.roi)}%</td></tr>`).join("")}<tr><td>Vegas closing line</td><td class="n">${r.x.dev.vegas.toFixed(3)}</td><td class="n">${r.x.vegas.toFixed(3)}</td><td class="n">–</td><td class="n">–</td></tr></tbody></table></div>`).join("")}
  <p class="fine">Models within 0.02 points of each other count as tied, and ties go to the simplest.</p></details>`;
}

function renderRatings(b) {
  $("#power").innerHTML = Object.entries(b.ratings).map(([lg, t]) => `<table><thead><tr><th class="n">#</th><th>${LEAGUE[lg]}${["cfb", "ncaab", "wcbb"].includes(lg) ? " top 25" : ""}</th>${lg === "nfl" ? "<th>Quarterback</th>" : ""}<th class="n">Rating</th></tr></thead><tbody>${t.map((x, i) => `<tr><td class="n">${i + 1}</td><td>${esc(x.team)}</td>${lg === "nfl" ? `<td>${esc(x.qb)}</td>` : ""}<td class="n">${plus(x.rating, ["nhl", "mlb"].includes(lg) ? 2 : 1)}</td></tr>`).join("")}</tbody></table>`).join("");
}

const fail = (sel) => (e) => { console.error(e); $(sel).innerHTML = '<p class="empty">Could not load this part. Try refreshing.</p>'; };
const test = get("backtest");
Promise.all([test, get("openers"), get("sports")]).then(renderTest).catch(fail("#verdict"));
get("board").then(async (b) => {
  const t = await test.catch(() => null);
  for (const lg in b.flags) for (const m in b.flags[lg]) b.flags[lg][m].works = !!t?.[lg] && promising(t[lg][m === "spread" ? "margin" : m]);
  const flagged = b.games.filter((g) => new Date(g.kickoff) > Date.now()).reduce((n, g) => n + Object.values(g.markets).filter((x) => (x.locked ?? x).flag).length, 0);
  $("#status").textContent = `${flagged} flagged ${flagged === 1 ? "line" : "lines"} coming up. Updated ${time(b.updated, { weekday: "short", hour: "numeric", minute: "2-digit" })}.`;
  const hours = (Date.now() - new Date(b.updated)) / 36e5;
  if (hours > 8) { $("#stale").hidden = false; $("#stale").textContent = `These lines are ${Math.round(hours)} hours old. The updater may be stuck.`; }
  const draw = (f) => renderBoard(b, f);
  const observed = b.games.concat(b.unpriced ?? []);
  const names = Object.keys(b.flags).filter((lg) => observed.some((g) => g.league === lg && new Date(g.kickoff) > Date.now()));
  $("#filters").innerHTML = [["all", "All"], ...names.map((lg) => [lg, LEAGUE[lg]]), ["flag", "Flagged only"]].map(([f, n]) => `<button data-f="${f}" aria-pressed="${f === "all"}">${n}</button>`).join("");
  draw("all"); renderRatings(b);
  document.querySelectorAll("[data-f]").forEach((x) => x.addEventListener("click", () => { document.querySelectorAll("[data-f]").forEach((y) => y.setAttribute("aria-pressed", y === x)); draw(x.dataset.f); }));
}).catch(fail("#games"));
const INPUT = { edge: "Pinnacle", kal: "Kalshi", drift: "price moves", hours: "time to start", main: "main or side line", league: "sport", market: "bet type", book: "book" };
get("learning").then((l) => { $("#learning").innerHTML = `<h3>The learner</h3><p class="sub">${l.leader ? `Version ${l.leader} has earned the right to post picks.` : l.ready ? "Making practice bets, not posting picks." : "Still gathering prices. Practice bets start at 200 prices from 100 games."} So far: ${l.watched} finished prices from ${l.games} games, ${l.watching} being watched, ${l.born} versions tried.</p>
  <div class="scroll"><table><thead><tr><th>Version</th><th class="n">Practice bets</th><th class="n">Average worth</th><th class="n">Next check</th><th>Looks at</th></tr></thead><tbody>${l.versions.map((v) => `<tr><td>${v.id}${v.live ? " · live" : ""}</td><td class="n">${v.bets}</td><td class="n">${v.value == null ? "–" : `${plus(v.value) || 0}%`}</td><td class="n">${v.next}</td><td>${v.inputs.map((x) => INPUT[x]).join(", ")}</td></tr>`).join("")}</tbody></table></div>
  <h3>Setting our own price</h3><p class="sub">A paper test: post an offer on Kalshi when Pinnacle says our price is good, and pull it when that changes. ${l.posting.passed ? "It has passed its check." : l.posting.stopped ? "Stopped: it was losing." : "Unproven."} So far: ${l.posting.posted} offers posted, ${l.posting.filled} taken${l.posting.value == null ? "" : `, worth ${plus(l.posting.value) || 0}% on average over ${l.posting.games} games`}. Next check at ${l.posting.next} games. Six more versions are learning which offers turn out well once someone takes them: ${l.posting.learner.watched} of 200 graded offers so far.</p>
  <h3>Following Kalshi</h3><p class="sub">Our newest paper test. When Kalshi and Pinnacle disagree, Pinnacle has tended to move to Kalshi, so this one trusts Kalshi and bets at slower sportsbooks. Nothing here is a pick.</p>
  <div class="scroll"><table><thead><tr><th>Book</th><th class="n">Paper bets</th><th class="n">Games graded</th><th class="n">Average worth</th><th class="n">Results</th><th>Status</th></tr></thead><tbody>${Object.entries(l.following || {}).map(([b, f]) => `<tr><td>${b}</td><td class="n">${f.bets}</td><td class="n">${f.games}</td><td class="n">${f.value == null ? "–" : `${plus(f.value) || 0}%`}</td><td class="n">${f.settled ? `${plus(f.units) || 0} units` : "–"}</td><td>${f.passed ? "Passed its check" : f.stopped ? "Stopped: losing" : `Next check at ${f.next} games`}</td></tr>`).join("")}</tbody></table></div>`; }).catch(() => {});
get("record").then(async (r) => { renderDeep(r); renderShop(r); renderRecord(r); $("#every").addEventListener("change", () => picks(r)); renderWinners(r, await get("winner_test")); }).catch(fail("#tiles"));

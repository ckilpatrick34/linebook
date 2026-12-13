// All-league walk-forward test of api/slate.mjs against free ESPN results and closing prices.
//   node research/leagues.mjs fetch          download finished games since 2024-08-01, then closing moneylines (slow, cached)
//   node research/leagues.mjs [file ...]     score one or more versions of slate.mjs on games from 2025-08-01 on
// Lower Brier is better. Soccer uses three-way Brier halved. Only checked-out code is run; downloads are JSON data.
import {footballHistory, footballDay, cacheFile} from "./football-history.mjs";
import fs from "node:fs";
import os from "node:os";
const dir = os.homedir() + "/.cache/linebook-replays/leagues/",
  D = 86400000,
  sum = (a) => a.reduce((s, x) => s + x, 0),
  day = (t) => new Date(t).toISOString().slice(0, 10);
const here = new URL("../api/slate.mjs", import.meta.url).pathname,
  text = (f) => fs.readFileSync(f, "utf8");
const catalog = JSON.parse(
  text(here)
    .match(/const catalog=(\{.*?\})\n/)[1]
    .replace(/(\w+):'/g, '"$1":\'')
    .replaceAll("'", '"'),
);
const num = (x) => (x == null || x === "" || !Number.isFinite(+x) ? null : +x);
fs.mkdirSync(dir, { recursive: true });
if (process.argv[2] === "fetch") {
  const get = async (url) => {
    for (let i = 0; i < 3; i++) {
      try {
        const r = await fetch(url, { signal: AbortSignal.timeout(15000) });
        if (r.ok) return await r.json();
        if (r.status === 404) return null;
      } catch {}
      await new Promise((r) => setTimeout(r, 800 * (i + 1)));
    }
  };
  const pool = async (items, n, f) => {
    let i = 0;
    await Promise.all(
      Array.from({ length: n }, async () => {
        while (i < items.length) await f(items[i++]);
      }),
    );
  };
  for (const [key, path] of Object.entries(catalog)) {
    if (key === "NCAAF") {
      // Rebuild into a separate file. A daily cache can be incomplete even when sorted.
      const last = footballDay(Date.now() - 2 * D).replaceAll("-", "");
      const games = await footballHistory("20240801", last, get);
      const target = dir + cacheFile(key), temp = target + "." + process.pid;
      fs.writeFileSync(temp, JSON.stringify(games));
      fs.renameSync(temp, target);
      console.log(key, games.length, "games, unpriced");
      continue;
    }
    const file = dir + cacheFile(key),
      old = fs.existsSync(file) ? JSON.parse(text(file)) : [],
      games = new Map(old.map((g) => [g.id, g])),
      days = [];
    for (
      let t = Math.max(
        Date.parse("2024-08-01T12:00Z"),
        (old.at(-1)?.t ?? 0) - 2 * D,
      );
      t < Date.now() - D;
      t += D
    )
      days.push(day(t).replaceAll("-", ""));
    const extra = { NCAAM: 50, NCAAW: 50, NCAABaseball: 50 }[key];
    await pool(days, 8, async (d) => {
      const j = await get(
        "https://site.api.espn.com/apis/site/v2/sports/" +
          path +
          "/scoreboard?limit=400&dates=" +
          d +
          (extra ? "&groups=" + extra : ""),
      );
      for (const e of j?.events || []) {
        const c = e.competitions?.[0],
          a = c?.competitors?.find((x) => x.homeAway === "away"),
          h = c?.competitors?.find((x) => x.homeAway === "home"),
          x = num(a?.score),
          y = num(h?.score);
        if (
          a?.id &&
          h?.id &&
          c.status?.type?.completed &&
          x !== null &&
          y !== null &&
          !games.has(e.id)
        )
          games.set(e.id, {
            id: e.id,
            cid: c.id,
            t: Date.parse(c.date || e.date),
            h: h.id,
            a: a.id,
            x,
            y,
            neutral: !!c.neutralSite,
          });
      }
    });
    const all = [...games.values()].sort((a, b) => a.t - b.t),
      [sport, league] = path.split("/");
    if (!key.startsWith("NCAA"))
      await pool(
        all.filter((g) => !g.o),
        6,
        async (g) => {
          const j = await get(
            "https://sports.core.api.espn.com/v2/sports/" +
              sport +
              "/leagues/" +
              league +
              "/events/" +
              g.id +
              "/competitions/" +
              g.cid +
              "/odds?limit=100",
          );
          if (j === undefined) return;
          g.o = (j?.items || [])
            .filter(
              (i) =>
                i?.provider?.name &&
                !/live|consensus|average|predictor/i.test(i.provider.name),
            )
            .map((i) => ({
              b: i.provider.name,
              h: num(
                i.moneyline?.home?.close?.odds ?? i.homeTeamOdds?.moneyLine,
              ),
              a: num(
                i.moneyline?.away?.close?.odds ?? i.awayTeamOdds?.moneyLine,
              ),
              d: num(i.moneyline?.draw?.close?.odds ?? i.drawOdds?.moneyLine),
            }))
            .filter((o) => o.h !== null && o.a !== null);
        },
      );
    fs.writeFileSync(file, JSON.stringify(all));
    console.log(
      key,
      all.length,
      "games,",
      all.filter((g) => g.o?.length).length,
      "priced",
    );
  }
} else {
  const files = process.argv.length > 2 ? process.argv.slice(2) : [here],
    imp = (v) => (v > 0 ? 100 / (100 + v) : -v / (100 - v)),
    f = (v) => (Number.isNaN(v) ? "   -  " : v.toFixed(4));
  const fits = files.map((file) => {
    const s = text(file),
      train = s.slice(
        s.indexOf("function train("),
        s.indexOf("async function supplement"),
      ),
      tune = s.slice(
        s.indexOf("const cutoff="),
        s.indexOf(" for(const g of today)models"),
      );
    return [
      new Function(
        "D",
        "sum",
        "day",
        train +
          ";return function(games,anchor,soccer){" +
          tune +
          ";return model}",
      )(D, sum, day),
      +(s.match(/const ids=Array\.from\(\{length:(?:[^:}]*:)?(\d+)\}/)?.[1] ?? 365),
    ];
  });
  console.log(
    "league".padEnd(13),
    "games",
    files.map((x) => x.split("/").pop().padEnd(11)).join(""),
    "| priced",
    files.map(() => "model ").join(" "),
    "market",
  );
  for (const key of Object.keys(catalog)) {
    if (!fs.existsSync(dir + cacheFile(key))) continue;
    const games = JSON.parse(text(dir + cacheFile(key))),
      soccer = catalog[key].startsWith("soccer"),
      rows = fits.map(() => []);
    fits.forEach(([fit, win], v) => {
      let lo = 0,
        i = 0;
      for (const d of new Set(games.map((g) => Math.floor(g.t / D)))) {
        const t = d * D;
        while (games[lo].t < t - win * D) lo++;
        while (games[i].t < t) i++;
        let j = i;
        while (j < games.length && games[j].t < t + D) j++;
        // every version is scored on the same games: those with 20+ results in the previous 35 days
        if (
          t < Date.parse("2025-08-01") ||
          games.slice(lo, i).filter((g) => g.t >= t - 35 * D).length < 20
        )
          continue;
        // Use the earliest Central day in this UTC bucket to purge the prior day.
        const history = games.slice(lo, i);
        if (key === "NCAAF") {
          const purge = footballDay(t - D);
          while (history.length && footballDay(history.at(-1).t) >= purge) history.pop();
        }
        if (key === "NCAAF" && history.filter(g => g.t >= t-35*D).length < 20) continue;
        const model = fit(history, t, soccer);
        for (const g of games.slice(i, j)) {
          const m = model(g),
            mg = g.y - g.x,
            b = g.o?.find((o) => o.h && o.a && (!soccer || o.d));
          let e,
            mk = NaN;
          if (soccer) {
            const P = [m.p, m.draw, 1 - m.p - m.draw],
              Y = [+(mg > 0), +(mg === 0), +(mg < 0)];
            e = sum(P.map((p, k) => (p - Y[k]) ** 2)) / 2;
            if (b) {
              const q = [imp(b.h), imp(b.d), imp(b.a)],
                s = sum(q);
              mk = sum(q.map((p, k) => (p / s - Y[k]) ** 2)) / 2;
            }
          } else {
            if (!mg) continue;
            e = (m.p - (mg > 0)) ** 2;
            if (b) {
              const h = imp(b.h),
                a = imp(b.a);
              mk = (h / (h + a) - (mg > 0)) ** 2;
            }
          }
          rows[v].push([e, mk]);
        }
      }
    });
    if (!rows[0].length) continue;
    const mean = (a, i) =>
        a.length ? sum(a.map((r) => r[i])) / a.length : NaN,
      priced = rows.map((a) => a.filter((r) => !Number.isNaN(r[1])));
    console.log(
      key.padEnd(13),
      String(rows[0].length).padStart(5),
      rows.map((a) => f(mean(a, 0)).padEnd(11)).join(""),
      "|",
      String(priced[0].length).padStart(6),
      priced.map((a) => f(mean(a, 0))).join(" "),
      f(mean(priced[0], 1)),
    );
  }
}

#!/usr/bin/env python3
"""ScreenLine — Solana watchlist screener & decision log.

Screens a WHOLE watchlist of Solana tokens in one run, ranks them by a
numeric risk score, and keeps a persistent decision log: every run is
appended to the log, and each new run is diffed against the previous one
so verdict changes and score moves are flagged explicitly instead of
being buried in separate snapshots.

Read-only, no wallet, no keys required. Data sources (all public):
  - DexScreener  — Solana pair data: price, liquidity, 1h buy/sell flow
  - CoinGecko    — 30 days of price history per token (momentum layer)
  - RugCheck     — mint/freeze authority, holder concentration, risks

Usage:
  python3 screener.py --watchlist watchlist.txt
  python3 screener.py --watchlist watchlist.txt --log decision-log.json \
      --reports reports/

The risk score is 0-100 (higher = riskier), computed by the fixed,
published point table in README.md ("How the scoring works"). Verdicts:
score >= 45 -> Avoid, 20-44 -> Caution, <= 19 -> Worth Watching, plus
two hard gates (liquidity < $50K, pair < 30 min old) that force Avoid.
A screen is not investment advice; it is a first pass with its work shown.
"""
import argparse, json, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

WIB = timezone(timedelta(hours=7))
VERSION = "1.0"
USER_AGENT = "screenline/1.0 (read-only watchlist screener)"

# ---------------------------------------------------------------- HTTP layer

class Fetcher:
    """Minimal JSON-over-HTTP client with one polite retry on HTTP 429."""

    def __init__(self):
        self.headers = {"User-Agent": USER_AGENT}
        key = os.environ.get("COINGECKO_API_KEY")
        if key:
            # Optional Analyst key (hackathon access form). Never required.
            self.cg_headers = dict(self.headers, **{"x-cg-pro-api-key": key})
        else:
            self.cg_headers = dict(self.headers)

    def get(self, url, coingecko=False, timeout=25):
        headers = self.cg_headers if coingecko else self.headers
        for attempt in (1, 2):
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return json.loads(r.read().decode()), r.status
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt == 1:
                    time.sleep(20)  # rate limited: back off once, don't hammer
                    continue
                if coingecko and e.code in (401, 403) and "x-cg-pro-api-key" in headers:
                    # Key header rejected -> fall back to the keyless public tier.
                    headers = self.headers
                    continue
                return None, e.code
            except Exception as e:
                return {"_error": str(e)}, 0
        return None, 0

# ------------------------------------------------------------ data gathering

class TokenSnapshot:
    """All raw inputs for one token, gathered live at run time."""

    def __init__(self, mint):
        self.mint = mint
        self.symbol = "?"
        self.name = "?"
        self.ok = False            # main pair found?
        self.price_usd = None
        self.liquidity_usd = 0.0
        self.buys_1h = 0
        self.sells_1h = 0
        self.change_h1 = None
        self.change_h24 = None
        self.pair_age_min = None
        self.main_dex = None
        # CoinGecko history (None = unavailable at run time)
        self.cg_change30 = None
        self.cg_change7 = None
        self.cg_drawdown = None
        # RugCheck (None = unavailable at run time)
        self.top10_pct = None
        self.mint_authority = None     # None = revoked/none, str = still active
        self.freeze_authority = None
        self.rc_warns = 0
        self.rc_dangers = 0
        self.rc_risk_names = []

    def load_market(self, fx):
        pairs, _ = fx.get(f"https://api.dexscreener.com/tokens/v1/solana/{self.mint}")
        if not isinstance(pairs, list):
            return
        sol = [p for p in pairs if p.get("chainId") == "solana"]
        if not sol:
            return
        sol.sort(key=lambda p: (p.get("liquidity") or {}).get("usd") or 0, reverse=True)
        main = sol[0]
        base = main.get("baseToken") or {}
        self.symbol = base.get("symbol") or "?"
        self.name = base.get("name") or "?"
        self.price_usd = main.get("priceUsd")
        self.liquidity_usd = (main.get("liquidity") or {}).get("usd") or 0.0
        tx = (main.get("txns") or {}).get("h1") or {}
        self.buys_1h = tx.get("buys") or 0
        self.sells_1h = tx.get("sells") or 0
        pc = main.get("priceChange") or {}
        self.change_h1 = pc.get("h1")
        self.change_h24 = pc.get("h24")
        created = main.get("pairCreatedAt")
        if created:
            self.pair_age_min = (time.time() * 1000 - created) / 60000.0
        self.main_dex = main.get("dexId")
        self.ok = True

    def load_history(self, fx):
        url = (f"https://api.coingecko.com/api/v3/coins/solana/contract/{self.mint}"
               f"/market_chart?vs_currency=usd&days=30")
        data, st = fx.get(url, coingecko=True)
        prices = data.get("prices") if isinstance(data, dict) else None
        if not prices or len(prices) < 2:
            return
        pts = [(t, float(p)) for t, p in prices if p]
        if len(pts) < 2:
            return
        first, last = pts[0][1], pts[-1][1]
        last_ts = pts[-1][0]
        week = [p for t, p in pts if t >= last_ts - 7 * 86400 * 1000]
        high = max(p for _, p in pts)
        self.cg_change30 = (last / first - 1) * 100
        self.cg_change7 = (last / week[0] - 1) * 100 if len(week) >= 2 else None
        self.cg_drawdown = (last / high - 1) * 100

    def load_security(self, fx):
        rc, _ = fx.get(f"https://api.rugcheck.xyz/v1/tokens/{self.mint}/report")
        if not isinstance(rc, dict) or "risks" not in rc:
            return
        top = rc.get("topHolders") or []
        if top:
            self.top10_pct = sum(float(h.get("pct", 0) or 0) for h in top[:10])
        token = rc.get("token") or {}
        self.mint_authority = token.get("mintAuthority")
        self.freeze_authority = token.get("freezeAuthority")
        for r in rc.get("risks") or []:
            if r.get("level") == "danger":
                self.rc_dangers += 1
                self.rc_risk_names.append(r.get("name", "danger risk"))
            elif r.get("level") == "warn":
                self.rc_warns += 1
                self.rc_risk_names.append(r.get("name", "warning"))

# ------------------------------------------------------------------ scoring

def score_snapshot(s):
    """Fixed point table (see README). Returns (score, verdict, reasons).

    Reasons are short strings naming the rule that fired and the number
    behind it — the board shows its work, like a trader's checklist.
    """
    pts = 0
    reasons = []
    hard_avoid = False

    # Liquidity (main pair)
    liq = s.liquidity_usd
    if liq < 50_000:
        pts += 35; hard_avoid = True
        reasons.append(f"liquidity ${liq:,.0f} under the $50K floor (+35, hard gate)")
    elif liq < 150_000:
        pts += 20; reasons.append(f"thin liquidity ${liq:,.0f} (< $150K) (+20)")
    elif liq < 500_000:
        pts += 10; reasons.append(f"modest liquidity ${liq:,.0f} (< $500K) (+10)")

    # 1h order flow
    total_1h = s.buys_1h + s.sells_1h
    if total_1h >= 20:
        if s.sells_1h > 1.3 * max(s.buys_1h, 1):
            pts += 25
            reasons.append(f"sell pressure: {s.sells_1h} sells vs {s.buys_1h} buys in 1h (+25)")
        elif s.sells_1h > s.buys_1h:
            pts += 12
            reasons.append(f"sellers ahead: {s.sells_1h} sells vs {s.buys_1h} buys in 1h (+12)")
    else:
        pts += 5; reasons.append(f"thin 1h activity ({total_1h} txns — flow unreadable) (+5)")

    # 24h move: crash or parabolic
    h24, h1 = s.change_h24, s.change_h1
    if h24 is not None and h24 <= -20:
        pts += 10; reasons.append(f"24h change {h24:+.1f}% (crash) (+10)")
    elif h24 is not None and h24 <= -10:
        pts += 5; reasons.append(f"24h change {h24:+.1f}% (+5)")
    if (h24 is not None and h24 >= 200) or (h1 is not None and h1 >= 50):
        pts += 8; reasons.append(f"parabolic move (h24 {h24}%, h1 {h1}%) (+8)")

    # CoinGecko 30d momentum
    if s.cg_change30 is None:
        pts += 5; reasons.append("CoinGecko history unavailable this run (+5 for the unknown)")
    else:
        c30 = s.cg_change30
        if c30 <= -40:
            pts += 15; reasons.append(f"30d change {c30:+.1f}% (deep downtrend) (+15)")
        elif c30 <= -20:
            pts += 10; reasons.append(f"30d change {c30:+.1f}% (+10)")
        elif c30 <= -10:
            pts += 5; reasons.append(f"30d change {c30:+.1f}% (+5)")
        elif c30 >= 100:
            pts += 8; reasons.append(f"30d change {c30:+.1f}% (overheated) (+8)")
        dd = s.cg_drawdown
        if dd is not None:
            if dd <= -50:
                pts += 10; reasons.append(f"drawdown from 30d high {dd:.1f}% (+10)")
            elif dd <= -35:
                pts += 6; reasons.append(f"drawdown from 30d high {dd:.1f}% (+6)")
            elif dd <= -20:
                pts += 3; reasons.append(f"drawdown from 30d high {dd:.1f}% (+3)")

    # Holder concentration
    if s.top10_pct is not None:
        t = s.top10_pct
        if t >= 60:
            pts += 15; reasons.append(f"top-10 holders {t:.1f}% of supply (+15)")
        elif t >= 50:
            pts += 10; reasons.append(f"top-10 holders {t:.1f}% of supply (+10)")
        elif t >= 40:
            pts += 5; reasons.append(f"top-10 holders {t:.1f}% of supply (+5)")

    # Authorities still active = the issuer can still change the rules
    if s.mint_authority:
        pts += 15; reasons.append("mint authority still active (+15)")
    if s.freeze_authority:
        pts += 10; reasons.append("freeze authority still active (+10)")

    # RugCheck flagged risks
    if s.rc_dangers:
        add = min(16, 8 * s.rc_dangers)
        pts += add; reasons.append(f"{s.rc_dangers} danger-level RugCheck risk(s) (+{add})")
    if s.rc_warns:
        add = min(9, 3 * s.rc_warns)
        pts += add; reasons.append(f"{s.rc_warns} RugCheck warning(s) (+{add})")

    # Pair age
    if s.pair_age_min is not None:
        age = s.pair_age_min
        if age < 30:
            pts += 15; hard_avoid = True
            reasons.append(f"main pair only {age:.0f} min old (+15, hard gate)")
        elif age < 360:
            pts += 8; reasons.append(f"main pair {age/60:.1f} h old (< 6 h) (+8)")
        elif age < 1440:
            pts += 4; reasons.append(f"main pair {age/60:.1f} h old (< 24 h) (+4)")

    score = min(100, pts)
    if hard_avoid or score >= 45:
        verdict = "Avoid"
    elif score >= 20:
        verdict = "Caution"
    else:
        verdict = "Worth Watching"
    if not reasons:
        reasons.append("no scoring rule fired — clean snapshot")
    return score, verdict, reasons

# -------------------------------------------------------------- decision log

class DecisionLog:
    """Append-only JSON log of every run, with diffing against the last one."""

    def __init__(self, path):
        self.path = path
        self.data = {"tool": "screenline", "version": 1, "runs": []}
        if os.path.exists(path):
            try:
                with open(path) as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict) and isinstance(loaded.get("runs"), list):
                    self.data = loaded
            except (json.JSONDecodeError, OSError):
                pass  # corrupt log: start fresh rather than crash the run

    def previous(self):
        return self.data["runs"][-1] if self.data["runs"] else None

    def append(self, run_record):
        self.data["runs"].append(run_record)
        with open(self.path, "w") as f:
            json.dump(self.data, f, indent=2)

    @staticmethod
    def diff(prev_run, cur_entries):
        """Compare the previous run's entries with this run's, by mint.
        Returns a list of human-readable change lines (possibly empty)."""
        lines = []
        if prev_run is None:
            return ["First run in this decision log — no previous run to compare against."]
        prev = prev_run.get("entries", {})
        for mint, cur in cur_entries.items():
            old = prev.get(mint)
            sym = cur["symbol"]
            if old is None:
                lines.append(f"NEW: {sym} enters the board at {cur['verdict']} (score {cur['score']})")
                continue
            d = cur["score"] - old["score"]
            if old["verdict"] != cur["verdict"]:
                lines.append(
                    f"CHANGED: {sym} {old['verdict']} -> {cur['verdict']} "
                    f"(score {old['score']} -> {cur['score']}, {d:+d}) — top driver now: "
                    f"{cur['top_reasons'][0] if cur['top_reasons'] else 'n/a'}")
            elif abs(d) >= 10:
                lines.append(
                    f"SCORE MOVE: {sym} stays {cur['verdict']} but score moved "
                    f"{old['score']} -> {cur['score']} ({d:+d})")
        for mint, old in prev.items():
            if mint not in cur_entries:
                lines.append(f"DROPPED: {old['symbol']} was on the previous board "
                             f"({old['verdict']}, score {old['score']}) but is not in this watchlist")
        if not lines:
            lines.append("No verdict changes and no score moves of 10+ points since the previous run.")
        return lines

# ---------------------------------------------------------------- reporting

def fmt_usd(x):
    if x is None:
        return "-"
    x = float(x)
    if x >= 1e9: return f"${x/1e9:.2f}B"
    if x >= 1e6: return f"${x/1e6:.2f}M"
    if x >= 1e3: return f"${x/1e3:.1f}K"
    return f"${x:.2f}"

def fmt_pct(x):
    return f"{x:+.1f}%" if x is not None else "-"

def render_report(run_record, change_lines, board):
    """board: list of (snapshot, score, verdict, reasons), riskiest first."""
    now = run_record["timestamp_wib"]
    out = []
    out.append(f"# ScreenLine board — run #{run_record['run_id']}")
    out.append(f"Snapshot: {now} WIB — {len(board)} token(s), ranked riskiest first. "
               f"Scores 0-100, higher = riskier. Rules: see README 'How the scoring works'.")
    out.append("")
    out.append("| # | Token | Score | Verdict | Price | Liquidity | 1h buys/sells | 30d (CG) | Drawdown | Top-10 |")
    out.append("|---|-------|-------|---------|-------|-----------|---------------|----------|----------|--------|")
    for i, (s, score, verdict, _r) in enumerate(board, 1):
        out.append(
            f"| {i} | {s.symbol} | {score} | {verdict} | ${s.price_usd} | {fmt_usd(s.liquidity_usd)} "
            f"| {s.buys_1h}/{s.sells_1h} | {fmt_pct(s.cg_change30)} | {fmt_pct(s.cg_drawdown)} "
            f"| {('%.1f%%' % s.top10_pct) if s.top10_pct is not None else '-'} |")
    out.append("")
    out.append("## Changes since the previous run (decision log)")
    for line in change_lines:
        out.append(f"- {line}")
    out.append("")
    out.append("## Why each token scored what it scored")
    for s, score, verdict, reasons in board:
        out.append(f"### {s.symbol} — {verdict} (score {score})")
        out.append(f"Mint: `{s.mint}` — main pair on {s.main_dex or '-'}.")
        for r in reasons:
            out.append(f"- {r}")
        out.append("")
    out.append("---")
    out.append("ScreenLine is a screening tool, not investment advice. Every figure is a live "
               "snapshot pulled at run time; re-run before acting on any of it.")
    out.append("Data: pair & flow data by DexScreener; price history by the CoinGecko API; "
               "security & holder data by RugCheck.")
    return "\n".join(out) + "\n"

def render_stdout(run_record, change_lines, board):
    lines = [f"ScreenLine run #{run_record['run_id']} — {run_record['timestamp_wib']} WIB "
             f"(riskiest first)"]
    lines.append(f"{'#':>2}  {'TOKEN':<10} {'SCORE':>5}  {'VERDICT':<15} {'LIQ':>9}  1H B/S")
    for i, (s, score, verdict, _r) in enumerate(board, 1):
        lines.append(f"{i:>2}  {s.symbol:<10} {score:>5}  {verdict:<15} "
                     f"{fmt_usd(s.liquidity_usd):>9}  {s.buys_1h}/{s.sells_1h}")
    lines.append("")
    lines.append("Changes since previous run:")
    for line in change_lines:
        lines.append(f"  - {line}")
    return "\n".join(lines)

# -------------------------------------------------------------------- main

def read_watchlist(path):
    mints = []
    with open(path) as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            mints.append(line.split()[0])
    return mints

def main():
    ap = argparse.ArgumentParser(description="ScreenLine — Solana watchlist screener & decision log")
    ap.add_argument("--watchlist", required=True, help="file with one Solana mint per line")
    ap.add_argument("--log", default="decision-log.json", help="decision log JSON (default: decision-log.json)")
    ap.add_argument("--reports", default="reports", help="directory for dated Markdown reports")
    ap.add_argument("--pause", type=float, default=2.0,
                    help="seconds to pause between tokens (be polite to public APIs)")
    args = ap.parse_args()

    mints = read_watchlist(args.watchlist)
    if not mints:
        print("watchlist is empty", file=sys.stderr)
        return 2

    fx = Fetcher()
    log = DecisionLog(args.log)
    prev_run = log.previous()

    board = []
    entries = {}
    for i, mint in enumerate(mints):
        if i:
            time.sleep(args.pause)
        snap = TokenSnapshot(mint)
        snap.load_market(fx)
        if not snap.ok:
            print(f"warning: no Solana pair found for {mint} — skipped", file=sys.stderr)
            continue
        snap.load_history(fx)
        snap.load_security(fx)
        score, verdict, reasons = score_snapshot(snap)
        board.append((snap, score, verdict, reasons))
        entries[mint] = {
            "symbol": snap.symbol,
            "score": score,
            "verdict": verdict,
            "price_usd": snap.price_usd,
            "top_reasons": reasons[:3],
        }

    if not board:
        print("no token could be screened", file=sys.stderr)
        return 1

    board.sort(key=lambda t: t[1], reverse=True)  # riskiest first

    now_wib = datetime.now(WIB)
    run_record = {
        "run_id": (prev_run["run_id"] + 1) if prev_run else 1,
        "timestamp_wib": now_wib.strftime("%Y-%m-%d %H:%M"),
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entries": entries,
    }
    change_lines = DecisionLog.diff(prev_run, entries)
    log.append(run_record)

    os.makedirs(args.reports, exist_ok=True)
    report_path = os.path.join(
        args.reports, f"screen-{now_wib.strftime('%Y-%m-%d-%H%M')}-run{run_record['run_id']}.md")
    with open(report_path, "w") as f:
        f.write(render_report(run_record, change_lines, board))

    print(render_stdout(run_record, change_lines, board))
    print(f"\nreport: {report_path}\ndecision log: {args.log} (run #{run_record['run_id']} appended)")
    return 0

if __name__ == "__main__":
    sys.exit(main())

# ScreenLine — Solana Watchlist Screener & Decision Log

**A watchlist is not a snapshot problem, it's a change problem.**
ScreenLine screens a whole list of Solana tokens in one run, ranks them
on a single risk board, and — the part most screeners skip — **remembers
every run**. Each new run is diffed against the previous one, so the
first thing you read is not a table, it's what *changed*: which token's
verdict flipped, which score jumped, and which rule drove it.

Built for the **Superteam Earn × CoinGecko "Long Tail: AI Agents with
CoinGecko Data"** hackathon, **Trading & Financial Markets track**.

- **Batch by design.** One watchlist file in, one ranked board out —
  built for a trader who re-checks the same 5–50 tokens every day.
- **A decision log, not screenshots.** Every run is appended to a JSON
  log; verdict changes are flagged mechanically (`CHANGED: BONK
  Avoid -> Caution (score 62 -> 38, -24)`), with the top scoring driver
  named.
- **Read-only.** No wallet, no signing, no trading, no keys required.
  It watches markets; it never touches funds.
- **Zero dependencies.** A single Python file, standard library only.

## Quickstart

Requirements: Python 3.9+ (standard library only — nothing to install).

```bash
git clone <this-repo>
cd screenline

# the shipped sample watchlist covers BONK, WIF, JUP and POPCAT
python3 screener.py --watchlist watchlist.txt

# run it again later — the board now opens with what changed
python3 screener.py --watchlist watchlist.txt
```

Outputs per run:

- the ranked board on stdout,
- a dated Markdown report in `reports/` (`screen-YYYY-MM-DD-HHMM-runN.md`),
- a new entry appended to `decision-log.json`.

Options: `--log PATH` (decision-log location), `--reports DIR`,
`--pause SECONDS` (delay between tokens, polite to public APIs).

Optional: export `COINGECKO_API_KEY` if you have a CoinGecko Analyst
key (hackathon builders could claim a complimentary one from the access
form in the Long Tail listing). **The screener works without it** — the
key only raises CoinGecko rate limits. Never commit a real key; see
`.env.example`.

## The watchlist file

One Solana mint per line; `#` starts a comment; anything after the mint
on a line is ignored, so you can annotate:

```
DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263   # BONK
EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm   # WIF (dogwifhat)
```

Symbols are resolved live from DexScreener at run time — the comments
are only a reading aid for humans.

## How the scoring works

Every token gets a **risk score from 0 to 100 (higher = riskier)**,
built by adding points from a fixed, published table. There is no ML
and no hidden weighting: the report lists every rule that fired, with
the number behind it.

| Signal | Condition | Points |
|---|---|---|
| Main-pair liquidity | < $50K | +35 **and hard gate** |
| | $50K – $150K | +20 |
| | $150K – $500K | +10 |
| 1h order flow (≥ 20 txns) | sells > 1.3× buys | +25 |
| | sells > buys | +12 |
| 1h activity | < 20 txns in the last hour | +5 |
| 24h price change | ≤ −20% | +10 |
| | ≤ −10% | +5 |
| Parabolic move | 24h ≥ +200% or 1h ≥ +50% | +8 |
| CoinGecko 30d change | ≤ −40% | +15 |
| | ≤ −20% | +10 |
| | ≤ −10% | +5 |
| | ≥ +100% (overheated) | +8 |
| Drawdown from 30d high | ≤ −50% | +10 |
| | ≤ −35% | +6 |
| | ≤ −20% | +3 |
| CoinGecko history | unavailable this run | +5 (unknown = risk) |
| Top-10 holder share | ≥ 60% | +15 |
| | ≥ 50% | +10 |
| | ≥ 40% | +5 |
| Mint authority | still active | +15 |
| Freeze authority | still active | +10 |
| RugCheck risks | per danger-level risk | +8 (max +16) |
| | per warning | +3 (max +9) |
| Main-pair age | < 30 min | +15 **and hard gate** |
| | < 6 h | +8 |
| | < 24 h | +4 |

Scores are capped at 100. Verdicts:

- **Avoid** — score ≥ 45, or a hard gate fired (liquidity under $50K,
  or a main pair younger than 30 minutes)
- **Caution** — score 20–44
- **Worth Watching** — score ≤ 19

The board is printed **riskiest first**: rank #1 is the token the rules
are most worried about right now, not a "top pick".

### Why a score, not just flags?

Flags tell you *whether* to worry; a score tells you *how much, and
compared to what*. On a 20-token watchlist, "three tokens are Caution"
is not actionable — "WIF jumped 24 points since yesterday because 1h
sell pressure took over" is. The score is what makes the decision log's
diffing possible.

## The decision log

`decision-log.json` is an append-only record of every run:

```json
{
  "tool": "screenline",
  "version": 1,
  "runs": [
    {
      "run_id": 1,
      "timestamp_wib": "2026-12-09 19:15",
      "timestamp_utc": "2026-12-09T12:15:00Z",
      "entries": {
        "<mint>": {
          "symbol": "BONK",
          "score": 31,
          "verdict": "Caution",
          "price_usd": "0.000001871",
          "top_reasons": ["modest liquidity $183,861 (< $500K) (+10)", "..."]
        }
      }
    }
  ]
}
```

On every run after the first, the new board is diffed against the
previous run and the report's **"Changes since the previous run"**
section leads with:

- `CHANGED:` — verdict flipped, with old/new score and the top driver
- `SCORE MOVE:` — same verdict, but the score moved ≥ 10 points
- `NEW:` / `DROPPED:` — tokens entering or leaving the watchlist

If nothing qualifies, the section says so plainly. Sample reports and
the sample log from real runs are in [`samples/`](samples/).

## How CoinGecko API is used

CoinGecko is ScreenLine's **momentum layer** — the difference between
"the price right now" and "the trend a trader is actually exposed to".

- **Endpoint:** `GET /api/v3/coins/solana/contract/{mint}/market_chart?vs_currency=usd&days=30`,
  called once per token per run — hourly price points for 30 days.
- **What the screener computes from it:** 30-day % change, 7-day %
  change, and drawdown from the 30-day high. The 30d change and the
  drawdown feed the scoring table directly (up to 25 of the 100
  points), so CoinGecko data can move a token across a verdict band on
  its own.
- **Key handling:** no key required — the public endpoint is the
  default. If `COINGECKO_API_KEY` is set, it is sent as the
  `x-cg-pro-api-key` header (Analyst plan = higher limits); if that
  header is rejected (401/403), the screener retries keyless. On
  HTTP 429 it backs off once instead of hammering.
- **Failure behaviour:** if history is unavailable for a token, the
  screener does not guess — it scores +5 for the unknown and says so in
  the reasons.
- **Attribution:** every report ends with "price history by the
  CoinGecko API".

## How Solana is used

Solana is the market this tool watches; everything is addressed by
Solana mint:

- **Input:** a watchlist of Solana mint addresses (SPL tokens).
- **DexScreener (Solana pairs):** each mint's pairs are filtered to
  `chainId == "solana"`; the deepest-liquidity pair is the main pair
  and supplies price, liquidity, 1h buy/sell counts, price changes and
  pair age.
- **RugCheck (Solana token report):** mint and freeze authority status,
  top-10 holder concentration, and warn/danger risk flags for that
  mint.
- **Deliberately not used:** no wallet connection, no transaction
  signing, no swaps, no order placement. A screener's job is to rank
  and to remember — execution stays with the human.

## What a real board looked like

First live board, 9 Dec 2026, 19:15 WIB (full report in
[`samples/`](samples/)):

| # | Token | Score | Verdict | Why it ranked there |
|---|-------|-------|---------|---------------------|
| 1 | JUP | 61 | Avoid | top-10 holders 64.7% (+15), 1h sell pressure 145 vs 107 (+25), modest main-pair liquidity |
| 2 | WIF | 43 | Caution | 1h sell pressure 54 sells vs 5 buys (+25), 30d −28.0% (+10) |
| 3 | POPCAT | 43 | Caution | 1h sell pressure 26 vs 7 (+25), 30d −28.4% (+10) |
| 4 | BONK | 31 | Caution | 30d −31.1% (+10), modest liquidity $183.9K (+10) |

Note what the board is for: JUP — a large, legitimate token — ranks
riskiest *on this snapshot* because the rules react to what the data
says this hour (holder concentration as reported by RugCheck, plus
live sell pressure), and every point is itemised so a human can
disagree with knowledge, not vibes.

## What was built from 1 Dec onwards

The whole tool was built inside the hackathon window:

- **9 Dec 2026 — v1.0:** watchlist loader, the three-source data layer
  (DexScreener pairs/flow, CoinGecko 30d history, RugCheck security),
  the published point-table scoring engine, the ranked board + Markdown
  report, and the persistent decision log with run-to-run diffing.
  First live boards the same evening: two real runs four minutes
  apart, with the log flagging a score move on JUP (61 -> 48) when its
  1h sell pressure cooled under the scoring threshold — see
  [`samples/`](samples/).

## Honest limitations

- Holder concentration is RugCheck's top-10 figure as reported; for
  some tokens it includes vesting, lock or treasury wallets. The board
  prints the number and its source; it does not silently "correct" it.
- The 1h flow window is short by design — it catches pressure early
  and can also cry wolf in a quiet hour. That is exactly why the
  decision log exists: one run is a snapshot, the log is the story.
- Scores are comparable *within* a run and across runs of the same
  rules version. If the point table ever changes, old log entries stay
  as they were scored at the time.
- This is a screening tool, not investment advice and not a trading
  signal. It ranks risk factors; it does not predict prices.

## License

MIT — see [`LICENSE`](LICENSE).

_Data: pair & flow data by DexScreener; price history by the
[CoinGecko API](https://www.coingecko.com/en/api); security & holder
data by RugCheck._

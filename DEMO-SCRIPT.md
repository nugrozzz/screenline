# Demo Video Script — ScreenLine Watchlist Screener & Decision Log

**Target length: ≤ 3:00.** Format: screen recording of a terminal (OBS /
built-in recorder) + voiceover or captions. Also works as a rendered
terminal-style video: type the commands, let the real output appear.
Narration below is written to be spoken at a natural pace (~130 wpm);
total ≈ 340 words ≈ 2:40.

Setup before recording: terminal at a readable font size (16–18pt),
project folder open, and — important — **run the screener once
off-camera a few minutes before you record**, so the decision log has
a previous run and the recorded run can diff against it.

**Standing rule for every number in this script:** the figures quoted
below are from the real test runs of 9 Dec 2026 (19:15 and 19:19 WIB).
Markets move. At recording time, **read the numbers that are actually
on your screen**, not the ones printed here — and if your recorded run
flags a verdict `CHANGED:` line instead of a `SCORE MOVE:`, narrate
that; it's the same feature firing harder.

---

## Shot list + narration

### 0:00–0:25 — The problem (title card or terminal, idle)
**On screen:** Title: "ScreenLine — Watchlist Screener & Decision Log".
Then the watchlist file, four mints, plain and boring.
**Narration:**
> "If you watch Solana tokens, you don't have a research problem. You
> have a repetition problem. The same list, checked again and again —
> and what you actually need to know is never the numbers. It's what
> changed since last time. That's what I built."

### 0:25–1:05 — Run #1: the whole watchlist at once
**On screen:** Terminal. Type and run:
`python3 screener.py --watchlist watchlist.txt`
Let the board print. Pause on the ranked table.
**Narration:**
> "One command screens the whole watchlist. Every token gets a risk
> score out of a hundred — higher means riskier — from a fixed,
> published point table: liquidity, one-hour buy and sell flow,
> thirty days of CoinGecko price history, holder concentration,
> authority flags. Tonight the board is topped by JUP at sixty-one:
> Avoid. Not because anyone said so — because its top ten holders sit
> at sixty-five percent and sellers ran the last hour. Every point is
> itemised in the report, so you can disagree with the machine and
> know exactly where."

*(Adapt to your run: name your actual #1 token, its score and its top
two scoring reasons, read off the report.)*

### 1:05–1:45 — The decision log: run it again
**On screen:** Wait a beat (or cut), then run the same command again:
`python3 screener.py --watchlist watchlist.txt`
This time, highlight the **"Changes since previous run"** section.
**Narration:**
> "Here's the part a normal screener can't do. Every run is appended
> to a decision log — and the next run diffs itself against it. Four
> minutes later, no verdict has flipped yet, but look: JUP's score
> dropped from sixty-one to forty-eight. The log flags it
> automatically, and the report shows why — the one-hour sell
> pressure cooled from a hundred forty-five sells to a hundred
> thirty-three, under the scoring threshold. When a verdict does
> flip, the same section leads with it: changed, old verdict, new
> verdict, and the rule that drove it."

*(In the 9 Dec test runs the flagged change was a SCORE MOVE on JUP,
61 -> 48, verdict unchanged at Avoid. If your recording run shows
`CHANGED:` for any token, lead with that instead — it's the stronger
version of the same moment. If it shows "no verdict changes", say
exactly that and point at the JUP-style score move or the log file
itself: the mechanism is the feature.)*

### 1:45–2:25 — How it works (three sources, one log)
**On screen:** README sections "How the scoring works", "How
CoinGecko API is used" and "How Solana is used" — or the
`decision-log.json` file opened briefly.
**Narration:**
> "Under the hood: DexScreener supplies the Solana pair data and the
> live order flow. The CoinGecko API supplies thirty days of price
> history per token — the momentum layer, worth up to twenty-five of
> the hundred points. RugCheck reads the chain for mint and freeze
> authority and holder concentration. One Python file, standard
> library only, read-only by design: no wallet, no signing, no
> trading. It ranks risk and it remembers — execution stays with the
> human."

### 2:25–2:50 — Close
**On screen:** The two dated reports side by side, or the README top
with the repo link.
**Narration:**
> "ScreenLine: screen the whole list, rank the risk, and never ask
> 'what changed?' again — the log already knows. The code, the point
> table, and real sample boards with their decision log are in the
> repo. Run it on your own watchlist and check my numbers. Thanks
> for watching."

---

## Recording notes

- **Pre-run once off-camera** (see setup) — without a previous run in
  the log, shot 3 has nothing to diff against and the headline feature
  doesn't appear.
- The gap between the two recorded runs can be a few minutes; the 1h
  flow window moves fast enough that score moves are common. A full
  verdict flip is a bonus, not a requirement — the script above is
  written around the score move the test runs actually produced.
- **Read the numbers on your screen.** The script's figures are from
  the 9 Dec test runs and will have moved by recording time.
- Keep the ranked table and the Changes section on screen for at least
  4–5 seconds each so judges can pause and read.
- Captions on (auto-captions are fine) — several judges watch muted.
- Upload unlisted/public to YouTube, Loom or X; the link must be
  viewable by anyone with the link.

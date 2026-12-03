# CLAUDE.md

Guidance for Claude Code working in this repo. Read `docs/PROJECT_CONTEXT.md` first for
a fast orient, then `docs/PLAN.md`, `docs/DATA_MODULE.md`, `docs/PROMPT_LIBRARY.md`, and
`docs/EVENTS_FEATURE.md` for full detail — this file is the quick operating brief.

## What we're building
A public (no-login) finance site: compare stocks, finance news, favorite tickers with
a price line chart, and a curated copy-only prompt library. See `docs/PLAN.md`.

## Stack (decided — do not re-litigate without being asked)
- Frontend: **vanilla HTML/CSS/JS** (no framework — owner does not write React)
- Charts: **TradingView Lightweight Charts** (plain JS; drawing only, no fetching)
- Backend: **Python + FastAPI**
- Hosting: **Render** (free tier)
- Data: **Finnhub free tier** (60 calls/min) via `finnhub-python` for US-listed
  tickers · **yfinance 1.4.1** for candles (all symbols) plus quote/profile/fundamentals/news
  for non-US/suffixed symbols (e.g. `NOKIA.HE`) — all yfinance calls go through a shared
  **curl_cffi** Chrome-impersonation session (`_yf_session` in `data.py`) to reduce
  datacenter-IP blocking on Render — see Gotchas
- Favorites: **browser localStorage** (no accounts, no DB in v1)
- Prompt library: **static JSON** in repo, read-only
- LLM: **none in v1** (v2 = user's own API key, browser-side only)

## Hard rules
- **Only the data module talks to external data providers.** Everything else goes
  through it. Providers: Finnhub (quote, news, fundamentals, profile for US-listed
  tickers) + yfinance (candles for all symbols; also quote, news, fundamentals,
  profile for non-US/suffixed symbols like `NOKIA.HE`, since Finnhub's free tier has
  zero coverage outside US exchanges — see Gotchas). Routing is decided per-symbol in
  `data.py` (`_is_yfinance_routed`, `SYMBOL_ALIASES`); successful response shapes never
  reveal which provider served them — only a `502` error's `detail` names the real
  provider (e.g. `"Quote fetch failed (yfinance)"`), to make outages diagnosable.
- **Cache every provider call** with the TTL from `docs/DATA_MODULE.md`. Finnhub is
  60/min free tier — caching is not optional. Same discipline applies to yfinance.
  All data endpoints are also rate-limited via **slowapi** (candles: 20/min;
  quote/fundamentals/profile/news: 60/min) to protect the unofficial yfinance
  scraping from symbol-enumeration abuse that per-symbol caching cannot block.
- **Reshape all provider responses** into the clean output shapes in `docs/DATA_MODULE.md`.
  The frontend must never see Finnhub's raw/terse fields or yfinance DataFrames.
- **Charts show completed daily closes (through yesterday).** Live price goes in the
  watchlist display, not the chart.
- **Prompt library is standalone** — it must not depend on the data layer in v1.
- **No accounts, no database, no server-side LLM calls in v1.**
- Keep v1 from blocking any v2 item (own-key prompt running, FMP fundamentals,
  real accounts). Don't paint us into a corner.

## Current state

**v1 complete and hardened, plus non-US ticker support (Step 7).** v2 not started.
The build log lives in `README.md` § Current status — don't duplicate it here; update
that file when steps land. This section only flags what's in flight or just-changed.

- Compare and News pages render **watchlist quick-chips** (from `ff_watchlist_v1`
  localStorage) that fill the ticker inputs on click — see `compare.js`/`news.js`.
- **Events Feed** (`routines/events-feed.md`) is a separate, out-of-band content
  routine — it web-searches for material M&A/partnership/capital-allocation news and
  writes `static/events.json` + `static/digest.json`. It does not call Finnhub or
  yfinance and is not invoked by the running app, so it doesn't fall under the "only
  the data module talks to providers" hard rule. Schema contract lives in
  `docs/EVENTS_FEATURE.md` (wins over the routine prompt if they disagree).
  The routine only opens a PR. `.github/workflows/events-automerge.yml` runs
  `scripts/validate_events.py` and squash-merges it if it touches nothing but
  the two JSON files.
  **`static/events.html` + `static/events.js`** render both files — fetched directly
  as static JSON via `apiGet()` (no API endpoint, no `data.py` involvement). Digest
  (`whatChanged` + `themes`) renders above the deal list; each deal card shows its
  full `phases` history plus `currentStatus`. Linked from the nav on every page.

## Frontend conventions
- **`static/format.js` is the shared helper module** — loaded via `<script src="/format.js">`
  before each page's own script (in every `*.html`). Cross-page helpers live there:
  `apiGet`, `escapeHtml`, `safeUrl`, currency formatting. Don't duplicate them per page.
- **The frontend renders via innerHTML template strings**, so any provider- or
  JSON-sourced string must be wrapped in `escapeHtml()` (and URLs in `safeUrl()`)
  before interpolation — see `news.js`/`compare.js`/`prompts.js`. (XSS hardening.)

## Next steps (v2 — not started)
v1 is complete and hardened. v2 is designed-for but not built — see `docs/PLAN.md`
§ Versioning for full rationale:
- "Run this prompt for me" using the user's own API key (browser-side only)
- Auto-fill prompts with live fetched data
- Deeper fundamentals (possibly add FMP as a second provider)
- Real accounts for syncing favorites across devices

## Gotchas
- **Every `@limiter.limit` endpoint must keep `request: Request` in its signature**
  even though the body never uses it — slowapi requires it. The IDE
  "request is not accessed" hint is expected; do not remove the param.
- **Candles use yfinance — do not "fix" this.** Finnhub's free tier returns 403 for
  `stock/candle` on US equities; this is permanent. yfinance is the deliberate fallback
  for candles only. If it breaks, `get_candles` returns an **empty series** (`{"series": []}`)
  rather than raising — it serves stale cache first if present, else the empty series.
  This is the documented exception: quote/fundamentals/profile/news still raise via
  `_stale_or_raise`. Fix a real outage by paying for Finnhub candles or finding a new
  free source. Candles are cached for **24 hours** (completed daily closes are final and
  never change, so 24h is safe). The `/candles/{symbol}` endpoint is also rate-limited
  at **20/min** per IP via slowapi.
- **yfinance datacenter-IP blocking.** Yahoo rate-limits/blocks Render's datacenter IP.
  All yfinance calls share a module-level **curl_cffi** Chrome-impersonation session
  (`_yf_session` in `data.py`). This **reduces but does not eliminate** blocking — if
  Yahoo still refuses Render's IP, charts degrade to empty and yfinance-routed quotes
  serve stale cache. The standing fallback remains paid Finnhub candles or another
  provider. `get_candles` also skips any `NaN` close (Yahoo sometimes returns one for
  the most recent bar; `NaN` serializes to invalid JSON and would blank the chart).
- `company_news` takes a date range; pass ~last 7 days, not a huge window.
- **`profile.marketCap` is raw units in the instrument's native currency**, for both
  providers. Finnhub's `marketCapitalization` (millions of USD) is multiplied by
  `1_000_000` in `get_profile` to match yfinance's raw-unit convention. AAPL ≈
  `4.34e12` → $4.34T. Always check `profile.currency` (`"USD"`, `"EUR"`, ...) before
  formatting — see `fmt()` in `static/compare.js` and `formatPrice()` in
  `static/format.js` for the working tiered/currency-aware conversion.
- **Non-US symbols**: a bare symbol like `NOKIA` is mapped to `NOKIA.HE` via
  `SYMBOL_ALIASES` in `data.py` (`_normalize_symbol`) before any provider call.
  Symbols already containing `.` pass through unchanged. Any normalized symbol
  containing `.` is routed to yfinance for quote/profile/fundamentals/news
  (`_is_yfinance_routed`) — Finnhub's free tier 403s on these. Add new tickers to
  `SYMBOL_ALIASES` as needed; it's a flat dict, no schema migration.
- **yfinance fundamentals need unit reconciliation** (see `_fetch_fundamentals_yf` in
  `data.py`): growth/margin/ROE come back as decimal fractions (×100 to match
  Finnhub's percent convention), and `debtToEquity` comes back as a percent-like
  number (÷100 to match Finnhub's plain-ratio convention).
- In-process dict cache is fine for v1 (vanishes on restart). Redis only if we ever
  run multiple instances. It's also **bounded**: `_store` evicts the oldest entries
  (by timestamp) once the dict exceeds 500 keys, down to ~400 — ticker symbols are
  public/unauthenticated input, so the key space is otherwise unbounded.
- **Every public `get_*` in `data.py` validates the symbol first** via
  `_validate_symbol`: uppercase, then must match `^[A-Z0-9.^-]{1,10}$`. A malformed
  symbol raises `ValueError` before any cache lookup or provider call; `main.py`
  catches that separately and returns `422 "Invalid ticker symbol"` (distinct from
  the `502` used for actual provider failures).
- **`profile.sector` is present only for yfinance-routed (non-US) profiles** —
  Finnhub's free profile has no separate sector field, so the Finnhub path omits
  `sector` entirely rather than duplicating `industry` under it. `static/compare.js`
  falls back to `industry` when `sector` is absent.
- Secrets: the Finnhub API key is an env var on Render. Never commit it.

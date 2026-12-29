# Adapters

An **adapter** is one outside party's whole presence in kanso. There are two kinds and the
rules are the same for both. A **data adapter** offers datasets, the credential names it
needs, the loaders that fetch through it and the provider that resolves its instruments. A
**broker adapter** declares the venue model of the venues it serves — the account type, the
currency and the costs research is measured under — and its package may carry that party's
public reference and history as a data adapter. kanso places no order, so no broker adapter
holds an execution client, a live feed or an account's credential. Either is the only way the
rest of kanso reaches that party; a data adapter is the same interface whether this package
ships it or you write it in `kanso_ext/`, and a broker adapter ships with kanso.

Two rules hold for every adapter and are worth stating before any particular one.

**The core knows no vendor and no broker.** No module outside an adapter's own package names
one, no framework behaviour requires one, and the whole test suite, `kanso doctor` and the
demo are green with every credential unset. Adapters are discovered from their adapter
directory rather than listed anywhere, so nothing in kanso has to be edited when one lands.
The single exemption is the rendered `kanso.toml`, which names a broker under
`[research] broker` as the operator's default; the core itself defaults it to nothing, and a
workspace naming a broker it has no adapter for falls back to the shipped venue defaults
rather than to a refusal.

**An adapter is enabled by its credentials, never by installation.** There are no extras to
install and no switch to flip. A registered adapter with nothing set is the ordinary state
of a fresh workspace: `kanso data adapters` lists it, says which variables it would need
and where each resolves from, and reaches nothing to say so. A source that needs no credential
is enabled by its `[adapters.<id>]` table instead, and asked for nothing without one.

## What a command tells you

| command | what it answers |
|---|---|
| `kanso data adapters` | what is registered: id, kind, capabilities, quota, loader ids, and per credential the name and where it resolves from — never a value. No network I/O |
| `kanso data adapters --check` | what your key *actually reaches*: one authenticated lookup first, then one entitlement probe per dataset and one history-floor measurement per entitled price series. It reports the number of requests it made, and exits 2 if a configured key does not authenticate |
| `kanso doctor` | the same registration facts, graded. Green whether or not an adapter is configured |
| `kanso doctor --check-adapters` | the same probe, graded. A dataset your plan excludes is reported and never graded down — it is a subscription, not a fault in the workspace; a credential that does not authenticate fails. No broker's account is read: kanso places no order |

`--check` asks a different question from the plain command, and the difference is the whole
design. What an adapter *offers* is a constant. What your key *reaches* — whether a dataset
is included, and how far back it goes — is a fact about a subscription on a day, so it is
measured every time rather than declared once. A constant would eventually tell you that
you are not entitled to something you pay for, which is the most expensive wrong answer an
adapter can give.

## Entitlement and the history floor are two different answers

A vendor may state several quite different conditions with one sentence: *this dataset is
not in your plan*, *this range is older than your plan's window*, *this ticker carries the
wrong market prefix*, *this key shape is not one we recognise*. kanso never reads that
sentence. It reduces the wire to a signal — rows, no rows, refused, rejected — and then
establishes meaning by asking a second question whose answer separates the cases:

- a **recent** window, where a plan's rolling history window cannot be the reason;
- a **control** endpoint that is not gated the same way, which says whether the vendor
  recognises the key at all;
- the **same question asked as widely as the endpoint admits**, where the recent window
  came back empty. For a listing that is the request with its dates taken off; for a price
  series the range is part of the address and cannot be taken off, so the widest form is
  the whole of history.

**A refusal is evidence about the plan; an empty page is evidence about the window.** The
two are never read as the same thing. A refusal at a recent date cannot be about the range,
so it is about the plan unless the vendor does not carry the key at all. An empty page is
about the fortnight it was asked over and nothing else — statements are quarterly and
filings episodic, so a fortnight of either holds nothing in the ordinary case — so the
question is asked again as widely as the endpoint admits. A series that answers *that* with
rows is included, whatever the fortnight held.

There is one refusal that is *not* about the plan, and it follows from the same rule. Where
a quiet fortnight is answered `200` with no rows and the whole-of-history form of the same
question is refused, what the source declined was a range starting at the epoch — below
every plan's history window. A series the plan excludes is refused at every date, this
fortnight included; this one was not, so the plan is not what refused it. It is reported
`ok` and its floor decides the range, rather than being reported as a subscription to buy.

**The control question is asked where the vendor keeps the key.** Which endpoint that is
depends on the class: an option contract is not in the generic ticker reference, which
rejects an option key outright, so asking it about one answers "unrecognised" for a
contract the vendor defines perfectly well. The result would be `malformed` reported for a
series the plan genuinely excludes — an operator sent to correct a ticker that was already
right. The same rule decides where a key is *resolved*, for the same reason.

Four outcomes come out of that, and they are reported and raised separately:

| outcome | what it means | fatal? | what to do |
|---|---|---|---|
| `not_entitled` | the plan does not include this dataset for this key | no — it ends one dataset and leaves the run alone | change the plan, or drop the series from the spec |
| `below_floor` | the source holds nothing that old | no — a backfill that reaches the floor has finished | ask for a range at or after the floor; `data backfill` clamps to it |
| `empty` | entitled, above the floor, and nothing is there | no — it ends one dataset and leaves the run alone | widen the range, or check the instrument traded over it |
| `malformed` | the request is not one the vendor honours | yes — every request of that shape fails the same way | fix the key or the prefix its class carries |

The three non-fatal ones are the three that are true of one series and say nothing about
the next, so a walk over a universe skips that series and keeps going. Only `malformed` is
fatal, because it is a statement about a request *shape*: every name behind it would be
asked the same broken way.

A path the source has retired is the one `malformed` request the action in the table does
not answer. It answers HTTP 410, and no key or prefix corrects it, so the probe's detail
names the path as retired and the failure raised from it carries the upgrade to a kanso
that asks its successor instead, in the order `docs/maintainers.md` gives every upgrade.
Stop the daemon if one runs: a service with its service manager, because a restart-always
policy would start it straight back after `kanso research stop`, and a daemon started by
hand with `kanso research stop`. Upgrade: `uv tool upgrade kanso` where kanso is installed
as a tool, or `uv lock --upgrade-package kanso && uv sync` in the project that depends on
it (`uv add kanso`) — `kanso init` writes no `pyproject.toml`, and run from the workspace,
uv finds the project's there or in a directory above it. Run `kanso doctor`; then start
the daemon again, a service with its service manager and one started by hand with
`kanso research start`. It keeps the outcome and its exit code, so it is told apart by the
detail or the remedy, not by the outcome.

**Entitlement is probed at the grain the source gates on.** For most classes that is the
endpoint: one answer covers the class. For indices it is the *ticker*, because the source
gates them by the feed behind each one — one index returns bars and the next does not, on
the same endpoint over the same range. What carries from one key to the next is the *plan*
answer, and only that: `not_entitled` and `ok` are facts about a subscription, while "this
key holds nothing" and "this key does not exist" are facts about one name and are
established for every name that asks. There is no feed allowlist anywhere in kanso, because
feeds are entitled in part and a name filter silently drops keys your plan does serve.

**The floor is measured per series, not per class.** For an instrument listed after your
plan's window opens, the floor is its listing date — which is the number a backfill wants
either way. A floor records the day it was probed, because a rolling window moves it.

A floor is read off the oldest row of a whole-of-history request, or found by halving the
start date where the source refuses such a request instead of truncating it. Halving needs
a start date known to serve; where there is none — the fortnight was quiet, or the rows
carry no readable date — the floor is reported **unmeasured**, at the epoch. That clamps
nothing, which is the safe answer: the alternative is a floor of a fortnight ago on a series
with twenty years behind it, and a backfill that fetches a fortnight and reports success.

**A reference listing is asked a question it can answer** — splits, dividends, financials,
filings. Those are sparse event series, and two things follow. No floor is measured for
one: a year holding nothing is an issuer's silence, not the source's edge, and the search
that finds a floor in a continuous price series returns an arbitrary year in a sparse one.
And each is probed **market-wide and with no date window at all**, because a fortnight of a
quarterly statement holds nothing in the ordinary case and a fortnight of one issuer holds
nothing nearly always. Only a listing the source **refuses** is `not_entitled`.

## A range straddling the floor is served truncated, silently

This is one behaviour to keep in mind when reading a manifest; a delayed plan's newest day,
under the Massive adapter below, is another.

Ask for 2021 to 2026 on a series whose history begins in 2024 and the source answers **HTTP
200 with a short series beginning at its floor**, with no warning and no error. A short row
count is therefore never evidence of anything, and no probe can see it.

kanso's answer is that **coverage is what was served**. Every loader compares what arrived
against what was asked for, records the *served* span in the manifest — never the requested
one — and reports the difference as a shortfall. `kanso data show` prints the served spans
and the holes between them, snapshots are pinned by coverage, and `data backfill` clamps to
the measured floor and says that it did. A hole is a day the instrument's market opened and
nothing holds: a weekend or a holiday no source could serve is never one, read off the
market's calendar (`docs/concepts.md`, Snapshot) rather than off the range a request asked
for. Nor does the source's own answer close one — neither a request answered with nothing,
which `data show` lists inside the hole it failed to fill, nor a truncated answer, whose
missing days stay a hole until a backfill asks for them again.

So: if a load returns fewer days than the spec named, read the manifest's span. It is the
truth about what you hold.

## The Massive adapter

### Credentials

Three names, each resolved on its own, from the workspace `.env` and then the process
environment. kanso never writes one to a file and never prints a value.

| variable | what it is for |
|---|---|
| `KANSO_MASSIVE_API_KEY` | the REST API. Sent in a request header, never in a URL |
| `KANSO_MASSIVE_ACCESS_KEY_ID` | the flat-file object store's access key id |
| `KANSO_MASSIVE_SECRET_KEY` | the flat-file object store's secret |

Two of them may hold the same value under some plans. Nothing in kanso relies on that: an
operator whose plan issues distinct keys, or who rotates one, must not have to discover
that kanso assumed otherwise.

A key that expires — an option or a futures contract — is discovered from the reference
endpoints at one request each rather than hard-coded, because a stale key comes back
refused and would be reported as a plan that excludes the class. A futures key is the E-mini
S&P 500's front month on the last settled day, read off `/futures/v1/contracts`, and its
minute aggregates are probed at `/futures/v1/aggs`, where the vendor serves them; the
survey used to ask the generic ticker listing, which lists no futures contract, and
reported futures `unprobed` on a plan that serves them. Where no contract is listed to
probe with, that class is reported `unprobed`: nothing was asked, so nothing was
established, which is a fifth answer and not one of the four above.

### What it offers

| class | datasets | entitlement grain |
|---|---|---|
| stocks | reference, bars, trades, quotes, corporate actions, financials, filings | endpoint |
| options | reference, bars, trades, quotes | endpoint |
| futures | reference, bars | endpoint |
| forex | reference, bars, quotes | endpoint |
| indices | reference, bars | **ticker** |

That is the offer, not your plan. Run `kanso data adapters --check` for the second.

### What it declares to a screen

`timestamps` is `consolidated_tape`: a print's and a quote's `ts_init` is the tape's instant
(`sip_timestamp`), and a bar's is its close, on the tape's clock rather than any venue's own.
`serves` answers `bar`, `trade` and `quote` for an instrument the store defines as a US equity
— a definition of asset class equity quoted in USD — and nothing for any other, and
`spec_for` writes the request-path spec those three loaders take: `asset_class: stocks`, the
symbol, the instrument's own venue, the window and, for bars, the resolution. A screen that
fetches through it needs `KANSO_MASSIVE_API_KEY`, as any request-path load does.

### Loaders

| loader | serves | transport |
|---|---|---|
| `massive_bars` | aggregate bars for any class — futures from `/futures/v1/aggs`, at sizes under a day (Futures, below) | REST |
| `massive_trades` | trade prints | REST |
| `massive_print_terms` | each print's exchange and condition codes, and whether they make it lit, as `print_terms` | REST |
| `massive_quotes` | top-of-book quotes | REST |
| `massive_bulk` | `1d` and `1m` bars for the classes the object store lays out | flat files over a signed object store |
| `massive_corporate_actions` | splits and dividends, as `CorporateAction` | REST |
| `massive_financials` | periodic statements, as the `financial_statement` type (usable in a hypothesis's `data_requirements`) | REST |

A quote's `bid_size` and `ask_size` are counts of **shares**, kept as served. The vendor's
reference material describes them as round lots; measured on 2026-10-20 — 843 rows of
`/v3/quotes/SPY` over two seconds of 2024-06-12 reading 100, 200, 300 … 2,500, and the same
instant in the `us_stocks_sip/quotes_v1` flat file carrying the same 400 and 200 — they are
shares on both transports, and the loader multiplies nothing. The displayed size a taker
fills against under `print_through`, and a book's touch budget, read that unit.

`massive_trades`, `massive_print_terms` and `massive_quotes` declare `chunk_days` 1: a liquid
name's day is millions of ticks — 3.4 million TQQQ quotes and 1.4 million NVDA prints on
2026-09-14 — so every load,
backfill and screen fetch writes one dataset a day as the pages stream in, and a walk that
fails loses that day and no other. A day costs its pages: the source serves 50,000 ticks a
page in a few seconds, every page of a walk at the size its first page asked for, and a
chunk is asked its own days of tape and the overnight tape after them, to 08:00 UTC — a
tick made before midnight and published within those hours is kept by the day it was made,
and over 32 tape days measured on 2026-10-15 none was published later. One session of XLE
quotes (2026-10-06, 587,623 points) walks 12 pages and loaded in 32–40 s on 2026-10-15;
asked a day either side, as it was until then, it walked 43 pages and three sessions of
tape and loaded in 97–105 s.

The bulk path is worth reaching for over long history where the store carries the class:
whether it does is a fact about the store's *layout*, never about a plan, and whether your
key can read it is measured with a one-byte ranged GET rather than by dragging a
multi-gigabyte day across to find out. Only a read proves entitlement there — the listing
is not scoped by product, so a prefix can list a decade cleanly and refuse every object in
it. Nothing chooses for you: the ids never collide, so a spec picks a transport by naming
one, and `data sync` continues a series over whichever transport wrote its newest dataset.

A `massive_bulk` spec names no session and no zone. The file's `window_start` and the API's
`t` are the same instant in different units — nanoseconds in the file, milliseconds over
the API — and that instant is the start of the vendor's calendar day, not the session's
open. A bar closes one resolution after its window opens on both transports, so there is
nothing about a session left for you to declare, and a daily bar's `ts_event` falls on the
UTC day after the one its window opened in. `start` and `end` are UTC days of `ts_event`
here as everywhere, so one range means the same days whichever transport serves it — which
is what lets a `backfill` over the bulk path and a `sync` over the request path extend one
series rather than interleave two conventions in it. The day's anchor has been measured for US
stocks and stock options. A stock's day opened at midnight New York, 05:00Z in winter and 04:00Z
in summer, up to trade date 2026-12-04, and from 2026-12-07 it opens at 21:00 New York the
evening before, when the night session does: measured on 2026-12-22 over the request path, SOXL's
bar of Monday 2026-12-07 opened at 02:00Z that day. kanso therefore stamps a stock's daily bar at
the New York midnight after its date up to 2026-12-04, and at 21:00 New York on its own date from
2026-12-07, which are the UTC day after it alike. An option's day still opened at midnight New
York on 2026-12-21. A daily bar of any other class is stamped by the same rule, one resolution
after whatever instant the vendor wrote, and that class's anchor has not been measured.

A stock's daily bar mixes two days. Its open, high, low and close are the regular session's; its
volume is the whole trade date's, pre-market, post-market and night among it. Over SOXL's 25
trade dates from 2026-11-16 to 2026-12-21 the one-minute bars of a date went below its daily low
on 14 and above its daily high on 16, by more than half a cent, before the night session began as
after it. So a daily bar cannot say whether an order resting outside regular hours would have
filled: load the minutes for that.

Two things do *not* follow from that, and both are yours to keep straight.

- **Prices.** Flat-file objects are unadjusted, so every `massive_bulk` dataset is
  `adjusted: false`. The catalog files an adjusted and an unadjusted series of the same
  bars in one place, so filling history over the bulk path and extending it with an
  `adjusted: true` request-path spec joins two price bases into one series with nothing
  marking the seam. Use the same basis on both, or keep them in separate workspaces.
- **Availability.** `publication` and `publication_rule` mean the same thing in both specs
  and are read the same way, because a delayed tier is delayed whichever way the day was
  fetched. Declare them on both halves or on neither; declaring them on one is a series
  with two conventions for when its bars became known.

### A delayed plan's newest day

A plan that serves a session only once it has ended stops at the newest day it serves. Asked
for a range running past it, the source answers **HTTP 200 with a series that ends there,
marked `status: DELAYED`**, and says nothing of what it left out. A range wholly past it, one
day asked alone included, is refused, HTTP 403. The mark belongs to an answer that reaches the
plan's newest day, not to a plan. Measured with the operator's key: on 2026-12-19 at 00:20Z,
the evening of 2026-12-18 in New York, SOXL's minutes for 2026-12-17 came back `DELAYED` and
2026-12-18 was refused, even asked alone. On 2026-12-20, SOXL's minute, five-minute and hourly
bars over 2026-12-17 to 2026-12-20 came back `DELAYED`, ending with the session of
2026-12-18, while 2026-12-17 asked alone came back `OK` and 2026-12-20 asked alone was refused.

A stock's day there is its session, overnight hours first. In December it runs from the bar
opened at 02:00Z, 21:00 New York time the evening before, to the one opened at 00:59Z, 19:59.
On 2026-07-15, before the overnight session, it ran from 04:00 to 19:59 New York time. It ends
at 20:00 New York time in both seasons, so the bars closing in a session's last hour in
winter, or at its last minute in summer, close on the next UTC day. Those are the only bars a
UTC day can hold before the session it belongs to has been served. A load holds them back
until something shows that session was served: a later row in the answer, an answer not
marked `DELAYED`, or the source answering that day asked alone with nothing, as it answers a
day with no session. Failing all three, they are not written: the manifest ends the day
before, and the day held back is a shortfall that `data sync`, which goes on from the
manifest's end, asks for again. The answer reached past that day, so rows for it asked alone
mean its session was served after the answer: written alone, the evening would end the
manifest on a day whose session is missing, so it stays held, and the next load or sync
writes it with its session. Counted by the day each
bar closes, a load of SOXL's minutes for 2026-12-15 to 2026-12-18 made at that 00:20Z would
otherwise have held 2026-12-18 served on the strength of the one hour of the session of
2026-12-17 that falls on it; `data show` would have listed no gap, and no `data sync` would
have asked for the session of 2026-12-18.

**Only that hour is held, and only until the source serves the day it falls on.** A day
whose last bars closed before midnight UTC, such as an early close or a session traded only in
regular hours, is never held, and the hour after a Friday's session is kept once the source
answers for the Saturday it falls on, with nothing. Where a load's only bars are the ones held, it is
refused (exit 2) with the day to wait for. `data sync` and `data backfill` write nothing for
such a chunk, record no empty answer for it, and ask for it again on the next run.

**Measured for a stock's minutes and hours alone.** A `DELAYED` answer is written as served,
as it always was, for a daily or weekly bar, for an option, an index or a future, for a stock's
seconds, and for trades and quotes: none of their truncations has been measured, and the plan
measured refuses a stock's seconds, trades and quotes. Where such an answer stops inside a day,
that day is recorded served.

None of this is publication. `publication: delayed` says how late a point became known;
`DELAYED` says where an answer stopped, and is read whatever the spec declares.

A load also asks for nothing after the day discovery bounds a spec to: the last settled day,
moved on by the bar's size where a bar closes a day or a week after it opens. This matters
because `data sync` asks a window reaching today without discovering one. The bound is a day,
not an instant: on a plan that serves the present, a daily bar whose session has not ended, or
a weekly bar inside its week, falls within it.

### Futures

A futures contract is read through the vendor's own futures endpoints and nowhere else:
`/futures/v1/contracts` and `/futures/v1/products` define it and `/futures/v1/aggs` serves
its bars. The generic ticker reference answers a futures key with a 404 and the generic
aggregates path serves none, both measured on 2026-10-29 with the operator's key.

```yaml
loader: massive_bars
asset_class: futures
instruments: [ESH5]                # as the vendor's listing spells the contract
venue: XCME                        # the contract's trading_venue
resolution: 1m                     # under a day; 1m and 1h were measured served
start: 2025-01-02
end: 2025-03-07
price_precision: 2                 # ES trades in 0.25
```

- **The instrument id carries the vendor's spelling.** kanso asks for a contract exactly as
  its id spells it, on the reference and the aggregates paths alike, and reads no year out
  of it, because the vendor spells each contract its own way. Measured on 2026-10-29: ES's
  listing as of 2026-10-24 named its singles with one year digit, `ESZ6` to `ESH2` — March
  2030's is `ESH0` — and CL's as of 2026-10-28 named its own with one through 2029 (`CLZ9`)
  and two from 2030 (`CLF30`, `CLZ30`, `CLZ36`); `/futures/v1/aggs` served `ESZ4` the
  December 2024 E-mini's minutes, answered `ESZ24` with an empty page, and served `CLZ30`
  the December 2030 crude's under its two digits. A product's listing as of a day, such as
  `/futures/v1/contracts?product_code=CL&type=single&date=2026-10-28`, names each contract it
  lists by the ticker to write, and a key it names no contract by is refused at resolution,
  pointing there.
- **Bars are sub-day only.** A row's `window_start` is the minute's (or the hour's) start in
  nanoseconds and the bar is stamped at its close, as every bar is. The vendor's session bar
  opens the day before the session it settles and states no instant it closed at, so `1d`
  and `1w` are refused before a request is spent. Bars are built from trades: a minute with
  no trade has no bar, which in a deferred contract is most minutes.
- **The quota is the futures endpoints' own.** The source throttled past a few futures
  requests a minute (HTTP 429) where the rest of the API took 90 a second, so every request
  under `/futures/` also counts against a bucket of `futures_requests_per_minute` (3 by
  default: three at once, then one each twenty seconds), which `kanso data adapters` and
  `kanso doctor` show beside the default, `90/s; futures 3/min`. Measured on 2026-10-29, a
  load of two sessions of one contract cost four — three to establish the plan and its floor,
  and one page of up to 50,000 bars — over 61 s, and resolving a contract two or three more;
  none of the 13 futures requests that run made, resolution and the survey's included, was
  throttled. A contract whose recent fortnight holds no minute is asked the whole-history
  question twice — once with no window and once from 1970, each up to 50,000 rows — because
  the futures aggregates endpoint keeps its window in its parameters: one futures request
  more per such contract, twenty seconds at the default rate. Resolving a contract asks for
  the day's row, the week's where the day holds none, its product, and, where the row states
  no tick, the rows of its life from the day asked to its last trade — one request for each
  page of up to 1,000 of them. Measured on 2026-10-29,
  `ESZ5` as of Saturday 2021-06-12 asked five: the day (no row), the week (six), its life to
  2025-12-19 in two pages, of 1,000 rows and of 455, and its product.
- **The history floor is the contract's, inside the plan's.** A range from 1970 came back
  truncated rather than refused, from 2024-10-29 for ESZ4 and ESH5 — two years before the
  measurement, the plan's edge — and from 2025-09-10 for ESZ6, a deferred contract that traded
  nothing inside the plan before then. A load records its contract's own; the survey's
  futures line is the front month's, and says so in a note.
- **No market calendar is on file for futures.** Coverage then counts every UTC day, so a
  weekend at a chunk's edge is a hole. `data load` writes a spec's span as one dataset and
  holds none; `data backfill`, which writes thirty days at a time, can leave a Saturday
  between two of them that a snapshot refuses.

### What a bar's open and close are

Measured on 2026-10-07 over REST: the unadjusted daily and one-minute aggregates
(`/v2/aggs/ticker/{ticker}/range/1/day/…` and `…/range/1/minute/…`, `adjusted=false`)
beside `/v3/trades/{ticker}` for the same day, the listing exchange from
`/v3/reference/tickers/{ticker}` as of that day, and the condition names and update rules
from `/v3/reference/conditions` asked with `data_type=trade` — asked without it, the quote
conditions come back under the same ids (15 is *Closed*, 16 *Resume*). Seven names — AAPL,
META and AMD listed on Nasdaq, UBER, JPM, CAT and LLY on NYSE — over 2026-08-12,
2026-09-16 and 2026-09-30: twenty-one name-days. The flat-file `day_aggs_v1` objects
`massive_bulk` reads carry the same open and close as REST on all twenty-one.

- **The close is the official close.** A daily bar's `close` is the price of the listing
  exchange's print carrying condition 15, *Market Center Official Close*, on 21 of 21
  name-days.
- **The open is not the official open.** That is the listing exchange's print carrying
  condition 16, *Market Center Official Open*, at the price and size of the opening cross,
  which carries 17, *Market Center Opening Trade*, and prints less than a millisecond
  earlier on both listings; 25, *Opening Prints*, was never seen. A daily bar's `open`,
  and the 09:30 one-minute bar's, which was the same price on every name-day, is the first
  print at or after 09:30:00 New York on the tape's clock, on any venue, that none of its
  conditions excludes from the consolidated open under the reference's update rules — 21
  of 21. Condition 16 is excluded, so the official open is never the bar's open; the cross
  itself is, when it prints first. That happened on 5 of the 12 NYSE name-days — CAT on
  all three, JPM and LLY on 2026-09-30 — and on none of the 9 Nasdaq ones, where another
  venue printed within 350 ms of the bell and Nasdaq's cross 0.48 to 1.54 s after it. On
  the 16 that differ the gap runs from 0.1 bp to 34 bp, median 7: META 2026-09-30 opened
  at 730.265 against Nasdaq's 728.57 (23 bp), AAPL 2026-09-16 at 332.53 against 332.38,
  AMD 2026-09-16 at 517.39 against 517.12, and UBER 2026-09-16 at 71.32 against NYSE's
  71.08, whose cross printed 19.8 s after the bell.
- **A reopening after a halt** prints on the listing exchange under 18, *Market Center
  Reopening Trade*: on every Nasdaq-listed LULD pause sampled from Nasdaq Trader's halt
  list between 2026-06-05 and 2026-10-02 that resumed before the close, eight of them, and
  on the one NYSE-listed one, VLN on 2026-06-05. 28, *Re-Opening Prints*, was never seen,
  although the reference maps 17 and 18 to the CTA feed and 25 and 28 to the UTP feed that
  carries Nasdaq-listed names. A halt that spans the open reopens as the open, under 17
  and 16: GFR, halted at 09:18 on 2026-08-05 and resumed at 10:11.

So a bar is the wrong source for anything that needs the auction's price, such as an
opening-gap measure or a market-on-open fill, and kanso's trade points are no better:
`massive_trades` keeps neither a print's exchange nor its conditions, because a
`TradeTick` has no field for either. Both are in the vendor's `/v3/trades` rows — the official
open is the listing exchange's condition-16 print — and `massive_print_terms` keeps them, one
`print_terms` point per print `massive_trades` keeps, at its instants and under its trade id.
The close needs nothing of the kind.

Nor does `massive_trades` drop a print by its conditions: one reported late or out of sequence
is kept at the instant the tape published it, and moves the sleeve and the marks like any other.
Measured on 2026-10-09 over unfiltered tapes, all hours: 0.94 % of QQQ's prints, 0.43 % of
SPY's and 0.65 % of SMH's were published more than a second after their participant time, at a
median 11, 4.7 and 17 bp from the live level. Where its terms are held it is not lit (below), so
under the print rules it fills no resting order and moves no queue, but a print outside the
quote in force still ends it, whatever its terms (`docs/workspace.md`, `limit_fill`). Nor does
it leave out a record that amends a print rather than trading: the vendor's flat files carry a
cancel, an error or a correction (correction 10, 11 or 12) as a row of its own at the instant it
reached the tape, and `massive_trades` builds a print from every row with a positive price and
size, so the sleeve, the marks and the venue read each such record as a print — over the flat
files of 139 sessions of twenty names, 13,842 cancel and 1,804 correction records. Its terms
mark it not lit. Whether the request path serves such records was not measured.

### Which prints are lit

`massive_print_terms` reads the same `/v3/trades` rows as `massive_trades` — a second walk of
the same pages, asked with a spec that names it in place of `massive_trades` — and keeps for
each print the vendor's `exchange` and
`conditions` as served and `lit`: whether the print was an execution on an exchange's
displayed book in the regular way, which a displayed order resting at its price there could
have been part of. Under the print rules only a lit print fills a resting order or moves the
queue ahead of one (`docs/workspace.md`, `limit_fill`). A print is lit when it was not
reported to a FINRA trade reporting facility (exchange 4, or a `trf_id`); when each of its
conditions is one the vendor's reference lets set the consolidated last price, or an
indicator it gives no update rule, and none marks an auction, official open or close, cash,
next-day, prior-reference, sold-last, out-of-sequence, average-price, contingent or
stock-option print (a cross trade, which the reference lets set the last price, is not among
them); when it is not one of the vendor's correction records; when it is priced in whole
cents; and when the tape carried it within a second of the participant's own instant. The
reference is `/v3/reference/conditions?asset_class=stocks&data_type=trade` as it answered on
2026-10-28, which the suite holds. Measured on the vendor's flat files of 139
sessions of twenty names by an independent derivation of these rules, which also keeps a print
to the regular session, 18.4 % of the 992.5 million prints in the session were lit, 34.4 % of
the shares; 41.4 % of them traded off any exchange and 67.6 % were odd lots, and 16,991 prints
outside the session met every other rule. On 376 SPY prints recorded from two seconds of
2025-01-02, the loader reads 134 lit, print for print the derivation's reading of the same
prints in that day's file. A file of your own carries terms through `csv_parquet` as any
custom type: map `trade_id` to the column your trade file's `trade_id` came from, and
`exchange`, `conditions` and `lit` to yours (`docs/workspace.md`).

### Reference resolution

Set `[data] reference = "massive"` in `kanso.toml` and `kanso data instruments resolve`
resolves ids through the adapter, one authenticated lookup per key, into the catalog's
instrument store. Options and futures resolve from the reference endpoints, which carry no
history window at all — a contract that expired long before the aggregate floor still
resolves, even though its prices cannot be read.

A futures contract resolves from its own two listings, as of the date asked: a bare key the
generic reference does not carry and that is spelled as a contract code is asked of
`/futures/v1/contracts` exactly as written, then its product of `/futures/v1/products` as of
the day the contract's row describes. A day the listing holds no row of the contract on —
measured, it held none of `ESH5` on the Saturdays before 2025-03-12, nor on Friday
2025-01-10 — is answered by the contract's latest row of the week to it, and a key with no
row in that week is refused, naming the product's listing to read its spelling off, or a day
the contract was listed to resolve it as of. Each
field was read off rows measured on 2026-10-29 before it was trusted:

| field | from |
|---|---|
| venue | the contract's `trading_venue` (`XCME`) |
| tick | the contract's `trade_tick_size` (0.25 for ES, 0.01 for CL); the source states it only from 2025-03-12 (measured on ES's rows), so a contract asked as of an earlier day takes it from the earliest day of its life that states one — a tick is a term the contract was listed with. A contract no row of which states one from the day asked to its last trade is refused, naming the `manual: true` entry in `instruments.yaml` that defines it — `instrument_class: future` and its `price_increment`, `multiplier`, `lot_size`, `currency`, `underlying`, `activation_ns` and `expiration_ns` under `override`, which is every field a future needs: that is every ES contract that last traded before 2025-03-12, `ESZ4` among them, the December 2024 E-mini whose minutes the plan serves from 2024-10-29 — none of its 46 rows from then to its last trade states a tick |
| listed and expiry | the contract's `first_trade_date` and `last_trade_date`; past its last trade a contract does not resolve, whether the listing still names it, inactive — `CLX6` eight days after — or names it no more — `ESZ5` ten months after |
| underlying, currency | the contract's `product_code`, the product's `trade_currency_code` |
| multiplier | the product's `unit_of_measure_qty`, only in a unit the price was measured quoted per one of: `IPNT` (ES, 50), `BBL` (CL, 1000), `TRYOZ` (GC, 100), `EUR` (6E, 125,000). ZN states 100,000 `USD` and is quoted in points of par, a point worth 1,000, so any other unit is refused by name and the contract is yours to write as a manual entry |

The asset class stays `COMMODITY`, the convention's: the product states one (`financials`,
`equity` for ES), but the engine's class is what picks a market calendar, and none is on
file for an exchange's futures.

Nothing is completed by a guess. A missing tick size, contract size, underlying, listing
date or expiry fails *that key*, by name, rather than being filled in: a guessed activation
date lets a card trade a contract before it existed, and that error is invisible in a
result.

Write a futures contract as the vendor's listing spells it: kanso resolves a key as the
listing names it on the day asked and checks no year against it. A one-digit year repeats
every decade — as of 2026-10-24 the listing named March 2030's E-mini `ESH0` — so resolve a
contract as of a day inside its own life, where the listing names that contract under the
key; a key the listing names no contract by is refused rather than respelled.

### Publication, and one refusal worth knowing about

`ts_init` is when information became public and `ts_event` is its economic reference time.
A dataset that cannot honestly state the first is refused rather than stamped with a guess,
and that has three visible consequences here.

- **Bars, trades and quotes** are `realtime` by default, which is what a real-time
  entitlement serves. On a delayed tier, declare `publication: delayed` in the spec and
  name the `publication_rule` availability comes from; every point is then stamped from
  it. Both transports read the two fields, because the delay belongs to the plan and not
  to the way a day was fetched.
- **Corporate actions**: a spec asking for dividends *alone* is stamped at the day each was
  declared and the dataset is `realtime`. Any spec that includes **splits** has only an
  effective date to work from, which is not an announcement, so that dataset declares
  `publication: unknown` — loadable, usable for price adjustment, and refused by
  `research begin`. If a hypothesis requires `corporate_action` data, write
  `kinds: [dividend]`; the sleeve is handed each declaration in `on_data` the moment it
  was made. Such a hypothesis cannot yet be *pinned* over a real universe: a dataset is
  covered from its first declaration to its last, and an issuer that declared none over
  the range is refused as empty — measured, AAPL asked for 2006-07-03..2026-09-05 is
  covered 2012-10-25..2026-07-30, and AMZN is refused after AAPL's dataset was written.
  That dataset stays: a spec of several issuers is written one issuer at a time, so an
  issuer refused as empty stops the load with every issuer before it written, and the
  refusal names only the issuer it stopped at.
- **Financials** are `delayed` under the `fundamental` publication rule, which derives no
  lag of its own and requires the source to state the instant. They come from the three
  statements listings that replaced `/vX/reference/financials` when the source retired it
  on 2026-10-09. It now answers HTTP 410, and wherever kanso meets a 410 — the probe
  discovery runs first, a listing, a filing's lookup — it names the path as retired, with
  the upgrade that moves to its successor, rather than telling an operator to check the
  ticker. A spec names `timeframe` — `quarterly` (the default), `annual` or `ttm` — and
  may name `statements`, any of `income_statement`, `balance_sheet` and
  `cash_flow_statement`; left out, it is every statement the grain has, and a balance
  sheet has no `ttm`, so asking for one is refused. Each point is one statement for one
  period: `items` holds every figure the row carries under `<statement>.<field>`
  (`income_statement.revenue`), and `units` is empty because the source states none. A
  concept a filing did not report separately is served as `0.0`.

  Three measured facts decide when a point becomes public, and the second is the one to
  plan around:

  - The source serves each period **once, as its most recent filing stated it**, and names
    only that filing's day. A restatement has replaced the original, which is not served.
    So a period is stamped at the acceptance of that most recent filing: on 2026-10-15 the
    median AAPL quarter's income statement named a filing 398 days after the quarter ended,
    because the next year's 10-Q repeats a quarter's income and cash flow, and its balance
    sheet one 34 days after. A later load stamps a period later, as further filings repeat
    it.
  - The instant comes from the source's two filings indexes: the filings index lists the
    issuer's periodic reports on that day, and the acceptance index holds each report's
    acceptance, read as the regulator's Eastern clock it was measured serving. A row whose
    report the acceptance index holds no instant for, or does not hold, is **dropped**,
    never stamped from a date. Measured over quarterly statements since 2009, 173 of
    AAPL's 200 rows are stamped, 171 of MSFT's 203, 159 of JPM's 184, 162 of NVDA's 207
    and 165 of BRK.B's 198. Dropping is the same in every command: `data backfill` and
    `data sync` ask thirty days at a time, one quarter at most, so a window whose quarter
    is dropped is answered empty — recorded so, as any empty chunk is, except a window
    past the newest day held, which is asked again next time — and the command goes on
    to the next. A `data load` whose whole span is dropped writes nothing and is refused as
    an empty dataset.
  - An issuer outside the United States files its annual report on Form 20-F, and the
    acceptance index holds none: BABA's and SONY's, measured. A spec whose statements over
    its whole range name only 20-F reports is refused, naming the form and the range, by
    `data load`, `data backfill` and `data sync` alike. A window cannot tell that on its
    own — an issuer that filed 20-Fs and then 10-Ks and 10-Qs has windows of each — so a
    window whose statements name only 20-Fs — a sync's window past the range too — has the
    spec's whole range asked again, and only if every statement over it names one too is
    it refused; otherwise its rows are dropped like any other, and the walk goes on. A sync
    extends a series that holds a stamped row of that range, so it is refused only once the
    source has come to name a 20-F for every statement of the range, and then in the words
    a load of the spec gives. A 40-F, a Canadian issuer's annual report, was not measured,
    and a row naming one is dropped where its instant is missing, as a domestic report's is.

  Being refused or dropped is the point: the alternative is a statement that appears to
  have been public before it was filed. Fuller coverage needs every version of a figure with
  the instant of the filing that stated it, which this source does not serve.

### Configuration

`[adapters.massive]` in `kanso.toml` is validated by the adapter's own model, which
accepts these keys and no others — a key it does not know is a typo, and a typo that is
tolerated is a setting that silently does nothing. It holds no credential.

| key | default | what it does |
|---|---|---|
| `base_url` | the vendor's API host | where REST requests go |
| `requests_per_second` | `90` | the rate limit every request in a command shares |
| `futures_requests_per_minute` | `3` | the futures endpoints' own rate limit, beside the one above: a burst of this many, then one each `60 / n` seconds |
| `timeout_s` | `120` | per-request timeout; a 50,000-row page of a liquid name's quotes measured well over 30 s |

`timeout_s` bounds one asking. Inside a REST cursor walk — every loader but `massive_bulk`,
which reads the object store — a page that did not answer, whether it timed out, lost its
connection, met a server error or came back unreadable, is asked for twice more, after 2 s
and then 8 s, before the command fails with the network remedy: the cursor names the page
exactly, so asking again neither skips nor repeats a row. A throttle is never asked again,
because it says `requests_per_second` is set above what the plan serves, and neither is a
probe's single request, because a probe that cannot reach the vendor should say so.

The object store's host and bucket are not configurable: they are measured constants of the
layout, and a wrong one is a mis-signed request rather than a redirect.

## The Cboe adapter

The exchange's volatility indices, one closing value for each session a file holds: what option prices say about
how far an index will move, which no price series holds. The files are public, so the adapter
has no credential, resolves no instrument and is **enabled by its table**. A workspace that
does not name it makes no request of the exchange, and `load` refuses (exit 2) until it does:

```toml
[adapters.cboe]           # takes no key
```

**Read the exchange's terms before you add it.** The files are offered as free downloads, but
its website terms (`https://www.cboe.com/terms`) allow one copy for personal, non-commercial
use, its disclaimers forbid storing index values in a database without written permission, and
its index policies document forbids copying them by automated means and giving them to a
machine-learning model. None of the three says whether it covers these files. kanso cannot
settle that for you, so nothing is asked of the exchange until you name it, and kanso ships
none of its values: the ones in the test suite are invented.

`kanso data adapters --check` asks for the VIX file and no other, so it says whether the
exchange answers and nothing about another index. No page of the exchange was found to link the
VIX3M, VIX6M, RVX or VXSMH files, which answer at the same address as the rest, so one may go
without notice; a file that is not served stops the command (exit 1), and one whose columns
changed is refused (exit 3).

### Loader

| loader | what it writes |
|---|---|
| `cboe_index` | one dataset per index, its type `<symbol>_index`, filed under the instrument the spec names |

```yaml
loader: cboe_index
indices: [VXN, VIX]       # each becomes a type of its own: vxn_index, vix_index
instrument: SOXL          # what the values are filed under, so a hypothesis on it can read them
venue: ARCX
end: 2026-12-24           # start is optional: each index begins where it is served from
```

A point carries one number, `close`. The files' open, high and low are not read: in places
they repeat the close, so a range struck from them would be zero on days that had one.

| index | what it measures | served from |
|---|---|---|
| `VIX` | the S&P 500's expected move over 30 days | 2003-09-22 |
| `VIX9D`, `VIX3M`, `VIX6M` | the same over 9 days, 3 months and 6 months | 2013-10-01, 2009-09-18, 2013-11-27 |
| `VVIX` | the VIX's own expected move | 2012-03-14 |
| `VXN` | the Nasdaq-100's | 2009-09-14 |
| `RVX` | the Russell 2000's | 2009-09-16 |
| `VXSMH` | a semiconductor fund's (SMH) | 2025-11-03 |

**A value nobody could have read on its day is never served.** Several files begin years
before their index existed, with values the exchange calculated backwards when it launched the
index. `served from` is the first session the file holds whose value was public that day: the
file's first row, or the day the exchange began publishing the index where that is later. A
`start` before it is refused. `SKEW` is left out because the exchange has proposed to recalculate
its history.

The exchange's current documents date VIX3M, RVX and VVIX later, to 2013 and 2014, than its own
releases and pages of the time, which are what is followed here. Whether any row of those earlier
years was recalculated since is stated nowhere. Three figures quoted in 2010 and 2011 agree with
the VIX3M file; none was found to test the other two. Set `start: 2014-02-03` to leave those
years out.

**Each point is stamped at 16:30 New York, or 13:30 on an early close**, fifteen minutes after
the exchange stops calculating (thirty for `VXSMH`, which stops at 16:00), under the
`official_close` publication rule, because the value goes to the exchange's data vendors as it is
struck. The free file is posted hours later: on
2026-12-24, a 13:00 close, the VXN file was last modified at 17:31 New York and the VIX file at
21:11. So a backtest reads the evening's value from 16:30, and a forecast you run by hand has
it only once the file is posted and `data sync` has fetched it.

A row dated on a day the US equity market was closed is not read, and one past the calendar
kanso holds is refused. What a file gets wrong is served as it states it: VXN on 2010-04-27
repeats the day before's value, and VVIX the last one on thirteen sessions from 2013-05-14 to
2014-05-13. Six sessions have no row: 2013-05-13 for VVIX, and 2018-05-01, 2018-12-03,
2019-02-20, 2019-07-05 and 2020-10-16 for RVX. No command reports those, and a hypothesis that
reads the index then reads the session before's value.

A file is a whole history, so a `backfill` or a `sync` asks once per index however long the
range, and the days after a file's last row are asked for again at the next `sync`. The exchange
corrects an error it finds within two business days and reissues the file; a `sync` asks only
for days after the last one held, so a correction to a row already loaded is not seen.

### What a hypothesis reads

An index is read like any custom type (`docs/extensions.md`). A screen names it as a signal,
and a forecast in its panel:

```yaml
signals:                  # a screen's
  fear: {type: vxn_index, field: close, instrument: SOXL.ARCX}
```

```yaml
panel:                    # a forecast's
  signals: [vxn_index, vix_index]
```

Two indices are two types because a forecast reads each signal as one series.

## The Alpaca adapter

A broker this package ships, for US equities. In this kanso it is one thing: the venue model
kanso costs a backtest with when `[research] broker` is `alpaca`, so a card is measured the
way the account that would trade it is charged. kanso places no order, so the package holds
no execution client, no live feed and no credential, and no command reads an
`[adapters.alpaca]` table; one an earlier kanso's clients read is left alone rather than
called an orphan.

### The venue model it declares

For every listing venue it serves — `XNAS`, `XNYS`, `ARCX`, `XASE`, `BATS`, `IEXG` and
`OTC`, the market identifier codes of the exchanges the broker names, `NASDAQ` measured on a
live asset row and the rest its documented values — one declaration: a `margin` account in
`USD`, a `commission_bps` of zero — the broker's published US equity commission, which leaves
out the regulatory fees passed through on a sale — an `orders_per_minute` of 190 and a
`requests_per_cancel` of 2. Slippage and the spread are not declared, since the broker
publishes neither. The commission is published, not measured here.

The rate is what the client an earlier kanso shipped sent at, kept so that no card's venue
model moves. The broker publishes 200 trading API requests a minute per account on its
standard plan and 1,000 on its Elite plan, and that client held every request it sent to 190,
under the 200. A submit was one request and a modify one, and a cancel two: the `DELETE`, and
then a read of the order, since no order stream reported what the cancel came to. So a
workspace whose `[research] broker` is `alpaca` researches every card with its orders held to
those requests — a burst of 190 and then 190 a minute, a cancel two of them
(`docs/workspace.md`, `costs.orders_per_minute`) — unless it states its plan's figure. Past it
a card drops the entries and modifies no request is available to — fewer left than they cost,
an entry's list one for each of its orders, all or none, or a cancel waiting for its two or an
exit owed waiting for one — and counts them on its `commands`, running on; it owes the exits
`submit_exit` sized and defers its cancels, and while a cancel waits for its two requests, or
an owed exit for one, no entry or modify takes one that comes back; and it is refused only for
an exit kanso did not size — one the strategy built itself, or an overlay's leg or clip — sent
with no request left for it. An account on the Elite plan states

```yaml
venues:
  XNAS:
    costs: {orders_per_minute: 1000}
```

in `portfolio.yaml`, for each venue its universe lists; the cancel's two are inherited.

## The OKX adapter

A crypto exchange, for perpetual swaps. The package holds the exchange's **venue model** —
what research is costed under when `[research] broker` is `okx` — and its **public data**, a
data adapter with id `okx` that resolves a listed swap into an instrument and loads its bars,
trade prints, book archives and realised funding into the catalog, with no credential at all.
kanso places no order, so the package holds no execution client, no live feed and no
account's credential: every command works with every `OKX` and `KANSO_OKX_*` variable unset,
and none of them configures anything.

### The region is declared, never defaulted

The exchange serves accounts from regional hosts, and **a key is accepted by one host
only**. Measured on 2026-09-30 with a signed `GET /api/v5/account/config`: an Australian
retail account's key was accepted by `us.okx.com` alone, and `www.okx.com`, `my.okx.com`
and `eea.okx.com` each answered "API key doesn't exist" — a refusal that reads like a
revoked key. The public reference reads the same host, so it is declared once, for the
account the workspace's research is for. The engine's regions and the hosts it maps them to:

| `region` | REST host |
|---|---|
| `global` | `https://www.okx.com` — also the engine's default when none is stated |
| `eea` | `https://eea.okx.com` |
| `us` | `https://us.okx.com` |

So **an Australian account states `region = "us"`**. Because the engine's default is the
global host, kanso gives `region` no default: the public reference refuses to resolve or load
until the table states one. No engine region maps to `my.okx.com` or `app.okx.com`; an account
served only by one of those has no region to state. `kanso doctor` re-checks the regions and
the hosts among its engine facts.

### Configuration

`[adapters.okx]` in `kanso.toml` is validated by the adapter's own model, which accepts
these keys and no others, wherever the adapter reads it. It holds no credential.

| key | default | what it does |
|---|---|---|
| `region` | *none* | `global`, `eea` or `us`, in any case; the regional host the public reference reads |
| `rate_per_second` | `5` | the flat quota kanso's own public requests to the API share — the reference's and the public-history loaders', however many are in flight; `1` to `1000` |

Five a second is a conservative default, not a measured ceiling. Every request kanso sends to
the API names one rate-limit key, and that is what holds it to the rate: the engine's client
holds a request to its default quota only under a key the request names, and a request that
names none is held to nothing (measured on `nautilus_trader 1.231.0`; `kanso doctor`
re-checks among its engine facts that a named key is held, from every thread that sends
under it). The quota admits a burst as large as the rate and then one request every
`1/rate_per_second` seconds, however many threads send. An archive fetched from the
exchange's file host is not an API request and is not metered. One endpoint is metered on a
quota of its own as well, whatever the table's rate: the trade-archive listing, at one
request a second after a two-second pause (below).

### The public reference

`[data] reference = "okx"` resolves the exchange's perpetual swaps, by the exchange's own
`instId` with the venue appended — `BTC-USDT-SWAP.OKX`, or the bare `BTC-USDT-SWAP` — into
the engine's `CryptoPerpetual`:

```toml
[adapters.okx]
region = "us"

[data]
reference = "okx"
```

```
$ kanso data instruments resolve BTC-USDT-SWAP.OKX ETH-USDT-SWAP.OKX --as-of 2026-10-01
```

It reads one public endpoint, `GET /api/v5/public/instruments?instType=SWAP&instId=…`, one
id per request, and **sends no credential**: no key, secret or passphrase, and no header but
a `User-Agent` — the exchange's edge refuses the Python standard library's default one with
HTTP 403 `error code: 1010`. So the adapter has no variable to be enabled by; it is enabled
by its table. A workspace with no `[adapters.okx]` makes no request of the exchange — `kanso
data adapters --check` and `kanso doctor --check-adapters` pass it by as unconfigured — and
one naming `okx` as its reference with no `region` is refused before anything is sent. The
host is the one the engine maps the region to; every regional host answered the listing on
2026-09-30, and the recordings the suite replays were made on `us.okx.com`. With the table
present and a `region` stated, `--check` makes one request, the unnarrowed swap listing, and
reports how many live linear swaps it lists. It never reports the exchange as "did not
authenticate", because nothing it sends could fail to: a host that does not answer the listing
— the edge's 403, a throttle that does not lift, a gateway error, a refused connection — is
the probe's failure.
`kanso data adapters --check` stops with exit 1 and that error, and `kanso doctor
--check-adapters` grades its `adapters` check `fail` with the same message; both carry a
network remedy — re-run, lower `rate_per_second`, or check the exchange's status page. A table that states no `region` — valid, since `rate_per_second` alone is
a table — gives the reference no host, so it counts as unconfigured: both probes pass it by without a request and go on to every other adapter.

What the listing's row becomes, measured on `BTC-USDT-SWAP` and `ETH-USDT-SWAP`:

| row field | definition field | `BTC-USDT-SWAP` on 2026-10-01 |
|---|---|---|
| `ctValCcy` | `base_currency` | `BTC` |
| second half of `uly` | `quote_currency` | `USDT` |
| `settleCcy` | `settlement_currency` | `USDT` |
| `ctVal` x `ctMult` | `multiplier` — the contract's size in the base currency | `0.01` |
| `tickSz` | `price_increment`, and `price_precision` from it | `0.1` |
| `lotSz` | `size_increment` and `lot_size` | `0.01` |
| `minSz` | `min_quantity` | `0.01` |
| `listTime` | the day it listed | 2019-11-12 |

A swap's row leaves `baseCcy` and `quoteCcy` empty, which is why the currencies are read from
`ctValCcy` and `uly`. **The definition's `maker_fee` and `taker_fee` are zero, stated as zero
by the adapter:** the listing carries no rate, and the runner charges commission once, from
the venue model below; a rate on the instrument would be charged again by the simulated venue
on every fill. Each id is refused by name (exit 3), and every refusal is reported together:

- an **inverse** contract (`ctType` `inverse`, such as `BTC-USD-SWAP`, margined and settled
  in the coin) — kanso trades linear perpetuals;
- a contract whose `state` is not `live` — suspended, or not yet open;
- an id asked for as of a day before its `listTime`, which is *listed after* that day;
- an id the exchange does not list (it answers code `51001` and no rows), or one it rejects
  as malformed (HTTP 400, code `51000` — its ids are in capitals);
- an id on another venue than `OKX`.

A throttle — HTTP 429, code `50011`, `Too Many Requests`, which the listing answered on
2026-10-01 to four of five lanes asking it within one second — is asked again after 2, 4, 6
and 8 seconds, the same wait the public history takes (below). A throttle that does not lift
by the fifth attempt, any other answer that is not the API's own — a gateway error, the
edge's 403, a code `51000` under HTTP 200, which the exchange was once seen to answer
transiently for a valid id — and a request that reached no answer at all stop the command
(exit 1) rather than marking an id, because nothing about the id was established.
`rate_per_second` holds one process to its rate, and every lane is a process of its own,
which is why a research run asks the reference nothing about an instrument the store holds
(`docs/workspace.md`, `instruments.yaml`).

The listing is today's. A contract the exchange has delisted is not in it and is unknown, and
a definition resolved as of an earlier day carries the terms the exchange lists today, dated
the day it was resolved as of. The entry kanso writes records `instrument_class: swap` and
`sources: {okx: BTC-USDT-SWAP}`; an `override` you add to it is applied over what the
exchange lists. A perpetual settles and is booked in USDT, so it validates on a USDT account:
`[research] currency = "USDT"`, or `[research] broker = "okx"`, whose venue `OKX` declares
one.

### The public history

Four loaders read the exchange's public history into the catalog. They send no credential —
the same client as the reference, a `User-Agent` and nothing else, on the table's host and
quota — so, like the reference, they are enabled by `[adapters.okx]` with a `region`, and a
workspace without the table makes no request. `kanso data adapters` lists their ids under
`okx`; listing them builds none.

| loader | type | reads | horizon, measured on 2026-09-30 |
|---|---|---|---|
| `okx_bars` | `bar` | `GET /api/v5/market/history-candles` | by bar size: `1m` reached back past 2021-01-01; `1s` reached 2026-03-14 and not 2026-03-01, a window that moves with the calendar |
| `okx_trades` | `trade` | the daily trade archives `GET /api/v5/public/market-data-history?module=1` lists, fetched from the exchange's file host | `BTC-USDT-SWAP`'s reach through 2022 and none is listed for 2021; the newest UTC day served is two behind today |
| `okx_book` | `book` | the daily 400-level order-book archives `GET /api/v5/public/market-data-history?module=4` lists, fetched from the exchange's file host | `BTC-USDT-SWAP`'s first archive is of 2022-12-21 and every day is listed from 2022-12-31 (measured 2026-10-02); the archives of 2026-08-31 and 2026-09-01 were last modified 18 minutes after their day ended |
| `okx_funding` | `funding` | `GET /api/v5/public/funding-rate-history` | about three months: `BTC-USDT-SWAP`'s oldest settlement was 2026-06-29 08:00 UTC |

A spec names the exchange's swaps and a range of UTC days of `ts_event`; the venue is the
exchange's, so it states none, and an id on another venue is refused:

```yaml
loader: okx_bars
instruments: [BTC-USDT-SWAP]     # the exchange's instId, or BTC-USDT-SWAP.OKX
start: 2026-09-28
end: 2026-09-28
resolution: 1m                   # okx_bars only; the others refuse one
```

`okx_book` reads one more key, which it requires and the others refuse: `levels`, from 1 to
400, the depth of each side kept exact (`#### okx_book`).

```
$ kanso data instruments resolve BTC-USDT-SWAP.OKX --as-of 2026-09-30
$ kanso data load --loader okx_bars --spec bars.yaml
```

**Resolve first.** Prices and sizes are read at the precision of the `CryptoPerpetual` the
catalog holds for the id, so an id not yet resolved is refused (exit 2) before any request,
naming the `kanso data instruments resolve` that fixes it. The precisions are recorded in the
dataset's request parameters — `inst_id`, `price_precision`, `size_precision` and the `host`
it was read from — which is where `data sync` reads them. A served number the precision
cannot hold exactly is refused (exit 3), never rounded: a contract's tick is re-set from
time to time, and a price rounded onto today's tick is one the exchange never printed; state
the precision it had in the entry's `override` and resolve again. **Sizes are in
contracts** — the unit the definition's lot is stated in, and the one kanso's notional
`qty x px x multiplier` reads.

**A range is served in full or refused by name** (exit 3). A range reaching before an
endpoint's horizon is refused naming the horizon and the `start` to write — it is never
loaded as an empty market — and one reaching into a UTC day that has not ended is refused
naming the last day that has. `data sync`, which extends a series to today, stops where the
source stops, and the manifest records the span actually served. Every dataset is
`realtime`: a bar is public at its close, a print when it prints and a funding payment when it
settles, so `ts_init` equals `ts_event` and no publication rule is involved.

**Throttles are waited out; nothing else is.** An answer of HTTP 429, code `50011`, is asked
again after 2, 4, 6 and 8 seconds — each request on its own, so a page throttled while others
are in flight waits out its own throttle, by the same client the reference asks through —
and a fifth stops the command (exit 1), as does any other answer that is not the API's
success, with a remedy to re-run or lower `rate_per_second`.

#### `okx_bars`

A candle is `[ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm]`, `ts` the millisecond
instant it **opened**. The bar is stamped at its close, `ts + size`, as both `ts_event` and
`ts_init`; its volume is `vol`, in contracts (on `BTC-USDT-SWAP`, `vol` 1439.97 beside
`volCcy` 14.3997 BTC at a contract of 0.01 BTC); and the candle still forming — the newest
row, `confirm` `"0"` — is dropped. Rows come newest first, 300 to a page whatever `limit`
asks, and `after` and `before` are both exclusive (`after=X` answers the candles that opened
before `X`).

**A day's pages are asked for together.** Measured on 2026-09-30 against `us.okx.com`, a
page of 300 candles answered in 0.4 to 0.8 seconds, so pages asked for one after another ran
at about 1.3 requests a second: a three-month load of `5s` bars, 95 days of 58 pages, took
about 75 minutes a swap. Pages are addressed by time, so a day is cut into slices of 300
candles back from its end, each asked for within the day's own bounds, and up to
`rate_per_second` of them are in flight at once — never more than 20, the most the exchange
documents this endpoint admitting from one address in two seconds — with the table's quota
holding the rate. At the default of five a second, a day of `5s` bars is 58 requests paced
by the quota rather than by the endpoint's answer time: driven through the engine's client
against a loopback stand-in for the endpoint answering each page in 0.4 to 0.8 seconds, one
day of `5s` bars took 36.0 seconds in 59 requests one after another and 11.5 seconds in 58
together — 5.03 a second, never more than 10 in one second or 15 in two — with the same
17,280 bars; at `rate_per_second = 2` the same day took 29.0 seconds, 2.00 a second. Driven
live against `us.okx.com` on 2026-10-01, the day of 2026-09-30 of `BTC-USDT-SWAP` `5s` bars
took 25.2 and 23.0 seconds one page after another and 13.8 and 14.1 seconds together, each
wall time including about 1.5 seconds of command start-up, with the same 17,280 bars in
byte-identical parquet; its pages answered in 0.48 to 0.78 seconds. A slice whose page holds
nothing as old as the slice's first candle is walked on from the page's oldest candle, so a
day with candles missing, or a page shorter than 300, yields exactly the bars a walk one
page at a time would. The bars are yielded oldest first, one day at a time.

The sizes are the endpoint's, in the spelling whose candles open on UTC — its `6H`, `12H`,
`1D` and `1W` open on Hong Kong time, `1D` at 16:00 UTC — and any other size is refused
before a request (the endpoint itself answers code `51000`, "Parameter bar error", for `2s`,
`10s`, `4m`, `3H`, `8H`, `2W` and `1h` in lower case):

| `resolution` | `1s` `5s` `15s` `30s` | `1m` `2m` `3m` `5m` `15m` `30m` | `1h` `2h` `4h` | `6h` `12h` | `1d` | `1w` |
|---|---|---|---|---|---|---|
| asked as | the same | the same | `1H` `2H` `4H` | `6Hutc` `12Hutc` | `1Dutc` | `1Wutc` |

A day holds the bars that close in it, so a `1w` bar, which opens and closes at Monday 00:00
UTC, belongs to a Monday: a `1w` spec whose range holds no Monday yields no bar and is refused
as a series the source served no points for, although the source holds it.

The horizon is found with requests of one row: day `D` is served when a candle closing at or
before `D` 00:00 is, and when a range's first day is not, the first day that is is found by
bisection up to today — a handful of requests — and named in the refusal.

#### `okx_trades`

The REST endpoint for past prints answers 100 a request and about 80 days back, and a day of
`BTC-USDT-SWAP` was 3.56 million prints on 2026-09-28, so this loader reads the **daily archives** the
exchange publishes instead: one zip a day, listed with a URL on the exchange's file host.

- **A price may be spelled as a float's full expansion.** GRVT-USDT-SWAP's archives of
  2026-09-14..24 spell prices such as `0.16186999999999999`, the double one step below the
  tick 0.16187. A value spelled with sixteen or more significant digits and within a millionth
  of a tick of the grid is read as that tick; a price truly between two ticks is refused, naming
  the row.
- **An archive's day is the exchange's, UTC+8.** The archive named `2023-01-01` holds the
  prints from 2022-12-31 15:59:41 UTC to 2023-01-01 15:59:51 UTC, and consecutive archives
  continue each other's trade ids. So a UTC day `D` is served by two archives, `D`'s and
  `D+1`'s, and only when both are listed — a day with one of them would be a third short. A
  range with a day that is not is refused naming the days and the archives they need. The
  archive is not listed as its day ends, and when it is was not measured: the archive of
  2026-09-30, whose day ended at 16:00 UTC, was still unlisted at 16:01, 16:52 and 17:03 UTC
  that day, when the newest listed was 2026-09-29's, so the last UTC day served was
  2026-09-28.
- **The file.** One CSV, oldest print first, read by column name: the header was
  `instrument_name,trade_id,side,price,size,created_time` through 2023 and gained `source` by
  2026. `size` is in contracts — on `USDC-USDT-SWAP`, a contract of 10 USDC, trade 3031605
  reads `9.0` in the archive and `sz` 9 from the REST endpoint — `side` is the taker's, and
  `created_time` the print's millisecond instant. A print becomes a `TradeTick` with the
  exchange's trade id, the taker's side as its aggressor, and `ts_event` = `ts_init` = the
  instant it printed. Every print is kept, whatever its `source`.
- **The listing** answers at most ten days a request (HTTP 400, code `50076`, for eleven)
  and throttles hard: it answered 429 to every second request sent half a second apart, to
  three of eight sent a second apart, and to none of six sent two seconds apart. So every
  listing request is sent after a pause of two seconds, on top of its own quota of one
  request a second — the slowest the engine's quota states, and a quota that admits a burst
  as large as its rate — and a 429 it draws all the same is waited out.
- **The archives are kept** in the catalog's adapter cache, `catalog/.cache/okx/trades/`,
  because a day reads two of them and a backfill reads each twice; each is written only once
  it has arrived whole and passes the zip's own CRC. They are public and re-fetchable, so
  deleting the directory costs a download and nothing else. A `BTC-USDT-SWAP` archive was 6
  to 18 MB a day in late September 2026 and about 1 MB in January 2023.

**A dataset holds one day.** `okx_trades` declares `chunk_days: 1`, so `kanso data load`,
`data backfill` and `data sync` write each UTC day of a range as a dataset of its own, with
its own manifest, and hand the catalog the prints as the loader streams them, a batch to a
write, each closed at the first new instant once it holds 250,000 prints. Every path used to
gather its whole span before writing, and one day of `BTC-USDT-SWAP`, two archives of 17.6
and 16.3 MB, peaked at 1.8 GB resident on 2026-09-30. Written a batch at a time, the same
day — 2026-09-28, the same two archives, 3,562,610 prints — loaded on 2026-10-02 at a peak
of 0.41 GB resident, in 187 seconds of wall time and 65 of CPU on a shared machine, niced,
downloads included.

#### `okx_book`

The exchange publishes a day of each swap's book, 400 levels a side, as one archive a day:
`<instId>-L2orderbook-400lv-<YYYY-MM-DD>.tar.gz`, listed by the same endpoint as the trade
archives under `module=4`. Measured against `us.okx.com` and its file host on 2026-10-02:

- **The listing** dates each archive by the **UTC** midnight of the day it is named for —
  not the exchange's, as a trade archive is — and `begin` and `end` sent at the UTC
  midnights of two days list exactly those days, both included. Ten days answer; eleven
  answer HTTP 400, code `50076`, so ranges are asked ten days at a time, each after the
  same two-second pause as the trade listing.
- **The archive** is a gzip of one tar member, `<name>.data`, of newline-delimited JSON:
  one message a line with exactly the keys `instId`, `action`, `ts`, `asks` and `bids`;
  `ts` the exchange's epoch milliseconds, each level `[price, size, orders]` as strings, its
  size in **contracts**, and `"0"` removing the level. The archive named for UTC day `D`
  holds `D`'s messages, 00:00:00.00x to 23:59:59.9xx UTC. Its first message is a full
  `snapshot`, another follows every fifteen minutes — 96 a day — and the rest are `update`s,
  as often as every 10 ms. `AEON-USDT-SWAP` on 2026-09-01 was 10,663,558 bytes, 10.2 MiB
  — the unit the listing's `sizeMB` is in, which said 10.17 — and 486,916 messages; a
  `BTC-USDT-SWAP` day is 273 to 423 MiB and about 5.9 million. No two
  messages of that AEON day shared a `ts`, and over 19 swaps on 2026-09-01 and `BTC` and
  `SOL` on 2026-07-15 no book was crossed after a message.
- **The download.** The engine's HTTP client refuses an answer over 100 MiB — `BTC-USDT-SWAP`
  2026-06-21, 286,582,314 bytes, was refused whole — so an archive is asked for in ranges of
  64 MiB, which the file host answers with 206 and the bytes, a short last piece, and 416 for
  a range that starts at the end, each piece written to disk as it arrives. The host's
  `etag` is the MD5 of the bytes, but the engine's client hands back no header, so each
  archive is read through once before it is used — the gzip's CRC and length, the tar, one
  member of the expected name.

**What a message becomes.** A spec names the depth `K` the engine's book is kept exact to:

```yaml
loader: okx_book
instruments: [AEON-USDT-SWAP]    # the exchange's instId, or AEON-USDT-SWAP.OKX
start: 2026-09-01
end: 2026-09-01
levels: 3                        # required, 1 to 400: the best K levels of each side
```

After each message, side by side — bids, then asks — the loader compares the archive's best
`K` levels with what it has handed the engine, and emits a `DELETE` for a price the engine
holds better than the archive's `K`-th that the archive no longer shows, then an `UPDATE` for
each of the best `K` whose size moved, then an `ADD` for each the engine does not hold. A
level pushed past `K` by better ones is **not** deleted: it stays in the engine's book at
the size it last had, so an order resting there keeps its place in the queue, and it is
updated or deleted if the window comes back over it. Nothing is ever a `CLEAR` or flagged
`F_SNAPSHOT` — the engine resets every resting order's queue on either — so a fifteen-minute
snapshot is diffed against the book like any update (on 2026-09-01 the one at 00:15 agreed
with the book the updates had built at every depth, and became no change at all). Each
message's changes share `ts_event` = `ts_init` = its `ts`, the instant the exchange stamped
it, and the last carries `F_LAST`; a message that moves nothing in the best `K` becomes
nothing. Prices and sizes are read at the definition's precision, exactly or refused.

**A day opens from the day before.** Day `D`'s first message meets the book as day `D - 1`
left it. A level the opening snapshot does not show at all is deleted — the exchange holds no
order there, so nothing was ahead of an order resting on it — and then every level of the
best `K`, and every deeper level the book held that the snapshot still shows, is added at the
snapshot's size. No level the exchange still shows is deleted at midnight, so an order
resting past `K` keeps its place in the queue across it (at `K` = 3 on 2026-09-01, 351 of
the levels 2026-08-31 closed with past the best three were still shown, and are kept). A run
that starts on `D` gets the additions on an empty book, and one that ran through `D - 1` has
its sizes restated — an `ADD` of a level the engine holds replaces its size and leaves its
queue alone — so on either the engine's best `K` equal the archive's after every message:
checked on `AEON-USDT-SWAP` 2026-09-01 opened from 2026-08-31, all 486,916 messages, at `K`
= 3 and at `K` = 10, both ways. What a day closes with is kept
in `catalog/.cache/okx/book/<instId>/`, a small JSON file per day and depth; a load whose
first day's predecessor is not kept there downloads that day's archive, runs it to its close
without writing anything, and keeps the result. An archive is deleted once its day has been
read; one left by a load that stopped part-way is used by the next.

**Use `levels: 3`, and rest inside the spread or in the best three.** Below `K` the book holds
levels at whatever size they had when they left the window, so a queue there is not modelled,
and every level of depth costs changes: at `K` = 3 the AEON day was 209,580 changes from
124,279 of its messages, at `K` = 10 437,794 from 199,015.

**Measured** with `kanso data load` on 2026-10-02 (`/usr/bin/time -l`, the shared machine
niced), each day downloading its own archive and the day before's. Both loads ran under the
day opening this version replaced, which deleted every level past `K` at midnight; the
present opening changes the AEON day from 209,367 changes to 209,580, measured with the
loader's own code over the same two archives, and the BTC count was not taken again:

| swap, day | `levels` | changes | archives | wall | CPU | peak resident |
|---|---|---|---|---|---|---|
| `AEON-USDT-SWAP` 2026-09-01 | 3 | 209,367 | 12.6 + 10.2 MiB | 50 s | 17 s | 0.34 GB |
| `BTC-USDT-SWAP` 2026-06-22 | 10 | 10,803,349 | 273 + 423 MiB | 20 min | 8.4 min | 0.43 GB |

A day is one dataset (`chunk_days: 1`) written to the catalog a batch at a time, each closed
at the first new instant once it holds 250,000 changes, so the peak follows the batch and a 64 MiB piece of the archive, not the day: written whole,
the 10.8 million changes of that `BTC-USDT-SWAP` day would have held near 8 GB, at the 204
bytes a change and 561-byte transient the engine's write was measured holding. A liquid
day is slow to load: of that day's 1,202 seconds, 507 were CPU — reading every message of
two days' archives and building the changes — and the rest the process spent off a CPU,
through the download of 696 MiB in 64 MiB pieces, the catalog's writes and a shared machine
running it niced. Load a liquid swap's days before a run needs them, not while lanes run.

**Refused** (exit 3): an archive of more or other than one member named for it, naming the
archive; and, naming the archive and the message's `ts`, a day not opened by a snapshot, a
message with another key, an action other than `snapshot` or `update`, another swap's
`instId`, a `ts` that goes back or falls outside the archive's day, a level the definition's
precision cannot hold, or a message after which the book is crossed or locked. A range with a UTC day the exchange lists no archive for is
refused at `discover` naming the days; an archive answered other than as above, or whose
bytes do not read through, stops the load (exit 1) and is not kept — running it again downloads it
again. The listing's `module=5` (5000 levels, from 2025-11-01) and `module=6` (tick by tick,
served on a plain-`http` link) are not read.

#### `okx_funding`

A row is `{fundingRate, realizedRate, fundingTime, method, formulaType, instId, instType}`.
**`realizedRate` is the payment** — the rate the settlement at `fundingTime` actually paid —
and it is what becomes `Funding.rate`; `fundingRate`, the rate published for the period, is
never read, and a row with no finite `realizedRate` is refused rather than filled from it.
The two agreed on all 281 rows of `BTC-USDT-SWAP` served on 2026-09-30. The point is stamped
at the settlement, `ts_event` = `ts_init` = `fundingTime`; the endpoint lists settled
periods only. Pages of 400, newest first, `after` and `before` exclusive; the horizon is
measured by walking the history back to an empty page — two requests for a swap settling
every eight hours — and the first whole UTC day served is the oldest settlement's day when
it fell at midnight, the next day otherwise.

### What it declares to a screen

`timestamps` is `exchange`: a print's and a book change's `ts_init` is the exchange's own
instant, and a bar's is its close on that clock. `serves` answers `trade` and `book` for a
swap on this venue, and `bar` beside them when the leg's bar size is one the candle endpoint
serves; nothing for an instrument on any other venue. `spec_for` writes the public-history
spec of `okx_bars`, `okx_trades` or `okx_book` for the window, a book exact to one level —
a screen reads the touch and nothing deeper. No credential is sent; `[adapters.okx]` must
name a region, as for any load.

`venues` is `OKX`: an id qualified with it — `ETH-USDT-SWAP.OKX` — that nothing has resolved
is resolved through this adapter whatever `[data] reference` names, so a workspace whose
reference is an equity vendor resolves the perpetuals it screens against with no switch.

### The venue it declares

Instruments trade on the venue `OKX`, the exchange's own, and an instrument id is the
exchange's `instId` with it appended: `BTC-USDT-SWAP.OKX`. The declaration is a margin
account settled in `USDT`, `commission_bps: 5.0` on a fill that takes liquidity and
`maker_bps: 2.0` on one that rested — and nothing else. Slippage and the spread fall to
kanso's shipped defaults, so a hypothesis on bars alone still states `spread: fixed_bps`
and its width; with neither quotes nor a width the venue model is refused rather than
costed at a spread of zero. The rates are charged once, by the runner, like every venue's:
the public reference hands kanso instruments whose own maker and taker rates are zero, so the
simulated venue charges nothing on top.

**The rates are the exchange's global Regular (Lv1) perpetual tier**, from its published
schedule, and nothing more: the exchange serves accounts through regional entities, each
with a Regular tier of its own, so the declaration is right for an account on the global
entity and can be wrong for any other. Measured with an operator's read-only key on an
account of the Australian entity, served by `us.okx.com`:

| day | account mode (`acctLv`) | `GET /api/v5/account/trade-fee?instType=SWAP` | in basis points |
|---|---|---|---|
| 2026-09-30 | `1`, spot mode | level `Lv1`, maker `-0.0002`, taker `-0.0005` | maker 2, taker 5: the global tier |
| 2026-10-01 | `2`, futures mode | level `Lv1`, maker `-0.0005`, taker `-0.0007`, on `maker`/`taker`, `makerU`/`takerU` and `makerUSDC`/`takerUSDC` alike | maker 5, taker 7: the Australian entity's |

The exchange signs a fee the account pays as negative. On 2026-10-01 the account's fee page
showed the same — Futures 0.0500 % maker, 0.0700 % taker — so the first day's answer, taken
for the account's tier, was the global one, and a workspace costed on the declaration charged
that account 3 bp too little on every fill that rested and 2 bp on every one that took. The
same call for `SPOT` answered 0.70 %, the Australian retail spot schedule, which is not
declared because the package declares perpetuals. The account read `posMode` as
`net_mode` on both days.

**The tier is declared, not fetched:** a card is costed before any account is opened, and a
tier is a fact about one account on one day. An account on another tier states its own rates
under `venues.OKX.costs` in `portfolio.yaml`, and the origin is recorded as
`venue_override`. Which rates those are is the operator's to read off the account's fee page:
kanso opens no account.

## Writing your own

A **data adapter** is a package exposing a module-level `ADAPTER` with `id`, `kind`
(`data` or `reference`), `capabilities`, `credentials`, and the methods the registry calls:
`client(ws)`, `configured(ws)`, `credential_origins(ws)`, `quota(ws)`, `loaders(ws)`,
`provider(ws)` — a `kanso.data.instruments.InstrumentProvider`, or `None` — and `survey(ws)`.
There is one package per outside party: a pure data vendor's lives under `data/adapters/`,
and a broker whose public history or reference data kanso reads keeps those in its own
package under `nautilus/adapters/`, exposed as the same `ADAPTER` beside its `BROKER`. The
data registry finds both — the vendor packages first, then the broker packages, a vendor's
id winning a clash — so `kanso data adapters`, the loaders and the instrument providers
reach a broker-side adapter exactly as they reach a vendor's. A workspace extension declares
its ids in `PROVIDES["adapters"]` and exposes them in an `ADAPTERS` mapping, exactly as it
declares loaders; an id that ships from either directory wins over it.

A **broker adapter** is a package under `nautilus/adapters/` exposing a module-level `BROKER`
with an `id`, `venue_declaration(venue)` — what it declares about a venue it serves, or
`None` — and `engine_facts`, the claims about the engine its package rests on, each a
`(claim, check)` pair that `kanso doctor` re-checks among the engine facts;
`nautilus.adapters.Venues` builds one from the three. That is the whole of what the core is
allowed to know about a broker. kanso places no order, so a broker adapter holds no
execution client, no live feed and no credential, and a workspace extension declares none:
`exec_clients` is not an extension kind, and an extension that names it in `PROVIDES` is
reported as declaring an unusable kind.

Four more members are optional, and are what a screen asks (`docs/concepts.md`, Screen):
`timestamps`, a word saying what the adapter's points' `ts_init` is — `exchange` for an
exchange's own instant, `consolidated_tape` for a tape's, or what else it is; `serves(ws,
definition, resolution)`, the leg types — `bar`, `trade`, `quote`, `book` — the adapter can
fetch for one instrument definition at that bar size; and `spec_for(ws, definition, kind,
resolution, start, end)`, the loader id and the spec document that fetch is made with. A
fourth, `venues`, names the venues whose instruments the adapter defines: a qualified id on
one that nothing has resolved is asked of it rather than of `[data] reference`, when it is
the only adapter declaring that venue. A screen plans a leg its catalog lacks onto the first adapter, by id, that serves it, and
fetches it with `kanso data backfill`'s own machinery from the spec it was given. An adapter
that declares none of them serves no screen and is otherwise unchanged; nothing is
asked of it to answer them — no credential, no request — so a plan is made in a workspace
holding none.

Two things are worth copying rather than reinventing.

`loaders(ws)` returns **factories**, not instances. Listing what an adapter can fetch must
not build a loader, because building one resolves a credential and `kanso data adapters`
has to answer in a workspace that has none.

`survey(ws)` returns measured reach, not declared reach. If your vendor states entitlement
and history in a document, the document is still not what your key holds today.

Everything that touches a credential takes the workspace as an argument and resolves at the
moment of use. Two workspaces on one host may hold two different accounts, and an adapter
that cached one would trade the other's money.

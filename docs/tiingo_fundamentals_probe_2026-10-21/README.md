# Tiingo fundamentals entitlement probe (2026-10-21)

- **Kind:** read-only, LIVE-RECORDED. 7 HTTP GETs to `api.tiingo.com/tiingo/fundamentals/*`,
  header auth, key read from the environment only. No code changed, nothing committed.
- **Trigger:** the user reported upgrading their Tiingo plan (2026-10-21). The last record
  of fundamentals access (`docs/phase4b_tiingo_certification.md`, 2026-09-16) was a
  plan-tier HTTP 400.
- **Runs:** run 1 at 23:34 UTC (`run1_not_entitled/`), run 2 at 23:36 UTC after the user reported requesting the add-on (`raw/`, `manifest.json`). **Run 2 is byte-identical to run 1 on all 7 calls** (same 400 bodies, same meta payloads), so the add-on was not yet active on the key in use (key fingerprint: SHA-256 prefix `775a9afd`, 40 chars; compare against the account that holds the add-on).
- **Not committed:** `meta_all.json` (14.6 MB coverage list) is kept locally only; its SHA-256 is in `manifest.json`.
- **Raw responses:** `raw/*.json`; `manifest.json` has status, bytes, elapsed and SHA-256 per
  call. Response headers are stored minus `Authorization`/`Set-Cookie`.

## Result

| Call | HTTP | Finding |
|---|---|---|
| `meta?tickers=txrh,twtr` | 200 | both resolve; `twtr` `isActive=false` with `statementLastUpdated` 2024-08-01; descriptive fields read "Field not available for free/evaluation" |
| `txrh/statements` (`asReported=true` and `false`) | **400** | `Error: Free and Power plans are limited to the DOW 30. ... E-mail support@tiingo.com to get the Fundamental Data API added as an add-on service.` |
| `twtr/statements` (`asReported=true`) | **400** | same body |
| `txrh/daily`, `twtr/daily` | **400** | same body |
| `meta` (all) | 200 | 20,370 rows / 19,574 distinct tickers; 7,800 active, 12,570 inactive; 2,474 ADR; 772 tickers with more than one `permaTicker` (symbol reuse) |

**Disposition: ENTITLEMENT NOT GRANTED for statements/daily.** The key in use is still
on a Free/Power tier for fundamentals. The "Fundamental Data API" is a separate add-on that
Tiingo enables on request by e-mail; the plan upgrade alone did not include it.

## What the free `meta` endpoint already tells us (useful for the v1.4 decision)

- **Coverage vs Dataset v1.2 pool:** 8,444 of the 10,903 pool tickers (77.4%) appear in the
  fundamentals meta list. The missing ones are dominated by warrants/units/rights
  (`…w`, `…u`, `…r` without the dash form), which the v1.2 eligibility rule already
  excludes, so effective coverage of the eligible universe is higher than 77%.
- **Delisted coverage exists:** 2,945 of the overlapping pool tickers have only inactive
  records, i.e. the add-on would include delisted names (no obvious survivorship cut at the
  coverage-list level). The actual history depth is unverified until statements can be
  pulled.
- **Identity:** the list is keyed by `permaTicker`; 772 symbols map to more than one
  company. Any v1.4 join must go through `permaTicker` (or the existing v1 `security_key`
  bridge), not the raw symbol.
- **Open questions that need the add-on:** statement filing-date field (PIT), history
  start year, `asReported` semantics, rate limits.

## Next step (user action)

The add-on has been requested (user, 2026-10-21) but was not active at run 2. Once Tiingo confirms activation, check that the key in `~/.secrets` belongs to that account (fingerprint above), then
re-run this probe (same script, same two tickers) and replace this disposition.

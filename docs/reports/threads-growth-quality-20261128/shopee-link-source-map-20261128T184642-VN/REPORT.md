# Shopee link sources in the existing repository

User asks where the repo can obtain links; this is a source/cached-data inventory, not a new distribution implementation.

## Preferred existing source

`data/cashback.sqlite`, `bot_state.deals_pool`, each item's `url`. Read-only snapshot at2026-11-28T11:45:21.415110+00:00(18:45:21VN):46entries,46cachedURLs,allhosts s.shopee.vn.30pass the current Growth content loader's six-hour/not-removed/lowest_30d filters and HTTPS shortlink shape check. This does not verify current stock, destination, commission attribution or prices on Shopee.

`app/features/threads/growth/content.py:57–85` already reads this source in SQLite mode=ro and returns Deal.url. It does not call providers, generate links or write the catalog. A ready integration should reuse this data path, rather than duplicate a catalog reader in a new worker.

## Source hierarchy and exact functions

1. `cashback_bot/deals.py:475–489`, deal_link(): return cached deal['url'] first. prefill_links():501–511creates missing shortlinks during catalog refresh;696calls the preparation stage.
2. `cashback_bot/shopee_shortener.py:56–104`, shorten_shopee_url(url,sub_id,timeout,deadline): cache keyed by URL/sub-ID, bounded timeout, lock/circuit breaker.107–140calls bridge /api/generate_shortlink and accepts HTTPS s.shopee.vn shortlink shape.
3. `scripts/shopee_bridge/server.mjs:129–135` handles generation. `browser.mjs:177–183` invokes batchCustomLink with subId1;245–255checks returned URL. Generation requires a functioning bridge and Affiliate session; no live-generation call was made in this audit.
4. `cashback_bot/affiliate.py:24–38`, build_an_redir(): local long affiliate URL construction with validated canonical product URL, affiliate ID and eight-character alphanumeric sub-ID. deal_link() uses this fallback at490–496. On construction failure it returns a bare product URL at497–498, which must not be labelled a verified affiliate link.
5. RioHub is TikTok Shop in this repo, not a Shopee source (`cashback_bot/riohub_client.py:1–7,42`).

Catalog creation uses AddLiveTag Market Search from deals.py and existing price-history filters. This is distinct from shortlink generation in the bridge. Existing customer notification code is not being repurposed or invoked by this inventory.

## Attribution and next integration boundary

Deal links commonly use the existing AUTOSALE marker. Reusing a cached link keeps that marker and does not establish Threads/post/keyword attribution. Do not reuse customer-specific sub-IDs. Do not bypass current Growth exact-URL guards or replay a completed one-post trial.

Independent read-only code review confirmed the hierarchy and fallback distinction. No application imports, provider calls, new link generation, external destination opening, DB writes, source edits, restart, public action, commit or push. This report supplies the source map requested; no new link-sending behavior is claimed.

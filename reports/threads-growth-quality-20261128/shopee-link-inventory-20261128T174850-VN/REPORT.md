# Shopee product-link request — read-only inventory

Owner asks why customer acquisition is slow and requests adding Shopee link sharing. No application, runtime policy, DB, campaign, process or public-action change has been made by this inventory.

## Verified code facts

- acquisition.py:277–283 requires a source post to mention Shopee/TikTok as well as a shopping need. An explicit product-link request without a platform token is rejected as no_matching_platform. This is a plausible restriction; actual rejection reasons for all34recent candidates were not persisted, so it is not their established collective cause.
- worker.py:453–471 and548–557 permit exact bot-variant URLs (and fixed Cashbot Zalo URL), not arbitrary Shopee product links. Help/engagement lanes are link-free. Direct product links cannot be enabled merely by increasing link frequency.
- content.py already supports original deal posts with cached Shopee item links. It reads the Cashbot deals pool read-only and keeps only non-removed lowest-30-day items seen within six hours. Catalog snapshot during inventory had45entries; this is not45currentlyverified products or evidence all45are eligible. No vendor/quote refresh was called.
- PLAN180-threads-shopee-content-trial is a historical one-original-post trial, not recurring reply authorization. Its fixed completed slot must not be replayed. The native-quote PLAN180 is a separate pilot and grants no Threads distribution permission.
- PLAN194continuous helper pins one Cashbot URL. Its owner-feed clarification allows direct sharing in principle only after a fresh inspected product and bounded exact-link manifest/helper extension. PLAN199 preserves these constraints. Morning remains stopped; do not create a second sender alongside Growth.

## Decision pending

A targeted question has been sent: direct Shopee product links for affiliate sales, or Cashbot links for bot-user acquisition. This changes matching, attribution, permitted URL manifest and acceptance proof. Do not silently choose between them while the decision is pending.

If direct products are selected, proposed bounded direction: one relevant verified product link only for an explicit product/link request, affiliate disclosure, current single sender, current quotas/cooldowns, exact product/name/link/freshness checks and tests. No broad unsolicited link distribution, arbitrary-host allowlist, automatic reopening of old trials or replay of existing replies.

Implementation is not assigned by this report. Record a bounded approved amendment/plan before source edits, preserve PLAN200phases2–5andAntiGate, and verify affected files/slot/unknown handling before any actual send. Current worker stays as it was. Further product/source selection depends on the owner's answer.

Independent code/plan inventory completed without imports, network calls, browser, DB mutations or process operations.

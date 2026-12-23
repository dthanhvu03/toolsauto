# PLAN-195 — One-SKU Stars activation decision packet

Prepared 26/11/2026, Asia/Saigon. Latest read-only cache observation: **13:31:57 VN** (`2026-11-26T06:31:57.558123+00:00`). Status: **not ready for production activation**. This packet prepares a bounded decision; it does not approve a Stars price, funding, purchase, refund, deployment, restart, marketing activation or a new deadline.

Scope: SKU21 only. PLAN-195 implementation authority and the owner waiver of Anti/Claude gates are already recorded; no request to approve that implementation again. SQL, sanitized results and calculation inputs are preserved in `activation-readiness-20261126.json` beside this file. No customer identifiers, credentials or delivered goods are included.

## Current evidence

The SQLite observation used `mode=ro`, `PRAGMA query_only=ON`, `BEGIN`, then `ROLLBACK`. It made no vendor or Telegram HTTP call and no production mutation.

| Item | Observed cache/config value |
| --- | ---: |
| Selected product ID | 21 |
| Name | Capcut Pro Cá Nhân 6 Tháng (BHF) |
| Existing VND sale price, not an approved Stars conversion | 234,000 VND |
| Cached unit vendor cost | 217,778 VND |
| Cached vendor stock / availability | 8 / available |
| Catalog synchronized | 13:31:10 VN |
| Cached vendor funds | 91,329 VND |
| Funds baseline synchronized | 13:31:11 VN |
| Available local stock, all products | 0 |
| Pending orders, all products | 0 |
| Production Stars tables | 0 |
| Stars enabled | false |
| Stars product / price / terms configured | false / false / false |

Catalog age was47.558123seconds and funds-baseline age46.558123seconds against the configured60second sync period when read. These are recent local cache observations, not an independent provider balance/stock confirmation. They expire as business activity occurs. The previous10:49 snapshot of92,309VND is stale; the980VND difference is not classified as an expense or new order by this packet.

## Funding arithmetic for review

At the observed cached cost and funds only:

| Planning quantity | Cached cost | Cached funds | Arithmetic shortfall |
| --- | ---: | ---: | ---: |
| 1 unit | 217,778 VND | 91,329 VND | 126,449 VND |
| 2 units prefunded | 435,556 VND | 91,329 VND | 344,227 VND |

This is not a funding recommendation, a spending cap, a confirmed provider quote or permission to top up/buy. Stars receipts and customer Store balances do not automatically fund the FatCat wallet. Even a sequential one-unit pilot needs sufficient verified capital before accepting payment; do not assume immediate Stars withdrawal or automatic capital recycling.

## Exact-product terms still unresolved

Cached SKU21 description says: Capcut Pro Individual, **6–7months**, package warranty; change the account email within2days; delivery format Mail/Password/Date/Linktomailbox; maximum2devices, with no warranty for problems caused by multiple-device login. This is a cached vendor description, not an issuer license or independent proof of authorized transfer.

Before offering this SKU, retain dated source evidence resolving:

1. Product name says6months while the description says6–7months: exact entitlement, start date and minimum remaining term.
2. Who owns the supplied account/mailbox and whether the recipient can lawfully take control; exact reseller/transfer authority for this SKU.
3. Meaning of BHF/package warranty: covered failures, exclusions, response time, replacement/refund terms and which party owes the customer a remedy.
4. Email-change deadline, two-device limitation, recovery access and what happens if transfer fails.

PLAN-097 already records general FatCat reseller operating authority; this packet neither requests that authority again nor claims the entire catalog is unlawful. No public source verifying this exact FatCat SKU was found in this review. CapCut's general membership help says benefits remain with the original account and are not transferable between accounts; this does not by itself settle the separate exact-SKU supplied-account question. Primary source: https://www.capcut.com/help/membership-benefits (read26/11/2026).

## Official Stars requirements and economics

Primary sources read26/11/2026:

- Telegram digital-goods documentation: https://core.telegram.org/bots/payments-stars . Digital sales in bots use Stars; `/paysupport` is mandatory. The pre-live checklist calls for accessible terms and buyer confirmation before purchase, plus a support route.
- Telegram Bot Developer Terms, sections6.2.4–6.2.6: https://telegram.org/tos/bot-developers . Current stated developer reward is0.013USD per earnedStar, subject to change. Availability can take up to21days; Fragment and jurisdiction restrictions apply. A15% fee applies to covered Stars purchases when private-chat topics are enabled.
- Withdrawal/config mechanics: https://core.telegram.org/api/stars . Actual withdrawal limits and availability require the applicable server/account state. A documented example minimum must not be treated as this bot's confirmed live limit.

Root follow-up verification completed: **271passed in42.46s**, comprising214Store-related tests (70Stars) and57heartbeat guards, with0connect/connect_ex attempts. Ruff/AST/scoped diff passed. Evidence: recovery-verification-20261126.json and recovery-suite-output-20261126.txt. Independent source review found no actionable defect in the3file support/consent scope. The earlier200test artifacts remain historical. Verified, accessible and stable-version customer-facing terms content is still a separate activation gate.

No blanket30% merchant deduction is assumed from the customer's app-store purchase price, and no “100%Stars” statement is treated as guaranteed fee-free VND proceeds. This review did not verify private-chat-topics status, this owner's Fragment eligibility, actual withdrawal minimum, exchange conversion, intermediary charges or taxes. Fragment's public page returned403 during review. None of those unknowns is set to zero.

### Variable planning model — no price selected

Let:

- `N` = owner-selected integer Stars price, currently unset.
- `r` = current nominal USD reward per earnedStar; official terms currently state0.013, but it can change.
- `q` = evidenced VND received per reward USD after the chosen conversion path; currently unknown.
- `t` = applicable deduction from received Stars, including the private-topics fee where relevant; currently unverified. Use0.15 only if it applies, not as an assumption about this bot.
- `C` = actual net vendor cost;217,778VND is only the present planning cache.
- `F`, `L`, `D` = additional fees not already netted, unresolved customer liabilities and direct costs.

Nominal planning proceeds: `N * (1 - t) * r * q`.

Planning contribution: `N * (1 - t) * r * q - C - F - L - D`.

An indicative price threshold for target contribution `M` would be `ceil((C + F + L + D + M) / ((1 - t) * r * q))`, only after all variables and the integer-price choice are established. **No arbitrary FX rate or price quote is selected by this packet.** The customer's cost to acquire Stars is a separate quantity.

Recognized contribution instead uses independently evidenced **net settled VND proceeds**, less actual net vendor cost, additional costs not already included in net settlement, liabilities and direct costs. Do not deduct a fee twice. Every zero needs proof; missing data stays null. Delivery confirmation, paid timestamp and charge/cost/settlement references are also required by the isolated ledger. A30,000VND target margin is not settled net profit, and fixed business costs still require separate treatment.

The existing VND cache spread is16,222VND per unit. Two units give32,444VND before unverified costs, leaving only2,444VND of cost headroom for a30,000VND contribution target. This arithmetic does not prove sales, permission to buy or realized profit and is not a Stars quote.

## Activation gates and required proof

| Gate | Current evidence/status | Required before activation |
| --- | --- | --- |
| Software baseline | Follow-up271passed/0networkattempts; Ruff/AST/diff pass; independent source review complete; feature default-off | Software checks passed for this scope; real canary remains separate |
| Buyer support and terms consent | Handler/consent code verified by final tests/review | Exact customer-facing terms reference still needs accessible verified stable-version content |
| Exact SKU and source/transfer/warranty terms | Cache only; discrepancies above | Dated exact-SKU evidence and approved customer promise |
| Price and proceeds economics | No XTR price configured | Owner selects integerStars quote after actual reward/deductions/conversion/availability review |
| Withdrawal and topics | Unverified | Owner/account eligibility, applicable withdrawal conditions, topics setting and all material fees evidenced |
| Vendor capacity/capital | Cache stock8; funds below one cached unit cost | Fresh source-backed cost/stock/funds and expressly approved bounded capital/spend if needed |
| Existing VND obligations | Pending-order count0 only | Reconcile pending/paid QR intents and other unresolved obligations; count0 alone does not clear QR obligations |
| Deployment safety | No live Stars schema; flagoff | Rollout-time private backup, additive migration, both store-api and store-bot on the same guards while off, version/readback checks |
| Real canary | None | Explicitly authorized bounded payment/delivery/reconciliation; no self-purchase to manufacture proof |
| Marketing | Store campaign hold/allowlist unchanged | Separate existing-policy gate; green checkout tests do not lift sales hold |

One unresolved Stars exposure deliberately blocks competing vendor spending during the pilot. Rollback must disable new invoices while continuing to journal/recover existing paid/unknown receipts. Never restore QR fallback for a quoted Stars SKU, drop evidence, blindly retry an unknown purchase/refund or count a cache spread as money earned.

## Smallest remaining owner decision

First finish the unresolved evidence and final patch verification above. Then present one concrete activation choice covering **the verified SKU/terms, selected integerStars price and understood proceeds path, bounded capital/spend/canary authority if needed, and rollout of both services with a fresh backup**. Preparation authority is already present; no price, funding or restart decision is implied here. If exact-SKU or withdrawal evidence is unavailable, retain default-off rather than asking for a blind activation approval.

The Store-only window **09:30:55–10:30:55 on26/11/2026 (VN)** remains closed as `not_achieved`. This packet does not extend/reset it or declare the separate campaign30k goal done. No new Stars payment, delivery or settled contribution is claimed.

## Verification boundary

Only this Markdown packet and its sibling JSON readiness report were authored by this reviewer. Production/cache observation was read-only; there was no provider/contact message, config change, product-price change, topup, purchase, refund, live migration, service restart, commit, push or archive.

# ADR-069 — Isolate Stars transactions and serialize pilot vendor exposure

Status: Accepted for PLAN195 by direct owner-authorized Codex; no Anti/Claude sign-off claimed. Date26/11/2026.

Context: Legacy Store orders/ledger/stats assume VND and automatically refund VND on delivery failures. Routing XTR through those paths would corrupt wallet and financial reports. Vendor reconciliation currently recognizes only VND orders.

Decision: separate Stars checkout/payment/delivery/evidence tables in the same SQLite DB; never credit XTR into VND wallets or orders. One verified configured SKU, quantity1, feature default-off and no guessed price/conversion. Journal each payment charge, including unmatched/second charges, before async work. Persist vendor idempotency key and network fences; unknown is a liability, not permission to rebuy/refund blindly. Delivery confirmation and vendor delivery are separate events. Real refunds remain owner-controlled.

For conservative one-SKU pilot, a pre-checkout transaction atomically checks no existing pending VND vendor work and reserves exclusive vendor exposure; new upstream VND buys/waiting releases block until Stars payment/vendor-cost/funds reconciliation is resolved. Do not hold SQLite transaction across HTTP. Freeze automatic capital reconciliation during unresolved exposure, then include actual Stars vendor cost once before releasing the hold. Unknown cost keeps the hold and contribution null. This trades concurrency for correctness and is not silently enabled.

VND contribution derives only from independently evidenced net settlement proceeds minus actual net vendor cost, additional costs not already in net settlement, obligations and direct costs. Every zero cost must be explicit; missing provenance means null. No arbitrary exchange rate, catalog spread or historical money becomes recognized proceeds.

Consequences: legacy VND data/report semantics preserved; new Stars receipts require separate reporting and cannot yet be counted by old order counters. One unresolved checkout can block upstream sales, requiring a runbook/owner review. Pilot must pass isolated concurrency/crash/payment/migration tests and product/price/funding gates before owner rollout. Disabling new invoices never discards prior paid events. No production schema mutation/restart in implementation task.

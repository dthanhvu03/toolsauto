# Independent context-first feature review

Observed at: 2026-11-29T13:15:48.065904+07:00

## Finding and correction

The original contextual AI Store help copy path did not bind named reply products to the persisted decision product. Pure-function checks with socket connections blocked reproduced valid Muse/Gemini help receipts accepting a CapCut troubleshooting reply. Neutral device/error questions passed; existing controls held replies naming Muse/Gemini.

The reviewed resume diff adds only the AI Store help named-product mismatch guard in `contextual.copy_check`. It checks all recognized names from `store_products(reply)` against `decision.product` before the unchanged legacy help-copy helper. Wrong-product or mixed-product help copy is held; neutral help and same-product CapCut help retain their prior behavior. Protected `acquisition.py` is unchanged by this correction. Conservative Muse/Gemini name holds remain intact.

## Inspection performed

- Reviewed the original feature delta for contextual.py, runner.py, worker.py and tests/test_threads_growth.py against the feature backup, plus the strict parser, receipt packing/reload and body/target checks.
- Inspected queue selection and immediate pre-send validation, regeneration, legacy fallback handling, profile identity, role, quota, catalog, durable submission fence and unresolved-send hold.
- Independently read the exact resume correction against `resume-20261129T131223-VN/before`: the five-line copy guard plus seven direct cases and two operator-edited sender cases.
- The direct cases cover wrong-product rejection, same-product CapCut acceptance and neutral Muse/Gemini acceptance. Sender cases begin from a valid approved help row, replace actual_reply with wrong-product copy, and assert zero sends with the receipt retained and row held.

## Result and limits

No remaining blocker found in the inspected correction or feature paths. Root is responsible for the final combined suite result; this review did not repeat that suite. The matching boundary remains the existing finite product-name recognizer. Software tests do not establish real-model semantic accuracy, runtime application or customer growth. No source/test edits, production DB operations, process operations or public/provider/customer actions were performed by this reviewer.

## Reviewed corrected files

- `app/features/threads/growth/contextual.py` SHA-256 `9d8a1a2b7b8de1fc2f9b87ff737a18c729537391d269f2c87efcfe1cbee3ead7`
- `tests/test_threads_growth.py` SHA-256 `9c7d63e9dda408a06ad93791da82357fdd70a40dbe5e4671b3beb502dffd28fc`

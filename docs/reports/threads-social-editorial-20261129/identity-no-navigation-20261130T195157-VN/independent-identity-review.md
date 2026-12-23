# Independent read-only identity repair review

Reviewer: Codex child identity_review. Scope: browser.py live_handle and appended growth regressions, compared with the saved identity-repair baseline.

No material correctness or safety blocker found in this patch.

- Live identity uses one current DOM evaluation of nav/role=navigation outside main/article/dialog, with the three observed global navigation destinations. Header/aside/general-page profile links, current profile URL and cached handle are not identity fallbacks.
- Same-origin strict profile-root parsing, unique root per qualifying landmark and unanimous normalized handle across landmarks fail closed on malformed, missing, ambiguous or conflicting evidence. A genuinely different identity is returned for the existing publisher mismatch guard to reject.
- No click, goto or adapter discovery is called. Current URL is checked after the DOM read; existing session/checkpoint guard is retained.
- Bounded navigation/link counts are checked using overflow sentinels (17 versus16 and65 versus64), so evidence is not silently truncated into success.
- Regression additions cover the reported page/composer loss, positive duplicate navigation, different account, malformed/foreign/credential/query/fragment URLs, partial/ambiguous/missing evidence, navigation race, DOM error and checkpoint propagation.

Read-only structural checks: only GrowthBrowser.live_handle changed from the saved browser baseline; no new class methods; preexisting growth test text is an exact prefix of current test file. Existing publisher/fence/composer/proof methods are unchanged.

I did not rerun parent-completed tests or call real browser/network/model/runtime actions. Parent reported25newregressions fail-before/pass-after with zero sockets; that test execution is parent evidence, not an independent rerun. This review is not Anti/Claude sign-off or live send proof.

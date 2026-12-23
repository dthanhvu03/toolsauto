# Context budget hold — read-only diagnosis

The first fresh runtime cycle has produced context_reader_context_budget_exceeded. This is a structural raw-payload parsing limit before branch selection and before AI content assessment. It is not max_turns=6 or a model token budget.

Exact current source evidence is in context-budget-source-proof.txt. browser.py320–322 defines12,000 visited values,128 unique posts and16,000 text characters. The shared structural reason may be caused by more than16payloads, depth greater than40, more than12,000 visited values, more than128 unique posts, or child fanout exceeding the remaining node budget (373–440). The text-character limit has its own distinct context_text_budget_exceeded reason. The reader combines embedded page data and captured responses before structural traversal (769–776); branch selection follows afterward. Root-focused opener selection excludes sibling replies from final conversation turns (483–499), but their raw payload can have been traversed first.

Live logs identify one of these structural guards; they do not identify which guard, prove unrelated page data caused it, prove the posts were unsuitable, or justify raising a budget. The unchanged conversation rows and empty action ledger are consistent with a pre-planner hold.

A separate bounded diagnostic follow-up would involve browser.py and tests/test_threads_context_reader.py: distinguish payload-count/node/depth/post/fanout limits with internal codes and bounded numeric counts. Existing worker logging already accepts those internal codes. Do not change extraction or limits before evidence. This follow-up is outside this authorized reload/observation step; no source edit or guard weakening was performed.

Independent read-only helper confirmed this trace. No browser/provider/public action or database mutation by the diagnosis.

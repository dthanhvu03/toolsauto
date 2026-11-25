# PLAN-190 — owner-delegated editorial sign-off review

Date: 25 November 2026, Vietnam time. Reviewer: Codex, under the owner's continuation and instruction to sign off. This delegation replaces the named Claude review role for this review; it does not change the acceptance criteria or authorize an approval when evidence fails.

**Verdict: REJECTED for the current 15-sample batch. AC8 is not met. No live rollout is approved by this review.**

## Evidence actually reviewed

- Read PLAN-190, TASK-076, `review.md`, `sample_manifest.json`, all 15 current `new_caption` values and recorded transcripts/provider metadata in `drafts.json`, the prompt construction in `app/core/orchestrator.py`, and its prompt-contract tests.
- Inspected existing first-frame images for 2092, 2090, 2091, 2096, 2086 and 2085 in `storage/media/reup/frames/<id>/f00_0.jpg`.
- Decoded frames directly to memory from the current clips for 2010, 2026, 2071, 2084, 1976 and 2034. Additional frames for 2071 showed the book cover at 18 seconds; the 1976 review also included a later demonstration frame. No extracted image was written to the repository or substituted for a missing source.
- Compared current source-video SHA256 values to the fixed manifest: all 12 available sources matched. Sources 2033, 2032 and 2061 were not located in the checked repository media locations; they also have no retained `storage/media/reup/frames/<id>` directory. Their previous visual observations remain historical reviewer notes, not a fresh visual inspection by this reviewer.
- No AI generation, provider call, production action, settings change, test rerun or source-code edit was performed for this review. The only new repository file written by this review is this report.

The scored text is each sample's current `new_caption`; for the eight previously revised samples this equals the stored `revised_caption`. Initial captions remain preserved in `drafts.json` and are not substituted to improve the result.

## Scoring

The five axes are the original 0–2 axes: facts, specificity, voice appropriate to the known audience, natural reply opportunity when suitable, and variety within the batch. Passing still requires **at least 8/10 and facts 2/2**. A declarative ending may earn 1 for reply opportunity and still pass; a question mark is not required. Reflective opinions are not treated as scientific claims merely because the source is a maxim. Invented claims about what groups of people do or fear, and unsupported product comparisons, are factual defects.

For the three unavailable clips, facts is provisionally 1 because current source substantiation is incomplete. This records an evidence gap, not a finding that every description is false. Their totals cannot establish acceptance until the exact source is recovered and reviewed.

| ID | Selected draft | Facts | Specific | Voice | Reply | Variety | Total | Decision and concrete evidence |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| 2092 | Initial | 2 | 2 | 2 | 2 | 0 | 8 | PASS at threshold. The source visibly lists reducing comparison, expectation and self-justification. Its closing `Trong 10 điều này, điều nào...` repeats 2084's closing formula, so variety is 0. |
| 2090 | Revised | 2 | 2 | 2 | 1 | 2 | 9 | PASS. The visible six-point source includes control of emotion/speech, patience and sincerity. Its reflective declarative ending gives room to agree or add experience without forcing another list question. |
| 2091 | Revised | 2 | 2 | 2 | 1 | 2 | 9 | PASS. Slower walking, straight posture and remembering another person's name are visible source items. No demographic knowledge is invented. |
| 2096 | Revised | 2 | 2 | 2 | 1 | 2 | 9 | PASS. The visible source explicitly concerns behavior under difficulty, power and personal interest. Its interpretive reflection remains within that theme. |
| 2086 | Revised | 2 | 2 | 2 | 1 | 2 | 9 | PASS. The visible ten-point source supports the quoted lines about speech in anger and unasked disclosure. The close is a specific reflection rather than a repeated list-selection question. |
| 2085 | Initial | 1 | 2 | 1 | 1 | 1 | 6 | FAIL. Neckline, sleeves and brooch are visible, and the transcript supports the U40/U50 sales address. It does not establish the invented shared worry `Nhiều chị U40, U50 cứ lăn tăn... không bị đứng tuổi`. This also conflicts with the prompt's express rule against assigning a fear to an age group. |
| 2033 | Revised | 1 | 2 | 2 | 1 | 2 | 8 | PENDING SOURCE. Historical notes support red color, length, pleating and a brooch; the revision removes the earlier body-benefit claim. The source video/frame is unavailable for independent factual 2/2 verification. |
| 2032 | Initial | 1 | 2 | 1 | 2 | 1 | 7 | PENDING SOURCE. The captured title/transcript are consistent with silk, decorated neckline and a party use case, but the transcript is noisy and the clip is unavailable. Fit/figure claims cannot be independently certified from those records alone. |
| 2010 | Revised | 2 | 2 | 2 | 2 | 1 | 9 | PASS. The brown long-sleeved outfit, drawstring trousers and flower hair accessory are visible; the short spoken question is in the captured transcript. The color-preference question is grounded, though another fashion sample also uses a preference choice. |
| 2026 | Revised | 2 | 2 | 2 | 1 | 2 | 9 | PASS. The clip shows the dark red ao dai, white bow/trim and flared sleeves. The current text describes visible gloss rather than asserting an unverified fabric composition. |
| 2071 | Initial | 1 | 2 | 1 | 2 | 1 | 7 | FAIL. The cover establishes `Dai Viet Ky Nhan` and 51 historical figures; the opening overlay also supports the school-history memory question. The added comparison `sống động hơn hẳn những trang sách giáo khoa khô khan` is not established by the inspected evidence and presents an unverified superiority claim as fact. |
| 2061 | Revised | 1 | 2 | 1 | 0 | 2 | 6 | FAIL + PENDING SOURCE. The recorded prior frame review supports the family principles, not `Nhiều người cứ mải tìm kiếm phong thủy tài lộc ở đâu xa xôi`. The ending also turns a maxim into broad assured prosperity and closes the discussion. The exact clip is unavailable for fresh review. |
| 2084 | Initial | 1 | 2 | 1 | 2 | 0 | 6 | FAIL. The on-screen principles support living nearby rather than together and respecting children's private lives. They do not establish that `Nhiều người bảo... dồn hết cho con cái rồi nương tựa`. The closing `Trong 5 điều này... khó thực hiện nhất?` also repeats 2092's formula. |
| 1976 | Initial | 2 | 2 | 2 | 2 | 1 | 9 | PASS. The visible demonstration and captured seller speech support softness, stretch, elastic waist and return to shape; the preference question relates to the displayed trousers. This is source-grounding acceptance, not independent long-term product-performance certification. |
| 2034 | Initial | 2 | 2 | 2 | 1 | 2 | 9 | PASS. The source visibly contains the frog/snake and sea/people metaphor quoted in the draft. It is reviewed as a reflection on that metaphor, not as zoological evidence. |

Current result: **9 PASS, 2 pending source verification, 4 FAIL**. Sample 2061 additionally lacks its source. These are this reviewer's scores, not a rewrite of the earlier preliminary review. The historical `14/15` remains preserved as an earlier assessment; it does not satisfy this delegated sign-off.

## Smallest prompt defect and repair path

The existing conversation prompt prohibits inferred fears for an age/gender group, but it does not clearly generalize that instruction to unsubstantiated social premises such as `Nhiều người...`. The model uses such premises to create a conversational hook even when the source only supplies a list of principles. The general factual rule also has not prevented an unsupported superiority comparison or turning a maxim into assured real-world results.

A narrow change can stay within Step 2's existing two-file scope, `app/core/orchestrator.py` and `tests/test_caption_prompt_contract.py`:

1. Explicitly forbid inventing audience behavior, beliefs, fears or attributed sayings as an opening, including an unnamed crowd, unless source evidence supports it. A genuinely hypothetical situation must be labeled as hypothetical.
2. Require advice/maxims to remain attributed reflections; do not convert them into guaranteed prosperity/results or add unverified product superiority comparisons.
3. Preserve the existing rule against repeated list-selection questions and the permission to use a declarative ending. Do not require every caption to ask a question or add a keyword-based production rejection rule for every occurrence of `nhiều người`.

This review does not implement those changes and does not certify that a new instruction alone fixes the observed outputs.

## Manual editorial candidate for 2061

**MANUAL DRAFT ONLY — NOT GENERATED PROOF, NOT ACCEPTED SAMPLE.** It is based on the earlier recorded frame observations and still requires the original source to be recovered and checked:

> Lời nhắc về gia đạo đặt sự hiền hòa của cha mẹ, sự đồng lòng của vợ chồng và nếp nhà ngăn nắp cạnh nhau. Những điều nhỏ hằng ngày cũng đáng để cả nhà cùng chăm chút. Nhà bạn có thói quen nào giúp mọi người dễ nói chuyện với nhau hơn?

This removes the invented crowd premise and the prosperity assurance, and offers one specific direction for a response. It must not be stored as if the provider generated it or used to claim the orchestrator passed.

## Harness and bounded continuation

No reusable generation harness was found in the checked `reports/`, `scripts/` or `/tmp` locations. The existing `/tmp/toolsauto-caption-prompt-audit-20261121.py` is an old AST-only diagnostic with mocked AI and assertions for the pre-fix bug. It is **not** a generation harness and should not be run to claim a new generation result.

The actual isolation requirements remain PLAN-190's sample-review section: call the orchestrator directly with copied, hash-checked assets; redirect thumbnails/audio/transcript temporary files and pipeline runtime state; use a read-only settings snapshot; stub scheduler/notifier; block RPA/shared cookies/browser fallback; record every facade attempt and actual API fallback; never call the live material service/router/processor/worker.

Recommended next bounded scope:

1. Recover the exact 2033/2032/2061 assets and match their manifest SHA256 values. Do not substitute another video or synthesize missing source evidence. If recovery fails, retain the source gate as pending.
2. Apply and verify the narrow two-file prompt change above, then preserve the previous batch and metadata unchanged.
3. Before any additional real generation, record an explicit amendment to the original one-rewrite-per-sample budget under the owner's continuation. A first **single 2061 run** can be a bounded diagnostic only after its source is recovered, with at most one facade call and no automatic retry; it cannot repair the other failed samples or approve all 15. Keep provider error/low-quality output pending.
4. To attempt complete AC8 acceptance, separately enumerate the other factual failures 2085/2071/2084 and every additional permitted call. Do not treat the unused numerical difference between 23 and 30 calls as permission to exceed the original per-sample rewrite cap. Re-review all 15 selected final outputs together for variety and factual grounding.

Owner-delegated review is complete; **quality sign-off is REJECTED**. The remaining blocker is evidence/output quality, not the absence of a reviewer identity. No rollout or runtime change follows from this report.

# PLAN-201 phase1B — bounded Thread context reader

Software scope: scanner.py, browser.py, new tests/test_threads_context_reader.py only. No runtime, config, process, model, browser, provider, production DB or public action.

## Actual verification

Final command and output in pytest-final.txt and pytest-final-junit.xml:

171 passed,232deselected in6.26s; SOCKET_CONNECT_ATTEMPTS=0; VERIFY_EXIT=0.
61new context-reader cases +110existing Growth browser/context contracts. RuffF/E9exit0; diffcheck0. All40existing functions except two intentionally extended metadata parsers have identical AST; every existingmethodsignature/default is unchanged. Sender/create_post/reply/strict reader bodies are unchanged in this phase. Source hashes match before/after tests in verification.json.

## API

ScannedPost retains positional/default compatibility and adds media_presence:bool|None, media_understanding:unknown/unread/not_applicable, bounded media_context_sha256 (metadata fingerprint only), parent_thread_id/root_thread_id/reply_to_author. Missing media is unknown, never false; no media interpretation or download.

GrowthBrowser.read_thread_context(post_url,own_handle=None,focus_thread_id=None,expected_root_id=None,max_turns=6)->ThreadContext. Pure browser.thread_context_from_payloads also accepts max_nodes<=12000. Reads one canonical HTTPS Threads page in the existing session, existing wide/strict payload reader, no click/media fetch. Checkpoints propagate to the existing account-disable handler; ordinary reads fail held.

ThreadContext fields: status complete/ambiguous/held,reason,source_url,root,target,parent,turns,observed_at,context_hash,order_basis,truncated,media_presence,media_understanding,own_handle,scope=bounded_visible_branch.

Each ThreadContextTurn carries post,speaker_role(self/root_author/other),parent_thread_id,order,is_self_continuation,is_author_continuation,directed_to_self. Supports own-original incoming comments and replies to our existing comment without attributing another commenter continuation to the root author.

Bounds: at most6turns plus separate root;16payloads/128posts/12000nodes/depth40/16000selectedtextchars. Metadata fingerprint has its own1024node/depth12/16000char limit. Missing identity/root/parent/order, conflicts, redirection or budget excess is explicitly held/ambiguous. NativeIDs resolve only against observed code/identity. Unknown siblings are not silently chronologically sorted. Body/identity/topology/media fingerprint bind the context hash; observation time does not. Same-presence changed media invalidates binding; conflicting duplicate media is ambiguous.

## Limits

Complete means bounded visible TEXT topology, not the full server-side thread or understanding of media. Phase1A/3must still evaluate topic/fact policy and hold media-dependent content. Novision route introduced. Explicit original/parent relationships must exist; sparse/DOM-only payload context is conservatively held. Old scan/DOM fallback contracts remain available unchanged. Integration is not enabled by this helper.

Historical first runs166pass then168pass are retained; unused testimport and conservative edge/binding checks were completed before final proof. No source outside phase scope changed by this agent.

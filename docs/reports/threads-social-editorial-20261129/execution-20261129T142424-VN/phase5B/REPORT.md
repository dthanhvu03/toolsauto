# PLAN201 phase5B software verification

Scope: existing app/features/threads/growth/config.py, app/core/settings.py; new tests/test_threads_social_config.py. Input byte/readback backups are under before/. No roleJSON/runtime settings/prodDB writes, process operation, provider/model/browser/public/customer action, commit or push.

Actual final single targeted run:

```text
74 passed in 2.37s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
```

Command/rawoutput: pytest-final.txt; machine-readable tests: pytest-final-junit.xml. Earlier72pass output retained in pytest-first.txt, superseded by2mixed-malformed-flag regressions. RuffF/E9 all3filesPASS/exit0; AST3PASS; scopeddiffcheck0. Before/after test hashes equal; verification.json contains hashes and AST checks.

AST comparison proves all24oldconfighelper/class definitions except WorkerConfig/load_worker_config unchanged, alloldWorkerConfigfieldprefix unchanged, all178existingregistryentries unchanged, and everyoldsettingshelper unchanged. Exactly11newregistrykeys added. Existing replydefaults/rolecaps/oldownslots not altered.

Coverage: dataclass+registrydefaultoff, approved3original/3opener/2continuation/10candidate/3draft/4source maxima, rolewrite/settingswrite prohibition, validISOoffset/Z/exact7daywindow, absent/malformed/naive/reversed/overlong dates, startinclusive/endexclusive, featureoff/expiryadoption, strictboolflags, badslots/duplicates, rawlimitclamp and directdataclassfailclosed, settingsoutagefailclosed. API.md states future worker/publisher integration responsibilities.

Execution Done. Cần Claude Code verify + handoff. Phase5B software only; not activated.

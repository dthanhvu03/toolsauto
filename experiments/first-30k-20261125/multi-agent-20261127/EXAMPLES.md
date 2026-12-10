# PLAN199 — bốn agent phối hợp: ví dụ cô lập

Tất cả model/browser/claim/record đều giả; state chỉ trong TemporaryDirectory. posted_verified trong ví dụ là mô phỏng. Không có bài gửi, model call hoặc tiền thật.

Lệnh thực tế:
```sh
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/multi-agent-20261127/examples-runner.txt
```

## four_roles_verified_fake_action

```json
{
  "outcome": "analyzed",
  "original_ids": [
    1
  ],
  "metadata": {
    "schema_version": 1,
    "status": "complete",
    "reused": false,
    "calls": 4,
    "call_count": 4,
    "token_cap_usage": 5400,
    "roles": {
      "coordinator": "completed",
      "filter": "completed",
      "classifier": "completed",
      "action": "completed"
    },
    "filter": {
      "total": 1,
      "kept": 1,
      "rejected": 0
    },
    "original_ids": [
      1
    ]
  },
  "role_calls": [
    {
      "role": "coordinator",
      "max_output_tokens": 400,
      "prompt_sha256": "2b268b34d0e5c952b524389804a726e1edbf5f94d2f312bff82f35739593830f"
    },
    {
      "role": "filter",
      "max_output_tokens": 1200,
      "prompt_sha256": "3c0b7e7c4f39c8b839e5a11f131c56f929c96ea3016f4394fa17aa6286f92810"
    },
    {
      "role": "classifier",
      "max_output_tokens": 2400,
      "prompt_sha256": "174dc21db1c7c65cc05bc3967efc780ff19a9b74a43227fbf9d7a7448fca715f"
    },
    {
      "role": "action",
      "max_output_tokens": 1400,
      "prompt_sha256": "138bf911a3627c8817b88ce3b6192cdedd1e401577956de998f39169586f1d3f"
    }
  ],
  "job_status": "posted_verified",
  "case": "four_roles_verified_fake_action",
  "simulated_only": true,
  "fake_browser_calls": 1,
  "fake_counts": {
    "claims": 1,
    "records": 1
  },
  "replay_executor_result": false,
  "final_ready_phase": null,
  "final_decision": {
    "status": "valid",
    "records": [
      {
        "action": "hoi_ro",
        "can_help": true,
        "evidence": "Mình muốn mua tai nghe Bluetooth Sony số 1 nhưng chưa chọn được loại.",
        "id": 1,
        "label": "hoi_mua",
        "missing": "Ngân sách",
        "need": "Chọn tai nghe Bluetooth Sony phù hợp.",
        "product": "",
        "reason": "Cần làm rõ ngân sách mà chủ bài chưa cung cấp.",
        "reason_code": "missing_context",
        "reply": "Bạn dự tính ngân sách khoảng bao nhiêu?",
        "state": "unclear",
        "support": ""
      }
    ],
    "choose": 1,
    "next_query": null,
    "diagnostic": {
      "status": "valid",
      "text_length": 437,
      "output_type": "str",
      "errors": [],
      "sample": "{\"choose\":1,\"next_query\":null,\"posts\":[{\"action\":\"hoi_ro\",\"can_help\":true,\"evidence\":\"Mình muốn mua tai nghe Bluetooth Sony số 1 nhưng chưa chọn được loại.\",\"id\":1,\"label\":\"hoi_mua\",\"missing\":\"Ngân sách\",\"need\":\"Chọn tai nghe Bluetooth Sony"
    }
  }
}
```

Đầu ra đã kiểm tra của từng role:
```json
[
  {
    "role": "coordinator",
    "payload": {
      "decision": "process",
      "reason": "Có bài mới cần lọc và phân loại."
    }
  },
  {
    "role": "filter",
    "payload": {
      "posts": [
        {
          "id": 1,
          "keep": true,
          "evidence": "Mình muốn mua tai nghe Bluetooth Sony số 1 nhưng chưa chọn được loại.",
          "reason": "Giữ bài để đánh giá nhu cầu."
        }
      ]
    }
  },
  {
    "role": "classifier",
    "payload": {
      "posts": [
        {
          "id": 1,
          "label": "hoi_mua",
          "need": "Chọn tai nghe Bluetooth Sony phù hợp.",
          "evidence": "Mình muốn mua tai nghe Bluetooth Sony số 1 nhưng chưa chọn được loại.",
          "state": "unclear",
          "missing": "Ngân sách",
          "can_help": true,
          "reason_code": "missing_context",
          "reason": "Chưa biết ngân sách để tư vấn cho phù hợp.",
          "product": ""
        }
      ],
      "next_query": null
    }
  },
  {
    "role": "action",
    "payload": {
      "choose": 1,
      "action": "hoi_ro",
      "reply": "Bạn dự tính ngân sách khoảng bao nhiêu?",
      "support": "",
      "reason_code": "missing_context",
      "reason": "Cần làm rõ ngân sách mà chủ bài chưa cung cấp."
    }
  }
]
```

## uncertain_action_no_replay

```json
{
  "outcome": "analyzed",
  "original_ids": [
    1
  ],
  "metadata": {
    "schema_version": 1,
    "status": "complete",
    "reused": false,
    "calls": 4,
    "call_count": 4,
    "token_cap_usage": 5400,
    "roles": {
      "coordinator": "completed",
      "filter": "completed",
      "classifier": "completed",
      "action": "completed"
    },
    "filter": {
      "total": 1,
      "kept": 1,
      "rejected": 0
    },
    "original_ids": [
      1
    ]
  },
  "role_calls": [
    {
      "role": "coordinator",
      "max_output_tokens": 400,
      "prompt_sha256": "4b2776322c5eb06f964276475ed77c1ed2f2c120864b2b18ebaca6096dc830c0"
    },
    {
      "role": "filter",
      "max_output_tokens": 1200,
      "prompt_sha256": "4bec00416ce3ff76a9d26d860abd3f3607a0784fdd6790da6711918190b74b29"
    },
    {
      "role": "classifier",
      "max_output_tokens": 2400,
      "prompt_sha256": "93a572dd91d9b135c7d7c69ff66906c87886c382deca105745f9e5ae6ca610b2"
    },
    {
      "role": "action",
      "max_output_tokens": 1400,
      "prompt_sha256": "8e379c88989bae155f2dfb1678eee94f81d45dd919331df5aad610cbe0ef0ea4"
    }
  ],
  "job_status": "unknown",
  "case": "uncertain_action_no_replay",
  "simulated_only": true,
  "fake_browser_calls": 1,
  "fake_counts": {
    "claims": 1,
    "records": 0
  },
  "replay_executor_result": false,
  "final_ready_phase": "unknown",
  "final_decision": {
    "status": "valid",
    "records": [
      {
        "action": "hoi_ro",
        "can_help": true,
        "evidence": "Mình muốn mua tai nghe Bluetooth Sony số 1 nhưng chưa chọn được loại.",
        "id": 1,
        "label": "hoi_mua",
        "missing": "Ngân sách",
        "need": "Chọn tai nghe Bluetooth Sony phù hợp.",
        "product": "",
        "reason": "Cần làm rõ ngân sách mà chủ bài chưa cung cấp.",
        "reason_code": "missing_context",
        "reply": "Bạn dự tính ngân sách khoảng bao nhiêu?",
        "state": "unclear",
        "support": ""
      }
    ],
    "choose": 1,
    "next_query": null,
    "diagnostic": {
      "status": "valid",
      "text_length": 437,
      "output_type": "str",
      "errors": [],
      "sample": "{\"choose\":1,\"next_query\":null,\"posts\":[{\"action\":\"hoi_ro\",\"can_help\":true,\"evidence\":\"Mình muốn mua tai nghe Bluetooth Sony số 1 nhưng chưa chọn được loại.\",\"id\":1,\"label\":\"hoi_mua\",\"missing\":\"Ngân sách\",\"need\":\"Chọn tai nghe Bluetooth Sony"
    }
  }
}
```

## filter_id_mapping

```json
{
  "case": "filter_id_mapping",
  "outcome": "analyzed",
  "original_ids": [
    2,
    3
  ],
  "metadata": {
    "schema_version": 1,
    "status": "complete",
    "reused": false,
    "calls": 4,
    "call_count": 4,
    "token_cap_usage": 5400,
    "roles": {
      "coordinator": "completed",
      "filter": "completed",
      "classifier": "completed",
      "action": "completed"
    },
    "filter": {
      "total": 3,
      "kept": 2,
      "rejected": 1
    },
    "original_ids": [
      2,
      3
    ]
  },
  "role_calls": [
    {
      "role": "coordinator",
      "max_output_tokens": 400,
      "prompt_sha256": "f9cb7666155075c5265719f91132a92a6c1967682b5a5e0ab1f3e0c68160f42f"
    },
    {
      "role": "filter",
      "max_output_tokens": 1200,
      "prompt_sha256": "027d93f350fc369209e62478a4920a0aa37de73f78a62356d5534a151c6e8b9e"
    },
    {
      "role": "classifier",
      "max_output_tokens": 2400,
      "prompt_sha256": "f9f1b6be05d40d69206e8d73b03435cd4a2d9f800d41319c195a2f41eeb4f8b3"
    },
    {
      "role": "action",
      "max_output_tokens": 1400,
      "prompt_sha256": "ae02ae2b6baa580cfc87bb5d240d8b9ed1aae97f2eff8d6d5ac634eeef1cf765"
    }
  ],
  "job_status": "complete",
  "final_decision": {
    "status": "valid",
    "records": [
      {
        "action": "hoi_ro",
        "can_help": true,
        "evidence": "Mình muốn mua tai nghe Bluetooth Sony số 2 nhưng chưa chọn được loại.",
        "id": 1,
        "label": "hoi_mua",
        "missing": "Ngân sách",
        "need": "Chọn tai nghe Bluetooth Sony phù hợp.",
        "product": "",
        "reason": "Cần làm rõ ngân sách mà chủ bài chưa cung cấp.",
        "reason_code": "missing_context",
        "reply": "Bạn dự tính ngân sách khoảng bao nhiêu?",
        "state": "unclear",
        "support": ""
      },
      {
        "action": "bo_qua",
        "can_help": true,
        "evidence": "Mình muốn mua tai nghe Bluetooth Sony số 3 nhưng chưa chọn được loại.",
        "id": 2,
        "label": "hoi_mua",
        "missing": "Ngân sách",
        "need": "Chọn tai nghe Bluetooth Sony phù hợp.",
        "product": "",
        "reason": "Chưa biết ngân sách để tư vấn cho phù hợp.",
        "reason_code": "missing_context",
        "reply": "",
        "state": "unclear"
      }
    ],
    "choose": 1,
    "next_query": null,
    "diagnostic": {
      "status": "valid",
      "text_length": 778,
      "output_type": "str",
      "errors": [],
      "sample": "{\"choose\":1,\"next_query\":null,\"posts\":[{\"action\":\"hoi_ro\",\"can_help\":true,\"evidence\":\"Mình muốn mua tai nghe Bluetooth Sony số 2 nhưng chưa chọn được loại.\",\"id\":1,\"label\":\"hoi_mua\",\"missing\":\"Ngân sách\",\"need\":\"Chọn tai nghe Bluetooth Sony"
    }
  }
}
```

## coordinator_rest

```json
{
  "case": "coordinator_rest",
  "outcome": "coordinator_rest",
  "original_ids": [
    1
  ],
  "metadata": {
    "schema_version": 1,
    "status": "rest",
    "reused": false,
    "calls": 1,
    "call_count": 1,
    "token_cap_usage": 400,
    "roles": {
      "coordinator": "completed",
      "filter": "not_run",
      "classifier": "not_run",
      "action": "not_run"
    },
    "filter": {
      "total": 1,
      "kept": 0,
      "rejected": 0
    },
    "original_ids": [
      1
    ]
  },
  "role_calls": [
    {
      "role": "coordinator",
      "max_output_tokens": 400,
      "prompt_sha256": "896f84662a5414760cd702dd72865b3ba85d9ba69c870d5f6d68755de9e4c507"
    }
  ],
  "job_status": "rest",
  "final_decision": {
    "status": "not_run",
    "records": [],
    "choose": 0,
    "next_query": null,
    "diagnostic": {
      "status": "not_run",
      "text_length": 0,
      "output_type": "str",
      "errors": [
        "coordinator_rest"
      ],
      "sample": ""
    }
  }
}
```

## filtered_out

```json
{
  "case": "filtered_out",
  "outcome": "filtered_out",
  "original_ids": [],
  "metadata": {
    "schema_version": 1,
    "status": "filtered_out",
    "reused": false,
    "calls": 2,
    "call_count": 2,
    "token_cap_usage": 1600,
    "roles": {
      "coordinator": "completed",
      "filter": "completed",
      "classifier": "not_run",
      "action": "not_run"
    },
    "filter": {
      "total": 1,
      "kept": 0,
      "rejected": 1
    },
    "original_ids": []
  },
  "role_calls": [
    {
      "role": "coordinator",
      "max_output_tokens": 400,
      "prompt_sha256": "36021cdc6e30d43f8dc38afe88a9ca30e6e4372a99e7d5e0ea414cdb46dc0b9c"
    },
    {
      "role": "filter",
      "max_output_tokens": 1200,
      "prompt_sha256": "ce25a1a63d15f26ca5288db2bd6d4c2bbbed61979150cc4810696ed61cb32581"
    }
  ],
  "job_status": "filtered_out",
  "final_decision": {
    "status": "not_run",
    "records": [],
    "choose": 0,
    "next_query": null,
    "diagnostic": {
      "status": "not_run",
      "text_length": 0,
      "output_type": "str",
      "errors": [
        "filtered_out"
      ],
      "sample": ""
    }
  }
}
```

## classifier_invalid_json

```json
{
  "case": "classifier_invalid_json",
  "outcome": "analysis_error",
  "original_ids": [
    1
  ],
  "metadata": {
    "schema_version": 1,
    "status": "terminal_error",
    "reused": false,
    "calls": 3,
    "call_count": 3,
    "token_cap_usage": 4000,
    "roles": {
      "coordinator": "completed",
      "filter": "completed",
      "classifier": "failed",
      "action": "not_run"
    },
    "filter": {
      "total": 1,
      "kept": 1,
      "rejected": 0
    },
    "original_ids": [
      1
    ]
  },
  "role_calls": [
    {
      "role": "coordinator",
      "max_output_tokens": 400,
      "prompt_sha256": "3e42af8c4f844f144f3b832f2c653f1242fe68fa4f44a6afd3ef4c144befdc08"
    },
    {
      "role": "filter",
      "max_output_tokens": 1200,
      "prompt_sha256": "92d4e0a2d883672c7294382a838869965f90669a7b73dd18ddcafcf8a6b4da71"
    },
    {
      "role": "classifier",
      "max_output_tokens": 2400,
      "prompt_sha256": "52c6eeba0809c50d31f693b23bf70645b8f1dbae98d8d8d42fa1d5d9e2a7bc9f"
    }
  ],
  "job_status": "terminal_error",
  "final_decision": {
    "status": "invalid_json",
    "records": [],
    "choose": 0,
    "next_query": null,
    "diagnostic": {
      "status": "invalid_json",
      "text_length": 8,
      "output_type": "str",
      "errors": [
        "json_error_at:0"
      ],
      "sample": "not JSON"
    }
  }
}
```

## wrapped_timeout

```json
{
  "case": "wrapped_timeout",
  "outcome": "analysis_error",
  "original_ids": [
    1
  ],
  "metadata": {
    "schema_version": 1,
    "status": "terminal_error",
    "reused": false,
    "calls": 1,
    "call_count": 1,
    "token_cap_usage": 400,
    "roles": {
      "coordinator": "failed",
      "filter": "not_run",
      "classifier": "not_run",
      "action": "not_run"
    },
    "filter": {
      "total": 1,
      "kept": 0,
      "rejected": 0
    },
    "original_ids": [
      1
    ]
  },
  "role_calls": [
    {
      "role": "coordinator",
      "max_output_tokens": 400,
      "prompt_sha256": "8f7edeb9f58c47509a1e4ad8f370bd5c97225e84aea15560111b1afe5ff2941c"
    }
  ],
  "job_status": "terminal_error",
  "final_decision": {
    "status": "timeout",
    "records": [],
    "choose": 0,
    "next_query": null,
    "diagnostic": {
      "status": "timeout",
      "text_length": 0,
      "output_type": "str",
      "errors": [
        "timeout"
      ],
      "sample": ""
    }
  }
}
```

## restart_reuses_coordinator

```json
{
  "case": "restart_reuses_coordinator",
  "prior_requests": 1,
  "remaining_requests": 3,
  "original_run_reused": true,
  "outcome": "analyzed",
  "original_ids": [
    1
  ],
  "metadata": {
    "schema_version": 1,
    "status": "complete",
    "reused": false,
    "calls": 4,
    "call_count": 4,
    "token_cap_usage": 5400,
    "roles": {
      "coordinator": "completed",
      "filter": "completed",
      "classifier": "completed",
      "action": "completed"
    },
    "filter": {
      "total": 1,
      "kept": 1,
      "rejected": 0
    },
    "original_ids": [
      1
    ]
  },
  "role_calls": [
    {
      "role": "coordinator",
      "max_output_tokens": 400,
      "prompt_sha256": "03e1342edc5e23cc53e93c45a65706cd013da9e77dc392507ccde0094759573a"
    },
    {
      "role": "filter",
      "max_output_tokens": 1200,
      "prompt_sha256": "72dc6d7d9a324a2ef02446533662642eb0e258f99a2ed6164a27d035c7f68615"
    },
    {
      "role": "classifier",
      "max_output_tokens": 2400,
      "prompt_sha256": "a7581f1637ce98dd7359663f059d53813eb7bc3e4d0aff7d436ae1cd36ba829d"
    },
    {
      "role": "action",
      "max_output_tokens": 1400,
      "prompt_sha256": "34fba52ea089857c6b03086305b321bf1353d1e8943306aa319fd95ae5e32027"
    }
  ],
  "job_status": "complete",
  "final_decision": {
    "status": "valid",
    "records": [
      {
        "action": "hoi_ro",
        "can_help": true,
        "evidence": "Mình muốn mua tai nghe Bluetooth Sony số 1 nhưng chưa chọn được loại.",
        "id": 1,
        "label": "hoi_mua",
        "missing": "Ngân sách",
        "need": "Chọn tai nghe Bluetooth Sony phù hợp.",
        "product": "",
        "reason": "Cần làm rõ ngân sách mà chủ bài chưa cung cấp.",
        "reason_code": "missing_context",
        "reply": "Bạn dự tính ngân sách khoảng bao nhiêu?",
        "state": "unclear",
        "support": ""
      }
    ],
    "choose": 1,
    "next_query": null,
    "diagnostic": {
      "status": "valid",
      "text_length": 437,
      "output_type": "str",
      "errors": [],
      "sample": "{\"choose\":1,\"next_query\":null,\"posts\":[{\"action\":\"hoi_ro\",\"can_help\":true,\"evidence\":\"Mình muốn mua tai nghe Bluetooth Sony số 1 nhưng chưa chọn được loại.\",\"id\":1,\"label\":\"hoi_mua\",\"missing\":\"Ngân sách\",\"need\":\"Chọn tai nghe Bluetooth Sony"
    }
  }
}
```

Chi tiết handoff hashes/payload và source hashes trong examples.json.

Socket connection attempts: 0. Synchronous HTTP180s là admission/postreturn deadline, không phải hard wall-clock cancellation.

# Demo workloads

Three realistic Claude API workloads with real production-style logs, for trying `triage` on
something closer to real traffic than the small samples in `examples/`.

| Folder | The app | Production model | Data |
|---|---|---|---|
| [`support-tickets/`](support-tickets/DATA.md) | Route support tickets (queue, priority, sentiment...) | Opus 5.5 | 300 synthetic tickets |
| [`invoices/`](invoices/DATA.md) | Extract invoices into JSON | Sonnet 5.5 | 300 synthetic invoices from a public dataset |
| [`contracts/`](contracts/DATA.md) | Review contracts for risky clauses | Opus 5.5 | 50 real SEC-filed contracts (CUAD) |

Each `replay.jsonl` is a log of real requests and real answers (recorded 17 Dec 2026). Each `report/` holds the `triage simulate --noise-floor` run on it, including `triage-simulate-outcomes.jsonl` (every per-request answer and grade, so `triage report` and `triage route` work offline); `route-*/` holds `triage route` results, in the
format `triage simulate` reads. Sources and licences: [`DATA_LICENSES.md`](DATA_LICENSES.md).

```bash
uv run triage audit "examples/workloads/*/replay.jsonl" -o reports/                       # free
uv run triage simulate examples/workloads/support-tickets/replay.jsonl \
  -t claude-haiku-5-5 -t claude-sonnet-5-5 --volume ticket-routing=40000 --dry-run         # free
```

Rebuild everything with [`scripts/build_workloads.py`](../../scripts/build_workloads.py)
(`inputs` is free; `tickets` and `baseline` call the API).

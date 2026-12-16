# Phase 2 deployment record

Verified on December 15, 2026 at 03:36 UTC in us-east-2. The 2026-12-11 FDA ZIP SHA-256 was e0074a0f5b3f59752addb8d1e89e494487b7ca4b993ffb2ce0c04c72c8b13fa8.

| Successful Glue run | Execution seconds | DPU-seconds |
|---|---:|---:|
| Extraction | 63 | 126 |
| Private load | 98 | 196 |
| Replay and controlled rollback | 101 | 202 |

Glue initially declined the replay request at its concurrency limit. The retry ran with the dedicated ETL role after bootstrap cleanup. RDS PostgreSQL 18.3 reported one loaded batch and one replay. The initial batch took 0.551046 seconds inside the pipeline. Raw staging contained 1,596 records for batch 1. One exact duplicate was logged, one warning was retained and zero records were rejected. Clean staging, facts, Parquet and Athena agreed on 1,595 presentations. No fact referenced an invalid version. Replay preserved the counts. The isolated control changed one episode, left 1,594 unchanged and rolled back. One real release supports no observed transitions.

The six production Athena queries took 5,215 ms in aggregate and scanned 61,252 bytes. PostgreSQL and Athena agreed across 20 posting-age rows, 3 status groups, 105 manufacturer groups, 9 reason groups, 10 availability groups and zero transitions. The previous six validation queries scanned 61,165 bytes. Local evidence files under .local include loaded.json, replay.json and pharma_snapshots.json. Run .venv/bin/python aws/reconcile_cloud.py to compare them offline.

The two temporary interface endpoints and bootstrap secret were removed. Only the S3 gateway endpoint and dedicated ETL secret remain in the project endpoint and secret inventories. RDS is private. Extraction and loading are on demand. See README.md for release-specific constraints.

Cost Explorer returned no tagged line items and marked the day estimated. Approximate list-price subtotal for 524 DPU-seconds, two partial endpoint hours, twelve minimum-size Athena scans and two Cost Explorer requests was USD 0.105. This excludes secret prorating, logs, S3, minor request and data processing charges, and existing RDS costs. It is not a final invoice.

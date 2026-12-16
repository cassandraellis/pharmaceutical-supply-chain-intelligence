# Recorded test results



The final recorded local run passed **12 of 12 tests in 1.753 seconds**. The first ten are in [test_pipeline.py](../tests/test_pipeline.py). The final two are in [test_controlled.py](../tests/test_controlled.py) and [test_reconcile.py](../tests/test_reconcile.py).

| Automated test | Recorded result |
|---|---|
| test_counts | Pass — 1,596 received, 1,595 accepted, one duplicate, no rejects, one warning and 148 manufacturer names |
| test_replay | Pass — episode, fact and version counts unchanged |
| test_incomplete | Pass — truncated input failed with a durable audit error |
| test_rollback | Pass — duplicate fact violation rolled back and preserved 1,595 open versions |
| test_reject | Pass — missing NDC failed validation |
| test_queries | Pass — five PostgreSQL analyses ran, totals agreed and the baseline had no transitions |
| test_parquet | Pass — 1,595 unique episodes and correct observation date |
| test_s3_contract | Pass — offline stub verified conditional upload arguments |
| test_quarantine | Pass — missing company generated a rejected-row issue under rollback |
| test_hash_sensitivity | Pass — distinct observed state combinations had distinct hashes |
| test_change_and_rollback | Pass — controlled change, version intervals, replay and rollback verified |
| test_postgres_and_parquet | Pass — all local PostgreSQL rows and fields matched the local Parquet export |

### AWS execution

| Glue operation | Execution time | DPU-seconds |
|---|---:|---:|
| FDA extraction | 63 s | 126 |
| Initial private load | 98 s | 196 |
| Private replay and rollback | 101 s | 202 |
| Total successful execution | 262 s | 524 |

The measured PostgreSQL batch took 0.551046 seconds within the initial job. Glue initially declined a replay request at the concurrency limit. Bounded retry succeeded. Execution times exclude queuing and endpoint setup.

The six production Athena queries took 5.215 seconds in aggregate and scanned 61,252 bytes. Earlier validation against the local Parquet copy took 4.214 seconds and scanned 61,165 bytes. [Cross-engine reconciliation](../aws/reconcile_cloud.py) matched the common output columns of all six production result sets against both PostgreSQL reports. This comparison covered analytical results. The field-by-field comparison was local.


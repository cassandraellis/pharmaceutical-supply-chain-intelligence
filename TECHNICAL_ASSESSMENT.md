# Pharmaceutical Supply Chain Disruption Intelligence
## Technical assessment | December 16, 2026

**The on-demand pipeline passed end-to-end verification for the 11 December 2026 openFDA Drug Shortages release.** It preserved 1,596 input rows and produced 1,595 unique presentation observations in PostgreSQL, Parquet and Athena. Replaying the same release added no warehouse facts. One real release establishes a baseline. The only tested change was a controlled transaction that rolled back.

This assessment uses the [deployment record](PHASE2.md), saved reports and implementation as of the last verification on 15 December at 03:36 UTC. It adds no new execution, billing or infrastructure observations.

## Reconciliation and quality

| Stage or outcome | Records | Interpretation |
|---|---:|---|
| FDA ZIP and S3 raw archive | 1,596 | Same verified archive |
| staging.raw | 1,596 | All input objects retained for the initial batch |
| Exact duplicate logged | 1 | Later copy excluded |
| Rejected | 0 | No invalid or ambiguous input remained after deduplication |
| Warning | 1 | Accepted with an identifier mismatch |
| staging.clean | 1,595 | Accepted initial batch |
| warehouse.dim_episode | 1,595 | Distinct presentation episodes |
| warehouse.dim_version | 1,595 | Initial open states |
| warehouse.fact_snapshot | 1,595 | One fact per episode on the release date |
| Curated S3 Parquet | 1,595 | One production snapshot |
| Athena production partition | 1,595 | 1,112 current + 423 to be discontinued + 60 resolved |
| Facts outside their version interval | 0 | Reconciliation passed |

**The difference is one exact duplicate for package NDC `65862-618-90`.** Both raw rows remain traceable. The first copy went into clean staging and the later copy generated a duplicate issue. The warning for `71288-205-03` arose because its top-level NDC was absent from the related package array. That row stayed in the warehouse.

The source contains 1,568 distinct top-level package NDCs. Adding company and posting date yields 1,592 combinations. Three pairs still differ by presentation, including two strengths associated with `57664-048-88`. Keeping presentation in the identity preserves these distinctions.

Counts above refer to the successful initial batch. Each retry retains separate staging and audit evidence. [Reconciliation SQL](sql/reconcile.sql) filters for loaded batches. Counting the entire staging history would include replay attempts. The local load and replay reports both show the same production facts.

## PostgreSQL model

The private RDS instance runs PostgreSQL 18.3. The pipeline connected to `pharma_db` with a dedicated ETL role. See [DDL](sql/schema.sql) and [warehouse load](sql/load.sql).

| Relation | Key and relationship |
|---|---|
| audit.batch | Identity id per attempt. A partial unique index permits one loaded batch per observation date. Holds release digest, timings, outcome and processing counts. |
| staging.raw | Primary key (batch, line). Batch references audit.batch. Payload is JSONB. |
| audit.issue | Identity id. Batch references audit.batch. When present, line links to staging.raw. Kinds are duplicate, reject, warning and error. |
| staging.clean | Primary key (batch, line) also references staging.raw. Unique per batch, NDC, company, posted date and presentation. |
| warehouse.dim_company | Unique reporting company name with surrogate id. |
| warehouse.dim_product | Unique pair of package NDC and presentation with surrogate id. |
| warehouse.dim_episode | Surrogate id. Unique product FK, company FK and initial posting date combination. |
| warehouse.dim_version | Surrogate id and episode FK. Unique episode and valid_from. Partial index permits one open version per episode. |
| warehouse.fact_snapshot | Primary key (observed, episode). Composite FK (episode, version) enforces version ownership. Unique (batch, line) references staging.clean. |
| warehouse.dim_manufacturer | Unique enriched manufacturer name with surrogate id. |
| warehouse.bridge_manufacturer | Primary key (observed, episode, manufacturer). Links a snapshot to zero or more manufacturers. |
| warehouse.snapshot | Reporting view joining the fact to episode, product, company and version. |

Company represents the reporting organization. Manufacturer comes from nested FDA enrichment. Categories remain arrays, and identifiers remain in the fact’s JSONB enrichment. This prevents unrelated identifier arrays from multiplying observations. The fact retains the release-specific drug, form, update date and update type. A date index is implicit in the fact primary key, with a second index for episode history.

## Extraction, validation and incremental processing

1. [Glue extraction](aws/extract.py) retrieves the official ZIP, checks its record total and stores the archive by release date and SHA-256 digest. The [private job](aws/cloud_load.py) validates the digest against the object key and verifies the RDS TLS certificate.
2. [Python ETL](pipeline.py) records the attempt and stages the raw objects. The release date comes from FDA metadata. Empty, partial or skipped releases fail before warehouse promotion.
3. The loader collapses whitespace, maps empty optional strings to nulls, preserves NDC leading zeros, requires three numeric NDC segments and parses US dates. It validates update chronology, required names, presentation, update type, status, category and nested array structures. Current records require availability. Discontinuation records require a discontinuation date. Missing enrichment is permitted. Categories are sorted and deduplicated.
4. A SHA-256 hash of JSON with sorted object keys identifies exact duplicate objects. Conflicting distinct rows sharing the full episode key are quarantined together. Rejected rows remain in raw staging with issue records. A batch with no acceptable rows fails.
5. A transaction advisory lock serializes warehouse promotion. The same observation date and release digest produce a replay audit entry. A conflicting same-date release or a backfill requires review. The release digest is sensitive to source row order.
6. Each new complete release inserts missing dimension members and compares each episode’s state hash with its open version. A new episode opens its first version. A changed state closes the old version and inserts a replacement. An unchanged state reuses the version. Every accepted episode receives one fact for that release.
7. Warehouse changes and successful batch completion commit together after count reconciliation. Errors are recorded separately so that rollback preserves diagnostic evidence. Parquet publication follows the database commit. A publication failure needs separate monitoring and retry.

### SCD Type 2 evidence

The state hash includes status, availability, shortage reason and discontinuation date. Each validity interval includes valid_from and excludes valid_to. A null end date means last known state. An absent record generates no automatic resolution. Transition SQL requires observations in adjacent releases.

| Scenario | Observed result |
|---|---|
| Genuine FDA baseline | 1,595 initial versions and zero observed transitions. The 60 resolved presentations are source classifications. Their transition dates were not observed. |
| Identical production replay | One loaded audit entry and one replay entry. No additional facts or historical changes. |
| Controlled change in local and AWS tests | In memory, one current, available presentation was marked resolved and its availability cleared for a test date. Zero new episodes, one change and 1,594 unchanged episodes. One version closed and a replacement opened. |
| Forced rollback | Temporary fact count reached 3,190, then returned to 1,595. No control batch or control release persisted. The published Parquet file contains only the real release. |

A company or presentation correction can change the episode key. Review possible corrections before classifying recurrences. Future genuine transitions require additional independent FDA snapshots.

## Test evidence and timing

The final recorded local run passed **12 of 12 tests in 1.753 seconds**. The first ten are in [test_pipeline.py](tests/test_pipeline.py). The final two are in [test_controlled.py](tests/test_controlled.py) and [test_reconcile.py](tests/test_reconcile.py).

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

The six production Athena queries took 5.215 seconds in aggregate and scanned 61,252 bytes. Earlier validation against the local Parquet copy took 4.214 seconds and scanned 61,165 bytes. [Cross-engine reconciliation](aws/reconcile_cloud.py) matched the common output columns of all six production result sets against both PostgreSQL reports. This comparison covered analytical results. The field-by-field comparison was local.

## Pharmaceutical findings

All percentages below use 1,112 current presentation episodes unless indicated. The figures describe the December 11 release. See [PostgreSQL queries](sql/insights.sql), [Athena SQL](aws/athena.sql), [comparison SQL](aws/compare.sql) and the production results summarized below.

| Analysis | Production Athena time | Findings |
|---|---:|---|
| Age since posting | 816 ms | Atropine sulfate injection (17 current presentations) and fentanyl citrate injection (20) each had an oldest posting of 5,458 days. PostgreSQL mean ages were 4,513.4 and 3,709.6 days. These measure listing age, not continuous unavailability. |
| Status | 1,001 ms | 1,112 current, 423 to be discontinued and 60 resolved. Discontinuation notices are a distinct group. |
| Manufacturer concentration | 674 ms | Hospira 182 (16.37%), Fresenius Kabi USA 144 (12.95%) and Hikma Pharmaceuticals USA 85 (7.64%) together represented 411 (36.96%). Unreported manufacturer accounted for 70 (6.29%). Multiple labels share the weight of one presentation. These shares measure representation in the shortage data, not market share. |
| Reasons | 775 ms | Unreported 648 (58.27%), Other 189, demand increase 135, active ingredient shortage 53, manufacturing discontinuation 50, shipping delay 21, manufacturing practice compliance 13, regulatory delay 2 and inactive ingredient shortage 1. The missing reasons limit causal comparisons. |
| Availability | 608 ms | 653 Available (58.72%), 292 Unavailable (26.26%), 157 Limited Availability (14.12%) and 10 other descriptions (0.90%). These are exact labels. The last group includes recovery dates and a misspelling. |
| Status or availability transitions | 1,341 ms | Zero comparable changes across genuine snapshots. There was only one observation date. |

**Operational interpretation.** Market-level shortage status and presentation availability answer different questions. For example, 653 presentations were marked available while their shortage status remained current. A review queue should preserve the precise availability text and flag the ten nonstandard descriptions before aggregating them. Concentration and posting age can prioritize investigation, but the source lacks inventory volumes, shipments and demand denominators.

## AWS resources and costs

### Retained in us-east-2

- Existing private RDS instance, PostgreSQL database `pharma_db`, three project schemas and the dedicated ETL login. The existing RDS security group stayed attached alongside the dedicated database group.
- Dedicated subnet in us-east-2c, route table, client, database and Secrets Manager endpoint security groups, S3 gateway endpoint and Glue NETWORK connection `pharma-private`.
- IAM execution roles `PharmaFDAExtract` and `PharmaDisruptionGlue`, on-demand jobs `pharma-fda-extract` and `pharma-private-load`, and the dedicated ETL secret.
- Private S3 bucket with raw ZIP, code and dependencies, curated Parquet, reports and Athena results. Public access blocking and encryption were configured.
- Glue database and table `pharma_disruption.pharma_snapshots`, December 11 partition and Athena workgroup `pharma-disruption` with a 10,000,000-byte per-query cap.

### Removed

Both temporary Secrets Manager interface endpoints, the temporary administrator bootstrap secret and its role permission, the validation-only Glue table and the S3 validation copy were removed. The final endpoint inventory showed only the S3 gateway. The project created no NAT gateway, DMS resources or additional RDS instance.

### Cost basis in USD

| Component | Basis | Estimated amount |
|---|---|---:|
| Glue | 524 DPU-seconds at $0.44 per DPU-hour | $0.06404 |
| Temporary endpoints | Two partial hours, each billed as one hour at $0.01 | $0.02000 |
| Athena | 12 queries including validation, 10 MB minimum each at $5/TB | $0.00060 |
| Cost Explorer | Two requests at $0.01 | $0.02000 |
| **Estimated deployment subtotal** | **Measured usage and recorded list rates** | **$0.10464** |

The subtotal excludes prorated secrets, S3 storage and requests, logs, data processing and existing RDS charges. Cost Explorer returned no tagged items and marked the day estimated. The final bill and credit consumption were unconfirmed. 

The retained secret adds approximately **$0.40 per month plus usage**. Future runs also incur Glue, API, Athena and temporary connectivity charges. The retained gateway endpoint has no hourly fee. Existing RDS costs continue independently. No automatic schedule was enabled.

## Current workspace

The tree groups generated dependencies and local PostgreSQL runtime files. Local evidence under .local is excluded by .gitignore.

```text
Pharma-Supply-Chain/
├── README.md
├── PHASE2.md
├── TECHNICAL_ASSESSMENT.md
├── .gitignore
├── requirements.txt
├── local.sh
├── pipeline.py
├── glue_job.py                         # local prototype
├── phase0_field_profile.csv
├── drug-shortages-0001-of-0001.json  # local extract, excluded from Git
├── drug-shortages-0001-of-0001.json.zip
├── sql/
│   ├── __init__.py
│   ├── schema.sql
│   ├── load.sql
│   ├── insights.sql
│   └── reconcile.sql
├── aws/
│   ├── resources.py
│   ├── storage.py
│   ├── private.py
│   ├── secure_prompt.py
│   ├── package.py
│   ├── execute.py
│   ├── extract.py
│   ├── cloud_load.py
│   ├── deployment.example.json
│   ├── deploy_load.py
│   ├── athena.sql
│   ├── compare.sql
│   ├── query.py
│   └── reconcile_cloud.py
├── tests/
│   ├── test_pipeline.py
│   ├── test_controlled.py
│   └── test_reconcile.py
├── .local/
│   ├── loaded.json
│   ├── replay.json
│   ├── pharma_snapshots.json
│   ├── pharma_validation.json
│   ├── 2026-12-11.parquet
│   ├── pharma_lib.zip
│   ├── rds.pem
│   ├── wheels/
│   └── data/                           # database files, logs and socket state omitted
└── .venv/                             # Python environment
```

## Further data collection

The deployment demonstrates a verified, on-demand FDA baseline and an idempotent replay. Routine historical collection still requires parameterizing the release key, report filenames, date predicates and fixed test counts. The private job needs a temporary Secrets Manager endpoint during execution. Keep the control fixture separate from later releases. A second real snapshot is the minimum evidence needed to assess observed changes.

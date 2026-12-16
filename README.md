# Pharmaceutical Supply Chain Intelligence

A drug shortage does not necessarily mean that every package or strength of the drug is unavailable. In the FDA's December 11, 2026 release, 653 presentations were listed as available even though the shortage was still current.

This project uses AWS to bring FDA drug shortage records into a PostgreSQL database, maintain a history of changes in product availability, and make the data available for analysis in Athena. The goal is to understand which drugs are affected, how long they have been listed, why shortages occur and which manufacturers appear most often in the records.

## Architecture

![FDA drug shortage pipeline](diagrams/architecture.svg)

An AWS Glue extraction job downloads the FDA release and archives it in S3. A second Glue job cleans and loads the records into Amazon RDS, where the staging tables, warehouse and audit logs are maintained. After the database transaction commits, the job exports a dated Parquet file to S3. Athena queries that file through the Glue Data Catalog.

The RDS database is private. The load job uses a dedicated IAM role, Secrets Manager and a private VPC connection. The pipeline runs on demand rather than on a continuous schedule.

**Tech stack:** AWS Glue, Amazon RDS (PostgreSQL 18.3), Amazon S3, Amazon Athena, AWS IAM, Amazon VPC, AWS Secrets Manager, Python, SQL, Psycopg and PyArrow.

## Data source

The source is the [openFDA Drug Shortages database](https://open.fda.gov/apis/drug/drugshortages/). The [December 11, 2026 snapshot](drug-shortages-0001-of-0001.json.zip) is included in the repository.

Each record contains information about a particular drug presentation, including its National Drug Code (NDC), reporting company, shortage status, availability, date first posted and reason for the shortage. Manufacturer information can include several names in a single record.

| Records received | Exact duplicates | Rejected | Records loaded |
| ---: | ---: | ---: | ---: |
| 1,596 | 1 | 0 | 1,595 |

One record was flagged for a mismatch between its package NDC and related package identifiers. It was retained, with the warning recorded in the audit table.

## ETL and database design

The database, `pharma_db`, separates the incoming data from the tables used for analysis. The warehouse grain is one shortage episode per FDA release date.

[![PostgreSQL entity relationship diagram](diagrams/erd.svg)](diagrams/erd.svg)

*Select the diagram to view the full-size table relationships.*

| Schema | Tables | Purpose |
| --- | --- | --- |
| staging | `raw`, `clean` | Retain source JSON and validated records before loading the warehouse. |
| warehouse | `dim_product`, `dim_company`, `dim_episode` | Identify a drug presentation, reporting company and shortage episode. |
| warehouse | `dim_version`, `fact_snapshot` | Store changes in shortage status and one observation per episode per FDA release. |
| warehouse | `dim_manufacturer`, `bridge_manufacturer` | Associate multiple manufacturers with a presentation without duplicating the fact. |
| audit | `batch`, `issue` | Track each load, record counts, duplicates, warnings and errors. |

The loader preserves leading zeros in NDCs, standardizes whitespace and dates, validates nested fields and removes exact duplicates. NDC alone is not a sufficient key: some distinct presentations share the same package identifier. The episode key also includes the presentation, reporting company and original posting date.

Changes to status, availability, shortage reason or discontinuation date are stored using **Slowly Changing Dimension Type 2 (SCD Type 2)**. When a state changes, its previous version is closed and a new version is recorded. An unchanged state keeps its existing version. Reprocessing the same release does not create additional facts.

The warehouse load uses a transaction and an advisory lock. Failed warehouse promotion rolls back while retaining staging and audit evidence. The completed database rows are reconciled before exporting the Parquet snapshot.

[Database schema](sql/schema.sql) · [ETL implementation](pipeline.py) · [Warehouse load SQL](sql/load.sql) · [Data dictionary](docs/data-dictionary.md)

## Pipeline walkthrough

The walkthrough follows an actual duplicate in the FDA release: two identical Quinapril Hydrochloride records at source lines 286 and 1,360. It shows how the warehouse load retained one presentation and how the saved Athena results reconciled with PostgreSQL.

![Offline pipeline walkthrough using the FDA ZIP and saved AWS results](diagrams/release-walkthrough.gif)

Run the same offline inspection from the repository root with `python3 examples/inspect_release.py`. It reads the original archive and saved reports, checks the duplicate, and compares all six query results before and after replay. No AWS credentials or additional services are needed.

## What the data shows

![Shortage classifications and availability](diagrams/shortage-status.svg)

![Manufacturer representation and shortage reasons](diagrams/shortage-drivers.svg)

- Increased demand was reported for 135 current presentations and active ingredient shortages for 53. A shortage reason was missing in 648 records, limiting comparisons across causes.
- Hospira, Fresenius Kabi USA and Hikma Pharmaceuticals USA accounted for 411 of the 1,112 current presentations combined (36.96%), based on fractional manufacturer attribution. This is their representation in the shortage records, not their market share.
- Atropine sulfate injection and fentanyl citrate injection both had listings dating back 5,458 days. This is the age of the oldest posting, not evidence of uninterrupted unavailability.

The SQL below illustrates how the pipeline keeps market-level shortage status separate from availability at the presentation level.

```sql
SELECT availability,
       COUNT(*) AS presentations,
       COUNT(DISTINCT ndc) AS packages
FROM warehouse.snapshot
WHERE observed = (SELECT MAX(observed) FROM warehouse.fact_snapshot)
  AND status = 'Current'
GROUP BY availability
ORDER BY presentations DESC;
```

The first three rows returned by this query:

| Availability | Presentations | Distinct packages |
| --- | ---: | ---: |
| Available | 653 | 650 |
| Unavailable | 292 | 292 |
| Limited Availability | 157 | 156 |

[More query results](docs/query-results.md) · [PostgreSQL queries](sql/insights.sql) · [Athena queries](aws/compare.sql)

## Testing and results

The AWS deployment was tested in US East (Ohio). PostgreSQL, the S3 Parquet export and Athena all returned 1,595 records. All six production Athena query results matched their PostgreSQL equivalents before and after replay.

| Test or measurement | Result |
| --- | --- |
| Local automated tests | 12 passed |
| Repeat load of the same FDA release | No additional facts |
| Controlled SCD Type 2 change | 1 changed episode; 1,594 unchanged |
| Rollback after controlled change | Original 1,595 facts preserved |
| Glue extraction | 63 seconds |
| Glue initial load | 98 seconds |
| Six Athena queries | 5.215 seconds total; 61,252 bytes scanned |

The SCD test used a controlled change and rolled it back. The published data contains only the genuine FDA release; measuring actual changes over time requires additional snapshots. The source also does not contain inventory volumes or shipment quantities.

The [test results](results/TEST_RESULTS.md), [technical assessment](TECHNICAL_ASSESSMENT.md) and [AWS deployment record](PHASE2.md) contain the recorded measurements and supporting details.

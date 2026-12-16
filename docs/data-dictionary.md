# Data dictionary

Database: `pharma_db` (PostgreSQL 18.3 on RDS). The [SQL schema](../sql/schema.sql) is the authoritative definition; the [ERD](../diagrams/erd.svg) shows the relationships.

The warehouse grain is one shortage episode per FDA release date. A product is identified by its NDC and presentation, and an episode is identified by its product, reporting company and first posting date.

## Staging

| Table | Column(s) | PostgreSQL type | Meaning |
| --- | --- | --- | --- |
| raw | batch, line | bigint, integer | Composite primary key; batch references audit.batch and line is the one-based source record position. |
| raw | payload | jsonb | Original FDA object, unchanged. |
| clean | batch, line | bigint, integer | Composite PK and FK to staging.raw. |
| clean | ndc, presentation | text | Package NDC (leading zeros preserved) and FDA product description. |
| clean | company, drug, form | text | Reporting company, generic drug name and optional dosage form. |
| clean | posted, updated | date | Initial posting and last update; update cannot precede posting. |
| clean | status | text | Current, Resolved or To Be Discontinued. |
| clean | availability, reason | text | Optional availability text and reported shortage reason. Current records require availability during ETL. |
| clean | discontinued, revised | date | Optional discontinuation and change dates. |
| clean | update_type | text | FDA update classification, such as Reverified. |
| clean | categories | text[] | Sorted, deduplicated therapeutic categories. |
| clean | enrichment | jsonb | Nested openFDA identifiers and manufacturer names. |
| clean | state_hash | text | SHA-256 of the four attributes used to detect state changes. |

Clean staging enforces uniqueness on `(batch, ndc, company, posted, presentation)`.

## Warehouse

| Table | Column(s) | PostgreSQL type | Meaning |
| --- | --- | --- | --- |
| dim_product | id | bigint identity | Primary key. |
| dim_product | ndc, presentation | text | Unique package NDC and presentation pair. |
| dim_company | id | bigint identity | Primary key. |
| dim_company | name | text | Unique reporting organization. |
| dim_episode | id | bigint identity | Primary key for a shortage episode. |
| dim_episode | product, company | bigint | FKs to dim_product.id and dim_company.id. |
| dim_episode | posted | date | Initial shortage posting date; unique with product and company. |
| dim_version | id | bigint identity | Primary key of a version. |
| dim_version | episode | bigint | FK to dim_episode.id. |
| dim_version | valid_from, valid_to | date | Start (inclusive) and end (exclusive) of the observed version. A null end means last known state. |
| dim_version | state_hash | text | Compares status, availability, reason and discontinued date. |
| dim_version | status, availability, reason | text | FDA shortage classification, optional package availability and reason. |
| dim_version | discontinued | date | Optional discontinuation date. |
| fact_snapshot | observed, episode | date, bigint | Composite primary key; one episode per release. |
| fact_snapshot | version | bigint | Together with episode, references dim_version(episode, id). |
| fact_snapshot | batch, line | bigint, integer | Composite FK to the accepted staging row; unique per fact. |
| fact_snapshot | drug, form, updated, update_type | text, text, date, text | Drug name, optional dosage form, update date and update classification for this release. |
| fact_snapshot | categories, enrichment | text[], jsonb | Therapeutic categories and original nested enrichment. |
| dim_manufacturer | id | bigint identity | Primary key. |
| dim_manufacturer | name | text | Unique enriched manufacturer label, distinct from reporting company. |
| bridge_manufacturer | observed, episode | date, bigint | Composite FK to fact_snapshot. |
| bridge_manufacturer | manufacturer | bigint | FK to dim_manufacturer.id. Along with observed and episode, forms the bridge's primary key. |

The partial unique index on dim_version permits only one open version per episode. The manufacturer bridge supports multiple labels for one presentation without creating extra facts.

## Audit

| Table | Column(s) | PostgreSQL type | Meaning |
| --- | --- | --- | --- |
| batch | id | bigint identity | Primary key for a load attempt. |
| batch | source, digest | text | Archive name and SHA-256 of the canonicalized source record list; digest may be null before decoding. |
| batch | observed | date | FDA release date; null until decoded. |
| batch | started, finished | timestamptz | Attempt start and optional completion times. |
| batch | state | text | running, loaded, failed or replay. |
| batch | received, accepted, rejected, duplicates | integer | Source and staging reconciliation counters. |
| batch | new_versions, changed, unchanged | integer | SCD Type 2 comparison counters. |
| issue | id | bigint identity | Primary key of a diagnostic entry. |
| issue | batch | bigint | FK to audit.batch. |
| issue | line | integer | Optional source row; (batch, line) references staging.raw when present. |
| issue | kind, detail | text | reject, duplicate, warning or error; accompanying explanation. |

## Analytical export

The `warehouse.snapshot` view joins facts with their dimensions. Glue exports these columns to Parquet, and the [Athena table](../aws/athena.sql) uses the release date as a partition.

| Field(s) | Athena type | Description |
| --- | --- | --- |
| observed, posted, updated, discontinued | date | FDA release date, first posting, update and optional discontinuation dates. |
| episode | bigint | Warehouse shortage episode identifier. |
| ndc, presentation, company | string | Product package identifier, presentation and reporting company. |
| drug, form, update_type | string | Generic drug, dosage form and update classification. |
| status, availability, reason | string | Observed shortage status, availability and reported reason. |
| manufacturers, categories | array&lt;string&gt; | Manufacturer labels and therapeutic categories. |
| release_day | string | External table partition for the FDA release date. |

Null reasons are reported as "Unreported" in analytical queries. Availability text is preserved rather than inferred from shortage status. Posting age measures days since the initial listing, not continuous unavailability.

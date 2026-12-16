-- Replace BUCKET. Run separately in a dedicated catalog database after approval.
CREATE EXTERNAL TABLE IF NOT EXISTS pharma_snapshots (
 observed date, episode bigint, ndc string, presentation string, company string,
 posted date, drug string, form string, updated date, update_type string,
 status string, availability string, reason string, discontinued date,
 manufacturers array<string>, categories array<string>
) PARTITIONED BY (release_day string)
STORED AS PARQUET LOCATION 's3://BUCKET/curated/';

MSCK REPAIR TABLE pharma_snapshots;

SELECT drug, count(*) AS current_presentations,
 max(date_diff('day',posted,observed)) AS oldest_posting_days
FROM pharma_snapshots WHERE release_day='2026-12-11' AND status='Current'
GROUP BY drug ORDER BY oldest_posting_days DESC LIMIT 20;

SELECT availability, coalesce(reason,'Unreported') AS shortage_reason,
 count(*) AS presentations, count(DISTINCT ndc) AS distinct_packages
FROM pharma_snapshots WHERE release_day='2026-12-11' AND status='Current'
GROUP BY 1,2 ORDER BY 3 DESC;

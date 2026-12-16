# Query results

These are the saved production Athena results for the December 11, 2026 FDA release, not newly executed SQL. The corresponding SQL is in [aws/athena.sql](../aws/athena.sql), [aws/compare.sql](../aws/compare.sql) and [sql/insights.sql](../sql/insights.sql). All six result sets matched PostgreSQL before and after replay.

The full, unabridged output is available as [pharma_snapshots.json](../results/pharma_snapshots.json).

## Oldest current shortage listings

Recorded Athena execution: 816 ms; 9,001 bytes scanned.

```sql
SELECT drug, count(*) AS current_presentations,
       max(date_diff('day',posted,observed)) AS oldest_posting_days
FROM pharma_snapshots
WHERE release_day='2026-12-11' AND status='Current'
GROUP BY drug ORDER BY oldest_posting_days DESC LIMIT 20;
```

First 10 rows shown; complete results in the saved report.

Posting age is not evidence of continuous unavailability.

| drug | current_presentations | oldest_posting_days |
| --- | --- | --- |
| Atropine Sulfate Injection | 17 | 5458 |
| Fentanyl Citrate Injection | 20 | 5458 |
| Epinephrine Bitartrate, Lidocaine Hydrochloride Injection | 22 | 5406 |
| Lidocaine Hydrochloride Injection | 65 | 5406 |
| Cefotaxime Sodium Powder, for Solution | 6 | 4315 |
| Sodium Acetate Injection | 15 | 3964 |
| Sodium Bicarbonate Injection | 11 | 3572 |
| Hydromorphone Hydrochloride Injection | 26 | 3328 |
| Morphine Sulfate Injection | 24 | 3328 |
| Dobutamine Hydrochloride Injection | 10 | 3322 |


## Shortage status

Recorded Athena execution: 1,001 ms; 9,225 bytes scanned.

```sql
SELECT status, count(*) AS presentations, count(DISTINCT episode) AS episodes
FROM pharma_snapshots WHERE release_day='2026-12-11'
GROUP BY status ORDER BY status;
```

| status | presentations | episodes |
| --- | --- | --- |
| Current | 1112 | 1112 |
| Resolved | 60 | 60 |
| To Be Discontinued | 423 | 423 |


## Manufacturer representation

Recorded Athena execution: 674 ms; 4,679 bytes scanned.

First 10 rows shown; complete results in the saved report.

Each presentation contributes a total weight of one across its manufacturer labels; unreported names are retained in the denominator. These are not market shares.

| label | presentations | pct_of_current |
| --- | --- | --- |
| Hospira, Inc. | 182.0 | 16.37 |
| Fresenius Kabi USA, LLC | 144.0 | 12.95 |
| Hikma Pharmaceuticals USA Inc. | 85.0 | 7.64 |
| Unreported | 70.0 | 6.29 |
| Baxter Healthcare Corporation | 50.0 | 4.5 |
| Eugia US LLC | 34.0 | 3.06 |
| Somerset Therapeutics, LLC | 25.0 | 2.25 |
| Sagent Pharmaceuticals | 22.0 | 1.98 |
| B. Braun Medical Inc. | 19.0 | 1.71 |
| Baxter Healthcare Company | 19.0 | 1.71 |


## Reported shortage reasons

Recorded Athena execution: 775 ms; 1,367 bytes scanned.

Unreported means no reason was provided.

| reason_group | presentations |
| --- | --- |
| Unreported | 648 |
| Other | 189 |
| Demand increase for the drug | 135 |
| Shortage of an active ingredient | 53 |
| Discontinuation of the manufacture of the drug | 50 |
| Delay in shipping of the drug | 21 |
| Requirements related to complying with good manufacturing practices | 13 |
| Regulatory delay | 2 |
| Shortage of an inactive ingredient component | 1 |


## Package availability

Recorded Athena execution: 608 ms; 16,285 bytes scanned.

```sql
SELECT availability, count(*) AS presentations, count(DISTINCT ndc) AS packages
FROM pharma_snapshots WHERE release_day='2026-12-11' AND status='Current'
GROUP BY availability ORDER BY 2 DESC;
```

Availability labels are shown exactly as stored, including the source spelling variation. The chart groups seven less-common descriptions.

| availability | presentations | packages |
| --- | --- | --- |
| Available | 653 | 650 |
| Unavailable | 292 | 292 |
| Limited Availability | 157 | 156 |
| Unavailable, 45 days | 3 | 3 |
| Unavailable, Next Delivery and Estimated Recovery: December 2026 | 2 | 2 |
| Unvailable | 1 | 1 |
| Unavailable, 20 days | 1 | 1 |
| Unavailable, Next Delivery and Estimated Recovery: December 2029 | 1 | 1 |
| Next Delivery and Estimated Recovery: December 2029 | 1 | 1 |
| Limited Availability, Next Delivery and Estimated Recovery: December 2029 | 1 | 1 |


## Changes between releases

Recorded Athena execution: 1,341 ms; 20,695 bytes scanned.

No rows returned. Only one genuine release was loaded; the SCD Type 2 change was a controlled rollback test.


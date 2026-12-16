-- Athena. Substitute the published partition for each date literal.
SELECT status, count(*) AS presentations, count(DISTINCT episode) AS episodes
FROM pharma_snapshots WHERE release_day='2026-12-11' GROUP BY status ORDER BY status;

WITH attributed AS (
 SELECT label, 1.0 / greatest(coalesce(cardinality(manufacturers),0),1) AS weight
 FROM pharma_snapshots
 CROSS JOIN UNNEST(IF(coalesce(cardinality(manufacturers),0)=0,
                      ARRAY['Unreported'],manufacturers)) AS t(label)
 WHERE release_day='2026-12-11' AND status='Current'
)
SELECT label, round(sum(weight),2) AS presentations,
 round(100.0*sum(weight)/sum(sum(weight)) OVER (),2) AS pct_of_current
FROM attributed GROUP BY label ORDER BY sum(weight) DESC,label;

SELECT coalesce(reason,'Unreported') AS reason_group,count(*) AS presentations
FROM pharma_snapshots WHERE release_day='2026-12-11' AND status='Current'
GROUP BY reason ORDER BY 2 DESC;

SELECT availability,count(*) AS presentations,count(DISTINCT ndc) AS packages
FROM pharma_snapshots WHERE release_day='2026-12-11' AND status='Current'
GROUP BY availability ORDER BY 2 DESC;

WITH releases AS (
 SELECT observed,lag(observed) OVER (ORDER BY observed) AS prior
 FROM (SELECT DISTINCT observed FROM pharma_snapshots)
)
SELECT r.observed,a.status AS old_status,b.status AS new_status,
 a.availability AS old_availability,b.availability AS new_availability,count(*) AS presentations
FROM releases r JOIN pharma_snapshots b ON b.observed=r.observed
JOIN pharma_snapshots a ON a.episode=b.episode AND a.observed=r.prior
WHERE a.status IS DISTINCT FROM b.status OR a.availability IS DISTINCT FROM b.availability
GROUP BY 1,2,3,4,5 ORDER BY 1;

-- Days since initial posting for currently listed presentations. No inferred resolution dates.
SELECT drug, count(*) presentations, max(observed-posted) oldest_posting_days,
 round(avg(observed-posted),1) mean_posting_days FROM warehouse.snapshot
WHERE observed=(SELECT max(observed) FROM warehouse.fact_snapshot) AND status='Current'
GROUP BY drug ORDER BY oldest_posting_days DESC,drug LIMIT 20;

-- Fractional attribution for multi-label products. Unknown remains in the denominator.
WITH labels AS (
 SELECT m.name,1.0/count(*) OVER(PARTITION BY s.episode) AS weight
 FROM warehouse.snapshot s LEFT JOIN warehouse.bridge_manufacturer b USING(observed,episode)
 LEFT JOIN warehouse.dim_manufacturer m ON m.id=b.manufacturer
 WHERE s.observed=(SELECT max(observed) FROM warehouse.fact_snapshot) AND s.status='Current'
)
SELECT coalesce(name,'Unreported') manufacturer,round(sum(weight),2) presentations,
 round(100*sum(weight)/sum(sum(weight)) OVER(),2) pct_of_current
FROM labels GROUP BY name ORDER BY sum(weight) DESC,name;

SELECT coalesce(reason,'Unreported') reason_group,count(*) presentations FROM warehouse.snapshot
WHERE observed=(SELECT max(observed) FROM warehouse.fact_snapshot) AND status='Current'
GROUP BY reason ORDER BY 2 DESC;

SELECT availability,count(*) presentations,count(DISTINCT ndc) packages FROM warehouse.snapshot
WHERE observed=(SELECT max(observed) FROM warehouse.fact_snapshot) AND status='Current'
GROUP BY availability ORDER BY 2 DESC;

-- Compare only consecutive releases with both observations present.
WITH releases AS (SELECT observed,lag(observed) OVER(ORDER BY observed) prior FROM audit.batch WHERE state='loaded')
SELECT r.observed,a.status old_status,b.status new_status,a.availability old_availability,
 b.availability new_availability,count(*) presentations FROM releases r
JOIN warehouse.snapshot b ON b.observed=r.observed
JOIN warehouse.snapshot a ON a.episode=b.episode AND a.observed=r.prior
WHERE (a.status,a.availability) IS DISTINCT FROM (b.status,b.availability)
GROUP BY 1,2,3,4,5 ORDER BY 1;

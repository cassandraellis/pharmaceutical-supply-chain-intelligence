WITH batches AS (
 SELECT id,observed,received,accepted,rejected,duplicates,new_versions,changed,unchanged,
        extract(epoch FROM finished-started) AS seconds
 FROM audit.batch WHERE state='loaded'
)
SELECT b.*,
 (SELECT count(*) FROM staging.raw WHERE batch=b.id) AS raw_rows,
 (SELECT count(*) FROM staging.clean WHERE batch=b.id) AS clean_rows,
 (SELECT count(*) FROM warehouse.fact_snapshot WHERE batch=b.id) AS facts,
 (SELECT count(*) FROM audit.issue WHERE batch=b.id AND kind='warning') AS warnings,
 (SELECT count(*) FROM warehouse.fact_snapshot f JOIN warehouse.dim_version v ON f.version=v.id
  WHERE f.batch=b.id AND (v.valid_from>f.observed OR v.valid_to<=f.observed)) AS invalid_versions
FROM batches b ORDER BY b.observed;

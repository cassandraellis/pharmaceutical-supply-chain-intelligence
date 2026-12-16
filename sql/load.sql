-- Caller holds a transaction advisory lock and binds the current batch as incoming.
INSERT INTO warehouse.dim_company(name) SELECT DISTINCT company FROM incoming ON CONFLICT DO NOTHING;
INSERT INTO warehouse.dim_product(ndc,presentation) SELECT DISTINCT ndc,presentation FROM incoming ON CONFLICT DO NOTHING;
CREATE TEMP TABLE matched ON COMMIT DROP AS
 SELECT i.*,p.id product_id,c.id company_id FROM incoming i
 JOIN warehouse.dim_product p USING(ndc,presentation) JOIN warehouse.dim_company c ON c.name=i.company;
INSERT INTO warehouse.dim_episode(product,company,posted)
 SELECT product_id,company_id,posted FROM matched ON CONFLICT DO NOTHING;
CREATE TEMP TABLE delta ON COMMIT DROP AS
 SELECT m.*,e.id episode,v.id previous,v.state_hash old_hash FROM matched m
 JOIN warehouse.dim_episode e ON (e.product,e.company,e.posted)=(m.product_id,m.company_id,m.posted)
 LEFT JOIN warehouse.dim_version v ON v.episode=e.id AND v.valid_to IS NULL;
UPDATE warehouse.dim_version v SET valid_to=d.observed FROM delta d
 WHERE v.id=d.previous AND d.state_hash<>d.old_hash;
INSERT INTO warehouse.dim_version(episode,valid_from,state_hash,status,availability,reason,discontinued)
 SELECT episode,observed,state_hash,status,availability,reason,discontinued FROM delta
 WHERE old_hash IS DISTINCT FROM state_hash;
INSERT INTO warehouse.fact_snapshot
 SELECT d.observed,d.episode,v.id,d.batch,d.line,d.drug,d.form,d.updated,d.update_type,d.categories,d.enrichment
 FROM delta d JOIN warehouse.dim_version v ON v.episode=d.episode AND v.valid_to IS NULL;
CREATE TEMP TABLE labels ON COMMIT DROP AS
 SELECT DISTINCT observed,episode,jsonb_array_elements_text(enrichment->'manufacturer_name') AS name FROM delta;
INSERT INTO warehouse.dim_manufacturer(name) SELECT DISTINCT name FROM labels ON CONFLICT DO NOTHING;
INSERT INTO warehouse.bridge_manufacturer SELECT observed,episode,id FROM labels JOIN warehouse.dim_manufacturer USING(name);
UPDATE audit.batch b SET new_versions=t.n,changed=t.c,unchanged=t.u FROM
 (SELECT batch,count(*) FILTER(WHERE previous IS NULL) n,count(*) FILTER(WHERE old_hash<>state_hash) c,
 count(*) FILTER(WHERE old_hash=state_hash) u FROM delta GROUP BY batch) t WHERE b.id=t.batch;

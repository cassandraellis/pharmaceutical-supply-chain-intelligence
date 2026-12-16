CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS audit;
CREATE SCHEMA IF NOT EXISTS warehouse;
CREATE TABLE IF NOT EXISTS audit.batch(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 source text NOT NULL, digest text, observed date,
 started timestamptz NOT NULL DEFAULT clock_timestamp(), finished timestamptz,
 state text NOT NULL DEFAULT 'running' CHECK(state IN ('running','loaded','failed','replay')),
 received int DEFAULT 0, accepted int DEFAULT 0, rejected int DEFAULT 0, duplicates int DEFAULT 0,
 new_versions int DEFAULT 0, changed int DEFAULT 0, unchanged int DEFAULT 0,
 CHECK(state <> 'loaded' OR (received=accepted+rejected+duplicates AND accepted=new_versions+changed+unchanged AND accepted>0 AND observed IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_release ON audit.batch(observed) WHERE state='loaded';
CREATE TABLE IF NOT EXISTS staging.raw(
 batch bigint REFERENCES audit.batch, line int CHECK(line>0), payload jsonb NOT NULL,
 PRIMARY KEY(batch,line)
);
CREATE TABLE IF NOT EXISTS audit.issue(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, batch bigint NOT NULL REFERENCES audit.batch,
 line int, kind text NOT NULL CHECK(kind IN ('reject','duplicate','warning','error')), detail text NOT NULL,
 FOREIGN KEY(batch,line) REFERENCES staging.raw
);
CREATE INDEX IF NOT EXISTS issue_batch ON audit.issue(batch,kind);
CREATE TABLE IF NOT EXISTS staging.clean(
 batch bigint, line int, ndc text NOT NULL, company text NOT NULL, posted date NOT NULL,
 presentation text NOT NULL, drug text NOT NULL, form text, updated date NOT NULL CHECK(updated>=posted),
 status text NOT NULL CHECK(status IN ('Current','Resolved','To Be Discontinued')),
 availability text, reason text, discontinued date, revised date, update_type text NOT NULL,
 categories text[] NOT NULL, enrichment jsonb NOT NULL, state_hash text NOT NULL,
 PRIMARY KEY(batch,line), FOREIGN KEY(batch,line) REFERENCES staging.raw,
 UNIQUE(batch,ndc,company,posted,presentation)
);
CREATE TABLE IF NOT EXISTS warehouse.dim_company(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, name text UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS warehouse.dim_product(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, ndc text NOT NULL, presentation text NOT NULL,
 UNIQUE(ndc,presentation)
);
CREATE TABLE IF NOT EXISTS warehouse.dim_episode(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, product bigint NOT NULL REFERENCES warehouse.dim_product,
 company bigint NOT NULL REFERENCES warehouse.dim_company, posted date NOT NULL,
 UNIQUE(product,company,posted)
);
CREATE TABLE IF NOT EXISTS warehouse.dim_version(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, episode bigint NOT NULL REFERENCES warehouse.dim_episode,
 valid_from date NOT NULL, valid_to date CHECK(valid_to>valid_from), state_hash text NOT NULL,
 status text NOT NULL, availability text, reason text, discontinued date,
 UNIQUE(episode,valid_from), UNIQUE(episode,id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open ON warehouse.dim_version(episode) WHERE valid_to IS NULL;
CREATE TABLE IF NOT EXISTS warehouse.fact_snapshot(
 observed date NOT NULL, episode bigint NOT NULL, version bigint NOT NULL,
 batch bigint NOT NULL, line int NOT NULL, drug text NOT NULL, form text, updated date NOT NULL, update_type text NOT NULL, categories text[] NOT NULL, enrichment jsonb NOT NULL, PRIMARY KEY(observed,episode),
 FOREIGN KEY(episode,version) REFERENCES warehouse.dim_version(episode,id),
 FOREIGN KEY(batch,line) REFERENCES staging.clean, UNIQUE(batch,line)
);
CREATE INDEX IF NOT EXISTS episode_history ON warehouse.fact_snapshot(episode,observed);
CREATE TABLE IF NOT EXISTS warehouse.dim_manufacturer(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, name text UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS warehouse.bridge_manufacturer(
 observed date, episode bigint, manufacturer bigint REFERENCES warehouse.dim_manufacturer,
 FOREIGN KEY(observed,episode) REFERENCES warehouse.fact_snapshot,
 PRIMARY KEY(observed,episode,manufacturer)
);
CREATE OR REPLACE VIEW warehouse.snapshot AS
 SELECT f.observed,f.episode,p.ndc,p.presentation,c.name company,e.posted,f.drug,f.form,
 f.updated,f.update_type,v.status,v.availability,v.reason,v.discontinued,
 f.enrichment->'manufacturer_name' manufacturers,f.categories
 FROM warehouse.fact_snapshot f JOIN warehouse.dim_episode e ON e.id=f.episode
 JOIN warehouse.dim_product p ON p.id=e.product JOIN warehouse.dim_company c ON c.id=e.company
 JOIN warehouse.dim_version v ON v.id=f.version;

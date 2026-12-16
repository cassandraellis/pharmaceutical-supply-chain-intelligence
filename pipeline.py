"""Load a complete, dated openFDA shortages release into PostgreSQL."""
import hashlib
import io
import json
import os
import re
import sys
import zipfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent


def sql(name):
    from importlib.resources import files
    return files('sql').joinpath(name + '.sql').read_text()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def decode(data):
    if data.startswith(b'PK'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            member, = z.namelist()
            data = z.read(member)
    return json.loads(data)


def clean(r):
    def field(k, required=False):
        x = r.get(k)
        if x is not None and not isinstance(x, str):
            raise ValueError(k)
        x = ' '.join(x.split()) if x else None
        if required and not x:
            raise ValueError(k)
        return x or None

    def day(k, required=False):
        x = field(k, required)
        return datetime.strptime(x, '%m/%d/%Y').date() if x else None

    ndc, company, presentation, drug, status, action = [
        field(k, True) for k in ('package_ndc', 'company_name', 'presentation',
                                 'generic_name', 'status', 'update_type')]
    if not re.fullmatch(r'[0-9]+-[0-9]+-[0-9]+', ndc):
        raise ValueError('invalid package_ndc')
    posted, updated = day('initial_posting_date', True), day('update_date', True)
    if updated < posted or status not in ('Current', 'Resolved', 'To Be Discontinued'):
        raise ValueError('chronology or status')
    extra = r.get('openfda')
    extra = {} if extra is None else extra
    categories = r.get('therapeutic_category')
    if not isinstance(extra, dict) or not categories:
        raise ValueError('classification')
    for arr in [categories, *extra.values()]:
        if not isinstance(arr, list) or any(not isinstance(x, str) or not x.strip() for x in arr):
            raise ValueError('unexpected nested data')
    availability, reason, end = field('availability'), field('shortage_reason'), day('discontinued_date')
    if (status == 'Current' and not availability) or (status == 'To Be Discontinued' and not end):
        raise ValueError('missing lifecycle attribute')
    state = digest([status, availability, reason, str(end)])
    return (ndc, company, posted, presentation, drug, field('dosage_form'), updated,
            status, availability, reason, end, day('change_date'), action,
            sorted(set(categories)), Jsonb(extra), state)


def stage(c, batch, rows):
    issues, candidates, seen = [], [], {}
    for line, r in enumerate(rows, 1):
        h = digest(r)
        if h in seen:
            issues.append((batch, line, 'duplicate', f"same as line {seen[h]}"))
            continue
        seen[h] = line
        try:
            if not isinstance(r, dict):
                raise ValueError('expected object')
            values = clean(r)
        except ValueError as exc:
            issues.append((batch, line, 'reject', str(exc)))
            continue
        candidates.append((line, values))
    counts = Counter(v[:4] for _, v in candidates)
    accepted = 0
    with c.cursor().copy('COPY staging.clean FROM STDIN') as cp:
        for line, v in candidates:
            if counts[v[:4]] > 1:
                issues.append((batch, line, 'reject', 'ambiguous episode'))
                continue
            related = (rows[line-1].get('openfda') or {}).get('package_ndc')
            if related and v[0] not in related:
                issues.append((batch, line, 'warning', 'NDC absent from related packages'))
            cp.write_row((batch, line, *v))
            accepted += 1
    c.cursor().executemany('INSERT INTO audit.issue(batch,line,kind,detail) VALUES (%s,%s,%s,%s)', issues)
    dup = len(rows) - len(seen)
    c.execute('UPDATE audit.batch SET accepted=%s,duplicates=%s,rejected=%s WHERE id=%s',
              (accepted, dup, len(seen)-accepted, batch))
    return accepted


def load(c, data, source):
    if not c.autocommit:
        raise ValueError('autocommit required for durable audit')
    batch = c.execute('INSERT INTO audit.batch(source) VALUES(%s) RETURNING id', (source,)).fetchone()[0]
    try:
        doc = decode(data)
        meta, rows = doc['meta'], doc['results']
        observed = date.fromisoformat(meta['last_updated'])
        h = digest(rows)
        c.execute('UPDATE audit.batch SET observed=%s,digest=%s,received=%s WHERE id=%s',
                  (observed, h, len(rows), batch))
        with c.cursor().copy('COPY staging.raw FROM STDIN') as cp:
            for i, row in enumerate(rows, 1):
                cp.write_row((batch, i, Jsonb(row)))
        if not rows or meta['results']['total'] != len(rows) or meta['results'].get('skip', 0):
            raise ValueError('incomplete release')
        with c.transaction():
            accepted = stage(c, batch, rows)
        if not accepted:
            raise ValueError('no valid rows')
        with c.transaction():
            c.execute('SELECT pg_advisory_xact_lock(407428)')
            old = c.execute("SELECT digest FROM audit.batch WHERE state='loaded' AND observed=%s",
                            (observed,)).fetchone()
            if old and old[0] == h:
                state = 'replay'
            else:
                if c.execute("SELECT 1 FROM audit.batch WHERE state='loaded' AND observed >= %s",
                             (observed,)).fetchone():
                    raise ValueError('out-of-order or conflicting release')
                c.execute('''CREATE TEMP TABLE incoming ON COMMIT DROP AS
                          SELECT s.*, b.observed FROM staging.clean s JOIN audit.batch b
                          ON b.id=s.batch WHERE s.batch=%s''', (batch,))
                c.execute(sql('load'))
                if c.execute('SELECT count(*) FROM warehouse.fact_snapshot WHERE batch=%s',
                             (batch,)).fetchone()[0] != accepted:
                    raise ValueError('fact count mismatch')
                state = 'loaded'
            c.execute('UPDATE audit.batch SET state=%s,finished=clock_timestamp() WHERE id=%s', (state, batch))
        return observed, state
    except Exception as exc:
        with c.transaction():
            c.execute("UPDATE audit.batch SET state='failed',finished=clock_timestamp() WHERE id=%s", (batch,))
            c.execute("INSERT INTO audit.issue(batch,kind,detail) VALUES (%s,'error',%s)",
                      (batch, f'{type(exc).__name__}: {exc}'[:1000]))
        raise


def parquet(c, observed):
    import pyarrow as pa
    import pyarrow.parquet as pq
    with c.cursor(row_factory=psycopg.rows.dict_row) as cur:
        rows = cur.execute('SELECT * FROM warehouse.snapshot WHERE observed=%s ORDER BY episode',
                           (observed,)).fetchall()
    types = dict(episode=pa.int64(), manufacturers=pa.list_(pa.string()), categories=pa.list_(pa.string()),
                 **{k: pa.date32() for k in ('observed','posted','updated','discontinued')})
    table = pa.Table.from_pylist(rows, schema=pa.schema([(k, types.get(k, pa.string())) for k in rows[0]]))
    buf = io.BytesIO()
    pq.write_table(table, buf, compression='snappy')
    return buf.getvalue()


if __name__ == '__main__':
    path = Path(sys.argv[1])
    with psycopg.connect(os.environ['PHARMA_DSN'], autocommit=True) as conn:
        conn.execute(sql('schema'))
        day, state = load(conn, path.read_bytes(), path.name)
        destination = ROOT / '.local' / f'{day}.parquet'
        destination.write_bytes(parquet(conn, day))
        print(state, destination)

"""One controlled variation in an isolated disposable local database."""
import os
import json
import uuid
import unittest
from datetime import timedelta

import psycopg
import pipeline as p


class ControlledChange(unittest.TestCase):
    def test_change_and_rollback(self):
        dsn = os.environ['PHARMA_DSN']
        with psycopg.connect(dsn, autocommit=True) as admin:
            self.assertEqual(admin.info.host, str(p.ROOT / '.local'))
            db = 'test_' + uuid.uuid4().hex
            admin.execute('CREATE DATABASE ' + db)
            try:
                with psycopg.connect(dsn, dbname=db, autocommit=True) as c:
                    c.execute(p.sql('schema'))
                    data = (p.ROOT/'drug-shortages-0001-of-0001.json.zip').read_bytes()
                    first, _ = p.load(c, data, 'FDA')
                    doc = p.decode(data)
                    second = first + timedelta(days=1)
                    doc['meta']['last_updated'] = second.isoformat()
                    row = next(r for r in doc['results'] if r['status']=='Current'
                               and r['package_ndc']=='0338-0017-41')
                    row['status'] = 'Resolved'
                    row.pop('availability')
                    with c.transaction(force_rollback=True):
                        variation = json.dumps(doc).encode()
                        p.load(c, variation, 'CONTROL ONLY')
                        self.assertEqual(c.execute("""SELECT new_versions,changed,unchanged
                          FROM audit.batch WHERE observed=%s""",(second,)).fetchone(),(0,1,1594))
                        self.assertEqual(c.execute("""SELECT v.status,v.availability,v.valid_from,v.valid_to
                          FROM warehouse.dim_version v WHERE v.episode IN
                          (SELECT episode FROM warehouse.dim_version WHERE valid_to IS NOT NULL)
                          ORDER BY valid_from""").fetchall(),
                          [('Current','Available',first,second),('Resolved',None,second,None)])
                        self.assertEqual(p.load(c,variation,'CONTROL RETRY')[1],'replay')
                        self.assertEqual(c.execute('SELECT count(*) FROM warehouse.fact_snapshot').fetchone(),(3190,))
                        self.assertEqual(len(c.execute(p.sql('insights').strip().rstrip(';').split(';')[-1]).fetchall()),1)
                    self.assertEqual(c.execute('SELECT count(*) FROM warehouse.fact_snapshot').fetchone(),(1595,))
                    self.assertEqual(c.execute('SELECT count(*) FROM warehouse.dim_version WHERE valid_to IS NOT NULL').fetchone(),(0,))
            finally:
                admin.execute('DROP DATABASE ' + db)

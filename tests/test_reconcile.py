from pathlib import Path
import os
import unittest

import psycopg
import pyarrow.parquet as pq
import pipeline as p


class LocalReconciliation(unittest.TestCase):
    def test_postgres_and_parquet(self):
        path = p.ROOT / '.local/2026-12-11.parquet'
        if not path.exists():
            self.skipTest('run local import first')
        with psycopg.connect(os.environ['PHARMA_DSN'],row_factory=psycopg.rows.dict_row) as c:
            self.assertEqual(c.info.host,str(p.ROOT/'.local'))
            c.execute('SET TRANSACTION READ ONLY')
            report = next(r for r in c.execute(p.sql('reconcile')) if str(r['observed'])=='2026-12-11')
            print(report)
            self.assertEqual(report['received'],report['raw_rows'])
            self.assertEqual(report['accepted'],report['clean_rows'])
            self.assertEqual(report['facts'],report['accepted'])
            self.assertEqual(report['invalid_versions'],0)
            rows=c.execute('SELECT * FROM warehouse.snapshot WHERE observed=%s ORDER BY episode',
                           (report['observed'],)).fetchall()
            self.assertEqual(len(rows),1595)
            self.assertTrue(rows==pq.read_table(path).to_pylist())

import io
import json
import os
import unittest
import uuid
from unittest.mock import patch

import psycopg
import pyarrow.parquet as pq
import pipeline as p
from glue_job import put_once
import boto3
from botocore.stub import Stubber


class TestFDA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.environ['PHARMA_DSN']
        admin = psycopg.connect(dsn, autocommit=True)
        cls.addClassCleanup(admin.close)
        if admin.info.host != str(p.ROOT / '.local'):
            raise RuntimeError('isolated local server required')
        db = 'test_' + uuid.uuid4().hex
        admin.execute('CREATE DATABASE ' + db)
        cls.addClassCleanup(admin.execute, 'DROP DATABASE ' + db)
        cls.c = psycopg.connect(dsn, dbname=db, autocommit=True)
        cls.addClassCleanup(cls.c.close)
        cls.c.execute(p.sql('schema'))
        cls.c.execute(p.sql('schema'))
        cls.data = (p.ROOT/'drug-shortages-0001-of-0001.json.zip').read_bytes()
        cls.day, _ = p.load(cls.c, cls.data, 'FDA')
        cls.doc = p.decode(cls.data)

    def row(self, query):
        return self.c.execute(query).fetchone()

    def test_counts(self):
        self.assertEqual(self.row("""SELECT received,accepted,duplicates,rejected,new_versions
          FROM audit.batch WHERE state='loaded'"""), (1596,1595,1,0,1595))
        self.assertEqual(self.row("SELECT count(*) FROM audit.issue WHERE kind='warning' AND batch=1"),(1,))
        self.assertEqual(self.row('SELECT count(*) FROM warehouse.dim_manufacturer'),(148,))

    def test_replay(self):
        self.assertEqual(p.load(self.c,self.data,'retry')[1], 'replay')
        for table in ('fact_snapshot','dim_version','dim_episode'):
            self.assertEqual(self.row('SELECT count(*) FROM warehouse.'+table),(1595,))

    def test_incomplete(self):
        doc = dict(self.doc, results=self.doc['results'][:-1])
        with self.assertRaisesRegex(ValueError,'incomplete'):
            p.load(self.c,json.dumps(doc).encode(),'truncated')
        self.assertEqual(self.row("""SELECT count(*) FROM audit.issue i JOIN audit.batch b ON b.id=i.batch
          WHERE b.source='truncated' AND b.state='failed' AND i.kind='error'"""),(1,))

    def test_rollback(self):
        with self.c.transaction(force_rollback=True):
            self.c.execute('CREATE TEMP TABLE incoming ON COMMIT DROP AS SELECT s.*,b.observed FROM staging.clean s JOIN audit.batch b ON b.id=s.batch WHERE b.state=\'loaded\'')
            with self.assertRaises(psycopg.errors.UniqueViolation), self.c.transaction():
                self.c.execute(p.sql('load'))
            self.assertEqual(self.row('SELECT count(*) FROM warehouse.dim_version WHERE valid_to IS NULL'),(1595,))

    def test_reject(self):
        # Fault injection only. Never promote corrupted input.
        damaged = dict(self.doc['results'][0])
        del damaged['package_ndc']
        with self.assertRaises(ValueError):
            p.clean(damaged)

    def test_queries(self):
        results = []
        for stmt in p.sql('insights').split(';'):
            if stmt.strip():
                rows = self.c.execute(stmt).fetchall()
                results.append(rows)
                print(rows[:3])
        self.assertEqual(len(results),5)
        self.assertEqual(results[-1],[])
        self.assertEqual(sum(r[1] for r in results[2]),sum(r[1] for r in results[3]))

    def test_parquet(self):
        t = pq.read_table(io.BytesIO(p.parquet(self.c,self.day)))
        self.assertEqual(t.num_rows,1595)
        self.assertEqual(len(set(t['episode'].to_pylist())),1595)
        self.assertEqual(set(t['observed'].to_pylist()),{self.day})

    def test_s3_contract(self):
        s3=boto3.client('s3',region_name='us-east-2',aws_access_key_id='offline',aws_secret_access_key='offline')
        with Stubber(s3) as stub:
            params=dict(Bucket='pharma-test',Key='raw/source.zip',Body=self.data,IfNoneMatch='*')
            stub.add_response('put_object',{},params)
            put_once(s3,'pharma-test','raw/source.zip',self.data)
            stub.assert_no_pending_responses()

    def test_quarantine(self):
        # Remove a required field from a real record, then roll back the entire test.
        from psycopg.types.json import Jsonb
        damaged = dict(self.doc['results'][0])
        del damaged['company_name']
        with self.c.transaction(force_rollback=True):
            b = self.row("INSERT INTO audit.batch(source) VALUES ('validation') RETURNING id")[0]
            self.c.execute('INSERT INTO staging.raw VALUES (%s,1,%s)',(b,Jsonb(damaged)))
            self.assertEqual(p.stage(self.c,b,[damaged]),0)
            self.assertEqual(self.c.execute('SELECT kind,detail FROM audit.issue WHERE batch=%s',(b,)).fetchone(),
                             ('reject','company_name'))

    def test_hash_sensitivity(self):
        # Compare real attribute combinations without constructing a time series.
        states = {}
        for r in self.doc['results']:
            val = p.clean(r)
            states.setdefault((val[7], val[8], val[9], val[10]),set()).add(val[-1])
        self.assertTrue(all(len(h)==1 for h in states.values()))
        self.assertEqual(len(set.union(*states.values())),len(states))
        self.assertTrue(any(a[0]==b[0] and a[1]!=b[1] and a[2:]==b[2:] for a in states for b in states))

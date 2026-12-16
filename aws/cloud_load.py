"""Glue driver. Runtime secrets are never passed through Glue arguments."""
import argparse,hashlib,json,logging,sys,tempfile,os,time
import boto3, psycopg, pipeline
from psycopg import sql
from datetime import timedelta
logging.disable(logging.CRITICAL)
p=argparse.ArgumentParser()
for name in ('bucket','key','sm_url','loader','host'):
    p.add_argument('--'+name,required=True)
p.add_argument('--bootstrap')
p.add_argument('--verify',action='store_true')
a,_=p.parse_known_args()
s3=boto3.client('s3',region_name='us-east-2')
sm=boto3.client('secretsmanager',region_name='us-east-2',endpoint_url=a.sm_url)
def get(key):
    return s3.get_object(Bucket=a.bucket,Key=key)['Body'].read()
def put(key,data):
    try:
        s3.head_object(Bucket=a.bucket,Key=key)
    except s3.exceptions.ClientError as error:
        if error.response['ResponseMetadata']['HTTPStatusCode']!=404: raise
        s3.put_object(Bucket=a.bucket,Key=key,Body=data)
    if get(key)!=data:
        raise RuntimeError('object conflict')
def secret(arn):
    return json.loads(sm.get_secret_value(SecretId=arn)['SecretString'])
def connect(conf,db='pharma_db'):
    return psycopg.connect(host=a.host,user=conf['username'],password=conf['password'],
        dbname=db,sslmode='verify-full',sslrootcert=cert.name,connect_timeout=12,autocommit=True)
def setup(etl):
    admin=secret(a.bootstrap)
    try:
        db=connect(admin)
    except psycopg.Error as exc:
        if 'database "pharma_db" does not exist' not in str(exc): raise
        with connect(admin,'postgres') as c:
            if c.execute("SELECT 1 FROM pg_database WHERE datname='pharma_db'").fetchone(): raise
            c.execute('CREATE DATABASE pharma_db')
        db=connect(admin)
    with db as c, c.transaction():
        if c.execute("SELECT 1 FROM pg_namespace WHERE nspname IN ('warehouse','staging','audit')").fetchone():
            raise RuntimeError('existing schemas')
        if c.execute("SELECT 1 FROM pg_roles WHERE rolname='pharma_etl'").fetchone():
            raise RuntimeError('existing role')
        c.execute(pipeline.sql('schema'))
        # Send only a SCRAM verifier in CREATE ROLE.
        verifier=c.pgconn.encrypt_password(etl['password'].encode(),b'pharma_etl',b'scram-sha-256').decode()
        c.execute(sql.SQL('CREATE ROLE pharma_etl LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}').format(sql.Literal(verifier)))
        c.execute('''GRANT CONNECT,TEMP ON DATABASE pharma_db TO pharma_etl;
          GRANT USAGE ON SCHEMA staging,warehouse,audit TO pharma_etl;
          GRANT SELECT,INSERT ON ALL TABLES IN SCHEMA staging,audit TO pharma_etl;
          GRANT SELECT ON ALL TABLES IN SCHEMA warehouse TO pharma_etl;
          GRANT INSERT ON warehouse.dim_company,warehouse.dim_product,warehouse.dim_episode,
             warehouse.dim_version,warehouse.dim_manufacturer,warehouse.bridge_manufacturer,
             warehouse.fact_snapshot TO pharma_etl;
          GRANT UPDATE ON audit.batch TO pharma_etl;
          GRANT UPDATE(valid_to) ON warehouse.dim_version TO pharma_etl;
          GRANT USAGE ON ALL SEQUENCES IN SCHEMA warehouse,audit TO pharma_etl''')
def control(c,data):
    doc=pipeline.decode(data)
    obs=__import__('datetime').date.fromisoformat(doc['meta']['last_updated'])
    doc['meta']['last_updated']=(obs+timedelta(days=1)).isoformat()
    row=next(r for r in doc['results'] if r['package_ndc']=='0338-0017-41')
    row['status']='Resolved'
    row.pop('availability')
    with c.transaction(force_rollback=True):
        pipeline.load(c,json.dumps(doc).encode(),'CONTROL-ROLLBACK')
        counts=c.execute("SELECT new_versions,changed,unchanged FROM audit.batch WHERE source='CONTROL-ROLLBACK'").fetchone()
        assert counts==(0,1,1594)
        assert c.execute('SELECT count(*) FROM warehouse.dim_version WHERE valid_to IS NOT NULL').fetchone()==(1,)
        assert c.execute('SELECT count(*) FROM warehouse.fact_snapshot').fetchone()==(3190,)
    assert not c.execute("SELECT 1 FROM audit.batch WHERE source='CONTROL-ROLLBACK'").fetchone()
    assert c.execute('SELECT count(*) FROM warehouse.fact_snapshot').fetchone()==(1595,)
    return counts
step='init'
try:
    with tempfile.NamedTemporaryFile() as cert:
        cert.write(get('code/rds.pem'))
        cert.flush()
        step='credentials'
        etl=secret(a.loader)
        if a.bootstrap:
            step='bootstrap'
            setup(etl)
        step='load'
        data=get(a.key)
        assert hashlib.sha256(data).hexdigest()==a.key.split('/')[-1][:-4]
        with connect(etl) as c:
            day,state=pipeline.load(c,data,a.key)
            step='publish'
            put('curated/release_day='+str(day)+'/snapshot.parquet',pipeline.parquet(c,day))
            step='checks'
            report=dict(state=state,day=day,db=c.execute('SELECT current_database(),current_user,version()').fetchone())
            if a.verify:
                assert state=='replay'
                report['controlled_then_rolled_back']=control(c,data)
            report['reconcile']=c.execute(pipeline.sql('reconcile')).fetchall()
            report['audit']=c.execute('SELECT state,count(*) FROM audit.batch GROUP BY state').fetchall()
            report['issues']=c.execute('SELECT kind,count(*) FROM audit.issue WHERE batch IN (SELECT id FROM audit.batch WHERE state=\'loaded\') GROUP BY kind').fetchall()
            report['queries']=[c.execute(q).fetchall() for q in pipeline.sql('insights').split(';') if q.strip()]
            report['statuses']=c.execute('SELECT status,count(*) FROM warehouse.snapshot GROUP BY status').fetchall()
            put('reports/'+state+'.json',json.dumps(report,default=str).encode())
except Exception as exc:
    print('PHARMA_FAILURE',step,type(exc).__name__,getattr(exc,'sqlstate',None),flush=True)
    raise RuntimeError('PHARMA_FAILURE '+step+' '+type(exc).__name__) from None

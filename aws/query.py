from resources import *
import hashlib,io
import pyarrow.parquet as pq
import re
ath=client('athena')
db='pharma_disruption'
wg='pharma-disruption'
day='2026-12-11'
qa='--local-check' in sys.argv
table='pharma_validation' if qa else 'pharma_snapshots'
base='validation/' if qa else 'curated/'
prefix=base+'release_day='+day+'/'
key=prefix+'snapshot.parquet'
sd=glue.get_table(DatabaseName=db,Name='pharma_snapshots')['Table']['StorageDescriptor']
if qa:
    data=(tmp/(day+'.parquet')).read_bytes()
    try:
        s3.put_object(Bucket=bucket,Key=key,Body=data,IfNoneMatch='*')
    except ClientError as e:
        if e.response['ResponseMetadata']['HTTPStatusCode']!=412: raise
    sd['Location']=f's3://{bucket}/{base}'
    try:
        glue.create_table(DatabaseName=db,TableInput=dict(Name=table,TableType='EXTERNAL_TABLE',StorageDescriptor=sd,PartitionKeys=[dict(Name='release_day',Type='string')]))
    except glue.exceptions.AlreadyExistsException:
        assert glue.get_table(DatabaseName=db,Name=table)['Table']['StorageDescriptor']['Location']==sd['Location']
data=s3.get_object(Bucket=bucket,Key=key)['Body'].read()
parquet=pq.read_table(io.BytesIO(data))
assert parquet.num_rows==1595
if qa:
    assert data==(tmp/(day+'.parquet')).read_bytes()
sd['Location']=f's3://{bucket}/{prefix}'
try:
    glue.create_partition(DatabaseName=db,TableName=table,PartitionInput=dict(Values=[day],StorageDescriptor=sd))
except glue.exceptions.AlreadyExistsException:
    assert glue.get_partition(DatabaseName=db,TableName=table,PartitionValues=[day])['Partition']['StorageDescriptor']['Location']==sd['Location']
queries=[(root/'aws/athena.sql').read_text().split(';')[2]]+(root/'aws/compare.sql').read_text().split(';')
results=[]
for q in queries:
    if not q.strip():continue
    q=q.replace('pharma_snapshots',table)
    assert re.search(r'\b(SELECT|WITH)\b',q)
    id=ath.start_query_execution(QueryString=q,QueryExecutionContext={'Database':db},WorkGroup=wg)['QueryExecutionId']
    while True:
        run=ath.get_query_execution(QueryExecutionId=id)['QueryExecution']
        state=run['Status']['State']
        if state not in ['RUNNING','QUEUED']:break
        time.sleep(1)
    if state!='SUCCEEDED':sys.exit(run['Status'].get('StateChangeReason',state))
    stats=run['Statistics']
    rows=[[x.get('VarCharValue') for x in row['Data']] for row in ath.get_query_results(QueryExecutionId=id)['ResultSet']['Rows']]
    results.append(dict(id=id,ms=stats['TotalExecutionTimeInMillis'],bytes=stats['DataScannedInBytes'],rows=rows))
    print(id,results[-1]['ms'],results[-1]['bytes'],rows[:4],flush=True)
(tmp/(table+'.json')).write_text(json.dumps(results,indent=2))
assert len(results)==6 and sum(int(x[1]) for x in results[1]['rows'][1:])==1595 and len(results[-1]['rows'])==1
print('total bytes',sum(x['bytes'] for x in results),'total ms',sum(x['ms'] for x in results))

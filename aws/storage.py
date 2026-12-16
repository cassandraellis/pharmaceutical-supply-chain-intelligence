from resources import *
import hashlib,io,zipfile
import pyarrow.parquet as pq
import pyarrow as pa

if bucket not in [x['Name'] for x in s3.list_buckets()['Buckets']]:
    s3.create_bucket(Bucket=bucket,CreateBucketConfiguration={'LocationConstraint':region})
    s3.put_bucket_tagging(Bucket=bucket,Tagging={'TagSet':taglist})
assert taglist[0] in s3.get_bucket_tagging(Bucket=bucket)['TagSet']
s3.put_public_access_block(Bucket=bucket,PublicAccessBlockConfiguration=dict(BlockPublicAcls=True,IgnorePublicAcls=True,BlockPublicPolicy=True,RestrictPublicBuckets=True))
arn='arn:aws:s3:::'+bucket
s3.put_bucket_policy(Bucket=bucket,Policy=json.dumps(dict(Version='2012-10-17',Statement=[
    dict(Effect='Deny',Principal='*',Action='s3:*',Resource=[arn,arn+'/*'],Condition={'Bool':{'aws:SecureTransport':'false'}})])))
s3.put_bucket_encryption(Bucket=bucket,ServerSideEncryptionConfiguration={'Rules':[{'ApplyServerSideEncryptionByDefault':{'SSEAlgorithm':'AES256'}}]})
def put(key,data):
    try:
        s3.put_object(Bucket=bucket,Key=key,Body=data,IfNoneMatch='*')
    except ClientError as e:
        if e.response['ResponseMetadata']['HTTPStatusCode']!=412: raise
    assert s3.get_object(Bucket=bucket,Key=key)['Body'].read()==data
    print(key,len(data))
data=(root/'drug-shortages-0001-of-0001.json.zip').read_bytes()
sha=hashlib.sha256(data).hexdigest()
assert sha=='e0074a0f5b3f59752addb8d1e89e494487b7ca4b993ffb2ce0c04c72c8b13fa8'
put(f'raw/2026-12-11/{sha}.zip',data)
for f in [tmp/'pharma_lib.zip',tmp/'rds.pem',*sorted((tmp/'wheels').glob('*.whl'))]:
    s3.upload_file(str(f),bucket,'code/'+f.name)
ath=client('athena')
wg='pharma-disruption'
if wg not in [w['Name'] for w in ath.list_work_groups()['WorkGroups']]:
    ath.create_work_group(Name=wg,Tags=taglist,Configuration=dict(EnforceWorkGroupConfiguration=True,
        BytesScannedCutoffPerQuery=10000000,ResultConfiguration=dict(OutputLocation=f's3://{bucket}/athena/',EncryptionConfiguration={'EncryptionOption':'SSE_S3'})))
db='pharma_disruption'
try:
    glue.create_database(DatabaseInput=dict(Name=db,LocationUri=f's3://{bucket}/curated/'))
except glue.exceptions.AlreadyExistsException:
    assert glue.get_database(Name=db)['Database']['LocationUri']==f's3://{bucket}/curated/'
table='pharma_snapshots'
schema=pq.read_schema(tmp/'2026-12-11.parquet')
cols=[dict(Name=f.name,Type={'date32[day]':'date','int64':'bigint','string':'string','list<element: string>':'array<string>','list<item: string>':'array<string>'}[str(f.type)]) for f in schema]
sd=dict(Columns=cols,Location=f's3://{bucket}/curated/',InputFormat='org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat',OutputFormat='org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat',SerdeInfo={'SerializationLibrary':'org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe'})
try:
    glue.create_table(DatabaseName=db,TableInput=dict(Name=table,TableType='EXTERNAL_TABLE',StorageDescriptor=sd,Parameters={'EXTERNAL':'TRUE','classification':'parquet'},PartitionKeys=[dict(Name='release_day',Type='string')]))
except glue.exceptions.AlreadyExistsException:
    assert glue.get_table(DatabaseName=db,Name=table)['Table']['StorageDescriptor']['Location']==sd['Location']
print(bucket,wg,db,table)

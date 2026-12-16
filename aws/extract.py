import boto3,hashlib,json,sys,urllib.request,zipfile,io
from argparse import ArgumentParser
from botocore.exceptions import ClientError
p=ArgumentParser()
p.add_argument('--bucket',required=True)
args,_=p.parse_known_args()
s3=boto3.client('s3',region_name='us-east-2')
with urllib.request.urlopen('https://download.open.fda.gov/drug/shortages/drug-shortages-0001-of-0001.json.zip',timeout=75) as response:
    data=response.read()
with zipfile.ZipFile(io.BytesIO(data)) as z:
    name,=z.namelist()
    doc=json.loads(z.read(name))
count=len(doc['results'])
assert count and count==doc['meta']['results']['total']
key='raw/'+doc['meta']['last_updated']+'/'+hashlib.sha256(data).hexdigest()+'.zip'
try:
    s3.head_object(Bucket=args.bucket,Key=key)
except ClientError as exc:
    if exc.response['ResponseMetadata']['HTTPStatusCode']!=404: raise
    s3.put_object(Bucket=args.bucket,Key=key,Body=data)
assert s3.get_object(Bucket=args.bucket,Key=key)['Body'].read()==data
print(json.dumps(dict(raw=key,records=count)))

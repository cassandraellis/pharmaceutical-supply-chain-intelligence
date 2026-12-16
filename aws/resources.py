"""Pharma-only deployment constants. No credentials are written locally."""
import boto3,json,sys,time
from pathlib import Path
from botocore.exceptions import ClientError
root=Path(__file__).resolve().parents[1]
tmp=root/'.local'
region='us-east-2'
config=json.loads((tmp/'deployment.json').read_text())
if any(not x or x.startswith('<') for x in config.values()):
    sys.exit('Complete .local/deployment.json before using the AWS scripts')
acct=config['account']
bucket='pharma-disruption-'+acct+'-use2'
host=config['host']
vpc=config['vpc']
project='PharmaSupplyChain'
tags={'Project':project}
taglist=[dict(Key=k,Value=v) for k,v in tags.items()]
session=boto3.Session(region_name=region)
client=session.client
if client('sts').get_caller_identity()['Account']!=acct:
    sys.exit('wrong AWS account')
glue=client('glue')
iam=client('iam')
s3=client('s3')
sm=client('secretsmanager')
ec=client('ec2')
role='PharmaDisruptionGlue'
bootstrap=config['bootstrap_secret']
loader=config['loader_secret']
def role_arn(name):
    return f'arn:aws:iam::{acct}:role/{name}'
def check_secret(name):
    try:
        d=sm.describe_secret(SecretId=name)
        assert taglist[0] in d['Tags']
        return d['ARN']
    except sm.exceptions.ResourceNotFoundException:
        return None

def init_role(name):
    trust={'Version':'2012-10-17','Statement':[dict(Effect='Allow',Principal={'Service':'glue.amazonaws.com'},Action='sts:AssumeRole')]}
    try:
        iam.create_role(RoleName=name,AssumeRolePolicyDocument=json.dumps(trust),Tags=taglist)
    except iam.exceptions.EntityAlreadyExistsException:
        assert taglist[0] in iam.get_role(RoleName=name)['Role']['Tags']
    print('role',name)
if __name__=='__main__':
    print('bootstrap present',bool(check_secret(bootstrap)))
    init_role(role)
    for name in ('pharma-private-load','pharma-fda-extract'):
        kwargs=dict(Name=name,Role=role_arn(role),GlueVersion='5.0',WorkerType='G.1X',NumberOfWorkers=2,
           Timeout=10,MaxRetries=0,Command=dict(Name='glueetl',ScriptLocation=f's3://{bucket}/code/{name}.py',PythonVersion='3'),Tags=tags)
        try:
            glue.create_job(**kwargs)
        except glue.exceptions.AlreadyExistsException:
            assert glue.get_job(JobName=name)['Job']['Role']==role_arn(role)
        print('job',name)

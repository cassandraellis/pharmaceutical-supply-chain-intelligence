"""Run a capped private load and replay. Always remove temporary credential access and interface endpoint."""
from execute import *
from private import endpoints,network,spec
import secrets
name='pharma-private-load'
def setrole(credentials):
    grants=[
        allow('s3:PutObject',[arn+'/curated/*',arn+'/reports/*']),
        allow('ec2:DescribeVpcEndpoints ec2:DescribeRouteTables ec2:DescribeNetworkInterfaces ec2:DescribeSecurityGroups ec2:DescribeSubnets ec2:DescribeVpcAttribute ec2:DescribeVpcs ec2:DescribeAvailabilityZones','*'),
        allow('ec2:CreateNetworkInterface',[f'arn:aws:ec2:{region}:{acct}:network-interface/*',f'arn:aws:ec2:{region}:{acct}:subnet/{config["subnet"]}',f'arn:aws:ec2:{region}:{acct}:security-group/{config["client_group"]}']),
        allow('ec2:DeleteNetworkInterface ec2:CreateTags ec2:DeleteTags',f'arn:aws:ec2:{region}:{acct}:network-interface/*'),
        allow('glue:GetConnection',[f'arn:aws:glue:{region}:{acct}:catalog',f'arn:aws:glue:{region}:{acct}:connection/pharma-private'])]
    if credentials:grants.append(allow('secretsmanager:GetSecretValue',credentials))
    policy(role,['code/*','curated/*','reports/*','raw/*'],grants)
def configure():
    wheels=','.join(f's3://{bucket}/code/{w.name}' for w in sorted((tmp/'wheels').glob('*.whl')))
    s3.upload_file(str(root/'aws/cloud_load.py'),bucket,'code/'+name+'.py')
    glue.update_job(JobName=name,JobUpdate=dict(Role=role_arn(role),GlueVersion='5.0',WorkerType='G.1X',NumberOfWorkers=2,Timeout=10,MaxRetries=0,
      Command=dict(Name='glueetl',ScriptLocation=f's3://{bucket}/code/{name}.py',PythonVersion='3'),
      Connections={'Connections':['pharma-private']},DefaultArguments={'--bucket':bucket,'--host':host,
        '--extra-py-files':f's3://{bucket}/code/pharma_lib.zip','--additional-python-modules':wheels,
        '--python-modules-installer-option':'--no-index',
        '--key':'raw/2026-12-11/e0074a0f5b3f59752addb8d1e89e494487b7ca4b993ffb2ce0c04c72c8b13fa8.zip'}))
def remove_endpoint(eid):
    result=ec.delete_vpc_endpoints(VpcEndpointIds=[eid])
    assert not result['Unsuccessful']
    for _ in range(24):
        if not any(e['VpcEndpointId']==eid and e['State']!='deleted' for e in endpoints()):
            print('temporary endpoint removed',eid);return
        time.sleep(5)
    raise RuntimeError('verify endpoint removal')
def deploy():
    admin=check_secret(bootstrap)
    etl=check_secret(loader)
    replay_only='--replay-only' in sys.argv
    if replay_only:
        assert etl and not admin
        s3.head_object(Bucket=bucket,Key='reports/loaded.json')
    else:
        configure()
    setrole([etl] if etl else [])
    print('private job configured; bootstrap present',bool(admin))
    if not admin and '--existing' not in sys.argv and not replay_only:return
    if not etl:
        assert admin
        etl=sm.create_secret(Name=loader,Tags=taglist,SecretString=json.dumps(dict(host=host,username='pharma_etl',
            password=secrets.token_urlsafe(36))))['ARN']
    if replay_only:
        subnet=config['subnet']
        groups={'secrets':config['endpoint_group']}
    else:
        subnet,groups=network()
    assert not any(e['VpcEndpointType']=='Interface' and e['State']!='deleted' for e in endpoints())
    eid=None
    try:
        setrole([etl,admin] if admin else [etl])
        ep=ec.create_vpc_endpoint(VpcId=vpc,VpcEndpointType='Interface',ServiceName='com.amazonaws.us-east-2.secretsmanager',
            PrivateDnsEnabled=False,SubnetIds=[subnet],SecurityGroupIds=[groups['secrets']],TagSpecifications=spec('vpc-endpoint'),
            PolicyDocument=json.dumps({'Statement':[dict(Effect='Allow',Principal='*',Action='secretsmanager:GetSecretValue',Resource=[etl,admin] if admin else [etl],Condition={'ArnEquals':{'aws:PrincipalArn':role_arn(role)}})]}))['VpcEndpoint']
        eid=ep['VpcEndpointId']
        for _ in range(36):
            state=ec.describe_vpc_endpoints(VpcEndpointIds=[eid])['VpcEndpoints'][0]['State']
            if state=='available':break
            time.sleep(5)
        else:raise RuntimeError('endpoint unavailable')
        dns=ec.describe_vpc_endpoints(VpcEndpointIds=[eid])['VpcEndpoints'][0]['DnsEntries'][0]['DnsName']
        args={'--loader':etl,'--sm_url':'https://'+dns}
        def invoke(opts):
            time.sleep(12)
            for delay in (10,20,40,60,90,None):
                try:
                    jobid=glue.start_job_run(JobName=name,Arguments=opts)['JobRunId']
                    break
                except glue.exceptions.ConcurrentRunsExceededException:
                    if delay is None: raise
                    time.sleep(delay)
            run(name,jobid)
        if not replay_only: invoke({**args,**({'--bootstrap':admin} if admin else {})})
        if admin:
            setrole([etl])
            sm.delete_secret(SecretId=admin,ForceDeleteWithoutRecovery=True)
            admin=None
        invoke({**args,'--verify':'true'})
        for state in ('loaded','replay'):
            body=s3.get_object(Bucket=bucket,Key='reports/'+state+'.json')['Body'].read()
            report=json.loads(body)
            (tmp/(state+'.json')).write_bytes(body)
            print({k:v for k,v in report.items() if k!='queries'})
            print([q[:3] for q in report['queries']])
    finally:
        try:
            if eid:remove_endpoint(eid)
        finally:
            try:setrole([etl])
            finally:
                if admin:sm.delete_secret(SecretId=admin,ForceDeleteWithoutRecovery=True)
if __name__=='__main__':
    deploy()

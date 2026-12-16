from resources import *
def allow(actions,resources):
    return dict(Effect='Allow',Action=actions.split(),Resource=resources)
arn='arn:aws:s3:::'+bucket
def policy(name,prefixes,permissions):
    iam.put_role_policy(RoleName=name,PolicyName='PharmaOnly',PolicyDocument=json.dumps(dict(Version='2012-10-17',Statement=[
        allow('s3:GetBucketLocation s3:ListBucket',arn),
        allow('s3:GetObject',[arn+'/'+x for x in prefixes]),
        allow('logs:CreateLogGroup logs:CreateLogStream logs:PutLogEvents',f'arn:aws:logs:{region}:{acct}:log-group:/aws-glue/*'),
        *permissions])))
def run(name,runid=None):
    if not runid:
        time.sleep(10)
        runid=glue.start_job_run(JobName=name)['JobRunId']
    print(name,runid,flush=True)
    for _ in range(70):
        job=glue.get_job_run(JobName=name,RunId=runid)['JobRun']
        if job['JobRunState'] not in ('STARTING','RUNNING','WAITING','STOPPING'):
            print({k:job.get(k) for k in ('JobRunState','ExecutionTime','DPUSeconds','StartedOn','CompletedOn')})
            if job['JobRunState']!='SUCCEEDED':
                print(job.get('ErrorMessage','')[:450] if name=='pharma-fda-extract' else 'Review sanitized diagnostics')
                sys.exit(1)
            return
        time.sleep(10)
    sys.exit('Run still active')
if __name__=='__main__':
    name='pharma-fda-extract'
    extractrole='PharmaFDAExtract'
    init_role(extractrole)
    policy(extractrole,['code/'+name+'.py','raw/*'],[allow('s3:PutObject',arn+'/raw/*')])
    s3.upload_file(str(root/'aws/extract.py'),bucket,'code/'+name+'.py')
    glue.update_job(JobName=name,JobUpdate=dict(Role=role_arn(extractrole),GlueVersion='5.0',WorkerType='G.1X',NumberOfWorkers=2,Timeout=6,MaxRetries=0,Command=dict(Name='glueetl',ScriptLocation=f's3://{bucket}/code/{name}.py',PythonVersion='3'),DefaultArguments={'--bucket':bucket}))
    run(name)
    print([o['Key'] for o in s3.list_objects_v2(Bucket=bucket,Prefix='raw/')['Contents']])

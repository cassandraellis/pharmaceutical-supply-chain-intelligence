from resources import *
def spec(kind):
    return [dict(ResourceType=kind,Tags=taglist)]
def filt(**kwargs):
    return [dict(Name=n,Values=[v]) for n,v in {'tag:Project':project,'vpc-id':vpc,**kwargs}.items()]
def endpoints():
    return ec.describe_vpc_endpoints(Filters=filt())['VpcEndpoints']
def network():
    subnets=ec.describe_subnets(Filters=filt())['Subnets']
    subnet=(subnets[0] if subnets else ec.create_subnet(VpcId=vpc,CidrBlock=config['cidr'],
            AvailabilityZone='us-east-2c',TagSpecifications=spec('subnet'))['Subnet'])['SubnetId']
    tables=ec.describe_route_tables(Filters=filt())['RouteTables']
    rt=tables[0] if tables else ec.create_route_table(VpcId=vpc,TagSpecifications=spec('route-table'))['RouteTable']
    if not rt['Associations']:
        ec.associate_route_table(RouteTableId=rt['RouteTableId'],SubnetId=subnet)
    assert not any(r.get('GatewayId','').startswith('igw-') for r in rt['Routes'])
    groups={}
    for suffix in ('client','database','secrets'):
        name='pharma-private-'+suffix
        g=ec.describe_security_groups(Filters=filt(**{'group-name':name}))['SecurityGroups']
        groups[suffix]=g[0]['GroupId'] if g else ec.create_security_group(GroupName=name,VpcId=vpc,
            Description='Pharma only '+suffix,TagSpecifications=spec('security-group'))['GroupId']
    for k,start,end in [('client',0,65535),('database',5432,5432),('secrets',443,443)]:
        try:
            ec.authorize_security_group_ingress(GroupId=groups[k],IpPermissions=[dict(IpProtocol='tcp',
                 FromPort=start,ToPort=end,UserIdGroupPairs=[{'GroupId':groups['client']}])])
        except ClientError as e:
            if e.response['Error']['Code']!='InvalidPermission.Duplicate': raise
    if not any(ep['ServiceName'].endswith('.s3') and ep['State'] in ('pending','available') for ep in endpoints()):
        ec.create_vpc_endpoint(VpcId=vpc,VpcEndpointType='Gateway',ServiceName='com.amazonaws.us-east-2.s3',
              RouteTableIds=[rt['RouteTableId']],TagSpecifications=spec('vpc-endpoint'))
    rds=client('rds')
    db=rds.describe_db_instances(DBInstanceIdentifier=config['instance'])['DBInstances'][0]
    assert db['Endpoint']['Address']==host and not db['PubliclyAccessible']
    ids=[g['VpcSecurityGroupId'] for g in db['VpcSecurityGroups']]
    if groups['database'] not in ids:
        assert not db['PendingModifiedValues'] and ids==[config['existing_group']]
        rds.modify_db_instance(DBInstanceIdentifier=config['instance'],VpcSecurityGroupIds=ids+[groups['database']])
    conn=dict(Name='pharma-private',ConnectionType='NETWORK',ConnectionProperties={},
          PhysicalConnectionRequirements=dict(SubnetId=subnet,SecurityGroupIdList=[groups['client']],AvailabilityZone='us-east-2c'))
    try:
        glue.create_connection(ConnectionInput=conn,Tags=tags)
    except glue.exceptions.AlreadyExistsException:
        assert glue.get_connection(Name=conn['Name'],HidePassword=True)['Connection']['PhysicalConnectionRequirements']['SubnetId']==subnet
    print(subnet,groups,flush=True)
    return subnet,groups
if __name__=='__main__':
    print('temporary credential available:',bool(check_secret(bootstrap)))
    network()

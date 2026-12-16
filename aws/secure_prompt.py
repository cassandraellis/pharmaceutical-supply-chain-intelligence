"""Run only in a local interactive terminal. No password arguments or output."""
import getpass
from pathlib import Path
import json
import logging
import resource
import sys
import warnings
import boto3
from botocore.exceptions import ClientError

logging.disable(logging.CRITICAL)
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
warnings.simplefilter('error', getpass.GetPassWarning)
if not sys.stdin.isatty() or not sys.stderr.isatty():
    sys.exit("Interactive Terminal required")
try:
    config = json.loads((Path(__file__).resolve().parents[1]/".local/deployment.json").read_text())
    session = boto3.Session(region_name='us-east-2')
    if session.client('sts').get_caller_identity()['Account'] != config['account']:
        sys.exit("Unexpected AWS account")
    client = session.client('secretsmanager')
    print('Pharma deployment | Ohio | private RDS | postgres')
    print('Hidden input goes directly to a temporary AWS Secrets Manager bootstrap secret.')
    password = getpass.getpass('PostgreSQL administrator password (hidden, Enter to submit): ')
    if not password:
        sys.exit('Cancelled')
    client.create_secret(Name=config['bootstrap_secret'],SecretString=json.dumps(dict(
        username='postgres',password=password)),
        Tags=[dict(Key='Project',Value='PharmaSupplyChain')])
    del password
    print('Bootstrap secret stored. You may close this window.')
except ClientError as e:
    sys.exit('AWS request failed: '+e.response['Error']['Code'])
except Exception:
    sys.exit('Secure prompt failed. No details printed.')

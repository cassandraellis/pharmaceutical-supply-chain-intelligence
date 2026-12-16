"""Glue Python job. Supply pipeline.py and sql/ together in a zip via --extra-py-files."""
import hashlib
import json
import sys
import urllib.request
from argparse import ArgumentParser

import boto3
import psycopg

import pipeline


def put_once(client, bucket, key, body):
    from botocore.exceptions import ClientError
    try:
        client.put_object(Bucket=bucket, Key=key, Body=body, IfNoneMatch='*')
    except ClientError as exc:
        if exc.response['ResponseMetadata']['HTTPStatusCode'] != 412:
            raise
        prior = client.get_object(Bucket=bucket, Key=key)['Body'].read()
        if prior != body:
            raise ValueError('immutable object conflict: ' + key) from exc


def main(args):
    parser = ArgumentParser()
    parser.add_argument('--bucket', required=True)
    parser.add_argument('--secret')
    parser.add_argument('--key')
    parser.add_argument('--mode', choices=['extract', 'load'], required=True)
    a, _ = parser.parse_known_args(args)
    s3 = boto3.client('s3', region_name='us-east-2')
    if a.mode == 'extract':
        url = 'https://download.open.fda.gov/drug/shortages/drug-shortages-0001-of-0001.json.zip'
        with urllib.request.urlopen(url, timeout=90) as response:
            body = response.read()
        day = pipeline.decode(body)['meta']['last_updated']
        key = f'raw/{day}/{hashlib.sha256(body).hexdigest()}.zip'
        put_once(s3, a.bucket, key, body)
        print(key)
        return
    if not a.secret or not a.key or not a.key.startswith('raw/'):
        parser.error('load requires --secret and --key raw/...')
    body = s3.get_object(Bucket=a.bucket, Key=a.key)['Body'].read()
    if a.key.split('/')[-1] != hashlib.sha256(body).hexdigest()+'.zip':
        raise ValueError('object digest mismatch')
    secrets = boto3.client('secretsmanager', region_name='us-east-2')
    config = json.loads(secrets.get_secret_value(SecretId=a.secret)['SecretString'])
    with psycopg.connect(host=config['host'], port=config.get('port',5432), dbname='pharma_db',
                         user=config['username'], password=config['password'], sslmode='verify-full',
                         connect_timeout=15, autocommit=True) as c:
        day, _ = pipeline.load(c, body, a.key)
        put_once(s3, a.bucket, f'curated/release_day={day}/snapshot.parquet', pipeline.parquet(c, day))


if __name__ == '__main__':
    main(sys.argv[1:])

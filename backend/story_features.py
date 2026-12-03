"""HTTP API routes for the daily story and Polly narration."""

import base64
import hashlib
import json
import logging
import os
from functools import lru_cache

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from backend import account_stories

logger = logging.getLogger(__name__)
ENGINE = 'neural'
MAX_SPEECH_LENGTH = 3000


@lru_cache
def asset_storage():
    return boto3.client('s3', config=Config(signature_version='s3v4'))


def latest_story():
    table = boto3.resource('dynamodb').Table(os.environ['STORY_TABLE'])
    results = table.query(
        KeyConditionExpression=Key('feed').eq('daily'), ConsistentRead=True,
        ScanIndexForward=False, Limit=1,
    )
    if not results['Items']:
        return 404, {'error': 'The first daily story has yet to arrive.'}
    object_key = results['Items'][0]['objectKey']
    response = asset_storage().get_object(Bucket=os.environ['STORY_BUCKET'], Key=object_key)
    with response['Body'] as body:
        return 200, json.load(body)


def narration(event):
    raw = event.get('body') or ''
    if len(raw) > 32000:
        return 413, {'error': 'Narration request is too large.'}
    try:
        body = json.loads(base64.b64decode(raw, validate=True) if event.get('isBase64Encoded') else raw)
    except ValueError:
        return 400, {'error': 'Invalid narration request.'}
    text = body.get('text') if isinstance(body, dict) else None
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_SPEECH_LENGTH:
        return 422, {'error': 'Narration supports up to 3,000 characters.'}
    text = text.strip()
    voice = os.environ['POLLY_VOICE']
    digest = hashlib.sha256(f'{ENGINE}\n{voice}\n{text}'.encode()).hexdigest()
    key = f'audio/{digest}.mp3'
    bucket = os.environ['STORY_BUCKET']
    s3 = asset_storage()
    result = s3.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1)
    if not any(item['Key'] == key for item in result.get('Contents', [])):
        response = boto3.client('polly').synthesize_speech(
            Engine=ENGINE, VoiceId=voice, Text=text, OutputFormat='mp3',
        )
        with response['AudioStream'] as audio:
            s3.put_object(Bucket=bucket, Key=key, Body=audio.read(), ContentType='audio/mpeg')
    url = s3.generate_presigned_url('get_object', Params={'Bucket': bucket, 'Key': key}, ExpiresIn=300)
    return 200, {'audioUrl': url, 'voice': voice}


def handler(event, context):
    try:
        route = event.get('routeKey')
        if route == 'GET /daily':
            status, result = latest_story()
        elif route == 'POST /speech':
            status, result = narration(event)
        elif route in {'POST /generate', 'GET /history', 'GET /schedules', 'PUT /schedules/{slot}'}:
            claims = event.get('requestContext', {}).get('authorizer', {}).get('jwt', {}).get('claims', {})
            subject = claims.get('sub')
            if not subject:
                return response(401, {'error': 'Sign in to use private history and schedules.'})
            if route == 'POST /generate':
                return account_stories.save_writing(subject, event)
            if route == 'GET /history':
                cursor = (event.get('queryStringParameters') or {}).get('cursor')
                status, result = 200, account_stories.history(subject, cursor)
            elif route == 'GET /schedules':
                status, result = 200, {'items': account_stories.list_schedules(subject),
                                      'emailAvailable': bool(os.environ.get('STORY_SENDER'))}
            else:
                username = claims.get('username')
                if not username:
                    return response(401, {'error': 'Sign out and sign in again to save a schedule.'})
                if len(event.get('body') or '') > 4096:
                    return response(413, {'error': 'Schedule request is too large.'})
                slot = int((event.get('pathParameters') or {}).get('slot', '0'))
                raw = event.get('body') or ''
                settings = json.loads(base64.b64decode(raw, validate=True) if event.get('isBase64Encoded') else raw)
                status, result = 200, {'item': account_stories.save_schedule(subject, username, slot, settings)}
        else:
            status, result = 404, {'error': 'Route not found.'}
    except ValueError as error:
        status, result = 422, {'error': str(error)}
    except Exception:
        logger.exception('Story feature request failed')
        status, result = 502, {'error': 'This Inkling feature is temporarily unavailable.'}
    return response(status, result)


def response(status, result):
    return {
        'statusCode': status,
        'headers': {'Content-Type': 'application/json', 'Cache-Control': 'no-store'},
        'body': json.dumps(result),
    }

"""Private history and recurring writing jobs keyed by the Cognito subject."""

import base64
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from backend import delivery_tracking
from backend.daily_story import client, invoke_writer, THEMES

logger = logging.getLogger(__name__)
MAX_SCHEDULES = 5
PAGE_SIZE = 20
SOURCES = {'manual', 'scheduled'}
FREQUENCIES = {'daily', 'weekdays', 'weekly'}
STORY_FIELDS = ('id', 'title', 'text', 'mood', 'format', 'length', 'createdAt', 'source', 'emailStatus', 'emailMessageId')


@lru_cache
def table():
    return boto3.resource('dynamodb').Table(os.environ['ACCOUNT_TABLE'])


def next_run(settings, after):
    zone = ZoneInfo(settings['timezone'])
    day = after.astimezone(zone).date()
    hour, minute = map(int, settings['time'].split(':'))
    for offset in range(15):
        date = day + timedelta(days=offset)
        if settings['frequency'] == 'weekdays' and date.weekday() >= 5:
            continue
        if settings['frequency'] == 'weekly' and date.weekday() != settings['weekday']:
            continue
        candidate = datetime(date.year, date.month, date.day, hour, minute, tzinfo=zone)
        timestamp = int(candidate.timestamp())
        # Skip a nonexistent local time when clocks move forward. Use the first occurrence in a fold.
        if datetime.fromtimestamp(timestamp, zone).strftime('%H:%M') != settings['time']:
            continue
        if timestamp > int(after.timestamp()):
            return timestamp
    raise ValueError('Could not find the next run for this schedule.')


def account_key(subject, sort):
    return {'owner': f'account#{subject}', 'record': sort}


def public_schedule(item):
    fields = ('time', 'timezone', 'frequency', 'format', 'email', 'enabled')
    return {
        **{field: item[field] for field in fields},
        'slot': int(item['record'].split('#')[1]),
        'weekday': int(item['weekday']),
        'nextRunAt': int(item['dueAt']) if 'dueAt' in item else None,
    }


def list_schedules(subject):
    items = table().query(
        KeyConditionExpression=Key('owner').eq(f'account#{subject}') & Key('record').begins_with('schedule#'),
        ConsistentRead=True,
    )['Items']
    return [public_schedule(item) for item in items]


def save_schedule(subject, username, slot, settings):
    if slot not in range(1, MAX_SCHEDULES + 1) or not isinstance(settings, dict):
        raise ValueError('Choose a schedule slot from 1 to 5.')
    key = account_key(subject, f'schedule#{slot}')
    if settings == {'remove': True}:
        table().delete_item(Key=key)
        return None
    time = settings.get('time')
    zone = settings.get('timezone')
    frequency = settings.get('frequency')
    weekday = settings.get('weekday', 0)
    format_ = settings.get('format')
    email, enabled = settings.get('email'), settings.get('enabled')
    if not isinstance(time, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', time):
        raise ValueError('Choose a valid time.')
    if not isinstance(zone, str) or not re.fullmatch(r'[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)+|UTC', zone) or len(zone) > 80:
        raise ValueError('Choose a time zone such as Asia/Kolkata.')
    try:
        ZoneInfo(zone)
    except ZoneInfoNotFoundError as error:
        raise ValueError('Choose a valid time zone.') from error
    if not isinstance(frequency, str) or frequency not in FREQUENCIES or type(weekday) is not int or weekday not in range(7):
        raise ValueError('Choose Daily, Weekdays or Weekly and a day of the week.')
    if format_ not in ('poem', 'story') or type(email) is not bool or type(enabled) is not bool:
        raise ValueError('Choose a poem or story and valid schedule preferences.')
    if email and not os.environ.get('STORY_SENDER'):
        raise ValueError('Email is unavailable until the Inkling sender address is configured.')
    item = {
        **key, 'username': username, 'version': uuid4().hex,
        'time': time, 'timezone': zone, 'frequency': frequency, 'weekday': weekday,
        'format': format_, 'email': email, 'enabled': enabled,
    }
    if enabled:
        item.update(queueIndex='enabled', dueAt=next_run(item, datetime.now(timezone.utc)))
    table().put_item(Item=item)
    return public_schedule(item)


def public_story(item):
    return {field: item[field] for field in STORY_FIELDS if field in item}


def history(subject, cursor):
    partition = f'account#{subject}'
    query = {
        'KeyConditionExpression': Key('owner').eq(partition) & Key('record').begins_with('history#'),
        'ConsistentRead': True, 'ScanIndexForward': False, 'Limit': PAGE_SIZE,
    }
    if cursor:
        if len(cursor) > 200 or not cursor.startswith('history#'):
            raise ValueError('Invalid history cursor.')
        query['ExclusiveStartKey'] = {'owner': partition, 'record': cursor}
    result = table().query(**query)
    return {
        'items': [public_story(item) for item in result['Items']],
        'cursor': result.get('LastEvaluatedKey', {}).get('record'),
    }


def save_writing(subject, event):
    response = invoke_writer(event)
    if response['statusCode'] == 200:
        story = json.loads(response['body'])
        created_at = datetime.now(timezone.utc).isoformat()
        body = event['body']
        inputs = json.loads(base64.b64decode(body) if event.get('isBase64Encoded') else body)
        story.update(createdAt=created_at, source='manual', length=inputs.get('length', 'short'))
        table().put_item(Item={**public_story(story), **account_key(subject, f"history#{created_at}#{story['id']}")})
        response['body'] = json.dumps(story)
    return response


def dispatch(event, context):
    """EventBridge wakes this function. SQS receives only schedules that are due."""
    now = datetime.now(timezone.utc)
    page = {}
    while not page or 'LastEvaluatedKey' in page:
        cursor = {'ExclusiveStartKey': page['LastEvaluatedKey']} if page else {}
        page = table().query(
            IndexName='DueSchedules',
            KeyConditionExpression=Key('queueIndex').eq('enabled') & Key('dueAt').lte(int(now.timestamp())),
            **cursor,
        )
        for schedule in page['Items']:
            enqueue(schedule, now)


def enqueue(schedule, now):
    due = int(schedule['dueAt'])
    job = {field: schedule[field] for field in ('owner', 'record', 'version')}
    client('sqs').send_message(
        QueueUrl=os.environ['STORY_QUEUE_URL'], MessageBody=json.dumps({**job, 'dueAt': due}),
    )
    try:
        table().update_item(
            Key={field: schedule[field] for field in ('owner', 'record')},
            UpdateExpression='SET dueAt = :next', ConditionExpression='#version = :version AND dueAt = :due',
            ExpressionAttributeNames={'#version': 'version'},
            ExpressionAttributeValues={':next': next_run(schedule, now), ':version': schedule['version'], ':due': due},
        )
    except ClientError as error:
        if error.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise


def process_job(job):
    owner = job['owner']
    schedule = table().get_item(Key={'owner': owner, 'record': job['record']}, ConsistentRead=True).get('Item', {})
    if not schedule.get('enabled') or schedule['version'] != job['version']:
        return
    when = datetime.fromtimestamp(job['dueAt'], timezone.utc)
    run_id = f"{job['record']}-{job['version']}-{job['dueAt']}"
    key = {'owner': owner, 'record': f'history#{when.isoformat()}#{run_id}'}
    story = table().get_item(Key=key, ConsistentRead=True).get('Item')
    if story is None:
        local_day = when.astimezone(ZoneInfo(schedule['timezone'])).date()
        response = invoke_writer({'body': json.dumps({
            'format': schedule['format'], 'length': 'short', 'mood': 'cozy',
            'theme': THEMES[local_day.toordinal() % len(THEMES)],
        })})
        if response['statusCode'] != 200:
            raise RuntimeError('The writing service could not generate this scheduled piece.')
        story = public_story(json.loads(response['body']))
        story.update(id=run_id, createdAt=when.isoformat(), source='scheduled', length='short', **key)
        try:
            table().put_item(Item=story, ConditionExpression='attribute_not_exists(#record)',
                             ExpressionAttributeNames={'#record': 'record'})
        except ClientError as error:
            if error.response['Error']['Code'] != 'ConditionalCheckFailedException':
                raise
            story = table().get_item(Key=key, ConsistentRead=True)['Item']
    # Archive the same saved text on every retry. DynamoDB owns the private history.
    client('s3').put_object(
        Bucket=os.environ['STORY_BUCKET'], Key=f"scheduled/{owner.removeprefix('account#')}/{run_id}.json",
        Body=json.dumps(public_story(story)).encode(), ContentType='application/json',
    )
    if schedule['email']:
        email_story(schedule, key, story)


def email_status(key, status):
    table().update_item(Key=key, UpdateExpression='SET emailStatus = :status',
                        ExpressionAttributeValues={':status': status})


def email_story(schedule, key, story):
    if 'emailStatus' in story:
        return
    try:
        user = client('cognito-idp').admin_get_user(UserPoolId=os.environ['COGNITO_USER_POOL_ID'],
                                                   Username=schedule['username'])
    except client('cognito-idp').exceptions.UserNotFoundException:
        email_status(key, 'unverified')
        return
    attrs = {attribute['Name']: attribute['Value'] for attribute in user['UserAttributes']}
    if not user['Enabled'] or not attrs.get('email') or attrs.get('email_verified') != 'true' or key['owner'] != f"account#{attrs.get('sub')}":
        email_status(key, 'unverified')
        return
    attempt = uuid4().hex
    tracking = delivery_tracking.prepare_send(table(), key, attempt, os.environ.get('SES_CONFIGURATION_SET'))
    try:
        table().update_item(Key=key, UpdateExpression='SET emailStatus = :status, emailAttempt = :attempt',
                            ConditionExpression='attribute_not_exists(emailStatus)',
                            ExpressionAttributeValues={':status': 'unconfirmed', ':attempt': attempt})
    except ClientError as error:
        if error.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise
        return
    try:
        response = client('sesv2').send_email(
            FromEmailAddress=os.environ['STORY_SENDER'], Destination={'ToAddresses': [attrs['email']]},
            Content={'Simple': {'Subject': {'Data': f"Inkling | {story['title'].splitlines()[0][:120]}"},
                                'Body': {'Text': {'Data': f"{story['title']}\n\n{story['text']}"}}}},
            **tracking,
        )
    except ClientError as error:
        status = error.response['ResponseMetadata']['HTTPStatusCode']
        code = error.response['Error']['Code']
        logger.warning('SES response for writing job: %s (%s)', code, status)
        if status == 429:
            table().update_item(Key=key, UpdateExpression='REMOVE emailStatus, emailAttempt',
                                ConditionExpression='emailAttempt = :attempt AND attribute_not_exists(emailOutcomePriority)',
                                ExpressionAttributeValues={':attempt': attempt})
            raise RuntimeError('SES temporarily rate limited delivery.') from None
        if 400 <= status < 500:
            email_status(key, 'rejected')
            return
        raise RuntimeError('SES did not confirm delivery acceptance.') from None
    except Exception:
        raise RuntimeError('SES did not confirm delivery acceptance.') from None
    delivery_tracking.mark_accepted(table(), key, attempt, response['MessageId'])

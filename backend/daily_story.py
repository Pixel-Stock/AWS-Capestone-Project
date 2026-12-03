"""Generate and deliver one scheduled story per date in India."""

import json
import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

INDIA = timezone(timedelta(hours=5, minutes=30))
THEMES = (
    'a tiny bookshop on a rainy evening', 'a friendship that starts at a tea stall',
    'a letter that finds its way home', 'a small kindness on a night train',
    'a rooftop garden with a secret', 'a lost recipe and a surprising reunion',
    'a lighthouse keeper and an unexpected visitor',
)


@lru_cache
def client(service):
    if service == 'sesv2':
        return boto3.client(service, config=Config(retries={'total_max_attempts': 1}))
    return boto3.client(service)


def generate_story(day):
    format_ = 'poem'
    prompt = {
        'theme': f'An uplifting story about {THEMES[day.toordinal() % len(THEMES)]}.',
        'format': format_, 'length': 'short', 'mood': 'cozy',
        'tone': 'gentle', 'style': 'lyrical', 'perspective': 'third',
    }
    response = invoke_writer({'body': json.dumps(prompt)})
    if response.get('statusCode') != 200:
        raise RuntimeError('Inkling writer did not return a successful story.')
    story = json.loads(response['body'])
    if not story.get('title') or not story.get('text'):
        raise RuntimeError('Inkling writer returned an empty story.')
    return {
        'id': story['id'], 'title': story['title'], 'text': story['text'],
        'format': format_, 'length': 'short', 'mood': 'cozy', 'storyDate': day.isoformat(),
    }


def invoke_writer(event):
    result = client('lambda').invoke(
        FunctionName=os.environ['WRITER_ARN'], InvocationType='RequestResponse',
        Payload=json.dumps({'body': event.get('body'), 'isBase64Encoded': bool(event.get('isBase64Encoded'))}).encode(),
    )
    with result['Payload'] as payload:
        response = json.load(payload)
    if result.get('FunctionError'):
        raise RuntimeError('Inkling writer could not complete the request.')
    return response


def archive_story(day, bucket, object_key):
    s3 = client('s3')
    try:
        response = s3.get_object(Bucket=bucket, Key=object_key)
    except s3.exceptions.NoSuchKey:
        story = generate_story(day)
        try:
            s3.put_object(
                Bucket=bucket, Key=object_key, Body=json.dumps(story, ensure_ascii=False).encode(),
                ContentType='application/json', IfNoneMatch='*',
            )
        except ClientError as error:
            if error.response['ResponseMetadata']['HTTPStatusCode'] != 412:
                raise
            response = s3.get_object(Bucket=bucket, Key=object_key)
        else:
            return story
    with response['Body'] as body:
        return json.load(body)


def deliver_email(table, key, story, existing):
    sender, recipient = os.environ['STORY_SENDER'], os.environ['STORY_RECIPIENT']
    if not sender or not recipient or existing.get('emailStatus') == 'sent':
        return
    # SES does not provide an idempotency key. Keep an ambiguous send claimed for review.
    try:
        table.update_item(
            Key=key, UpdateExpression='SET emailStatus = :sending',
            ConditionExpression='attribute_not_exists(emailStatus)',
            ExpressionAttributeValues={':sending': 'sending'},
        )
    except ClientError as error:
        if error.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise
        if table.get_item(Key=key, ConsistentRead=True).get('Item', {}).get('emailStatus') == 'sent':
            return
        raise RuntimeError('Previous email delivery is unconfirmed. Check SES before replaying.') from None

    try:
        response = client('sesv2').send_email(
            FromEmailAddress=sender, Destination={'ToAddresses': [recipient]},
            Content={'Simple': {
                'Subject': {'Data': f"Inkling daily story | {story['storyDate']}"},
                'Body': {'Text': {'Data': f"{story['title']}\n\n{story['text']}"}},
            }},
        )
    except ClientError as error:
        if 400 <= error.response['ResponseMetadata']['HTTPStatusCode'] < 500:
            table.update_item(Key=key, UpdateExpression='REMOVE emailStatus')
        raise

    table.update_item(
        Key=key, UpdateExpression='SET emailStatus = :sent, emailMessageId = :id',
        ExpressionAttributeValues={':sent': 'sent', ':id': response['MessageId']},
    )


def handler(event, context):
    table = boto3.resource('dynamodb').Table(os.environ['STORY_TABLE'])
    bucket = os.environ['STORY_BUCKET']
    for message in event['Records']:
        job = json.loads(message['body'])
        if 'owner' in job:
            from backend.account_stories import process_job
            process_job(job)
            continue
        scheduled = datetime.fromisoformat(job['scheduledTime'])
        if scheduled.utcoffset() is None:
            raise ValueError('scheduledTime must include a time zone.')
        day = scheduled.astimezone(INDIA).date()
        key = {'feed': 'daily', 'storyDate': day.isoformat()}
        item = table.get_item(Key=key, ConsistentRead=True).get('Item', {})
        if item.get('emailStatus') == 'sent':
            continue
        object_key = f'daily/{day.isoformat()}.json'
        story = archive_story(day, bucket, object_key)
        if not item:
            table.update_item(
                Key=key, UpdateExpression='SET title = :title, objectKey = :object',
                ExpressionAttributeValues={':title': story['title'], ':object': object_key},
            )
        deliver_email(table, key, story, item)

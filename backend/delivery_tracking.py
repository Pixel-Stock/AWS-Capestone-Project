"""Apply SES delivery events to the writing entry that caused the send."""

import os
import re
import time

import boto3
from botocore.exceptions import ClientError

TAG_NAME = 'inkling-delivery'
SUPPRESSION_TYPES = {
    'Suppressed', 'OnAccountSuppressionList', 'OnTenantSuppressionList', 'EmailValidationSuppressed',
}
OUTCOMES = {
    'Email Delivery Delayed': ('delayed', 1),
    'Email Delivered': ('delivered', 2),
    'Email Bounced': ('bounced', 3),
    'Email Rejected': ('rejected', 3),
    'Email Complaint Received': ('complaint', 4),
}


def route_key(attempt):
    return {'owner': f'delivery#{attempt}', 'record': 'email'}


def prepare_send(table, story_key, attempt, configuration):
    if not configuration:
        return {}
    # Write the lookup before calling SES so an event can arrive before the SES API reply.
    table.put_item(Item={
        **route_key(attempt), 'storyKey': story_key, 'expireAt': int(time.time()) + 30 * 86400,
    })
    return {'ConfigurationSetName': configuration, 'EmailTags': [{'Name': TAG_NAME, 'Value': attempt}]}


def mark_accepted(table, story_key, attempt, message_id):
    try:
        table.update_item(
            Key=story_key,
            UpdateExpression='SET emailStatus = :status, emailMessageId = :message',
            ConditionExpression='emailAttempt = :attempt AND attribute_not_exists(emailOutcomePriority)',
            ExpressionAttributeValues={':attempt': attempt, ':status': 'sent', ':message': message_id},
        )
    except ClientError as error:
        if error.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise


def apply_event(table, event):
    event_type = event.get('detail-type')
    if event.get('source') != 'aws.ses' or event_type not in OUTCOMES:
        return
    detail = event.get('detail', {})
    mail = detail.get('mail', {})
    tokens = mail.get('tags', {}).get(TAG_NAME, [])
    message_id = mail.get('messageId')
    if not isinstance(tokens, list) or len(tokens) != 1 or not re.fullmatch(r'[a-f0-9]{32}', str(tokens[0])):
        return
    if not isinstance(message_id, str) or not message_id:
        return
    attempt = tokens[0]
    lookup = table.get_item(Key=route_key(attempt), ConsistentRead=True).get('Item')
    if not lookup:
        return
    status, priority = OUTCOMES[event_type]
    if status == 'bounced':
        bounce = detail.get('bounce', {})
        if bounce.get('bounceSubType') in SUPPRESSION_TYPES:
            status = 'suppressed'
        elif any('5.7.26' in (recipient.get('diagnosticCode') or '') for recipient in bounce.get('bouncedRecipients', [])):
            status = 'authentication_failed'
    try:
        table.update_item(
            Key=lookup['storyKey'],
            UpdateExpression='SET emailStatus = :status, emailMessageId = :message, emailOutcomePriority = :priority',
            ConditionExpression='emailAttempt = :attempt AND '
                                '(attribute_not_exists(emailOutcomePriority) OR emailOutcomePriority < :priority)',
            ExpressionAttributeValues={':attempt': attempt, ':status': status, ':message': message_id,
                                       ':priority': priority},
        )
    except ClientError as error:
        if error.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise


def handler(event, context):
    apply_event(boto3.resource('dynamodb').Table(os.environ['ACCOUNT_TABLE']), event)

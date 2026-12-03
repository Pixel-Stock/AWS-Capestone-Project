import unittest
from unittest.mock import Mock

from botocore.exceptions import ClientError

from backend import delivery_tracking


ATTEMPT = '1' * 32
STORY_KEY = {'owner': 'account#test', 'record': 'history#test'}


def ses_event(kind, **extra):
    return {'source': 'aws.ses', 'detail-type': kind, 'detail': {
        'mail': {'messageId': 'ses-id', 'tags': {delivery_tracking.TAG_NAME: [ATTEMPT]}}, **extra,
    }}


class DeliveryTrackingTests(unittest.TestCase):
    def test_stores_route_before_returning_correlation_tag(self):
        table = Mock()
        options = delivery_tracking.prepare_send(table, STORY_KEY, ATTEMPT, 'mail-config')
        stored = table.put_item.call_args.kwargs['Item']
        self.assertEqual(stored['storyKey'], STORY_KEY)
        self.assertEqual(stored['owner'], 'delivery#' + ATTEMPT)
        self.assertEqual(options, {'ConfigurationSetName': 'mail-config', 'EmailTags': [
            {'Name': 'inkling-delivery', 'Value': ATTEMPT},
        ]})

    def test_suppression_is_distinct_from_inbox_delivery(self):
        table = Mock()
        table.get_item.return_value = {'Item': {'storyKey': STORY_KEY}}
        delivery_tracking.apply_event(table, ses_event('Email Bounced', bounce={
            'bounceSubType': 'OnAccountSuppressionList',
        }))
        operation = table.update_item.call_args.kwargs
        self.assertEqual(operation['Key'], STORY_KEY)
        self.assertEqual(operation['ExpressionAttributeValues'][':status'], 'suppressed')
        self.assertEqual(operation['ExpressionAttributeValues'][':attempt'], ATTEMPT)

    def test_gmail_authentication_rejection_reports_status_without_recipient_address(self):
        table = Mock()
        table.get_item.return_value = {'Item': {'storyKey': STORY_KEY}}
        delivery_tracking.apply_event(table, ses_event('Email Bounced', bounce={
            'bouncedRecipients': [{'emailAddress': 'example@example.com', 'diagnosticCode': '550 5.7.26 unauthenticated'}],
        }))
        values = table.update_item.call_args.kwargs['ExpressionAttributeValues']
        self.assertEqual(values[':status'], 'authentication_failed')
        self.assertNotIn('example@example.com', str(values))

    def test_ignores_untagged_and_unknown_attempts(self):
        table = Mock()
        event = ses_event('Email Delivered')
        event['detail']['mail']['tags'] = {}
        delivery_tracking.apply_event(table, event)
        table.get_item.assert_not_called()
        table.get_item.return_value = {}
        delivery_tracking.apply_event(table, ses_event('Email Delivered'))
        table.update_item.assert_not_called()

    def test_bounce_having_arrived_before_send_response_is_not_overwritten(self):
        table = Mock()
        table.update_item.side_effect = ClientError({'Error': {'Code': 'ConditionalCheckFailedException'}}, 'UpdateItem')
        delivery_tracking.mark_accepted(table, STORY_KEY, ATTEMPT, 'ses-id')
        self.assertIn('attribute_not_exists(emailOutcomePriority)', table.update_item.call_args.kwargs['ConditionExpression'])

    def test_later_notification_only_advances_outcome(self):
        table = Mock()
        table.get_item.return_value = {'Item': {'storyKey': STORY_KEY}}
        delivery_tracking.apply_event(table, ses_event('Email Delivered'))
        operation = table.update_item.call_args.kwargs
        self.assertIn('emailOutcomePriority < :priority', operation['ConditionExpression'])
        self.assertEqual(operation['ExpressionAttributeValues'][':priority'], 2)
        self.assertEqual(operation['ExpressionAttributeValues'][':status'], 'delivered')


if __name__ == '__main__':
    unittest.main()

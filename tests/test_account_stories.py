import io
import json
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import Mock, patch

from backend import account_stories, story_features


class AccountStoriesTests(unittest.TestCase):
    def test_saved_dynamodb_schedule_loads_through_authenticated_api(self):
        table = Mock()
        table.query.return_value = {'Items': [{
            'record': 'schedule#2', 'time': '07:00', 'timezone': 'Asia/Kolkata',
            'frequency': 'weekly', 'weekday': Decimal(3), 'format': 'poem', 'email': True,
            'enabled': True, 'dueAt': Decimal(1796340600),
        }]}
        event = {'routeKey': 'GET /schedules',
                 'requestContext': {'authorizer': {'jwt': {'claims': {'sub': 'alice'}}}}}
        with patch.object(account_stories, 'table', return_value=table):
            response = story_features.handler(event, None)
        self.assertEqual(response['statusCode'], 200)
        schedule = json.loads(response['body'])['items'][0]
        self.assertEqual((schedule['slot'], schedule['weekday'], schedule['nextRunAt']), (2, 3, 1796340600))

    def test_schedule_is_capped_and_saved_under_cognito_subject(self):
        table = Mock()
        rule = {'timezone': 'Asia/Kolkata', 'time': '07:00', 'frequency': 'daily',
                'format': 'poem', 'email': False, 'enabled': True}
        with patch.object(account_stories, 'table', return_value=table):
            for bad_slot in (0, 6, 100):
                with self.assertRaises(ValueError):
                    account_stories.save_schedule('alice', 'alice-username', bad_slot, rule)
            table.put_item.assert_not_called()
            result = account_stories.save_schedule('alice', 'alice-username', 5, {**rule, 'owner': 'bob'})
        self.assertEqual(result['time'], '07:00')
        self.assertEqual(result['slot'], 5)
        self.assertEqual(table.put_item.call_args.kwargs['Item']['owner'], 'account#alice')

    def test_next_run_respects_local_time_and_frequency(self):
        rule = {'timezone': 'Asia/Kolkata', 'time': '07:00', 'frequency': 'weekdays', 'weekday': 0}
        friday_after_run = datetime(2026, 12, 4, 3, 0, tzinfo=timezone.utc)
        monday_run = datetime(2026, 12, 7, 1, 30, tzinfo=timezone.utc)
        self.assertEqual(account_stories.next_run(rule, friday_after_run), monday_run.timestamp())
        self.assertEqual(account_stories.next_run({**rule, 'frequency': 'weekly'}, friday_after_run),
                         monday_run.timestamp())

    def test_api_uses_only_authorizer_identity_even_with_forged_parameters(self):
        event = {'routeKey': 'GET /history', 'queryStringParameters': {'sub': 'bob', 'cursor': 'history#example'},
                 'requestContext': {'authorizer': {'jwt': {'claims': {'sub': 'alice'}}}}}
        with patch.object(account_stories, 'history', return_value={'items': [], 'cursor': None}) as history:
            self.assertEqual(story_features.handler(event, None)['statusCode'], 200)
            history.assert_called_once_with('alice', 'history#example')
            self.assertEqual(story_features.handler({'routeKey': 'GET /history'}, None)['statusCode'], 401)

    def test_manual_writer_persists_success_and_passes_writer_errors_through(self):
        table = Mock()
        item = {'id': 'example', 'title': 'Hello', 'text': 'Here is a poem.', 'format': 'poem'}
        event = {'body': '{"length":"long"}'}
        responses = [{'statusCode': 502, 'body': '{"error":"Unavailable"}'},
                     {'statusCode': 200, 'body': json.dumps(item)}]
        with patch.object(account_stories, 'table', return_value=table), \
                patch.object(account_stories, 'invoke_writer', side_effect=responses):
            self.assertEqual(account_stories.save_writing('alice', event)['statusCode'], 502)
            table.put_item.assert_not_called()
            self.assertEqual(account_stories.save_writing('alice', event)['statusCode'], 200)
        saved = table.put_item.call_args.kwargs['Item']
        self.assertEqual(saved['owner'], 'account#alice')
        self.assertEqual(saved['length'], 'long')
        self.assertEqual(saved['source'], 'manual')

    def test_queued_run_reuses_saved_text_when_retried(self):
        table, storage = Mock(), Mock()
        schedule = {'enabled': True, 'version': 'v1', 'timezone': 'Asia/Kolkata',
                    'format': 'poem', 'email': False}
        history = {'id': 'previous-run', 'title': 'Saved', 'text': 'Original words.'}
        table.get_item.side_effect = [{'Item': schedule}, {'Item': history}]
        job = {'owner': 'account#alice', 'record': 'schedule#1', 'version': 'v1', 'dueAt': 1796261400}
        with patch.dict('os.environ', {'STORY_BUCKET': 'private-archive'}), \
                patch.object(account_stories, 'table', return_value=table), \
                patch.object(account_stories, 'client', return_value=storage), \
                patch.object(account_stories, 'invoke_writer') as writer:
            account_stories.process_job(job)
        writer.assert_not_called()
        saved = storage.put_object.call_args.kwargs
        self.assertTrue(saved['Key'].startswith('scheduled/alice/'))
        self.assertEqual(json.load(io.BytesIO(saved['Body']))['text'], 'Original words.')

    def test_stale_queue_message_is_ignored_after_schedule_edit(self):
        table = Mock()
        table.get_item.return_value = {'Item': {'enabled': True, 'version': 'v2'}}
        job = {'owner': 'account#alice', 'record': 'schedule#1', 'version': 'v1', 'dueAt': 1796261400}
        with patch.object(account_stories, 'table', return_value=table), \
                patch.object(account_stories, 'invoke_writer') as writer:
            account_stories.process_job(job)
        writer.assert_not_called()
        table.get_item.assert_called_once()

    def test_personal_email_only_uses_verified_address_of_same_cognito_user(self):
        table, cognito, ses = Mock(), Mock(), Mock()
        ses.send_email.return_value = {'MessageId': 'ses-message-id'}
        cognito.admin_get_user.return_value = {'Enabled': True, 'UserAttributes': [
            {'Name': 'sub', 'Value': 'alice'}, {'Name': 'email', 'Value': 'alice@example.com'},
            {'Name': 'email_verified', 'Value': 'true'},
        ]}
        services = {'cognito-idp': cognito, 'sesv2': ses}
        with patch.dict('os.environ', {'COGNITO_USER_POOL_ID': 'pool', 'STORY_SENDER': 'sender@example.com',
                                        'SES_CONFIGURATION_SET': 'tracking'}), \
                patch.object(account_stories, 'table', return_value=table), \
                patch.object(account_stories, 'client', side_effect=services.__getitem__):
            story = {'title': 'A Story', 'text': 'Story text', 'email': 'other@example.com'}
            account_stories.email_story({'username': 'name'}, {'owner': 'account#alice', 'record': 'history#1'}, story)
            account_stories.email_story({'username': 'name'}, {'owner': 'account#bob', 'record': 'history#2'}, story)
        ses.send_email.assert_called_once()
        self.assertEqual(ses.send_email.call_args.kwargs['Destination'], {'ToAddresses': ['alice@example.com']})
        self.assertEqual(ses.send_email.call_args.kwargs['ConfigurationSetName'], 'tracking')
        self.assertEqual(ses.send_email.call_args.kwargs['EmailTags'][0]['Name'], 'inkling-delivery')


if __name__ == '__main__':
    unittest.main()

import io
import json
import unittest
from unittest.mock import Mock, patch

from botocore.exceptions import ClientError, ReadTimeoutError

from backend import daily_story, story_features


class DailyStoryTests(unittest.TestCase):
    def test_queue_retries_use_original_india_date_and_skip_accepted_email(self):
        table = Mock()
        table.get_item.return_value = {'Item': {'emailStatus': 'sent'}}
        event = {'Records': [{'body': '{"scheduledTime":"2026-12-02T20:00:00Z"}'}]}
        with patch.dict('os.environ', {'STORY_TABLE': 'index', 'STORY_BUCKET': 'archive'}), \
                patch.object(daily_story.boto3, 'resource') as dynamo, \
                patch.object(daily_story, 'archive_story') as archive:
            dynamo.return_value.Table.return_value = table
            daily_story.handler(event, None)
        table.get_item.assert_called_once_with(
            Key={'feed': 'daily', 'storyDate': '2026-12-03'}, ConsistentRead=True,
        )
        archive.assert_not_called()

    def test_existing_archive_is_reused(self):
        storage = Mock()
        story = {'title': 'A tiny bookshop', 'text': 'Once upon a time.'}
        storage.get_object.return_value = {'Body': io.BytesIO(json.dumps(story).encode())}
        with patch.object(daily_story, 'client', return_value=storage), \
                patch.object(daily_story, 'generate_story') as writer:
            self.assertEqual(daily_story.archive_story(None, 'archive', 'daily/story.json'), story)
        writer.assert_not_called()

    def test_ambiguous_ses_timeout_keeps_claim_to_avoid_duplicate_email(self):
        table, ses = Mock(), Mock()
        ses.send_email.side_effect = ReadTimeoutError(endpoint_url='https://email.example.com')
        with patch.dict('os.environ', {'STORY_SENDER': 'a@example.com', 'STORY_RECIPIENT': 'b@example.com'}), \
                patch.object(daily_story, 'client', return_value=ses):
            with self.assertRaises(ReadTimeoutError):
                daily_story.deliver_email(table, {}, {'storyDate': '2026-12-03', 'title': 'A', 'text': 'B'}, {})
        table.update_item.assert_called_once()
        self.assertEqual(table.update_item.call_args.kwargs['UpdateExpression'], 'SET emailStatus = :sending')

    def test_definitive_ses_rejection_releases_claim_for_retry(self):
        table, ses = Mock(), Mock()
        ses.send_email.side_effect = ClientError({
            'Error': {'Code': 'MessageRejected'}, 'ResponseMetadata': {'HTTPStatusCode': 400},
        }, 'SendEmail')
        with patch.dict('os.environ', {'STORY_SENDER': 'a@example.com', 'STORY_RECIPIENT': 'b@example.com'}), \
                patch.object(daily_story, 'client', return_value=ses):
            with self.assertRaises(ClientError):
                daily_story.deliver_email(table, {}, {'storyDate': '2026-12-03', 'title': 'A', 'text': 'B'}, {})
        table.update_item.assert_called_with(Key={}, UpdateExpression='REMOVE emailStatus')


class NarrationTests(unittest.TestCase):
    def test_synthesizes_neural_audio_then_serves_cached_audio(self):
        storage, polly = Mock(), Mock()
        storage.list_objects_v2.return_value = {'Contents': []}
        storage.generate_presigned_url.return_value = 'https://archive.example.com/audio'
        polly.synthesize_speech.return_value = {'AudioStream': io.BytesIO(b'speech')}
        event = {'routeKey': 'POST /speech', 'body': json.dumps({'text': 'Read this story.'})}
        with patch.dict('os.environ', {'STORY_BUCKET': 'archive', 'POLLY_VOICE': 'Kajal'}), \
                patch.object(story_features, 'asset_storage', return_value=storage), \
                patch.object(story_features.boto3, 'client', return_value=polly):
            self.assertEqual(story_features.handler(event, None)['statusCode'], 200)
            audio_key = storage.put_object.call_args.kwargs['Key']
            storage.list_objects_v2.return_value = {'Contents': [{'Key': audio_key}]}
            self.assertEqual(story_features.handler(event, None)['statusCode'], 200)
        polly.synthesize_speech.assert_called_once_with(
            Engine='neural', VoiceId='Kajal', Text='Read this story.', OutputFormat='mp3',
        )
        storage.generate_presigned_url.assert_called_with(
            'get_object', Params={'Bucket': 'archive', 'Key': audio_key}, ExpiresIn=300,
        )

    def test_too_long_is_rejected_before_a_paid_call(self):
        event = {'routeKey': 'POST /speech', 'body': json.dumps({'text': 'a' * 3001})}
        with patch.object(story_features, 'asset_storage') as storage:
            self.assertEqual(story_features.handler(event, None)['statusCode'], 422)
        storage.assert_not_called()


if __name__ == '__main__':
    unittest.main()

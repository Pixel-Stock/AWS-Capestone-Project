import io
import json
import unittest
from unittest.mock import patch
from backend import groq_lambda
from backend.groq_generation import MOOD_GUIDANCE, generate, prompts
from backend.input_contract import validate_body

class GenerationTests(unittest.TestCase):
    def test_all_moods_are_explicit(self):
        for mood in MOOD_GUIDANCE:
            data = validate_body(json.dumps({'mood': mood}).encode())
            system, user = prompts(data)
            self.assertIn('Mood: ' + mood, user)
            self.assertIn(MOOD_GUIDANCE[mood], user)
            self.assertIn('Do not impose whimsy', system)

    def test_choice_reaches_groq_and_result(self):
        data = validate_body(b'{"mood":"funny","format":"story","tone":"playful"}')
        def opener(request, timeout):
            sent = json.loads(request.data)
            self.assertEqual(request.get_header('User-agent'), 'Inkling/1.0')
            self.assertIn('Mood: funny', sent['messages'][1]['content'])
            self.assertIn('Tone: playful', sent['messages'][1]['content'])
            return io.BytesIO(b'{"choices":[{"finish_reason":"stop","message":{"content":"A Title\\n\\nA funny story."}}]}')
        result = generate(data, api_key='test', opener=opener)
        self.assertEqual((result['title'], result['mood']), ('A Title', 'funny'))

    def test_lambda_retries_truncation_without_changing_the_prompt(self):
        calls = []

        def opener(request, timeout):
            calls.append(json.loads(request.data))
            choice = {'finish_reason': 'length', 'message': {'content': None}}
            if len(calls) == 2:
                choice = {'finish_reason': 'stop', 'message': {'content': 'Bookshop Splash\n\nYour bookmark needed a lifeboat.'}}
            return io.BytesIO(json.dumps({'choices': [choice]}).encode())

        with patch.dict('os.environ', {'GROQ_MODEL': 'openai/gpt-oss-20b'}), patch.object(
            groq_lambda, 'generate', lambda data: generate(data, api_key='test', opener=opener)
        ):
            response = groq_lambda.handler({'body': '{"mood":"funny","format":"poem"}'}, None)

        self.assertEqual(response['statusCode'], 200)
        result = json.loads(response['body'])
        self.assertEqual((result['title'], result['text'], result['mood']),
                         ('Bookshop Splash', 'Your bookmark needed a lifeboat.', 'funny'))
        self.assertEqual([call['max_completion_tokens'] for call in calls], [1536, 3072])
        self.assertEqual(calls[0]['messages'], calls[1]['messages'])
        self.assertIn('Mood: funny', calls[0]['messages'][1]['content'])
        self.assertEqual(calls[0]['reasoning_effort'], 'low')
        self.assertIs(calls[0]['include_reasoning'], False)

    def test_retry_stops_after_two_truncated_responses(self):
        data = validate_body(b'{"length":"long"}')
        calls = []

        def opener(request, timeout):
            calls.append(json.loads(request.data)['max_completion_tokens'])
            return io.BytesIO(b'{"choices":[{"finish_reason":"length","message":{"content":"Partial text"}}]}')

        with self.assertRaisesRegex(RuntimeError, 'token limit twice'):
            generate(data, api_key='test', opener=opener)
        self.assertEqual(calls, [2560, 4096])

if __name__ == '__main__':
    unittest.main()

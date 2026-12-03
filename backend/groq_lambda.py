"""API Gateway HTTP API adapter for the Groq writer."""
import base64
import json
import logging
from backend.groq_generation import generate
from backend.input_contract import InputError, validate_body

logger = logging.getLogger(__name__)

def handler(event, context):
    try:
        raw = event.get('body') or ''
        raw = base64.b64decode(raw, validate=True) if event.get('isBase64Encoded') else raw.encode('utf-8')
        result = generate(validate_body(raw))
        status = 200
    except InputError as exc:
        status, result = exc.status, {'error': str(exc)}
    except (ValueError, UnicodeError):
        status, result = 400, {'error': 'Invalid request body.'}
    except Exception:
        logger.exception('Generation failed')
        status, result = 502, {'error': 'The writing service is unavailable. Please try again.'}
    return {'statusCode': status, 'headers': {'Content-Type': 'application/json', 'Cache-Control': 'no-store'}, 'body': json.dumps(result)}

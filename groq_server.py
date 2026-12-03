"""Local development server for the real Groq generation flow."""
import json
from http.server import HTTPServer, SimpleHTTPRequestHandler
from backend.groq_generation import generate
from backend.input_contract import InputError, validate_body, MAX_BODY_BYTES

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory='frontend', **kwargs)

    def do_POST(self):
        if self.path != '/generate':
            self.send_error(404)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size < 0 or size > MAX_BODY_BYTES:
                raise InputError(413, 'Request body is too large.')
            result = generate(validate_body(self.rfile.read(size)))
            status = 200
        except InputError as exc:
            status, result = exc.status, {'error': str(exc)}
        except (RuntimeError, ValueError) as exc:
            status, result = 502, {'error': str(exc) if isinstance(exc, RuntimeError) else 'Invalid request.'}
        payload = json.dumps(result).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

if __name__ == '__main__':
    print('Inkling Groq development server: http://localhost:3000')
    HTTPServer(('127.0.0.1', 3000), Handler).serve_forever()

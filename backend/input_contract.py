"""Validation for Inkling's proposed asynchronous generation API."""

import hashlib
import json

MAX_BODY_BYTES = 8192
OPTIONS = {
    "mood": ("whimsical", {"whimsical", "adventurous", "cozy", "mysterious", "funny", "romantic", "bittersweet"}),
    "format": ("poem", {"poem", "story"}),
    "length": ("short", {"short", "long"}),
    "tone": ("gentle", {"gentle", "dramatic", "playful"}),
    "style": ("lyrical", {"lyrical", "modern", "classic"}),
    "perspective": ("first", {"first", "second", "third"}),
}


class InputError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def validate_body(raw: bytes) -> dict:
    if len(raw) > MAX_BODY_BYTES:
        raise InputError(413, "Request body is too large.")
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise InputError(400, "Request body must be valid JSON.") from exc
    if not isinstance(body, dict):
        raise InputError(400, "Request body must be an object.")
    if set(body) - ({"name", "theme"} | set(OPTIONS)):
        raise InputError(422, "Unexpected request field.")
    result = {}
    for field, limit in (("name", 60), ("theme", 100)):
        value = body.get(field, "")
        if not isinstance(value, str) or len(value.strip()) > limit:
            raise InputError(422, f"Invalid {field}.")
        result[field] = value.strip()
    for field, (default, allowed) in OPTIONS.items():
        value = body.get(field, default)
        if not isinstance(value, str) or value not in allowed:
            raise InputError(422, f"Invalid {field}.")
        result[field] = value
    return result


def payload_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

import json
import unittest

from backend.input_contract import InputError, payload_hash, validate_body


class InputContractTests(unittest.TestCase):
    def test_defaults_and_canonical_hash(self):
        self.assertEqual(payload_hash(validate_body(b'{}')), payload_hash(validate_body(b'{"name":" "}')))
        self.assertEqual(validate_body(b'{}')["format"], "poem")

    def test_invalid_bodies(self):
        for raw, status in ((b'{', 400), (b'null', 400), (b'[]', 400), (b'{"owner":"x"}', 422), (b'{"mood":[]}', 422), (b' ' * 8193, 413)):
            with self.subTest(raw=raw[:30]), self.assertRaises(InputError) as caught:
                validate_body(raw)
            self.assertEqual(caught.exception.status, status)

    def test_unicode_and_length_boundaries(self):
        for field, character, limit in (("name", "अ", 60), ("theme", "🌧", 100)):
            with self.subTest(field=field):
                value = character * limit
                raw = json.dumps({field: f" {value} "}, ensure_ascii=False).encode()
                self.assertEqual(validate_body(raw)[field], value)

                too_long = json.dumps({field: value + character}, ensure_ascii=False).encode()
                with self.assertRaises(InputError) as error:
                    validate_body(too_long)
                self.assertEqual(error.exception.status, 422)


if __name__ == "__main__":
    unittest.main()

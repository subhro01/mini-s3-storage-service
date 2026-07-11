import tempfile
import unittest
from pathlib import Path

from services.api.app.hashing import sha256_bytes, sha256_file


class HashingTests(unittest.TestCase):
    def test_bytes_and_file_hash_match(self) -> None:
        payload = b"large payload, small test"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "payload.bin"
            path.write_bytes(payload)

            self.assertEqual(sha256_file(path), sha256_bytes(payload))


if __name__ == "__main__":
    unittest.main()


import tempfile
import unittest
import uuid

from services.api.app.blob_store import BlobStore
from services.api.app.hashing import sha256_bytes


class BlobStoreTests(unittest.TestCase):
    def test_assemble_and_promote_content_addressed_blob(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = BlobStore(directory)
            upload_id = uuid.uuid4()
            first = store.write_chunk(upload_id, 0, b"hello ")
            second = store.write_chunk(upload_id, 1, b"world")

            staged = store.assemble_staged_blob(upload_id, [first.path, second.path])
            promoted = store.promote(staged.path, staged.sha256)

            self.assertEqual(staged.sha256, sha256_bytes(b"hello world"))
            self.assertTrue(promoted.path.endswith(staged.sha256))
            self.assertTrue(promoted.created)


if __name__ == "__main__":
    unittest.main()

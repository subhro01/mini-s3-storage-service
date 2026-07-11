import unittest

from services.api.app.upload_math import expected_chunk_size


class UploadMathTests(unittest.TestCase):
    def test_expected_chunk_sizes(self) -> None:
        self.assertEqual(expected_chunk_size(10, 4, 0), 4)
        self.assertEqual(expected_chunk_size(10, 4, 1), 4)
        self.assertEqual(expected_chunk_size(10, 4, 2), 2)


if __name__ == "__main__":
    unittest.main()

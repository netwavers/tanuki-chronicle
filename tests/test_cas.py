"""
Unit tests for Content-Addressable Storage (CAS).
"""

from pathlib import Path
import shutil
import tempfile
import unittest

from tanuki_chronicle.cas import CASStore


class TestCASStore(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_cas_")
        self.cas = CASStore(base_dir=self.temp_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_store_and_retrieve_text(self):
        text = "# TANUKI Chronicle\n\nWorld Tree System Architecture."
        content_hash, path = self.cas.store_text(text, ext="md")
        
        self.assertTrue(content_hash.startswith("sha256:"))
        self.assertTrue(path.exists())
        
        # Check sharding: <temp_dir>/<digest[:2]>/<digest[2:]>.md
        digest = content_hash.split(":")[1]
        expected_parent = Path(self.temp_dir) / digest[:2]
        self.assertEqual(path.parent, expected_parent)
        self.assertEqual(path.name, f"{digest[2:]}.md")

        # Retrieve text
        retrieved = self.cas.retrieve_text(content_hash)
        self.assertEqual(retrieved, text)
        self.assertTrue(self.cas.exists(content_hash))

    def test_store_and_retrieve_bytes(self):
        data = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        content_hash, path = self.cas.store_bytes(data, ext="png")
        
        self.assertTrue(self.cas.exists(content_hash))
        retrieved_data = self.cas.retrieve_bytes(content_hash)
        self.assertEqual(retrieved_data, data)

    def test_deduplication(self):
        text = "Identical Content for Deduplication Test"
        hash1, path1 = self.cas.store_text(text, ext="txt")
        hash2, path2 = self.cas.store_text(text, ext="txt")
        
        self.assertEqual(hash1, hash2)
        self.assertEqual(path1, path2)

    def test_store_file(self):
        source_file = Path(self.temp_dir) / "original.json"
        source_file.write_text('{"key": "value"}', encoding="utf-8")

        content_hash, cas_path = self.cas.store_file(source_file)
        self.assertTrue(self.cas.exists(content_hash))
        self.assertEqual(self.cas.retrieve_text(content_hash), '{"key": "value"}')

    def test_nonexistent_hash_raises(self):
        fake_hash = "sha256:0000000000000000000000000000000000000000000000000000000000000000"
        self.assertFalse(self.cas.exists(fake_hash))
        with self.assertRaises(FileNotFoundError):
            self.cas.retrieve_text(fake_hash)


if __name__ == "__main__":
    unittest.main()

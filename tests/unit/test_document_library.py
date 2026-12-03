"""公开资料生成、清单与独立Skill/SDK一致性；不读运行配置。"""

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("document_library_builder", ROOT / "scripts/build_document_center.py")
assert spec and spec.loader
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class DocumentLibraryTests(unittest.TestCase):
    def test_all_downloads_match_catalog_and_current_sdk(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "documents"
            count = builder.generate(output)
            catalog = json.loads((output / "catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(catalog["version"], "2.1.1")
            self.assertEqual(count, len(catalog["items"]) + 1)
            self.assertEqual({entry["filename"] for entry in catalog["items"]} | {"catalog.json"}, {p.name for p in output.iterdir()})
            for entry in catalog["items"]:
                payload = (output / entry["filename"]).read_bytes()
                self.assertEqual(len(payload), entry["size_bytes"])
                self.assertEqual(hashlib.sha256(payload).hexdigest(), entry["sha256"])
            sdk = (ROOT / "apps/agent/src/autojobs_agent/script_sdk.py").read_bytes()
            self.assertEqual((output / "script_sdk.py").read_bytes(), sdk)
            standard = (output / "ai-script-standard.md").read_text(encoding="utf-8")
            self.assertIn(sdk.decode("utf-8").rstrip(), standard)
            self.assertIn("## 8 可直接运行的最小参考脚本", standard)
            archive, = output.glob("*.zip")
            with zipfile.ZipFile(archive) as bundle:
                self.assertEqual(bundle.read("autojobs-automation/assets/script_sdk.py"), sdk)
            expected = hashlib.sha256(archive.read_bytes()).hexdigest() + "  " + archive.name + "\n"
            self.assertEqual(archive.with_suffix(".SHA256SUMS.txt").read_bytes(), expected.encode())
            self.assertEqual(builder.generate(output, check=True), count)

    def test_stale_and_unlisted_files_are_rejected_without_deletion(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "documents"
            builder.generate(output)
            stale = output / "api-guide.md"
            stale.write_bytes(b"old docs")
            with self.assertRaises(ValueError):
                builder.generate(output, check=True)
            builder.generate(output)
            unexpected = output / ".env"
            unexpected.write_bytes(b"synthetic fixture, never published")
            with self.assertRaises(ValueError):
                builder.generate(output)
            self.assertTrue(unexpected.is_file())

    def test_missing_source_does_not_create_partial_downloads(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "documents"
            with patch.object(builder, "DOCUMENTS", (("missing", "missing", "test", "test", "missing.md"),)):
                with self.assertRaises(ValueError):
                    builder.generate(output)
            self.assertFalse(output.exists())

    def test_output_links_and_directories_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "documents"
            builder.generate(output)
            target = output / "api-guide.md"
            target.unlink()
            target.mkdir()
            with self.assertRaises(ValueError):
                builder.generate(output)
            with patch.object(Path, "is_symlink", return_value=True):
                with self.assertRaises(ValueError):
                    builder.generate(Path(directory) / "other")


if __name__ == "__main__":
    unittest.main()

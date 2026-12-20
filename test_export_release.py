import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import export_release as release


class ReleaseTests(unittest.TestCase):
    def test_changed_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sample = root / "sample.wav"
            sample.write_bytes(b"original")
            manifest = root / "manifest.json"
            release.write(manifest, {"sha256": release.inventory(root)})
            with patch.object(release, "MANIFEST_SHA256", release.sha(manifest)):
                sample.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "changed files"):
                    release.verify(root)
                sample.unlink()
                with self.assertRaisesRegex(ValueError, "missing"):
                    release.verify(root)
                sample.write_bytes(b"original")
                (root / "extra").touch()
                with self.assertRaisesRegex(ValueError, "unexpected"):
                    release.verify(root)
                release.write(manifest, {"sha256": release.inventory(root)})
                with self.assertRaisesRegex(ValueError, "untrusted manifest"):
                    release.verify(root)

    def test_recorded_cohort(self):
        if not release.RUN.is_dir():
            self.skipTest("requires the original lab")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            release.build(root)
            data = release.read(root / "website/snapshot.json")
            self.assertEqual(
                [e["full"]["median_first_s"] for e in data["engines"]],
                [1.174, 1.441, 1.622],
            )
            self.assertEqual([e["full"]["runs"] for e in data["engines"]], [20] * 3)
            self.assertEqual(data["engines"][2]["paced"]["median_gap_ms"], 86)
            self.assertEqual([r["over_500_ms"] for r in data["live"]], [11, 49, 52])
            self.assertEqual([r["underruns"] for r in data["live"]], [18, 0, 6])
            for line in data["lines"]:
                self.assertEqual(len(line["pairs"]), 6)
                for pair in line["pairs"]:
                    self.assertNotEqual(pair["a"]["engine"], pair["b"]["engine"])
                    for side in pair.values():
                        self.assertTrue((root / "website" / side["clip"]).is_file())

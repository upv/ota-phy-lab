"""CPU acceptance and data-integrity checks; no device access."""
import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser

import numpy as np
from PIL import Image

import ota_lab as lab


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets = []

    def handle_starttag(self, tag, attrs):
        self.targets.extend(value for key, value in attrs if key in ("src", "href"))


class ViewerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        lab.make_demo(self.source, "tone", 42, 32)
        self.manifest = lab.load_json(self.source / "recording.json")

    def save(self):
        lab.dump(self.source / "recording.json", self.manifest)

    def load(self):
        self.save()
        return lab.load_capture(self.source / "recording.json")

    def run_main(self, args):
        with contextlib.redirect_stdout(io.StringIO()):
            return lab.main(args)

    def test_qam_unit_power_cardinality_and_independent_examples(self):
        combined = self.root / "combined"
        combined.mkdir()
        lab.make_demo(combined, "all", 42, 32)
        _, blocks = lab.load_capture(combined / "recording.json")
        for (name, qm), (iq, reference, _) in zip(lab.PRESETS.items(), blocks):
            with self.subTest(qm=qm):
                points = lab.square_qam(qm)
                self.assertEqual(len(np.unique(points)), 2**qm)
                self.assertAlmostEqual(float(np.mean(abs(points)**2)), 1.0)
                single = self.root / name
                single.mkdir()
                lab.make_demo(single, name, 42, 32)
                _, one = lab.load_capture(single / "recording.json")
                np.testing.assert_array_equal(iq, one[0][0])
                np.testing.assert_array_equal(reference, one[0][1])
                evm = np.sqrt(np.mean(abs(iq-reference)**2))
                self.assertLess(abs(evm - 10**(-32/20)), .002)

    def test_gap_exclusion_and_known_tone_frequency(self):
        manifest, blocks = self.load()
        iq, _, mask = blocks[0]
        self.assertEqual(mask.sum(), 3584)
        self.assertFalse(mask[1024:1536].any())
        iq[~mask] = complex(float("nan"), float("nan"))
        freq, fft, bounds = lab.spectrum(iq, manifest["records"][0]["segments"], 1e6, 1024)
        self.assertEqual(bounds, [1536, 2560])
        self.assertEqual(freq[np.argmax(abs(fft))], 125000)
        self.assertAlmostEqual(float(abs(fft).max()), 1, delta=.01)

    def test_adjacent_segments_are_never_stitched(self):
        iq = np.ones(16, dtype=complex)
        self.assertIsNone(lab.spectrum(iq, [[0, 4], [4, 8], [8, 12], [12, 16]], 1e6, 16))
        result = lab.spectrum(iq, [[0, 8], [8, 16]], 1e6, 16)
        self.assertEqual(result[2], [0, 8])

    def test_invalid_ranges(self):
        for ranges in ([[0, 20], [19, 30]], [[4, 3]], [[-1, 4]], [[0, 4097]], [[False, 4]], []):
            with self.subTest(ranges=ranges):
                self.manifest["records"][0]["segments"] = ranges
                with self.assertRaises(ValueError):
                    self.load()

    def test_checksum_and_path_refusal(self):
        record = self.manifest["records"][0]
        original = record["array_sha256"]
        record["array_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.load()
        record["array_sha256"] = original
        for name in ("../tone.npz", "/tone.npz", "sub\\tone.npz"):
            record["array_file"] = name
            with self.assertRaisesRegex(ValueError, "basename"):
                self.load()

    def test_modulation_binding_and_no_mcs_inference(self):
        record = self.manifest["records"][0]
        record["identity"]["grant_id"] = "grant-1"
        record["modulation"].update(mcs=4, binding=copy.deepcopy(record["identity"]))
        self.load()
        self.assertIsNone(record["modulation"]["qm"])
        for field, value in (("frame", 1), ("slot", 2), ("direction", "UL"),
                             ("stream_id", "other"), ("grant_id", "other"), ("capture_id", "other")):
            with self.subTest(field=field):
                binding = copy.deepcopy(record["identity"])
                binding[field] = value
                record["modulation"]["binding"] = binding
                with self.assertRaisesRegex(ValueError, "binding differs"):
                    self.load()
        record["modulation"]["binding"] = None
        with self.assertRaisesRegex(ValueError, "exact binding"):
            self.load()

    def test_nonfinite_and_noncomplex_measured_samples_rejected(self):
        record = self.manifest["records"][0]
        for iq in (np.zeros(4096), np.full(4096, complex(float("nan"), 0))):
            np.savez(self.source / "tone.npz", iq=iq)
            record["array_sha256"] = lab.digest(self.source / "tone.npz")
            with self.assertRaises(ValueError):
                self.load()

    def test_duplicate_json_and_huge_rate_rejected(self):
        (self.source / "recording.json").write_text('{"format":1,"format":2}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            lab.load_capture(self.source / "recording.json")
        self.manifest["records"][0]["sample_rate_hz"] = 10**500
        with self.assertRaisesRegex(ValueError, "sample rate"):
            self.load()

    def test_render_gallery_replay_and_output_preservation(self):
        output = self.root / "result"
        self.manifest["origin"] = "user-recording"
        self.manifest["records"][0]["modulation"]["source"] = '<script>alert("test")</script>'
        self.save()
        source_hashes = {p.name: lab.digest(p) for p in self.source.iterdir()}
        self.run_main(["view", "--input", str(self.source / "recording.json"), "--output", str(output)])
        report = lab.load_json(output / "report.json")
        self.assertFalse(report["fresh_capture"])
        self.assertFalse(report["fresh_decode"])
        self.assertEqual(report["slots"][0]["modulation"], "unknown")
        self.assertEqual(report["slots"][0]["measured_samples"], 3584)
        page = (output / "index.html").read_text()
        self.assertNotIn('<script>', page)
        self.assertIn('&lt;script&gt;', page)
        links = Links()
        links.feed(page)
        for name in links.targets:
            self.assertTrue((output / name).is_file(), name)
        with Image.open(output / "record-00.png") as image:
            image.verify()
        before = {p.relative_to(output).as_posix(): lab.digest(p) for p in output.rglob("*") if p.is_file()}
        with self.assertRaises(FileExistsError):
            self.run_main(["demo", "--output", str(output)])
        after = {p.relative_to(output).as_posix(): lab.digest(p) for p in output.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(source_hashes, {p.name: lab.digest(p) for p in self.source.iterdir()})
        replay = self.root / "replay"
        self.run_main(["view", "--input", str(output / "input/recording.json"), "--output", str(replay)])
        for name in ("report.json", "slot_summary.json", "record-00.png"):
            self.assertEqual(lab.digest(output / name), lab.digest(replay / name))
        _, original = lab.load_capture(output / "input/recording.json")
        _, repeated = lab.load_capture(replay / "input/recording.json")
        np.testing.assert_array_equal(original[0][0], repeated[0][0])

    def test_concurrent_writers_only_one_succeeds(self):
        output = self.root / "race"
        command = [sys.executable, str(Path(lab.__file__).with_name("run_lab.py")),
                   "demo", "--example", "tone", "--output", str(output)]
        processes = [subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        results = [p.communicate(timeout=60) for p in processes]
        self.assertEqual(sorted(p.returncode for p in processes), [0, 1], results)
        self.assertTrue((output / "index.html").is_file())
        self.assertFalse(list(output.rglob("*.lock")))
        lab.load_capture(output / "input/recording.json")


if __name__ == "__main__":
    unittest.main()

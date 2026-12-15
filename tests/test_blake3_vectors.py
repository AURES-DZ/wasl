"""BLAKE3 correctness: official-pattern vectors + streaming equivalence."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.blake3_impl import _PureBlake3, blake3_file, blake3_hex  # noqa: E402

# Reference digests produced by the reference `blake3` package for the
# input pattern byte(i) = i % 251 (the official test-vector pattern).
KNOWN = {
    0: "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262",
    1: "2d3adedff11b61f14c886e35afa036736dcd87a74d27b5c1510225d0f592e213",
    1024: "42214739f095a406f3fc83deb889744ac00df831c10daa55189b5d121c855af7",
}


class TestBlake3Vectors(unittest.TestCase):
    def test_known_vectors(self):
        for n, expected in KNOWN.items():
            data = bytes(i % 251 for i in range(n))
            with self.subTest(n=n):
                h = _PureBlake3()
                h.update(data)
                self.assertEqual(h.hexdigest(), expected)
                self.assertEqual(blake3_hex(data), expected)

    def test_streaming_matches_oneshot(self):
        for n in (63, 64, 65, 1023, 1025, 2049, 3073, 10240, 100_003):
            data = bytes((i * 7) % 256 for i in range(n))
            h = _PureBlake3()
            i = 0
            steps = [1, 63, 64, 100, 1024, 7, 8192]
            k = 0
            while i < n:
                step = steps[k % len(steps)]
                h.update(data[i:i + step])
                i += step
                k += 1
            with self.subTest(n=n):
                self.assertEqual(h.hexdigest(), blake3_hex(data))

    def test_file_and_segments(self):
        import tempfile, os
        data = bytes((i * 13) % 256 for i in range(50_000))
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as d:
            p = os.path.join(d, "f.bin")
            Path(p).write_bytes(data)
            whole, segs = blake3_file(p, segment_size=16384)
            self.assertEqual(whole, blake3_hex(data))
            self.assertEqual(segs, [blake3_hex(data[i:i + 16384])
                                    for i in range(0, len(data), 16384)])


if __name__ == "__main__":
    unittest.main()

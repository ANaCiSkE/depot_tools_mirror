#!/usr/bin/env python3
# Copyright 2026 The Chromium Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.

import os
import sys
import tempfile
import unittest

_THIS_DIR = os.path.abspath(os.path.dirname(__file__))
_ROOT_DIR = os.path.abspath(os.path.join(_THIS_DIR, "..", ".."))
sys.path.insert(0, _ROOT_DIR)

import metadata.discover  # noqa: E402


class DiscoverTest(unittest.TestCase):
    def test_is_metadata_file_recognizes_known_readme_variants(self):
        expected = [
            "README.chromium",
            "README.angle",
            "README.pdfium",
            "README.crashpad",
            "README.skia",
            "README.swarming",
            "README.v8",
            "README.webrtc",
            "README.google",
            "README.libaom",
        ]
        for filename in expected:
            self.assertTrue(
                metadata.discover.is_metadata_file(
                    os.path.join("third_party", "dep", filename)
                ),
                filename,
            )

    def test_is_metadata_file_rejects_non_metadata_files(self):
        rejected = [
            "README.md",
            "README.txt",
            "README.chromium.template",
            "README.chromium.test",
            "README.google3",
            "README.clank",
            "LICENSE",
            "main.py",
        ]
        for filename in rejected:
            self.assertFalse(
                metadata.discover.is_metadata_file(
                    os.path.join("third_party", "dep", filename)
                ),
                filename,
            )

    def test_find_metadata_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            rel_paths = [
                os.path.join("a", "README.chromium"),
                os.path.join("b", "README.pdfium"),
                os.path.join("c", "README.angle"),
                os.path.join("d", "README.md"),
                os.path.join("e", "README.chromium.template"),
            ]
            for rel in rel_paths:
                full = os.path.join(tmpdir, rel)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "w", encoding="utf-8") as f:
                    f.write("Name: test\n")

            found = metadata.discover.find_metadata_files(tmpdir)
            self.assertEqual(
                found,
                sorted(
                    [
                        os.path.join(tmpdir, "a", "README.chromium"),
                        os.path.join(tmpdir, "b", "README.pdfium"),
                        os.path.join(tmpdir, "c", "README.angle"),
                    ]
                ),
            )


if __name__ == "__main__":
    unittest.main()

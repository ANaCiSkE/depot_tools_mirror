# Copyright 2024 The Chromium Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Deprecated no-op shim for the removed Android fast local build server."""

import contextlib


@contextlib.contextmanager
def build_server_context(build_id, out_dir, use_android_build_server=False):
    """No-op context manager kept while build/util/ide_query still imports it.

    The Android fast local build server was disabled in crrev.com/c/8844778
    (crbug.com/579786031). Remove this file and its OWNERS entries once
    chromium/src/build/util/ide_query and downstream copies drop the import.
    """
    del build_id, out_dir, use_android_build_server
    yield

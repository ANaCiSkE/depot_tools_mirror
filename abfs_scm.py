# Copyright 2026 The Chromium Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""SCM wrapper for ABFS (CASFS) checkouts."""

import gclient_scm


class AbfsWrapper(gclient_scm.GitWrapper):
    """Git SCM wrapper that accelerates clones inside an ABFS mount."""

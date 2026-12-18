#!/usr/bin/env vpython3
# coding=utf-8
# Copyright 2012 The Chromium Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.

# /// script
# requires-python = '>=3.11,<3.12'
# dependencies = [
#   'cffi==2.0.0',
#   'cryptography==45.0.5',
#   'pycparser==2.21',
#   'fido2==2.0.0'
# ]
# ///
"""Unit tests for luci_auth_fido2_plugin.py."""

import logging
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fido2.webauthn import PublicKeyCredentialDescriptor
from fido2.webauthn import PublicKeyCredentialRequestOptions
from fido2.webauthn import PublicKeyCredentialType
from fido2.webauthn import UserVerificationRequirement

import luci_auth_fido2_plugin as plugin

_SAMPLE_REQ = (
    b'{"type":"get","origin":"https://accounts.google.com","requestData":'
    b'{"rpId":"google.com","challenge":"alice-==","timeout":30000,'
    b'"allowCredentials":[{"type":"public-key","id":"key="}],'
    b'"userVerification":"preferred","extensions":{"appid":"google.com"}}}'
)


class TestFido2Plugin(unittest.TestCase):
    def test_parse_plugin_request(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LUCI_AUTH_OVERRIDE_FIDO_UV", None)
            got = plugin.parse_plugin_request(_SAMPLE_REQ)
        want = plugin.PluginRequest(
            origin="https://accounts.google.com",
            public_key_credential_request=PublicKeyCredentialRequestOptions(
                challenge=b"jX\x9c{",
                timeout=30_000,
                rp_id="google.com",
                allow_credentials=[
                    PublicKeyCredentialDescriptor(
                        type=PublicKeyCredentialType.PUBLIC_KEY,
                        id=b"\x91\xec",
                    )
                ],
                user_verification=UserVerificationRequirement.DISCOURAGED,
            ),
        )
        self.assertEqual(got, want)

    def test_parse_plugin_request_uv_env_override(self):
        cases = [
            ("preferred", UserVerificationRequirement.PREFERRED),
            (" Preferred ", UserVerificationRequirement.PREFERRED),
            ("REQUIRED", UserVerificationRequirement.REQUIRED),
            ("discouraged", UserVerificationRequirement.DISCOURAGED),
            ("", UserVerificationRequirement.DISCOURAGED),
        ]
        for env_val, want_uv in cases:
            with self.subTest(env_val=env_val):
                with mock.patch.dict(
                    os.environ, {"LUCI_AUTH_OVERRIDE_FIDO_UV": env_val}
                ):
                    got = plugin.parse_plugin_request(_SAMPLE_REQ)
                self.assertEqual(
                    got.public_key_credential_request.user_verification,
                    want_uv,
                )

    def test_parse_plugin_request_uv_env_invalid_falls_back(self):
        with mock.patch.dict(
            os.environ, {"LUCI_AUTH_OVERRIDE_FIDO_UV": "bogus"}
        ):
            with self.assertLogs(level="WARNING") as logs:
                got = plugin.parse_plugin_request(_SAMPLE_REQ)
        self.assertEqual(
            got.public_key_credential_request.user_verification,
            UserVerificationRequirement.DISCOURAGED,
        )
        self.assertTrue(
            any("LUCI_AUTH_OVERRIDE_FIDO_UV" in m for m in logs.output)
        )


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG if "-v" in sys.argv else logging.ERROR
    )
    unittest.main()

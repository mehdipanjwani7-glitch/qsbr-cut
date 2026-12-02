"""Local fixture diagnostic; does not modify CPython or its test assertions."""

import hashlib
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock
import urllib.request

from test.test_urllib2_localnet import ProxyAuthTests


def run():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ProxyAuthTests)
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output).run(suite)
    return {
        "tests": result.testsRun,
        "errors": [test.id() for test, _ in result.errors],
        "failures": [test.id() for test, _ in result.failures],
        "successful": result.wasSuccessful(),
    }


with mock.patch.dict(os.environ, {"NO_PROXY": "", "no_proxy": ""}):
    system_bypass = urllib.request.proxy_bypass("localhost")
    environment_bypass = urllib.request.proxy_bypass_environment("localhost")

original = run()
with mock.patch("urllib.request.proxy_bypass", urllib.request.proxy_bypass_environment):
    controlled = run()

assert system_bypass and not environment_bypass
assert original["tests"] == 4 and len(original["errors"]) == 3
assert not original["failures"]
assert controlled["tests"] == 4 and controlled["successful"]
print(json.dumps({
    "binary_sha256": hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest(),
    "system_bypasses_localhost_with_empty_no_proxy": system_bypass,
    "environment_only_bypasses_localhost": environment_bypass,
    "original_fixture": original,
    "environment_only_control": controlled,
    "scope": "Diagnostic control for host proxy bypass dependency; original tests and assertions unchanged. Not a clean full-suite or platform integration pass.",
}, indent=2))

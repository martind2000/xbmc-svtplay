"""Regression coverage for the null/absent ``videoReferences[].resolve`` fix.

The old ``"resolve" in video`` guard let a null resolve through to
``requests.get(None)``. The resulting exception was then handled with
``"Exception when querying " + None``, raising TypeError from inside the
except block and defeating the ``video["url"]`` fallback. These tests are
offline: every HTTP call and log call is stubbed.
"""
from __future__ import absolute_import, unicode_literals

import os
import sys
import unittest

# Manipulate path first to add stubs
sys.path.append(os.path.dirname(os.path.abspath(__file__)) + "/lib")

from resources.lib.api import svt

# Module-level double-underscore names are not mangled, but a direct
# ``svt.__get_video_url`` reference inside a test class would be. Use getattr.
_get_video_url = getattr(svt, "__get_video_url")
_get_resolved_url = getattr(svt, "__get_resolved_url")

try:
  _STRING_TYPES = (basestring,)  # noqa: F821 - Python 2
except NameError:
  _STRING_TYPES = (str,)  # Python 3


class FakeResponse(object):
  """Minimal requests.Response stand-in with a controllable json() result."""

  def __init__(self, json_value=None, json_exception=None):
    self._json_value = json_value
    self._json_exception = json_exception
    self.json_calls = 0

  def json(self):
    self.json_calls += 1
    if self._json_exception is not None:
      raise self._json_exception
    return self._json_value


class TestSvtResolveRegression(unittest.TestCase):

  def setUp(self):
    self._original_get = svt.requests.get
    self._original_error = svt.logging.error
    self.get_calls = []
    self.error_calls = []
    svt.logging.error = self._record_error

  def tearDown(self):
    svt.requests.get = self._original_get
    svt.logging.error = self._original_error

  def _record_error(self, message):
    self.error_calls.append(message)

  def _recording_get(self, response):
    def fake_get(*args, **kwargs):
      self.get_calls.append((args, kwargs))
      return response
    return fake_get

  def _raise_get(self, exception):
    def fake_get(*args, **kwargs):
      self.get_calls.append((args, kwargs))
      raise exception
    return fake_get

  def _install_get(self, handler):
    svt.requests.get = handler

  # AC-1: falsy resolve values make no HTTP request and do not resolve.
  def test_resolved_url_none_returns_none_without_http(self):
    self._install_get(self._recording_get(FakeResponse({"location": "http://resolved"})))
    self.assertIsNone(_get_resolved_url(None))
    self.assertEqual(len(self.get_calls), 0)

  def test_resolved_url_empty_string_returns_none_without_http(self):
    self._install_get(self._recording_get(FakeResponse({"location": "http://resolved"})))
    self.assertIsNone(_get_resolved_url(""))
    self.assertEqual(len(self.get_calls), 0)

  def test_get_video_url_resolve_none_uses_fallback(self):
    self._install_get(self._recording_get(FakeResponse({"location": "http://resolved"})))
    json_obj = {"videoReferences": [
      {"format": "hls", "resolve": None, "url": "http://fallback/stream.m3u8"}]}
    self.assertEqual(_get_video_url(json_obj), "http://fallback/stream.m3u8")
    self.assertEqual(len(self.get_calls), 0)

  def test_get_video_url_resolve_empty_string_uses_fallback(self):
    self._install_get(self._recording_get(FakeResponse({"location": "http://resolved"})))
    json_obj = {"videoReferences": [
      {"format": "hls", "resolve": "", "url": "http://fallback/stream.m3u8"}]}
    self.assertEqual(_get_video_url(json_obj), "http://fallback/stream.m3u8")
    self.assertEqual(len(self.get_calls), 0)

  # AC-2: resolver failures return None and the handler never raises TypeError.
  def test_resolved_url_get_exception_is_handled(self):
    self._install_get(self._raise_get(Exception("boom")))
    self.assertIsNone(_get_resolved_url("http://resolve"))
    self.assertEqual(len(self.get_calls), 1)
    self.assertEqual(len(self.error_calls), 1)
    self.assertTrue(isinstance(self.error_calls[0], _STRING_TYPES))

  def test_resolved_url_json_exception_is_handled(self):
    response = FakeResponse(json_exception=ValueError("bad json"))
    self._install_get(self._recording_get(response))
    self.assertIsNone(_get_resolved_url("http://resolve"))
    self.assertEqual(response.json_calls, 1)
    self.assertEqual(len(self.error_calls), 1)
    self.assertTrue(isinstance(self.error_calls[0], _STRING_TYPES))

  def test_resolved_url_missing_location_is_handled(self):
    self._install_get(self._recording_get(FakeResponse({"not_location": "x"})))
    self.assertIsNone(_get_resolved_url("http://resolve"))
    self.assertEqual(len(self.error_calls), 1)
    self.assertTrue(isinstance(self.error_calls[0], _STRING_TYPES))

  def test_resolved_url_exception_log_is_type_safe_for_non_string(self):
    # Old handler did `"Exception when querying " + resolve_url`; a non-string
    # truthy value made the except clause itself raise TypeError.
    self._install_get(self._raise_get(Exception("boom")))
    self.assertIsNone(_get_resolved_url(12345))
    self.assertEqual(len(self.get_calls), 1)
    self.assertEqual(len(self.error_calls), 1)
    self.assertTrue(isinstance(self.error_calls[0], _STRING_TYPES))
    self.assertIn("12345", self.error_calls[0])

  # AC-3: absent/falsy resolve values fall back; a truthy value still resolves.
  def test_get_video_url_missing_resolve_key_uses_fallback(self):
    self._install_get(self._recording_get(FakeResponse({"location": "http://resolved"})))
    json_obj = {"videoReferences": [
      {"format": "hls", "url": "http://fallback/stream.m3u8"}]}
    self.assertEqual(_get_video_url(json_obj), "http://fallback/stream.m3u8")
    self.assertEqual(len(self.get_calls), 0)

  def test_get_video_url_falsy_present_resolve_values_use_fallback(self):
    for value in (None, "", 0, False, [], {}):
      self.get_calls = []
      self._install_get(self._recording_get(FakeResponse({"location": "http://resolved"})))
      json_obj = {"videoReferences": [
        {"format": "hls", "resolve": value, "url": "http://fallback/stream.m3u8"}]}
      self.assertEqual(_get_video_url(json_obj), "http://fallback/stream.m3u8",
                       "resolve value {!r}".format(value))
      self.assertEqual(len(self.get_calls), 0, "resolve value {!r}".format(value))

  def test_get_video_url_truthy_resolve_calls_resolver(self):
    response = FakeResponse({"location": "http://resolved/stream.m3u8"})
    self._install_get(self._recording_get(response))
    json_obj = {"videoReferences": [
      {"format": "hls", "resolve": "http://resolve", "url": "http://fallback/stream.m3u8"}]}
    self.assertEqual(_get_video_url(json_obj), "http://resolved/stream.m3u8")
    self.assertEqual(len(self.get_calls), 1)
    args, kwargs = self.get_calls[0]
    self.assertEqual(args, ("http://resolve",))
    self.assertEqual(kwargs, {"timeout": 2})

  # AC-4: the public entry point returns the fallback shape without a crash.
  def test_resolve_show_json_returns_fallback_without_type_error(self):
    self._install_get(self._recording_get(FakeResponse({"location": "http://resolved"})))
    for resolve in (None, ""):
      self.get_calls = []
      json_obj = {
        "videoReferences": [
          {"format": "hls", "resolve": resolve, "url": "http://fallback/stream.m3u8"}],
        "subtitleReferences": [
          {"url": "http://subs/stream.vtt"}],
      }
      self.assertEqual(svt.resolveShowJson(json_obj), {
        "videoUrl": "http://fallback/stream.m3u8",
        "subtitleUrl": "http://subs/stream.vtt"})
      self.assertEqual(len(self.get_calls), 0)
      self.assertEqual(len(self.error_calls), 0)

  # Edge: mixed valid/null resolve references.
  def test_multiple_hls_references_mixed_resolve(self):
    self._install_get(self._recording_get(
      FakeResponse({"location": "http://resolved/second.m3u8"})))
    json_obj = {"videoReferences": [
      {"format": "hls", "resolve": None, "url": "http://fallback/first.m3u8"},
      {"format": "hls", "resolve": "http://resolve/second",
       "url": "http://fallback/second.m3u8"},
    ]}
    self.assertEqual(_get_video_url(json_obj), "http://resolved/second.m3u8")
    self.assertEqual(len(self.get_calls), 1)
    self.assertEqual(self.get_calls[0][0], ("http://resolve/second",))

  def test_multiple_hls_references_failed_resolve_uses_fallback(self):
    self._install_get(self._raise_get(Exception("boom")))
    json_obj = {"videoReferences": [
      {"format": "hls", "resolve": "http://resolve/bad", "url": "http://fallback/first.m3u8"},
      {"format": "hls", "resolve": None, "url": "http://fallback/second.m3u8"},
    ]}
    self.assertEqual(_get_video_url(json_obj), "http://fallback/first.m3u8")
    self.assertEqual(len(self.get_calls), 1)
    self.assertEqual(len(self.error_calls), 1)
    self.assertTrue(isinstance(self.error_calls[0], _STRING_TYPES))


if __name__ == "__main__":
  unittest.main()

"""Dependency-free Windows checks. No desktop input, capture, network or credentials.

Run: python -B -m unittest discover -s tests -p test_windows_offline_unittest.py -v
with PYTHONPATH pointing to this checkout's src directory.
These exercise Python translations, not the native Rust client.
"""

import asyncio
import ctypes
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from freefall._win32 import OUR_TAG
from freefall.act import windows as W
from freefall.act.events import OSEvent
from freefall.act.executor import Executor
from freefall.clock import SessionClock
from freefall.commands import parse_line
from freefall.providers import chatgpt


class WindowsOfflineTests(unittest.TestCase):
    def backend(self):
        b = W.WindowsBackend.__new__(W.WindowsBackend)
        b._user32 = SimpleNamespace(MapVirtualKeyW=lambda *_: 30)
        b._virtual_screen = lambda: (-1920, 0, 3840, 1080)
        sent = []
        b._dispatch = sent.append
        return b, sent

    @unittest.skipUnless(sys.platform == "win32", "Win32 ABI")
    def test_win32_input_layout(self):
        self.assertEqual(ctypes.sizeof(W.INPUT), 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)

    def test_click_is_tagged_and_positioned_on_virtual_desktop(self):
        b, sent = self.backend()
        b.post(OSEvent("mouse_down", -100, 200))
        b.post(OSEvent("mouse_up"))
        self.assertEqual(len(sent[0]), 2)
        self.assertTrue(sent[0][0].mi.dwFlags & W.MOUSEEVENTF_VIRTUALDESK)
        self.assertEqual(sent[0][1].mi.dwFlags, W.MOUSEEVENTF_LEFTDOWN)
        self.assertEqual(sent[1][0].mi.dwFlags, W.MOUSEEVENTF_LEFTUP)
        self.assertTrue(all(i.mi.dwExtraInfo == OUR_TAG for call in sent for i in call))

    def test_unicode_pacing_surrogates_newline_and_tab(self):
        b, sent = self.backend()
        with patch.object(W.time, "sleep") as sleep:
            b.post(OSEvent("unicode", text="A\U0001f600\r\n\t"))
        self.assertEqual([len(call) for call in sent], [2, 4, 2, 2])
        self.assertEqual([i.ki.wScan for i in sent[1]], [0xD83D, 0xD83D, 0xDE00, 0xDE00])
        self.assertEqual(sent[2][0].ki.wVk, 13)
        self.assertEqual(sent[3][0].ki.wVk, 9)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [0.015] * 3 + [0.004])
        self.assertTrue(all(i.ki.dwExtraInfo == OUR_TAG for call in sent for i in call))

    def test_partial_send_reports_failure(self):
        b, _ = self.backend()
        b._dispatch = W.WindowsBackend._dispatch.__get__(b)
        b._user32.SendInput = lambda *_: 1
        with self.assertRaisesRegex(OSError, "1/2 events"):
            b.post(OSEvent("unicode", text="x"))

    def test_long_type_refused_before_dispatch(self):
        b, sent = self.backend()
        ex = Executor(b, SessionClock(), live=True)
        result = asyncio.run(ex.execute(parse_line('type "' + "a" * 1001 + '"'), None))
        self.assertIn("1001 characters refused", result.error)
        self.assertEqual(sent, [])

    def test_stop_releases_held_key_and_does_not_type(self):
        posted = []
        ex = Executor(SimpleNamespace(post=posted.append), SessionClock(), live=True)
        asyncio.run(ex.execute(parse_line("hold shift"), None))
        ex.killswitch.on_escape(1.0)
        ex.killswitch.on_escape(1.1)
        result = asyncio.run(ex.execute(parse_line('type "not sent"'), None))
        self.assertEqual(result.error, "stopped by kill switch")
        self.assertEqual([(e.kind, e.key) for e in posted], [("key_down", "shift"), ("key_up", "shift")])
        self.assertEqual(ex.held.keys, [])

    @unittest.skipUnless(sys.platform == "win32", "Windows trust refusal")
    def test_chatgpt_fails_closed_without_launching_cli(self):
        with patch.object(chatgpt.subprocess, "run", side_effect=AssertionError("must not launch")):
            self.assertIn("ownership checks", chatgpt.ownership_issue())
            self.assertIsNone(chatgpt.find_codex(None))


if __name__ == "__main__":
    unittest.main()

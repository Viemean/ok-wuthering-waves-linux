import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.task.linux_idle import _EV_KEY, _EV_REL, _LinuxIdleTracker, _is_virtual_device_name, linux_player_idle
from src.task.quest_story import player_idle


class TestLinuxIdle(unittest.TestCase):
    def test_virtual_device_names_are_filtered(self):
        self.assertTrue(_is_virtual_device_name('ok-script-uinput-keyboard'))
        self.assertTrue(_is_virtual_device_name('gamescope virtual pointer'))
        self.assertFalse(_is_virtual_device_name('Logitech USB Receiver'))

    def test_tracker_idle_timeout_and_held_keys(self):
        tracker = _LinuxIdleTracker()
        self.assertTrue(tracker.is_idle(2.0, now=10.0))

        # Press W at t=10.0: not idle while held even after 5s
        tracker.record_event(_EV_KEY, 17, 1, now=10.0)
        self.assertFalse(tracker.is_idle(2.0, now=11.0))
        self.assertFalse(tracker.is_idle(2.0, now=15.0))

        # Release W at t=15.0: not idle until 2.0s after release
        tracker.record_event(_EV_KEY, 17, 0, now=15.0)
        self.assertFalse(tracker.is_idle(2.0, now=16.5))
        self.assertTrue(tracker.is_idle(2.0, now=17.0))

        # Mouse move resets idle timer
        tracker.record_event(_EV_REL, 0, 5, now=17.5)
        self.assertFalse(tracker.is_idle(2.0, now=19.0))
        self.assertTrue(tracker.is_idle(2.0, now=19.5))

    def test_unfocused_window_is_always_idle(self):
        window = Mock()
        window.is_foreground.return_value = False
        executor = SimpleNamespace(device_manager=SimpleNamespace(hwnd_window=window))

        with patch('src.task.linux_idle._tracker') as tracker:
            self.assertTrue(linux_player_idle(executor))
            tracker.ensure_started.assert_not_called()

    def test_foreground_window_uses_evdev_then_x11_fallback(self):
        window = Mock()
        window.is_foreground.return_value = True
        executor = SimpleNamespace(device_manager=SimpleNamespace(hwnd_window=window))

        with patch('src.task.linux_idle._tracker') as tracker:
            tracker.ensure_started.return_value = True
            tracker.is_idle.return_value = False
            self.assertFalse(linux_player_idle(executor))

        with patch('src.task.linux_idle._tracker') as tracker, \
                patch('src.task.linux_idle._query_x11_idle_ms', return_value=1500):
            tracker.ensure_started.return_value = False
            self.assertFalse(linux_player_idle(executor))

        with patch('src.task.linux_idle._tracker') as tracker, \
                patch('src.task.linux_idle._query_x11_idle_ms', return_value=2500):
            tracker.ensure_started.return_value = False
            self.assertTrue(linux_player_idle(executor))

    def test_quest_story_player_idle_delegates_on_linux(self):
        executor = SimpleNamespace(device_manager=SimpleNamespace(hwnd_window=None))
        with patch('src.task.quest_story.sys.platform', 'linux'), \
                patch('src.task.linux_idle.linux_player_idle', return_value=False) as mock_idle:
            self.assertFalse(player_idle(executor))
            mock_idle.assert_called_once_with(executor)


if __name__ == '__main__':
    unittest.main()

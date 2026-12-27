import unittest
from unittest.mock import patch

import config


class TestCalculatePcExePath(unittest.TestCase):

    def test_none_path_uses_linux_proc_lookup(self):
        expected = "/games/Wuthering Waves Game/Wuthering Waves.exe"

        with patch.object(config, "_find_pc_exe_linux", return_value=expected) as find:
            result = config.calculate_pc_exe_path(None)

        find.assert_called_once_with()
        self.assertEqual(expected, result)

    def test_none_path_returns_none_when_no_process_is_found(self):
        with patch.object(config, "_find_pc_exe_linux", return_value=None) as find:
            result = config.calculate_pc_exe_path(None)

        find.assert_called_once_with()
        self.assertIsNone(result)

    def test_running_path_derives_windows_game_executable(self):
        running_path = (
            r"C:\Games\Wuthering Waves Game\Client\Binaries"
            r"\Win64\Client-Win64-Shipping.exe"
        )

        result = config.calculate_pc_exe_path(running_path)

        self.assertEqual(r"C:\Games\Wuthering Waves Game\Wuthering Waves.exe", result)

    def test_running_path_derives_posix_game_executable(self):
        running_path = (
            "/mnt/games/Wuthering Waves Game/Client/Binaries"
            "/Win64/Client-Win64-Shipping.exe"
        )

        result = config.calculate_pc_exe_path(running_path)

        self.assertEqual("/mnt/games/Wuthering Waves Game/Wuthering Waves.exe", result)


if __name__ == "__main__":
    unittest.main()

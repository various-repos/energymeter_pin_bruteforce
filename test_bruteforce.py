"""Unit tests for bruteforce.py.

The LED, Camera and sleep calls are patched out, so these run on any machine
without a Raspberry Pi and without any real delay. Run with: python3 -m unittest
"""

import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import bruteforce


class MeterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        # No real delays.
        self._patch(mock.patch.object(bruteforce, "sleep"))

        # Recording camera.
        self.camera = mock.MagicMock()
        self._patch(mock.patch.object(bruteforce, "Camera", return_value=self.camera))

        # A distinct recording LED mock per GPIO pin.
        self.leds: dict[int, mock.MagicMock] = {}

        def make_led(pin: int) -> mock.MagicMock:
            led = mock.MagicMock(name=f"LED{pin}")
            self.leds[pin] = led
            return led

        self._patch(mock.patch.object(bruteforce, "LED", side_effect=make_led))

    def _patch(self, patcher) -> None:
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_meter(self) -> bruteforce.Meter:
        # Timing values are irrelevant because sleep is mocked.
        return bruteforce.Meter(bruteforce.Timing(), self.tmp.name)

    def photo_path(self, subdir: str, pin: int) -> str:
        return os.path.join(self.tmp.name, subdir, f"{pin:04d}.jpg")

    # -- construction -------------------------------------------------------- #
    def test_creates_output_directories(self) -> None:
        self.make_meter()
        self.assertTrue(os.path.isdir(os.path.join(self.tmp.name, "photos-pin")))
        self.assertTrue(os.path.isdir(os.path.join(self.tmp.name, "photos-after-pin")))

    # -- digit entry --------------------------------------------------------- #
    def test_pulse_count_matches_digit_sum_plus_wake(self) -> None:
        meter = self.make_meter()
        meter.enter_pin(1934)  # 1 wake pulse + (1+9+3+4) increments = 18
        self.assertEqual(self.leds[17].on.call_count, 18)
        self.assertEqual(self.leds[17].off.call_count, 18)

    def test_pin_zero_only_wakes_no_increments(self) -> None:
        meter = self.make_meter()
        meter.enter_pin(0)  # all digits are 0 -> only the single wake pulse
        self.assertEqual(self.leds[17].on.call_count, 1)

    def test_enter_pin_captures_display_photo_once(self) -> None:
        meter = self.make_meter()
        meter.enter_pin(42)
        self.camera.take_photo.assert_called_once_with(self.photo_path("photos-pin", 42))

    def test_photo_filename_is_zero_padded(self) -> None:
        meter = self.make_meter()
        meter.take_photo(meter.after_dir, 7)
        self.camera.take_photo.assert_called_once_with(self.photo_path("photos-after-pin", 7))

    # -- main loop ----------------------------------------------------------- #
    def test_run_iterates_range_and_records_state(self) -> None:
        meter = self.make_meter()
        state = bruteforce.State(os.path.join(self.tmp.name, "last_pin.txt"))
        bruteforce.run(meter, state, start=10, end=12, resume=False)
        # 3 PINs, two photos each (during + after).
        self.assertEqual(self.camera.take_photo.call_count, 6)
        self.assertEqual(state.read_last_pin(), 12)

    def test_run_resumes_after_last_pin(self) -> None:
        state = bruteforce.State(os.path.join(self.tmp.name, "last_pin.txt"))
        state.write_last_pin(10)
        meter = self.make_meter()
        bruteforce.run(meter, state, start=0, end=12, resume=True)
        # Resumes at 11 -> tests 11 and 12 = 2 PINs = 4 photos.
        self.assertEqual(self.camera.take_photo.call_count, 4)

    def test_run_ignores_state_when_resume_disabled(self) -> None:
        state = bruteforce.State(os.path.join(self.tmp.name, "last_pin.txt"))
        state.write_last_pin(10)
        meter = self.make_meter()
        bruteforce.run(meter, state, start=0, end=1, resume=False)
        self.assertEqual(self.camera.take_photo.call_count, 4)  # PINs 0 and 1

    def test_run_nothing_to_do_when_already_complete(self) -> None:
        state = bruteforce.State(os.path.join(self.tmp.name, "last_pin.txt"))
        state.write_last_pin(12)
        meter = self.make_meter()
        bruteforce.run(meter, state, start=0, end=12, resume=True)
        self.camera.take_photo.assert_not_called()


class StateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "last_pin.txt")

    def test_missing_file_returns_minus_one(self) -> None:
        self.assertEqual(bruteforce.State(self.path).read_last_pin(), -1)

    def test_invalid_content_returns_minus_one(self) -> None:
        with open(self.path, "w") as handle:
            handle.write("not-a-number")
        self.assertEqual(bruteforce.State(self.path).read_last_pin(), -1)

    def test_write_then_read_roundtrips(self) -> None:
        state = bruteforce.State(self.path)
        state.write_last_pin(1934)
        self.assertEqual(state.read_last_pin(), 1934)


class ParseArgsTests(unittest.TestCase):
    def test_defaults(self) -> None:
        args = bruteforce.parse_args([])
        self.assertEqual((args.start, args.end), (0, 9999))
        self.assertTrue(args.resume)

    def test_no_resume_flag(self) -> None:
        self.assertFalse(bruteforce.parse_args(["--no-resume"]).resume)

    def test_rejects_start_greater_than_end(self) -> None:
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            bruteforce.parse_args(["--start", "5", "--end", "3"])

    def test_rejects_out_of_range(self) -> None:
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            bruteforce.parse_args(["--start", "20000"])


if __name__ == "__main__":
    unittest.main()

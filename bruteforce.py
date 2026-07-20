#!/usr/bin/env python3
"""Brute-force the PIN of an optical-interface energy meter with a Raspberry Pi.

An LED pulses light at the meter's optical sensor to increment each PIN digit,
and a camera photographs the display for every attempt so the unlocking PIN can
be found by reviewing the captures. Progress is saved so a run can resume.

Tested on an Iskra MT631. See README.md for wiring, usage and timing details.

WARNING: Only use against a meter you own or are authorised to test. Use at your
own risk.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
from dataclasses import dataclass
from time import sleep
from types import FrameType

log = logging.getLogger("bruteforce")


# --------------------------------------------------------------------------- #
# Hardware abstraction
# --------------------------------------------------------------------------- #
# gpiozero and picamera2 only work on a Raspberry Pi. Importing them on any
# other machine fails, so we fall back to lightweight mocks that log what
# *would* happen. This keeps the module importable off-device (e.g. for the
# unit tests); it does not drive real hardware.

try:
    from gpiozero import LED  # type: ignore
    from picamera2 import Picamera2  # type: ignore

    HARDWARE_AVAILABLE = True

    class Camera:
        """Thin wrapper around picamera2 for simple still captures."""

        def __init__(self) -> None:
            self._cam = Picamera2()
            self._cam.configure(self._cam.create_still_configuration())
            self._cam.start()

        def take_photo(self, path: str) -> None:
            self._cam.capture_file(path)

except Exception:  # pragma: no cover - depends on the host
    HARDWARE_AVAILABLE = False

    class LED:  # type: ignore
        """Minimal stand-in for gpiozero.LED used when the library is unavailable."""

        def __init__(self, pin: int) -> None:
            self.pin = pin

        def on(self) -> None:
            log.debug("[mock] LED(%s) on", self.pin)

        def off(self) -> None:
            log.debug("[mock] LED(%s) off", self.pin)

    class Camera:  # type: ignore
        """Minimal stand-in for the camera used when picamera2 is unavailable."""

        def take_photo(self, path: str) -> None:
            log.debug("[mock] take_photo(%s)", path)


@dataclass
class Timing:
    """All configurable delays, in seconds.

    The defaults match a meter that increments a digit per light pulse and
    auto-advances to the next digit after roughly three seconds of inactivity.
    Tune these to match your specific meter model.
    """

    pulse_duration: float = 0.5
    before_first_digit: float = 5.0
    between_increments: float = 0.5
    between_digits: float = 3.5
    after_last_digit: float = 1.0
    before_next_pin: float = 0.1


class Meter:
    """Drives the LED and camera to enter PINs into the meter."""

    PIN_LENGTH = 4

    def __init__(
        self,
        timing: Timing,
        output_dir: str,
        led_pin: int = 17,
    ) -> None:
        self.timing = timing
        self.output_dir = output_dir
        self.during_dir = os.path.join(output_dir, "photos-pin")
        self.after_dir = os.path.join(output_dir, "photos-after-pin")

        os.makedirs(self.during_dir, exist_ok=True)
        os.makedirs(self.after_dir, exist_ok=True)

        self.led = LED(led_pin)
        self.camera = Camera()

    def pulse(self) -> None:
        """Emit a single light pulse (one simulated button press)."""
        self.led.on()
        sleep(self.timing.pulse_duration)
        self.led.off()

    def take_photo(self, directory: str, pin: int) -> None:
        """Photograph the meter display, naming the file after the PIN."""
        path = os.path.join(directory, f"{pin:04d}.jpg")
        self.camera.take_photo(path)

    def enter_pin(self, pin: int) -> None:
        """Enter a single 4-digit PIN and capture the resulting display."""
        # Wake the meter / open the PIN prompt.
        self.pulse()
        sleep(self.timing.before_first_digit)

        for index, digit in enumerate(f"{pin:04d}"):
            log.debug("Entering digit %d/%d: %s", index + 1, self.PIN_LENGTH, digit)
            for _ in range(int(digit)):
                self.pulse()
                sleep(self.timing.between_increments)

            # Capture the display as the final digit is confirmed.
            if index == self.PIN_LENGTH - 1:
                self.take_photo(self.during_dir, pin)

            sleep(self.timing.between_digits)

        sleep(self.timing.after_last_digit)


# --------------------------------------------------------------------------- #
# Progress persistence
# --------------------------------------------------------------------------- #
class State:
    """Tracks the last successfully attempted PIN so runs can resume."""

    def __init__(self, path: str) -> None:
        self.path = path

    def read_last_pin(self) -> int:
        try:
            with open(self.path) as handle:
                return int(handle.read().strip())
        except (FileNotFoundError, ValueError):
            return -1

    def write_last_pin(self, pin: int) -> None:
        with open(self.path, "w") as handle:
            handle.write(str(pin))


# --------------------------------------------------------------------------- #
# Main loop
# --------------------------------------------------------------------------- #
def run(
    meter: Meter,
    state: State,
    start: int,
    end: int,
    resume: bool,
) -> None:
    """Iterate over the PIN range, entering each PIN and recording progress."""
    first = start
    if resume:
        last_pin = state.read_last_pin()
        if last_pin >= start:
            first = last_pin + 1
            log.info("Resuming after last tested PIN: %04d", last_pin)

    if first > end:
        log.info("Nothing to do: already tested up to %04d.", end)
        return

    log.info("Testing PINs %04d..%04d", first, end)
    for pin in range(first, end + 1):
        log.info("Testing PIN: %04d", pin)
        meter.enter_pin(pin)
        meter.take_photo(meter.after_dir, pin)
        state.write_last_pin(pin)
        sleep(meter.timing.before_next_pin)

    log.info("Finished. Review the photos in %s to find the working PIN.", meter.output_dir)


def _install_signal_handlers() -> None:
    """Exit cleanly on SIGTERM (e.g. systemd stop) so state is preserved."""

    def handler(signum: int, frame: FrameType | None) -> None:
        log.info("Received signal %d, stopping.", signum)
        sys.exit(0)

    signal.signal(signal.SIGTERM, handler)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Brute-force the PIN of an optical-interface energy meter.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    parser.add_argument("--start", type=int, default=0, help="First PIN to test (0-9999).")
    parser.add_argument("--end", type=int, default=9999, help="Last PIN to test (0-9999).")
    parser.add_argument(
        "--output-dir",
        default="output",
        help="Directory for captured photos and progress state.",
    )
    parser.add_argument(
        "--no-resume",
        dest="resume",
        action="store_false",
        help="Ignore saved progress and start from --start.",
    )

    hw = parser.add_argument_group("hardware")
    hw.add_argument("--led-pin", type=int, default=17, help="GPIO pin driving the optical LED.")

    t = parser.add_argument_group("timing (seconds)")
    t.add_argument("--pulse-duration", type=float, default=Timing.pulse_duration)
    t.add_argument("--before-first-digit", type=float, default=Timing.before_first_digit)
    t.add_argument("--between-increments", type=float, default=Timing.between_increments)
    t.add_argument("--between-digits", type=float, default=Timing.between_digits)
    t.add_argument("--after-last-digit", type=float, default=Timing.after_last_digit)
    t.add_argument("--before-next-pin", type=float, default=Timing.before_next_pin)

    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")

    args = parser.parse_args(argv)

    if not 0 <= args.start <= 9999 or not 0 <= args.end <= 9999:
        parser.error("--start and --end must be between 0 and 9999.")
    if args.start > args.end:
        parser.error("--start must not be greater than --end.")

    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if not HARDWARE_AVAILABLE:
        log.warning(
            "gpiozero/picamera2 not available: running with mock hardware. "
            "No light pulses or photos will be produced."
        )

    _install_signal_handlers()

    timing = Timing(
        pulse_duration=args.pulse_duration,
        before_first_digit=args.before_first_digit,
        between_increments=args.between_increments,
        between_digits=args.between_digits,
        after_last_digit=args.after_last_digit,
        before_next_pin=args.before_next_pin,
    )

    meter = Meter(
        timing=timing,
        output_dir=args.output_dir,
        led_pin=args.led_pin,
    )
    state = State(os.path.join(args.output_dir, "last_pin.txt"))

    try:
        run(meter, state, args.start, args.end, args.resume)
    except KeyboardInterrupt:
        log.info("Interrupted by user. Progress saved; rerun to resume.")
        return 130

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

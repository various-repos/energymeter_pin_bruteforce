# Energy Meter PIN Brute-Force

Brute-force the PIN of an optical-interface energy meter using a Raspberry Pi.

Many modern electricity meters — such as the German *moderne Messeinrichtung* —
hide historical consumption and instantaneous power behind a 4-digit PIN. These
meters are operated through a single **optical button**: you hold a flashlight
in front of the meter's photodiode and every flash of light counts as one
button press. This project automates that interaction so the full PIN space can
be searched unattended.

**Tested on:** Iskra MT631. It should work on any single-optical-button meter
that enters a PIN by incrementing digits and auto-advancing — adjust the
[timings](#timing) to match your model.

Not considered are meters that have a rate limit on PIN attempts.

> ⚠️ **Use only on a meter you own or are explicitly authorised to test.**
> **Use at your own risk** — see [Legal & safety](#legal--safety).

## Motivation

The PIN unlocks the meter's own consumption data — data about my own
electricity use. My grid provider never answered my request for it, and I had
heard that a newly installed meter can stay unregistered in the provider's
system for quite a while, leaving no one able to hand out the PIN. Rather than
wait indefinitely, I built this to gain access to my own meter.

## How it works

The meter enters a PIN one digit at a time:

1. A light pulse wakes the meter and opens the PIN prompt.
2. Each additional pulse **increments the current digit** by one.
3. After a short pause with no pulses, the meter **auto-advances** to the next
   digit.
4. After the 4th digit the meter either unlocks (showing the extended display)
   or rejects the PIN.

A Raspberry Pi reproduces this with two pieces of hardware:

- An **LED** aimed at the meter's optical sensor emits the light pulses.
- A **camera** photographs the display for every attempt. Because there is no
  electrical feedback telling us whether a PIN was accepted, you review the
  captured photos afterwards to spot the one PIN that unlocked the meter.

Every attempt is photographed and named after the PIN (`0000.jpg` …
`9999.jpg`), and the last tested PIN is written to a state file so the run can
resume after an interruption or reboot.

## Hardware

| Component            | Notes                                                        |
| -------------------- | ------------------------------------------------------------ |
| Raspberry Pi         | Any model with GPIO and a camera connector.                  |
| Camera               | Pi Camera Module                                             |
| LED                  | Aimed at the meter's optical sensor.                         |
| Resistor             | Current-limiting resistor in series with the LED.            |

Default GPIO wiring (configurable via command-line flag):

| GPIO (BCM) | Purpose                                              |
| ---------- | ---------------------------------------------------- |
| 17         | Optical LED — emits the light pulses to the meter.   |

Position the LED directly over the meter's optical interface, and the camera so
that the display fills the frame.

## Installation

On the Raspberry Pi, install the camera and GPIO libraries from the system
package manager:

```bash
git clone https://github.com/various-repos/energymeter_pin_bruteforce.git
cd energymeter_pin_bruteforce
sudo apt install python3-picamera2 python3-gpiozero
```

## Usage

```bash
# Test the full PIN space 0000..9999 (resumes automatically if interrupted).
python3 bruteforce.py

# Test a sub-range.
python3 bruteforce.py --start 1000 --end 1999

# Ignore saved progress and start over.
python3 bruteforce.py --no-resume
```

Output is written to `output/` by default:

```
output/
├── last_pin.txt          # resume state: the last PIN attempted
├── photos-pin/           # display captured as the 4th digit is entered (to check the PIN was entered correctly)
│   └── 1234.jpg
└── photos-after-pin/     # display captured after the attempt completes (to check if the meter unlocked)
    └── 1234.jpg
```

When the run finishes (or when you find the unlocked display while browsing the
photos), the filename of that photo **is** the PIN.

### Timing

The defaults assume a meter that increments one digit per pulse and
auto-advances after roughly three seconds. Every delay is tunable — run
`python3 bruteforce.py --help` for the full list. The most important ones:

| Flag                   | Default | Meaning                                               |
| ---------------------- | ------- | ----------------------------------------------------- |
| `--pulse-duration`     | 0.5     | How long the LED stays on per pulse.                  |
| `--before-first-digit` | 5.0     | Pause after waking the meter, before the 1st digit.   |
| `--between-increments` | 0.5     | Pause between successive pulses within one digit.     |
| `--between-digits`     | 3.5     | Pause to let the meter auto-advance to the next digit.|
| `--after-last-digit`   | 1.0     | Pause after the final digit before photographing.     |
| `--before-next-pin`    | 0.1     | Pause between consecutive PIN attempts.               |

Dial these in against your specific meter before starting a long run.

> ⏱️ **A full 0–9999 sweep takes days.** With the default timings a
> single attempt takes on the order of half a minute (a pulse plus the
> auto-advance wait for every digit), so all 10,000 PINs add up to several days
> of continuous running.

## Run as a service

To keep the sweep running across reboots, install the included systemd unit.
Edit `energymeter_pin_bruteforce.service` first so `User`, `WorkingDirectory`
and the script path match your setup, then:

```bash
sudo cp energymeter_pin_bruteforce.service /lib/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now energymeter_pin_bruteforce.service

# Follow progress:
journalctl -u energymeter_pin_bruteforce.service -f
```

Thanks to the resume state, the service picks up where it left off after a
restart / power loss.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, tests and linting.

## Legal & safety

- **Authorisation.** Only run this against an energy meter you own or have
  explicit written permission to test.
- **Non-destructive.** The tool only shines light at the meter's optical sensor
  and photographs the display — the same actions a person could perform by hand.
  It does not open, modify or interfere with the metering circuitry. Still, make
  sure the meter allows unlimited amount of PIN attempts and has no rate limit.
- **No warranty.** Provided as-is under the MIT License; see [LICENSE](LICENSE).

## Acknowledgements

Polished with the help of [Claude Code](https://claude.com/claude-code).


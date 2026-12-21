# CLI Alarm Clock

A command-line alarm clock in Python that uses only the standard library: no
dependencies, no database, no web UI.

> **Status: work in progress.** Only time parsing is implemented so far. The
> command-line interface, waiting, ringing, snooze and dismiss are planned and
> do not work yet.

## Requirements

- Python 3.10 or later
- Windows, macOS or Linux (beeping uses `winsound` on Windows and the terminal
  bell elsewhere)

## Planned usage

```
python alarm.py 07:30 [-m "Stand-up"] [--snooze SECONDS] [--timeout SECONDS]
```

| Option | Default | Meaning |
|---|---|---|
| `HH:MM` | required | Alarm time in 24-hour format, `00:00`–`23:59` |
| `-m` | none | Message shown when the alarm rings |
| `--snooze` | `15` | Snooze length in seconds |
| `--timeout` | `600` | Stop ringing after this many seconds with no response |

While the alarm rings, type a key and press Enter:

- `s`: snooze (rings again after the snooze length)
- `d`: dismiss and exit
- `Ctrl+C`: quit at any time

## How times are interpreted

- The format is strictly `HH:MM` in 24-hour time. Spaces around the time are
  ignored. `7:30`, `24:00`, `12:60`, `07:30:00` and `7:30pm` are rejected.
- If the time today is now or has already passed, the alarm is set for
  tomorrow. Example: `00:00` entered at 23:59 rings one minute later.
- Rollover across month ends, year ends and leap days is handled.

## Known limitations

- **One alarm at a time**, and it only rings once (no repeating alarms).
- **The terminal must stay open.** The alarm runs in the foreground and is
  not saved anywhere.
- **It cannot wake a sleeping laptop.** If the computer is asleep at alarm
  time, the alarm rings as soon as it wakes up (planned).
- Snooze and dismiss need Enter after the key.

## Running the tests

```
python -m unittest test_alarm -v
```

The tests pass the current time in as a parameter, so they never depend on
the real clock and finish instantly.

## Project layout

| File | Contents |
|---|---|
| `alarm.py` | The alarm module. Currently `parse_hhmm`, `next_occurrence` and `parse_alarm_time`. |
| `test_alarm.py` | Unit tests (`unittest`) |
| `README.md` | This file |

## Roadmap

- [x] Parse `HH:MM` and work out the next time the alarm should ring
- [ ] Wait loop that checks the real clock every second, so the alarm still
      rings after the laptop wakes from sleep
- [ ] Ringing with snooze and dismiss via keyboard input
- [ ] Command-line interface (`argparse`) with exit codes

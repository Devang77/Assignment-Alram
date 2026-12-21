"""CLI alarm clock (standard library only).

Usage:
    python alarm.py HH:MM [-m MESSAGE] [--snooze SECONDS] [--timeout SECONDS]

While ringing: type 's' + Enter to snooze, 'd' + Enter to dismiss.
Ctrl+C cancels at any time.

Note: Python cannot wake a sleeping laptop. If the machine is asleep at the
alarm time, the alarm rings as soon as it resumes and reports how late it is.
"""

import argparse
import queue
import re
import sys
import threading
import time
from datetime import datetime, timedelta

DEFAULT_SNOOZE_SECONDS = 15
DEFAULT_TIMEOUT_SECONDS = 600
LATE_WARNING = timedelta(minutes=1)

_HHMM = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])")


def parse_hhmm(text):
    """Parse a strict 24-hour 'HH:MM' string into (hour, minute).

    Surrounding whitespace is ignored. Raises ValueError for anything else,
    e.g. '7:30', '24:00', '12:60', '07:30:00'.
    """
    if not isinstance(text, str):
        raise ValueError(f"expected a string, got {type(text).__name__}")
    match = _HHMM.fullmatch(text.strip())
    if not match:
        raise ValueError(f"invalid time {text!r}: use 24-hour HH:MM, 00:00-23:59")
    return int(match.group(1)), int(match.group(2))


def next_occurrence(hour, minute, now):
    """Return the next datetime strictly after `now` at hour:minute.

    If that time today is at or before `now`, the alarm is for tomorrow.
    Uses timedelta so month/year ends and leap days roll over correctly.
    """
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def parse_alarm_time(text, now: datetime):
    """Parse 'HH:MM' and return the next datetime it refers to after `now`."""
    hour, minute = parse_hhmm(text)
    return next_occurrence(hour, minute, now)


def format_duration(delta):
    """Format a timedelta as 'Hh MMm SSs' (negative values clamp to zero)."""
    total = max(0, int(delta.total_seconds()))
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}h {minutes:02d}m {seconds:02d}s"


def beep():
    """Make a sound: winsound on Windows, terminal bell elsewhere."""
    try:
        import winsound
        winsound.Beep(1000, 400)
    except (ImportError, RuntimeError):
        print("\a", end="", flush=True)


def wait_until(target, now_fn=datetime.now, sleep_fn=time.sleep, poll=1.0):
    """Block until the wall clock reaches `target`; return how late we are.

    Sleeps in short steps and re-reads the wall clock each time, so laptop
    sleep/resume and clock changes are noticed within one poll interval.
    """
    while True:
        now = now_fn()
        if now >= target:
            return now - target
        sleep_fn(min(poll, (target - now).total_seconds()))


def drain(keys):
    """Discard anything already typed, so stray keys can't dismiss instantly."""
    while True:
        try:
            keys.get_nowait()
        except queue.Empty:
            return


def ring(message, keys, now_fn=datetime.now, sleep_fn=time.sleep, beep_fn=beep,
         timeout=DEFAULT_TIMEOUT_SECONDS, interval=1.0):
    """Beep until the user snoozes/dismisses or `timeout` seconds pass.

    Returns 'snooze', 'dismiss' or 'timeout'.
    """
    drain(keys)
    print(f"\n*** {message} ***   s + Enter = snooze, d + Enter = dismiss", flush=True)
    start = now_fn()
    while True:
        try:
            line = keys.get_nowait()
        except queue.Empty:
            line = None
        if line is not None:
            command = line.strip().lower()
            if command == "s":
                return "snooze"
            if command == "d":
                return "dismiss"
            print("Type s or d, then Enter.", flush=True)
            continue
        if (now_fn() - start).total_seconds() >= timeout:
            return "timeout"
        beep_fn()
        sleep_fn(interval)


def start_input_thread(stream=None):
    """Read lines from `stream` (default stdin) into a queue on a daemon thread."""
    stream = stream if stream is not None else sys.stdin
    keys = queue.Queue()

    def reader():
        while True:
            line = stream.readline()
            if not line:
                return
            keys.put(line)

    threading.Thread(target=reader, daemon=True).start()
    return keys


def _positive_seconds(text):
    value = float(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return value


def main(argv=None, now_fn=datetime.now, sleep_fn=time.sleep, beep_fn=beep, keys=None):
    parser = argparse.ArgumentParser(description="One-shot CLI alarm clock.")
    parser.add_argument("time", help="alarm time, 24-hour HH:MM (e.g. 07:30)")
    parser.add_argument("-m", "--message", default="ALARM", help="text shown when ringing")
    parser.add_argument("--snooze", type=_positive_seconds, default=DEFAULT_SNOOZE_SECONDS,
                        help=f"snooze length in seconds (default {DEFAULT_SNOOZE_SECONDS})")
    parser.add_argument("--timeout", type=_positive_seconds, default=DEFAULT_TIMEOUT_SECONDS,
                        help=f"stop ringing after this many seconds with no response "
                             f"(default {DEFAULT_TIMEOUT_SECONDS})")
    args = parser.parse_args(argv)

    try:
        target = parse_alarm_time(args.time, now_fn())
    except ValueError as exc:
        parser.error(str(exc))  # exits with code 2

    if keys is None:
        keys = start_input_thread()

    try:
        while True:
            print(f"Alarm set for {target:%Y-%m-%d %H:%M:%S} "
                  f"(in {format_duration(target - now_fn())}). Ctrl+C to cancel.", flush=True)
            late = wait_until(target, now_fn, sleep_fn)
            if late > LATE_WARNING:
                print(f"(late by {format_duration(late)} - was the system asleep?)", flush=True)
            result = ring(args.message, keys, now_fn, sleep_fn, beep_fn, args.timeout)
            if result == "snooze":
                target = now_fn() + timedelta(seconds=args.snooze)
                print(f"Snoozed for {args.snooze:g}s.", flush=True)
                continue
            if result == "dismiss":
                print("Dismissed.")
            else:
                print("Alarm missed (no response).")
            return 0
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 130


if __name__ == "__main__":
    sys.exit(main())

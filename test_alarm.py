import contextlib
import io
import queue
import unittest
from datetime import datetime, timedelta

from alarm import (main, next_occurrence, parse_alarm_time, parse_hhmm, ring,
                   start_input_thread, wait_until)


class ParseHHMMTests(unittest.TestCase):
    def test_valid(self):
        cases = {
            "00:00": (0, 0),
            "23:59": (23, 59),
            "07:05": (7, 5),
            "12:00": (12, 0),
            "19:30": (19, 30),
            "  08:15 \n": (8, 15),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_hhmm(text), expected)

    def test_invalid(self):
        bad = [
            "", "   ", "24:00", "12:60", "7:30", "07:3", "07:30:00",
            "-1:00", "ab:cd", "0730", "07-30", "07: 30", "\uff10\uff17:\uff13\uff10",
            "07:30pm", "99:99", "1\u0665:30", "07:3\u0660",
        ]
        for text in bad:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_hhmm(text)

    def test_non_string(self):
        for value in (None, 730, (7, 30)):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_hhmm(value)


class NextOccurrenceTests(unittest.TestCase):
    def test_later_today(self):
        now = datetime(2026, 12, 21, 9, 0)
        self.assertEqual(next_occurrence(10, 0, now), datetime(2026, 12, 21, 10, 0))

    def test_earlier_means_tomorrow(self):
        now = datetime(2026, 12, 21, 9, 0)
        self.assertEqual(next_occurrence(8, 0, now), datetime(2026, 12, 22, 8, 0))

    def test_same_minute_means_tomorrow(self):
        for now in (datetime(2026, 12, 21, 9, 0, 0),
                    datetime(2026, 12, 21, 9, 0, 30)):
            with self.subTest(now=now):
                self.assertEqual(next_occurrence(9, 0, now),
                                 datetime(2026, 12, 22, 9, 0))

    def test_next_minute_seconds_away(self):
        now = datetime(2026, 12, 21, 9, 0, 59, 999999)
        self.assertEqual(next_occurrence(9, 1, now), datetime(2026, 12, 21, 9, 1))

    def test_result_has_no_seconds(self):
        now = datetime(2026, 12, 21, 9, 12, 34, 567890)
        target = next_occurrence(10, 0, now)
        self.assertEqual((target.second, target.microsecond), (0, 0))
        self.assertGreater(target, now)


class MidnightTests(unittest.TestCase):
    def test_midnight_from_just_before(self):
        now = datetime(2026, 12, 21, 23, 59)
        self.assertEqual(next_occurrence(0, 0, now), datetime(2026, 12, 22, 0, 0))

    def test_midnight_from_exactly_midnight(self):
        now = datetime(2026, 12, 22, 0, 0)
        self.assertEqual(next_occurrence(0, 0, now), datetime(2026, 12, 23, 0, 0))

    def test_late_evening_set_just_after_midnight(self):
        now = datetime(2026, 12, 22, 0, 0, 1)
        self.assertEqual(next_occurrence(23, 59, now), datetime(2026, 12, 22, 23, 59))

    def test_year_end(self):
        now = datetime(2026, 12, 31, 23, 30)
        self.assertEqual(next_occurrence(0, 15, now), datetime(2027, 1, 1, 0, 15))

    def test_month_end(self):
        now = datetime(2026, 4, 30, 22, 0)
        self.assertEqual(next_occurrence(6, 0, now), datetime(2026, 5, 1, 6, 0))

    def test_leap_day(self):
        now = datetime(2028, 2, 28, 23, 0)
        self.assertEqual(next_occurrence(7, 0, now), datetime(2028, 2, 29, 7, 0))

    def test_non_leap_year_feb(self):
        now = datetime(2027, 2, 28, 23, 0)
        self.assertEqual(next_occurrence(7, 0, now), datetime(2027, 3, 1, 7, 0))


class ParseAlarmTimeTests(unittest.TestCase):
    def test_combines_parse_and_rollover(self):
        now = datetime(2026, 12, 21, 23, 59, 50)
        self.assertEqual(parse_alarm_time("00:00", now), datetime(2026, 12, 22, 0, 0))

    def test_invalid_propagates(self):
        with self.assertRaises(ValueError):
            parse_alarm_time("24:00", datetime(2026, 12, 21, 9, 0))


class FakeClock:
    """Wall clock whose sleep() advances time instantly. `jumps` maps the
    Nth sleep call (0-based) to an extra timedelta, simulating laptop sleep
    or clock changes."""

    def __init__(self, start, jumps=None):
        self.t = start
        self.calls = 0
        self.jumps = jumps or {}

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += timedelta(seconds=seconds) + self.jumps.get(self.calls, timedelta())
        self.calls += 1


class ScriptedBeeper:
    """Records when each beep happens; after the Nth beep, types script[N]."""

    def __init__(self, clock, keys, script):
        self.clock, self.keys, self.script = clock, keys, list(script)
        self.times = []

    def __call__(self):
        self.times.append(self.clock.now())
        if self.script:
            line = self.script.pop(0)
            if line is not None:
                self.keys.put(line)


def quiet():
    stack = contextlib.ExitStack()
    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
    stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
    return stack


class WaitUntilTests(unittest.TestCase):
    def test_returns_exactly_at_target_never_early(self):
        clock = FakeClock(datetime(2026, 12, 21, 9, 0, 0, 500000))
        target = datetime(2026, 12, 21, 9, 0, 10)
        late = wait_until(target, clock.now, clock.sleep)
        self.assertEqual(clock.now(), target)
        self.assertEqual(late, timedelta(0))

    def test_already_past_returns_immediately(self):
        clock = FakeClock(datetime(2026, 12, 21, 9, 0, 5))
        late = wait_until(datetime(2026, 12, 21, 9, 0), clock.now, clock.sleep)
        self.assertEqual(clock.calls, 0)
        self.assertEqual(late, timedelta(seconds=5))

    def test_laptop_sleep_rings_on_resume_and_reports_lateness(self):
        # Second sleep call "suspends" the laptop for 2 hours.
        clock = FakeClock(datetime(2026, 12, 21, 9, 0), jumps={1: timedelta(hours=2)})
        target = datetime(2026, 12, 21, 9, 30)
        late = wait_until(target, clock.now, clock.sleep)
        self.assertEqual(clock.calls, 2)
        self.assertGreater(late, timedelta(hours=1, minutes=29))

    def test_clock_jumps_backward_keeps_waiting(self):
        clock = FakeClock(datetime(2026, 12, 21, 9, 0), jumps={0: timedelta(hours=-1)})
        target = datetime(2026, 12, 21, 9, 0, 30)
        late = wait_until(target, clock.now, clock.sleep)
        self.assertEqual(clock.now(), target)
        self.assertEqual(late, timedelta(0))

    def test_wait_across_midnight(self):
        clock = FakeClock(datetime(2026, 12, 31, 23, 59, 58))
        target = datetime(2027, 1, 1, 0, 0)
        wait_until(target, clock.now, clock.sleep)
        self.assertEqual(clock.now(), target)


class RingTests(unittest.TestCase):
    def run_ring(self, script, prefill=(), timeout=600):
        clock = FakeClock(datetime(2026, 12, 21, 9, 0))
        keys = queue.Queue()
        for line in prefill:
            keys.put(line)
        beeper = ScriptedBeeper(clock, keys, script)
        with quiet():
            result = ring("Wake up", keys, clock.now, clock.sleep, beeper, timeout=timeout)
        return result, beeper

    def test_snooze(self):
        self.assertEqual(self.run_ring(["s\n"])[0], "snooze")

    def test_dismiss(self):
        self.assertEqual(self.run_ring(["d\n"])[0], "dismiss")

    def test_case_and_whitespace_ignored(self):
        self.assertEqual(self.run_ring(["  S \n"])[0], "snooze")
        self.assertEqual(self.run_ring(["D\r\n"])[0], "dismiss")

    def test_junk_ignored_until_valid_key(self):
        result, beeper = self.run_ring(["x\n", "\n", "snooze\n", "d\n"])
        self.assertEqual(result, "dismiss")
        self.assertEqual(len(beeper.times), 4)

    def test_keeps_ringing_without_input_then_times_out(self):
        result, beeper = self.run_ring([], timeout=10)
        self.assertEqual(result, "timeout")
        self.assertEqual(len(beeper.times), 10)

    def test_keys_typed_before_ringing_are_discarded(self):
        result, beeper = self.run_ring([None, None, "s\n"], prefill=["d\n"])
        self.assertEqual(result, "snooze")
        self.assertEqual(len(beeper.times), 3)


class InputThreadTests(unittest.TestCase):
    def test_lines_arrive_in_queue(self):
        keys = start_input_thread(io.StringIO("s\nd\n"))
        self.assertEqual(keys.get(timeout=2), "s\n")
        self.assertEqual(keys.get(timeout=2), "d\n")


class MainTests(unittest.TestCase):
    def test_snooze_then_dismiss_across_midnight_and_year_end(self):
        clock = FakeClock(datetime(2026, 12, 31, 23, 59, 50))
        keys = queue.Queue()
        beeper = ScriptedBeeper(clock, keys, ["s\n", "d\n"])
        with quiet():
            code = main(["00:00"], clock.now, clock.sleep, beeper, keys)
        self.assertEqual(code, 0)
        # First ring at midnight; 's' read 1s later; snooze 15s -> 00:00:16.
        self.assertEqual(beeper.times, [datetime(2027, 1, 1, 0, 0, 0),
                                        datetime(2027, 1, 1, 0, 0, 16)])

    def test_custom_snooze_length(self):
        clock = FakeClock(datetime(2026, 12, 21, 9, 0, 50))
        keys = queue.Queue()
        beeper = ScriptedBeeper(clock, keys, ["s\n", "d\n"])
        with quiet():
            main(["09:01", "--snooze", "60"], clock.now, clock.sleep, beeper, keys)
        self.assertEqual(beeper.times[1] - beeper.times[0], timedelta(seconds=61))

    def test_timeout_returns_zero(self):
        clock = FakeClock(datetime(2026, 12, 21, 9, 0, 55))
        with quiet():
            code = main(["09:01", "--timeout", "5"], clock.now, clock.sleep,
                        lambda: None, queue.Queue())
        self.assertEqual(code, 0)

    def test_invalid_time_exits_2(self):
        for bad in (["24:00"], ["7:30"], ["09:00", "--snooze", "0"], []):
            with self.subTest(argv=bad), quiet():
                with self.assertRaises(SystemExit) as cm:
                    main(bad, keys=queue.Queue())
                self.assertEqual(cm.exception.code, 2)

    def test_ctrl_c_returns_130(self):
        def interrupted(_seconds):
            raise KeyboardInterrupt
        clock = FakeClock(datetime(2026, 12, 21, 9, 0))
        with quiet():
            code = main(["10:00"], clock.now, interrupted, lambda: None, queue.Queue())
        self.assertEqual(code, 130)


if __name__ == "__main__":
    unittest.main()

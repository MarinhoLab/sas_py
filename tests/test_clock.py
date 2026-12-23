# Copyright (c) 2012-2026 Murilo Marques Marinho
#
#    This file is part of sas_py.
#
#    sas_py is free software: you can redistribute it and/or modify
#    it under the terms of the GNU Lesser General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    sas_py is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU Lesser General Public License for more details.
#
#    You should have received a copy of the GNU Lesser General Public License
#    along with sas_py.  If not, see <https://www.gnu.org/licenses/>.

"""Tests for the Clock: sampling times, sleeps, statistics, and that sleeping releases the GIL."""
import threading
import time

import pytest

from marinholab.sas.core import Clock, ShutdownSignaler, Statistics


def _ticks_during(blocking_call):
    """Count how often a second Python thread runs while blocking_call executes."""
    ticks = 0
    stop = threading.Event()

    def ticker():
        nonlocal ticks
        while not stop.is_set():
            ticks += 1
            time.sleep(0.001)

    t = threading.Thread(target=ticker, daemon=True)
    t.start()
    time.sleep(0.005)
    start = ticks
    try:
        blocking_call()
        return ticks - start
    finally:
        stop.set()
        t.join()


def test_blocking_sleep_releases_gil():
    clock = Clock(0.01)
    clock.init()
    assert _ticks_during(lambda: clock.blocking_sleep_seconds(0.3)) > 3


def test_update_and_sleep_releases_gil():
    clock = Clock(0.3)
    clock.init()
    clock.update_and_sleep()
    assert _ticks_during(clock.update_and_sleep) > 3


def test_safe_sleep_releases_gil_and_honors_shutdown():
    clock = Clock(0.01)
    clock.init()
    signaler = ShutdownSignaler()
    assert signaler.should_shutdown() is False
    assert _ticks_during(lambda: clock.safe_sleep_seconds(0.3, signaler)) > 3

    signaler.shutdown()
    assert signaler.should_shutdown() is True
    start = time.monotonic()
    clock.safe_sleep_seconds(5.0, signaler)
    assert time.monotonic() - start < 2.5


@pytest.mark.parametrize("seconds", [0.0005, 0.1, 2.5, 60.0])
def test_sampling_time(seconds):
    # The ones over 2.147 s used to overflow a 32-bit integer of nanoseconds.
    assert Clock(seconds).get_desired_thread_sampling_time_sec() == pytest.approx(seconds, abs=1e-9)


@pytest.mark.parametrize(
    "sleep",
    [
        lambda clock, seconds: clock.blocking_sleep_seconds(seconds),
        lambda clock, seconds: clock.safe_sleep_seconds(seconds, ShutdownSignaler()),
    ],
    ids=["blocking", "safe"],
)
def test_sleep_is_never_too_short(sleep):
    # 0.3 / 0.1 is slightly less than 3, and used to be rounded down to 2 sampling times.
    clock = Clock(0.1)
    clock.init()
    start = time.perf_counter()
    sleep(clock, 0.3)
    assert 0.295 <= time.perf_counter() - start < 2.0


def test_safe_sleep_needs_a_signaler():
    clock = Clock(0.01)
    clock.init()
    with pytest.raises(TypeError):
        clock.safe_sleep_seconds(0.1, None)  # pyright: ignore[reportArgumentType]


def test_times_and_statistics():
    clock = Clock(0.1)
    clock.init()
    clock.update_and_sleep()
    time.sleep(0.03)
    clock.update_and_sleep()

    computational = clock.get_time(Clock.TimeType.Computational)
    idle = clock.get_time(Clock.TimeType.Idle)
    assert computational >= 0.03
    assert idle != computational
    assert clock.get_time(Clock.TimeType.EffectiveSampling) == pytest.approx(computational + idle)
    assert clock.get_elapsed_time_sec() >= computational
    assert clock.get_desired_thread_sampling_time_sec() == 0.1
    assert 0 < clock.get_statistics(Statistics.Mean, Clock.TimeType.Computational) < computational


def test_statistics_can_be_turned_off():
    clock = Clock(0.01, enable_statistics=False)
    clock.init()
    clock.update_and_sleep()
    with pytest.raises(RuntimeError):
        clock.get_statistics(Statistics.Mean, Clock.TimeType.Idle)

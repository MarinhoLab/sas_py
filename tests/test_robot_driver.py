# Copyright (c) 2026 Murilo Marques Marinho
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

import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from marinholab.sas.core import RobotDriver, ShutdownSignaler

POSITIONS = np.array([0.1, -0.2, 0.3])
LIMITS = (np.array([-1.0, -2.0, -3.0]), np.array([1.0, 2.0, 3.0]))

# The arguments of each method, and what the overrides below return.
REQUIRED_METHODS = {
    "connect": ((), None),
    "disconnect": ((), None),
    "initialize": ((), None),
    "deinitialize": ((), None),
    "get_joint_positions": ((), POSITIONS),
    "set_target_joint_positions": ((POSITIONS,), None),
}
OPTIONAL_METHODS = {
    "get_joint_velocities": ((), 2 * POSITIONS),
    "set_target_joint_velocities": ((2 * POSITIONS,), None),
    "get_joint_torques": ((), 3 * POSITIONS),
    "set_target_joint_torques": ((3 * POSITIONS,), None),
}
METHODS = {
    **REQUIRED_METHODS,
    **OPTIONAL_METHODS,
    "get_joint_limits": ((), LIMITS),
    "set_joint_limits": ((LIMITS,), None),
}


def call_from_cpp(driver, name, *args):
    """Call the method as C++ does: the one of the base class is a C++ function that calls the virtual method."""
    return getattr(RobotDriver, name)(driver, *args)


@pytest.mark.parametrize("name", METHODS)
def test_cpp_calls_the_python_method(name):
    args, result = METHODS[name]
    calls = []

    def method(self, *args):
        calls.append(args)
        return result

    driver = type("Driver", (RobotDriver,), {name: method})(ShutdownSignaler())
    np.testing.assert_equal(call_from_cpp(driver, name, *args), result)
    np.testing.assert_equal(calls, [args])


@pytest.mark.parametrize("name", REQUIRED_METHODS)
def test_required_methods_have_no_default(name):
    with pytest.raises(RuntimeError, match="pure virtual"):
        call_from_cpp(RobotDriver(ShutdownSignaler()), name, *METHODS[name][0])


@pytest.mark.parametrize("name", OPTIONAL_METHODS)
def test_optional_methods_say_that_they_are_not_implemented(name):
    with pytest.raises(RuntimeError, match="Not implemented"):
        call_from_cpp(RobotDriver(ShutdownSignaler()), name, *METHODS[name][0])


def test_override_can_use_the_method_of_the_base_class():
    class Driver(RobotDriver):
        def set_joint_limits(self, joint_limits):
            super().set_joint_limits((joint_limits[0] / 2, joint_limits[1] / 2))

    driver = Driver(ShutdownSignaler())
    call_from_cpp(driver, "set_joint_limits", LIMITS)
    np.testing.assert_equal(driver.get_joint_limits(), (LIMITS[0] / 2, LIMITS[1] / 2))


def test_exceptions_of_overrides_arrive_unchanged():
    class Driver(RobotDriver):
        def connect(self):
            raise ConnectionError("The robot is off.")

    with pytest.raises(ConnectionError, match="The robot is off."):
        call_from_cpp(Driver(ShutdownSignaler()), "connect")


def test_positions_have_to_be_a_vector():
    class Driver(RobotDriver):
        def get_joint_positions(self):  # pyright: ignore[reportIncompatibleMethodOverride]
            return None

    with pytest.raises(RuntimeError, match="cast"):
        call_from_cpp(Driver(ShutdownSignaler()), "get_joint_positions")


def test_driver_needs_a_signaler():
    with pytest.raises(TypeError):
        RobotDriver(None)  # pyright: ignore[reportArgumentType]


def wait_for_alarm(driver, timeout=10.0):
    """Return the message of the watchdog's exception. It is empty if there is no alarm."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            driver.check_for_watchdog_exceptions()
        except RuntimeError as e:
            return str(e)
        time.sleep(0.01)
    return ""


def test_watchdog_needs_a_signal_in_every_period():
    driver = RobotDriver(ShutdownSignaler())
    driver.watchdog_set_maximum_acceptable_delay(1.0)
    driver.watchdog_trigger(datetime.now(), datetime.now(), True)
    driver.watchdog_start(timedelta(seconds=1))

    end = time.monotonic() + 1.5
    while time.monotonic() < end:
        driver.watchdog_trigger(datetime.now(), datetime.now(), True)
        driver.check_for_watchdog_exceptions()
        time.sleep(0.02)

    assert "signal was lost" in wait_for_alarm(driver)


def test_watchdog_waits_one_period_for_the_first_signal():
    driver = RobotDriver(ShutdownSignaler())
    driver.watchdog_start(timedelta(seconds=2))

    end = time.monotonic() + 0.5
    while time.monotonic() < end:
        driver.check_for_watchdog_exceptions()
        time.sleep(0.02)

    assert "signal was lost" in wait_for_alarm(driver)


@pytest.mark.parametrize("hours", [-11, 0, 5, 14])
def test_watchdog_uses_the_time_zone(hours):
    driver = RobotDriver(ShutdownSignaler())
    driver.watchdog_set_maximum_acceptable_delay(1.0)
    now = datetime.now(timezone(timedelta(hours=hours)))
    driver.watchdog_trigger(now, datetime.now(), True)
    driver.watchdog_start(timedelta(seconds=1))
    time.sleep(0.5)
    driver.check_for_watchdog_exceptions()
    assert "signal was lost" in wait_for_alarm(driver, timeout=4.0)


def test_watchdog_needs_a_datetime():
    driver = RobotDriver(ShutdownSignaler())
    for time_points in ((time.time(), datetime.now()), (datetime.now(), None)):
        with pytest.raises(TypeError, match="datetime"):
            driver.watchdog_trigger(*time_points, True)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    "delay, status, message",
    [(timedelta(seconds=10), True, "delayed"), (timedelta(0), False, "status is false")],
)
def test_watchdog_alarm(delay, status, message):
    driver = RobotDriver(ShutdownSignaler())
    driver.watchdog_set_maximum_acceptable_delay(1.0)
    now = datetime.now()
    driver.watchdog_trigger(now - delay, now, status)
    driver.watchdog_start(timedelta(seconds=5))
    assert message in wait_for_alarm(driver, timeout=4.0)

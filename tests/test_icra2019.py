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

import numpy as np
import pytest
from dqrobotics import DQ, E_, Ad, cross, j_, k_, rotation, translation
from dqrobotics.utils import DQ_Geometry

from marinholab.sas.core import ActuationType, SerialManipulatorSimulatorFriendly

# There are not wheels of qpOASES for every platform.
pytest.importorskip("marinholab.solvers.qpoases")

from marinholab.sas.core.papers.icra2019 import Controller  # noqa: E402
from marinholab.sas.core.papers.icra2019._debug import normalize_verbose  # noqa: E402

PERIOD = 0.01
GAIN = 10.0
RADIUS = 0.005
TOOL = 6
Q = np.array([0.1, 0.4, -0.2, 0.9, 0.3, 0.7, 0.0])


@pytest.fixture
def arm():
    """An arm with seven joints and a tool of 0.4 m along the z-axis of the last one."""
    rz, ry = ActuationType.RZ, ActuationType.RY
    links = [1 + 0.5 * E_ * length * k_ for length in (0.2, 0.2, 0.2, 0.2, 0.2, 0.1, 0.4)]
    return SerialManipulatorSimulatorFriendly([DQ([1])] * 7, links, [rz, ry, rz, ry, rz, ry, rz])


def controller(arm, rcm_constraints=None, alpha=0.999, damping=0.01, **kwargs):
    return Controller(arm, GAIN, damping, alpha, rcm_constraints, **kwargs)


def move(controller, xd, steps):
    """Yield the joint positions of each step of the simulated robot."""
    q = Q
    for _ in range(steps):
        q = q + controller.compute_setpoint_control_signal(q, xd) * PERIOD
        yield q


def tool_line(arm, q):
    x = arm.fkm(q, TOOL)
    direction = Ad(rotation(x), k_)
    return direction + E_ * cross(translation(x), direction)


def distance_to_tool(arm, q, point):
    return np.sqrt(DQ_Geometry.point_to_line_squared_distance(point, tool_line(arm, q)))


def point_on_tool(arm, behind_the_tip):
    x = arm.fkm(Q)
    return translation(x) - behind_the_tip * Ad(rotation(x), k_)


def moved(x, offset):
    return (1 + 0.5 * E_ * offset) * x


def last_error(controller):
    error = controller.get_last_error()
    assert error is not None
    return error


def position_error(arm, q, xd):
    return np.linalg.norm((translation(arm.fkm(q)) - translation(xd)).vec4())


def test_reaches_the_target(arm):
    xd = arm.fkm(Q + 0.3)
    c = controller(arm)
    assert c.get_last_error() is None
    with pytest.raises(AssertionError):
        c.get_last_robot_pose()

    *_, before, q = move(c, xd, 1000)

    assert position_error(arm, q, xd) < 1e-3
    np.testing.assert_allclose((rotation(arm.fkm(q)) - rotation(xd)).vec4(), np.zeros(4), atol=1e-2)
    # The results of the last step are the ones for the positions that it got.
    assert c.get_last_robot_pose() == arm.fkm(before)
    rotation_error, translation_error = last_error(c)
    np.testing.assert_allclose(translation_error, (translation(arm.fkm(before)) - translation(xd)).vec4(), atol=1e-12)
    assert np.linalg.norm(rotation_error) < 1e-2


def test_joint_limits(arm):
    arm.set_lower_q_limit(Q - 0.1)
    arm.set_upper_q_limit(Q + 0.1)
    path = np.array(list(move(controller(arm), arm.fkm(Q + 0.3), 1000)))
    assert np.all(path >= Q - 0.1 - 1e-6)
    assert np.all(path <= Q + 0.1 + 1e-6)
    assert np.max(np.abs(path[-1] - Q)) == pytest.approx(0.1, abs=1e-3), "The target has to need more than the limits."


def test_errors_decay_with_the_gain(arm):
    c = controller(arm, alpha=0.5, damping=0.001)
    steps = move(c, arm.fkm(Q + 0.2), 11)
    next(steps)
    first = last_error(c)
    for _ in steps:
        pass
    ratios = np.linalg.norm(last_error(c), axis=1) / np.linalg.norm(first, axis=1)
    np.testing.assert_allclose(ratios, (1 - GAIN * PERIOD) ** 10, rtol=0.05)


def test_tool_stays_at_the_remote_center(arm):
    point = point_on_tool(arm, 0.2)
    xd = moved(arm.fkm(Q), 0.05 * j_)

    free = [distance_to_tool(arm, q, point) for q in move(controller(arm), xd, 1000)]
    assert max(free) > 5 * RADIUS, "The target has to need more than the radius."

    path = list(move(controller(arm, [(point, RADIUS, TOOL)]), xd, 1000))
    distances = [distance_to_tool(arm, q, point) for q in path]
    assert max(distances) < RADIUS + 1e-4
    assert distances[-1] == pytest.approx(RADIUS, abs=1e-4), "It may use the whole radius."
    assert position_error(arm, path[-1], xd) < 1e-3


def test_tool_returns_to_the_remote_center(arm):
    x = arm.fkm(Q)
    point = point_on_tool(arm, 0.2) + 2 * RADIUS * Ad(rotation(x), j_)
    path = list(move(controller(arm, [(point, RADIUS, TOOL)]), x, 1000))
    assert distance_to_tool(arm, path[0], point) > 1.5 * RADIUS
    assert distance_to_tool(arm, path[-1], point) == pytest.approx(RADIUS, abs=1e-4)


def test_both_signs_of_the_target_are_the_same_pose(arm):
    xd = arm.fkm(Q + 0.3)
    c = controller(arm, alpha=0.5)
    signal = c.compute_setpoint_control_signal(Q, xd)
    assert np.linalg.norm(signal) > 0.1
    np.testing.assert_allclose(c.compute_setpoint_control_signal(Q, -1 * xd), signal, atol=1e-8)


def test_damping_can_be_a_matrix(arm):
    xd = arm.fkm(Q + 0.3)
    c = controller(arm)
    signal = c.compute_setpoint_control_signal(Q, xd)
    c.damping = 0.01**2 * np.eye(7)
    np.testing.assert_allclose(c.compute_setpoint_control_signal(Q, xd), signal, atol=1e-8)


def test_target_has_to_be_a_pose(arm):
    with pytest.raises(Exception, match="unit"):
        controller(arm).compute_setpoint_control_signal(Q, 2 * arm.fkm(Q))


def test_debug_output(arm, capsys):
    x = arm.fkm(Q)
    beside_the_tool = point_on_tool(arm, 0.2) + 0.006 * Ad(rotation(x), j_)
    constraints = [(point_on_tool(arm, 0.2), RADIUS, TOOL), (beside_the_tool, RADIUS, TOOL)]

    controller(arm, constraints).compute_setpoint_control_signal(Q, x)
    assert capsys.readouterr().out == ""

    controller(arm, constraints, verbose=True).compute_setpoint_control_signal(Q, x)
    first, second, violation = capsys.readouterr().out.splitlines()
    assert first.startswith("[rcm         #0] signed_error=+")
    assert second.startswith("[rcm         #1] signed_error=-")
    assert "VIOLATION: RCM safe radius exceeded by 0.001000 m" in violation


def test_verbose_settings():
    assert normalize_verbose(True) == {"rcm": True}
    assert normalize_verbose(False) == {"rcm": False}
    assert normalize_verbose({}) == {"rcm": False}
    assert normalize_verbose({"rcm": True}) == {"rcm": True}
    with pytest.raises(ValueError, match="other"):
        normalize_verbose({"other": True})
    with pytest.raises(TypeError):
        normalize_verbose("rcm")  # pyright: ignore[reportArgumentType]

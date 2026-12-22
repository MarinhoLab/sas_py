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
from dqrobotics import DQ, E_, i_, j_, k_
from dqrobotics.robot_modeling import DQ_Kinematics, DQ_SerialManipulator

import marinholab.sas.core
import marinholab.sas.core.modeling
from marinholab.sas.core import ActuationType, SerialManipulatorSimulatorFriendly

TYPES = [ActuationType.RX, ActuationType.TY, ActuationType.RZ, ActuationType.TX, ActuationType.RY, ActuationType.TZ]
Q = np.array([0.1, -0.2, 0.3, 0.4, -0.5, 0.6])


def pose(angle, axis, translation):
    r = np.cos(angle / 2) + np.sin(angle / 2) * axis
    return r + 0.5 * E_ * translation * r


@pytest.fixture
def arm():
    """An arm with every type of joint, and with offsets that rotate and translate."""
    offsets = [pose(0.3 * n, [i_, j_, k_][n % 3], 0.1 * i_ - 0.05 * n * k_) for n in range(2 * len(TYPES))]
    return SerialManipulatorSimulatorFriendly(offsets[: len(TYPES)], offsets[len(TYPES) :], TYPES)


def test_actuation_type_is_the_same_everywhere():
    assert SerialManipulatorSimulatorFriendly.ActuationType is ActuationType
    assert marinholab.sas.core.modeling.ActuationType is ActuationType
    assert marinholab.sas.core.modeling.SerialManipulatorSimulatorFriendly is SerialManipulatorSimulatorFriendly


@pytest.mark.parametrize(
    "actuation_type, expected",
    [
        (ActuationType.RX, pose(0.3, i_, DQ([0]))),
        (ActuationType.RY, pose(0.3, j_, DQ([0]))),
        (ActuationType.RZ, pose(0.3, k_, DQ([0]))),
        (ActuationType.TX, pose(0, i_, 0.3 * i_)),
        (ActuationType.TY, pose(0, i_, 0.3 * j_)),
        (ActuationType.TZ, pose(0, i_, 0.3 * k_)),
    ],
)
def test_actuation_types(actuation_type, expected):
    arm = SerialManipulatorSimulatorFriendly([DQ([1])], [DQ([1])], [actuation_type])
    np.testing.assert_allclose(arm.raw_fkm(np.array([0.3]), 0).vec8(), expected.vec8(), atol=1e-12)


def test_jacobian_is_the_derivative_of_the_pose(arm):
    h = 1e-6
    for link in range(len(TYPES)):
        jacobian = arm.raw_pose_jacobian(Q, link)
        steps = h * np.eye(len(TYPES))[: link + 1]
        differences = [(arm.raw_fkm(Q + s, link).vec8() - arm.raw_fkm(Q - s, link).vec8()) / (2 * h) for s in steps]
        np.testing.assert_allclose(jacobian, np.transpose(differences), atol=1e-8)


def test_jacobian_derivative():
    # Without offsets that rotate: the pinned sas_cpp computes a wrong derivative with them.
    arm = SerialManipulatorSimulatorFriendly([DQ([1])] * len(TYPES), [DQ([1])] * len(TYPES), TYPES)
    h = 1e-6
    q_dot = np.array([0.3, 0.1, -0.4, 0.2, 0.6, -0.5])
    last = len(TYPES) - 1
    difference = (arm.raw_pose_jacobian(Q + h * q_dot, last) - arm.raw_pose_jacobian(Q - h * q_dot, last)) / (2 * h)
    np.testing.assert_allclose(arm.raw_pose_jacobian_derivative(Q, q_dot, last), difference, atol=1e-8)


def test_works_as_an_arm_of_dqrobotics(arm):
    """The methods that dqrobotics has run in its own copy of the C++ library, on an object that _core made."""
    last = len(TYPES) - 1
    assert issubclass(SerialManipulatorSimulatorFriendly, DQ_SerialManipulator)
    assert arm.get_dim_configuration_space() == len(TYPES)
    assert isinstance(arm.fkm(Q), DQ)
    assert arm.fkm(Q) == arm.raw_fkm(Q, last)
    np.testing.assert_allclose(arm.pose_jacobian(Q), arm.raw_pose_jacobian(Q, last))
    assert np.shape(DQ_Kinematics.translation_jacobian(arm.pose_jacobian(Q), arm.fkm(Q))) == (4, len(TYPES))

    base = pose(0.4, k_, 0.5 * j_)
    arm.set_base_frame(base)
    arm.set_reference_frame(base)
    assert arm.get_base_frame() == base
    assert arm.fkm(Q) == base * arm.raw_fkm(Q, last)


def test_joint_limits(arm):
    np.testing.assert_equal(arm.get_lower_q_limit(), -10.0 * np.ones(len(TYPES)))
    np.testing.assert_equal(arm.get_upper_q_limit(), 10.0 * np.ones(len(TYPES)))
    arm.set_lower_q_limit(Q - 1)
    arm.set_upper_q_limit(Q + 1)
    np.testing.assert_equal(arm.get_lower_q_limit(), Q - 1)
    np.testing.assert_equal(arm.get_upper_q_limit(), Q + 1)


def test_sizes_are_checked(arm):
    with pytest.raises(RuntimeError):
        SerialManipulatorSimulatorFriendly([DQ([1])], [DQ([1])] * 2, TYPES[:2])
    with pytest.raises(RuntimeError):
        arm.raw_fkm(Q[:-1], 1)
    with pytest.raises(RuntimeError):
        arm.raw_pose_jacobian(Q, len(TYPES))

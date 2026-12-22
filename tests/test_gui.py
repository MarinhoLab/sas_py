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

import pytest

QtCore = pytest.importorskip("PyQt6.QtCore")
QtWidgets = pytest.importorskip("PyQt6.QtWidgets")

from marinholab.sas.core.gui import camera_style, common_style, touchscreen_style  # noqa: E402
from marinholab.sas.core.gui.state import set_state  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test", "-platform", "offscreen"])


@pytest.mark.parametrize(
    "style_sheet",
    [common_style.COMMON_STYLE_SHEET, camera_style.STYLE_SHEET, touchscreen_style.STYLE_SHEET],
    ids=["common", "camera", "touchscreen"],
)
def test_qt_understands_the_style_sheet(app, style_sheet):
    messages = []
    previous = QtCore.qInstallMessageHandler(lambda kind, context, message: messages.append(message))
    try:
        app.setStyleSheet(style_sheet)
        QtWidgets.QLabel("label").ensurePolished()
    finally:
        app.setStyleSheet("")
        QtCore.qInstallMessageHandler(previous)
    assert messages == []


def test_set_state_changes_the_look(app):
    app.setStyleSheet(camera_style.STYLE_SHEET)
    try:
        label = QtWidgets.QLabel("label")
        label.setObjectName("connectionLabel")
        colors = set()
        for state in ("connecting", "ready", "error"):
            set_state(label, state)
            colors.add(label.palette().color(label.foregroundRole()).name())
        assert len(colors) == 3
    finally:
        app.setStyleSheet("")

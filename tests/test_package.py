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

"""Tests of the installed package: its modules, type stubs, files and commands."""

import ast
import importlib
import importlib.metadata
import pkgutil
import re
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

import pytest

import marinholab.sas.core
from marinholab.sas.core import _core

PACKAGE = Path(marinholab.sas.core.__file__).parent
MODULES = ["marinholab.sas.core", *(m.name for m in pkgutil.walk_packages([str(PACKAGE)], "marinholab.sas.core."))]
COMMANDS = importlib.metadata.distribution("marinholab-sas-core").entry_points.select(group="console_scripts")
STUBS = {c.name: c for c in ast.parse((PACKAGE / "_core.pyi").read_text()).body if isinstance(c, ast.ClassDef)}


@pytest.mark.parametrize("name", MODULES)
def test_module_can_be_imported(name):
    if ".papers.icra2019" in name:
        pytest.importorskip("marinholab.solvers.qpoases")
    module = importlib.import_module(name)
    for public_name in getattr(module, "__all__", []):
        assert hasattr(module, public_name)


@pytest.mark.parametrize("name", STUBS)
def test_type_stubs(name):
    """The stubs have the methods and the names of the arguments that the extension module has."""
    extension_class = getattr(_core, name)
    methods = {m.name: m for m in STUBS[name].body if isinstance(m, ast.FunctionDef)}
    for method_name, method in methods.items():
        signature = getattr(extension_class, method_name).__doc__.strip().splitlines()[0]
        assert re.findall(r"[(,] ?(\w+): ", signature) == [a.arg for a in method.args.args], signature

    own = {n for n, value in vars(extension_class).items() if callable(value) and not n.startswith("_")}
    nested = {c.name for c in STUBS[name].body if isinstance(c, ast.ClassDef)}
    if not hasattr(extension_class, "__members__"):
        assert own - nested == methods.keys() - {"__init__"}


def test_files():
    from marinholab.sas.core.gui.logo import LOGO_PATH

    assert (PACKAGE / "py.typed").is_file()
    assert ElementTree.parse(LOGO_PATH).getroot().tag == "{http://www.w3.org/2000/svg}svg"


@pytest.mark.parametrize("command", COMMANDS, ids=lambda c: c.name)
def test_command(command):
    assert callable(command.load())
    # In another process, because one of the examples changes the scheduling policy.
    subprocess.run([sys.executable, "-m", command.module], check=True, timeout=60)


def test_marinholab_is_a_namespace(tmp_path):
    """marinholab and marinholab.sas have no __init__.py, or they would hide the packages of other distributions."""
    other = tmp_path / "marinholab" / "other_package"
    other.mkdir(parents=True)
    (other / "__init__.py").touch()
    program = f"import sys; sys.path.insert(0, {str(tmp_path)!r}); import marinholab.other_package, marinholab.sas.core"
    subprocess.run([sys.executable, "-c", program], check=True, timeout=60)
    assert getattr(marinholab, "__file__", None) is None
    assert getattr(marinholab.sas, "__file__", None) is None


@pytest.mark.skipif(sys.platform != "linux", reason="needs ldd")
def test_dqrobotics_is_linked_statically():
    libraries = subprocess.run(["ldd", _core.__file__], check=True, capture_output=True, text=True).stdout
    assert "libc.so" in libraries
    assert "dqrobotics" not in libraries

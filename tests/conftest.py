"""Offline core tests. HA adapter contracts use explicit doubles, not HA Core."""
import importlib.util
from pathlib import Path
import sys
import types

ROOT = Path(__file__).resolve().parents[1]
# Load the dependency-free modules without executing the HA-only __init__.
parent = types.ModuleType("custom_components")
parent.__path__ = [str(ROOT / "custom_components")]
sys.modules.setdefault("custom_components", parent)
package = types.ModuleType("custom_components.cl_modbus_studio")
package.__path__ = [str(ROOT / "custom_components" / "cl_modbus_studio")]
sys.modules[package.__name__] = package

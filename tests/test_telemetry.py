"""onnxruntime reads ORT_DISABLE_TELEMETRY once, when it is imported: it has to be set before that."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Stands in for onnxruntime and notes what it would have read at its import.
SCRIPT = """
import importlib, os, sys, types
from importlib.machinery import ModuleSpec

class Finder:
    def find_spec(self, name, path=None, target=None):
        return ModuleSpec(name, self) if name == "onnxruntime" else None
    def create_module(self, spec):
        return types.ModuleType("onnxruntime")
    def exec_module(self, module):
        module.seen = os.environ.get("ORT_DISABLE_TELEMETRY")

sys.meta_path.insert(0, Finder())
importlib.import_module(sys.argv[1])
import onnxruntime
print("seen", onnxruntime.seen)
"""


@pytest.mark.parametrize("module", ["voice.tts", "voice.stt", "voice.models"])
@pytest.mark.parametrize("chosen, seen", [(None, "1"), ("0", "0")])
def test_onnxruntime_finds_its_telemetry_switched_off(module, chosen, seen):
    env = {k: v for k, v in os.environ.items() if k != "ORT_DISABLE_TELEMETRY"}
    if chosen is not None:
        env["ORT_DISABLE_TELEMETRY"] = chosen         # somebody who sets it keeps their choice
    out = subprocess.run([sys.executable, "-c", SCRIPT, module], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert f"seen {seen}" in out.stdout, out.stderr

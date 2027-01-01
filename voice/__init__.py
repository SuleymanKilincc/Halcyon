import os

# onnxruntime, which the voice runs on, reports usage to Microsoft in its Linux and macOS packages since 1.29, and
# writes a device id to the home folder. Halcyon promises that nothing leaves the machine, so that is switched off
# here: this file runs before any voice module can import onnxruntime. Whoever sets the variable is left alone.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

"""
The last step of setup, run with the new environment's Python:

    venv\\Scripts\\python -m installer.check --cuda qwen3.5:9b

It shows what the window will run on this machine (core.profiles.resolve with typing=True, the
window's own planner, so it names the model the window loads, not the voice one), and fails when
PyTorch cannot use the card setup installed it for. A busy card at this moment only gives a warning:
the window plans again at every start.
"""

from __future__ import annotations

import argparse
import sys


def problems(expected_cuda: bool, torch_cuda: bool, model: str, installed: set[str] | None,
             chosen: str) -> tuple[list[str], list[str]]:
    """What stops the window (errors) and what is only worth saying (warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    if expected_cuda and not torch_cuda:
        errors.append("PyTorch cannot use the NVIDIA card (torch.cuda.is_available() is False); "
                      "update the graphics driver, then run install.bat again.")
    if installed is None:
        errors.append("Ollama does not answer; start it, then run install.bat again.")
    elif model not in installed:
        errors.append(f"{model} is not in Ollama; run install.bat again to download it.")
    elif chosen != model and chosen not in installed:
        # The window would not start now: it checks its model before anything else (review).
        warnings.append(f"Right now the graphics memory is too busy for {model}, and the window would "
                        f"need {chosen}, which is not downloaded. Close programs that use the graphics "
                        f"card, or run: ollama pull {chosen}")
    elif chosen != model:
        warnings.append(f"The window would start with {chosen} right now, not {model}: the graphics "
                        "memory is busy. It plans again at every start.")
    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cuda", action="store_true", help="setup installed PyTorch for an NVIDIA card")
    parser.add_argument("model", help="the language model setup downloaded")
    args = parser.parse_args(argv)

    import torch

    from core.hardware import detect
    from core.llm import installed_models
    from core.profiles import resolve
    from core.textonly import wire_name

    hardware = detect()
    installed = installed_models()
    profile = resolve(hardware, installed=installed, typing=True)
    print(hardware.summary())
    print()
    print(profile.describe())
    print(f"  sent to Ollama as: {wire_name(profile.llm_model, installed)}")
    errors, warnings = problems(args.cuda, torch.cuda.is_available(), args.model, installed, profile.llm_model)
    from installer.machine import webview2_version

    if webview2_version() is None:
        errors.append("The Microsoft Edge WebView2 Runtime is not installed, and the window is drawn "
                      "with it. Install it from https://developer.microsoft.com/microsoft-edge/webview2/")
    for line in warnings:
        print(f"\nNote: {line}")
    for line in errors:
        print(f"\nERROR: {line}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

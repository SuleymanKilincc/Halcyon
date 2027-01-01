"""
Run inside the new environment by setup: download the Whisper model and Halcyon's voice now, so the
first press of the microphone does not wait for them.

    python -m installer.speech small large-v3-turbo           # download
    python -m installer.speech small large-v3-turbo --check   # exit 0 when all are already here
"""

from __future__ import annotations

import sys


def main(argv: list[str]) -> int:
    from voice.stt import without_pyav

    without_pyav()                  # setup leaves PyAV out; faster-whisper imports it at the top
    from faster_whisper import download_model

    from voice.models import ensure_supertonic, supertonic_ready
    from voice.settings import DEFAULT

    models = [a for a in argv if not a.startswith("--")]
    if "--check" in argv:
        try:
            for model in models:
                download_model(model, local_files_only=True)
        except Exception:  # noqa: BLE001 - not in the cache, in whatever form huggingface_hub says it
            return 1
        return 0 if supertonic_ready(DEFAULT.models_dir) else 1
    for model in models:
        print(f"Whisper {model} ...", flush=True)
        download_model(model)
    ensure_supertonic(DEFAULT.models_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

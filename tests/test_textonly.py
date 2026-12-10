"""Text-only copies of models with a vision projector (core/textonly.py) and where they are used."""

from __future__ import annotations

import struct

import pytest

from core.profiles import PERFORMANCE
from core.textonly import base_name, gguf_architecture, text_name, text_only_modelfile, wire_name
from core.vram import RUNNER_GIB, reclaimable_vram_gib


def gguf(path, architecture: str):
    """The start of a GGUF file: magic, version, tensor and key counts, then general.architecture."""
    key = b"general.architecture"
    value = architecture.encode()
    path.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, 1) + struct.pack("<Q", len(key)) + key
                     + struct.pack("<IQ", 8, len(value)) + value + b"\0" * 64)
    return path


def test_the_copy_is_a_tag_of_the_same_model_and_maps_back():
    assert text_name("qwen3.5:9b") == "qwen3.5:9b-text"
    assert text_name("gemma") == "gemma:latest-text"
    for model in ("qwen3.5:9b", "qwen3.5:2b", "gemma"):
        assert base_name(text_name(model)) == model
    assert base_name("qwen3.5:9b") == "qwen3.5:9b"


def test_ollama_is_sent_the_copy_only_when_it_exists():
    assert wire_name("qwen3.5:9b", {"qwen3.5:9b", "qwen3.5:9b-text"}) == "qwen3.5:9b-text"
    assert wire_name("qwen3.5:9b", {"qwen3.5:9b"}) == "qwen3.5:9b"
    assert wire_name("qwen3.5:9b", None) == "qwen3.5:9b"         # Ollama not answering


def test_the_architecture_is_read_from_the_file_header(tmp_path):
    assert gguf_architecture(gguf(tmp_path / "model", "qwen35")) == "qwen35"
    assert gguf_architecture(gguf(tmp_path / "mmproj", "clip")) == "clip"
    (tmp_path / "other").write_bytes(b"not a gguf file")
    assert gguf_architecture(tmp_path / "other") is None
    assert gguf_architecture(tmp_path / "missing") is None


def test_only_the_projector_lines_are_dropped(tmp_path):
    model, projector = gguf(tmp_path / "model", "qwen35"), gguf(tmp_path / "mmproj", "clip")
    shown = f"FROM {model}\nFROM {projector}\nTEMPLATE {{{{ .Prompt }}}}\nRENDERER qwen3.5\nPARSER qwen3.5\n"
    assert text_only_modelfile(shown) == f"FROM {model}\nTEMPLATE {{{{ .Prompt }}}}\nRENDERER qwen3.5\nPARSER qwen3.5\n"
    assert text_only_modelfile(f"FROM {model}\nPARSER qwen3.5\n") is None      # no projector: nothing to make
    assert text_only_modelfile(f"FROM {projector}\n") is None                   # nothing would be left


def test_a_loaded_copy_counts_the_runner_memory_of_its_model():
    copy = {"models": [{"name": "qwen3.5:9b-text", "size_vram": 5 * 2**30}]}
    assert reclaimable_vram_gib(copy) == pytest.approx(5 + RUNNER_GIB["qwen3.5:9b"])


def test_the_client_sends_the_copy_but_keeps_the_plans_name(monkeypatch):
    from dataclasses import replace

    import core.llm as llm_module

    asked = []

    def installed(base_url=None):
        asked.append(base_url)
        return {PERFORMANCE.llm_model, text_name(PERFORMANCE.llm_model)}

    monkeypatch.setattr(llm_module, "installed_models", installed)
    llm = llm_module.SpeechLLM(PERFORMANCE, base_url="http://test.invalid")
    assert llm.model == PERFORMANCE.llm_model                  # the router and the planner compare this
    assert llm.ollama_model == text_name(PERFORMANCE.llm_model)
    assert llm.ollama_model == text_name(PERFORMANCE.llm_model)
    assert len(asked) == 1                                     # asked once per model

    other = replace(PERFORMANCE, llm_model="qwen3.5:2b")
    llm.reconfigure(other)
    assert llm.ollama_model == "qwen3.5:2b"                    # no copy of that one
    assert len(asked) == 2


def test_the_request_and_the_unload_name_the_copy(monkeypatch):
    import core.llm as llm_module

    sent = []

    class Client:
        def chat(self, **payload):
            sent.append(payload["model"])
            return iter(())

        def generate(self, **payload):
            sent.append(payload["model"])

    monkeypatch.setattr(llm_module, "installed_models", lambda base_url=None: {text_name(PERFORMANCE.llm_model)})
    llm = llm_module.SpeechLLM(PERFORMANCE, base_url="http://test.invalid")
    llm._client = Client()
    list(llm._raw_stream([{"role": "user", "content": "hi"}]))
    llm.unload()
    assert sent == [text_name(PERFORMANCE.llm_model)] * 2

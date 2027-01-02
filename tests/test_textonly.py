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


def blob(folder, architecture: str, value=None):
    """A GGUF file named the way Ollama names its blobs (sha256-<64 hex digits>)."""
    import hashlib

    digest = hashlib.sha256((value or architecture).encode()).hexdigest()
    return gguf(folder / f"sha256-{digest}", architecture)


def test_the_copy_is_a_tag_of_the_same_model_and_maps_back():
    assert text_name("qwen3.5:9b") == "qwen3.5:9b-text"
    assert text_name("gemma") == "gemma:latest-text"
    for model in ("qwen3.5:9b", "qwen3.5:2b", "gemma"):
        assert base_name(text_name(model)) == model
    assert base_name("qwen3.5:9b") == "qwen3.5:9b"
    assert base_name("my-text") == "my-text" and base_name("my-text:latest") == "my-text:latest"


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


def test_the_architecture_is_the_key_itself_not_its_text_in_another_value(tmp_path):
    """A value holding the words "general.architecture" came first: a byte search took it (review)."""
    path = tmp_path / "decoy"

    def entry(key: bytes, value: bytes) -> bytes:
        return struct.pack("<Q", len(key)) + key + struct.pack("<IQ", 8, len(value)) + value

    path.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, 4)
                     + entry(b"general.name", b"see general.architecture")
                     + struct.pack("<Q", 3) + b"ids" + struct.pack("<IIQ", 9, 5, 3) + struct.pack("<3i", 1, 2, 3)
                     + struct.pack("<Q", 6) + b"tokens" + struct.pack("<IIQ", 9, 8, 2)
                     + struct.pack("<Q", 1) + b"a" + struct.pack("<Q", 2) + b"bc"
                     + entry(b"general.architecture", b"clip"))
    assert gguf_architecture(path) == "clip"


def test_only_the_projector_lines_are_dropped(tmp_path):
    from core.textonly import NotInspectable

    model, projector = blob(tmp_path, "qwen35"), blob(tmp_path, "clip")
    shown = f"FROM {model}\nFROM {projector}\nTEMPLATE {{{{ .Prompt }}}}\nRENDERER qwen3.5\nPARSER qwen3.5\n"
    assert text_only_modelfile(shown) == f"FROM {model}\nTEMPLATE {{{{ .Prompt }}}}\nRENDERER qwen3.5\nPARSER qwen3.5\n"
    assert text_only_modelfile(f"FROM {model}\nPARSER qwen3.5\n") is None      # no projector: nothing to make
    assert text_only_modelfile(f"FROM {projector}\n") is None                   # nothing would be left

    # Not being able to look is not "no projector" (review), and only Ollama's own blobs are opened.
    elsewhere = gguf(tmp_path / "notes.txt", "clip")
    for line in (f"FROM {elsewhere}", f"FROM {tmp_path / ('sha256-' + '0' * 64)}"):
        with pytest.raises(NotInspectable):
            text_only_modelfile(f"FROM {model}\n{line}\n")
    (tmp_path / ("sha256-" + "1" * 64)).write_bytes(b"not a gguf file")
    with pytest.raises(NotInspectable):
        text_only_modelfile(f"FROM {model}\nFROM {tmp_path / ('sha256-' + '1' * 64)}\n")


def test_a_loaded_copy_counts_the_runner_memory_of_its_model():
    copy = {"models": [{"name": "qwen3.5:9b-text", "size_vram": 5 * 2**30}]}
    assert reclaimable_vram_gib(copy) == pytest.approx(5 + RUNNER_GIB["qwen3.5:9b"])


def no_lookups(monkeypatch):
    """Any question to Ollama about its models fails the test: the client must not ask (review)."""
    import core.llm as llm_module

    def asked(*args, **kwargs):
        raise AssertionError("the client asked Ollama for its models")

    monkeypatch.setattr(llm_module, "installed_models", asked)
    return llm_module


def test_the_client_sends_the_copy_but_keeps_the_plans_name(monkeypatch):
    from dataclasses import replace

    llm_module = no_lookups(monkeypatch)
    llm = llm_module.SpeechLLM(PERFORMANCE, base_url="http://test.invalid")
    assert llm.ollama_model == PERFORMANCE.llm_model           # no inventory: the name as given (--model, benches)

    llm.use_inventory({PERFORMANCE.llm_model, text_name(PERFORMANCE.llm_model)})
    assert llm.model == PERFORMANCE.llm_model                  # the router and the planner compare this
    assert llm.ollama_model == text_name(PERFORMANCE.llm_model)

    llm.reconfigure(replace(PERFORMANCE, llm_model="qwen3.5:2b"))
    assert llm.ollama_model == "qwen3.5:2b"                    # no copy of that one


class Client:
    """Ollama's client: records the model of each request; `missing` names answer 404."""

    def __init__(self, missing=()):
        self.sent, self.missing = [], set(missing)

    def chat(self, **payload):
        from ollama import ResponseError

        self.sent.append(payload["model"])
        model = payload["model"]

        def stream():           # like ollama's: the request fails when it is read, not when it is made
            if model in self.missing:
                raise ResponseError(f"model '{model}' not found", 404)
            yield {"message": {"content": "hi"}}
        return stream()

    def generate(self, **payload):
        self.sent.append(payload["model"])


def test_the_request_and_the_unload_name_the_copy(monkeypatch):
    llm_module = no_lookups(monkeypatch)
    llm = llm_module.SpeechLLM(PERFORMANCE, base_url="http://test.invalid")
    llm.use_inventory({text_name(PERFORMANCE.llm_model)})
    llm._client = Client()
    response = llm._raw_stream([{"role": "user", "content": "hi"}])
    assert llm._client.sent == []                              # nothing sent until the reader reads it
    assert list(response) == [{"message": {"content": "hi"}}]
    llm.unload()
    assert llm._client.sent == [text_name(PERFORMANCE.llm_model)] * 2


def test_a_copy_removed_while_the_window_is_open_falls_back_to_the_model(monkeypatch):
    llm_module = no_lookups(monkeypatch)
    copy = text_name(PERFORMANCE.llm_model)
    llm = llm_module.SpeechLLM(PERFORMANCE, base_url="http://test.invalid")
    llm.use_inventory({PERFORMANCE.llm_model, copy})
    llm._client = Client(missing={copy})
    assert list(llm._raw_stream([{"role": "user", "content": "hi"}])) == [{"message": {"content": "hi"}}]
    assert llm._client.sent == [copy, PERFORMANCE.llm_model]
    assert llm.ollama_model == PERFORMANCE.llm_model           # and every later request too

    llm._client = Client(missing={PERFORMANCE.llm_model})      # any other failure is the caller's
    from ollama import ResponseError
    with pytest.raises(ResponseError):
        list(llm._raw_stream([{"role": "user", "content": "hi"}]))
    assert llm._client.sent == [PERFORMANCE.llm_model]


def test_a_manual_model_is_sent_by_its_exact_name(monkeypatch):
    import voice.cli as cli

    seen = {}

    class Fake:
        max_tool_rounds = 0

        def use_inventory(self, installed):
            seen["installed"] = installed

        def warmup(self):
            pass

    monkeypatch.setattr(cli, "build_llm", lambda profile, tools=None: Fake())
    cli.make_llm_handler(PERFORMANCE, None, modes=False, installed={"x"}, text_copy=False)
    assert "installed" not in seen
    cli.make_llm_handler(PERFORMANCE, None, modes=False, installed={"x"})
    assert seen["installed"] == {"x"}

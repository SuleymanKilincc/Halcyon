"""
Record your own voice for `python -m bench.wake_eval --recordings`: is "Hey Halcyon" heard?

    record_voice.bat                      # or: python -m bench.record_voice
    python -m bench.record_voice --again far      # record one part anew
    python -m bench.record_voice --check          # only listen to the microphone for a moment

It shows a sentence, beeps, records until you have finished it, and goes on by itself, so nothing
has to be pressed from across the room. Ctrl+C stops; the next run goes on where it stopped.

What is kept is the plain microphone signal, silence before and after included: the benchmark then
finds the speech in it the way the voice loop does, so a call that is never noticed counts as well.
The recordings stay on this computer, in workspace/recordings, which git ignores. Nothing is sent
anywhere. To delete them, delete that folder.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import wave
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from voice.settings import SAMPLE_RATE, VAD_FRAME_SAMPLES

FOLDER = Path(__file__).resolve().parent.parent / "workspace" / "recordings"
LIST = "takes.json"
LONGEST = 9.0              # seconds for one sentence, also when music keeps the speech from ending
AFTER = 0.6                # kept after the speech ended
QUIET, LOUD = 0.01, 0.98   # peaks: too faint to be the sentence, or cut off by the microphone


@dataclass(frozen=True)
class Part:
    key: str
    title: str
    ready: str                      # what to do before it starts
    sentences: tuple[str, ...]
    called: bool
    wait: float = 0.0               # seconds to get into place
    seconds: float | None = None    # a fixed length instead of one sentence


PARTS = (
    Part("near", "Yakından", "Bilgisayarın başında, normal sesinle konuş.", (
        "Hey Halcyon.",
        "Hey Halcyon, saat kaç?",
        "Hey Halcyon, bugün hava nasıl?",
        "Hey Halcyon, notlarımı özetler misin?",
        "Hey Halcyon, masaüstümde hangi dosyalar var?",
        "Selam Halcyon, projemdeki hataları göster.",
        "Hey Halcyon, yarın alarm kurmam lazım mı?",
        "Hey Halcyon.",
    ), called=True),
    Part("far", "Uzaktan", "Başladıktan sonra 2-3 metre uzaklaş. Her bipten sonra aynı cümleyi söyle: "
         "\"Hey Halcyon, saat kaç?\"", ("Hey Halcyon, saat kaç?",) * 6, called=True, wait=8.0),
    Part("music", "Müzik açıkken", "Normal sesle dinlediğin bir müzik aç, bilgisayarın başında konuş.", (
        "Hey Halcyon.",
        "Hey Halcyon, saat kaç?",
        "Hey Halcyon, bu klasörde kaç resim var?",
        "Hey Halcyon, bugün hava nasıl?",
        "Selam Halcyon, ne yapıyorsun?",
        "Hey Halcyon, notlarımı özetler misin?",
    ), called=True, wait=3.0),
    Part("other", "Çağırmadan", "Müziği kapat. Bu cümlelerde Halcyon'u çağırmıyorsun, uyanmaması gerekiyor.", (
        "Otobüs yine on dakika gecikti, çok üşüdüm.",
        "Hey, dur bir dakika, telefonum çalıyor.",
        "Selam, kahve içer misin?",
        "Halcyon dün bana hava durumunu söyledi.",
        "Hey Hakan, gelirken ekmek al.",
        "Hey Halime, çay hazır.",
        "Selam Hilal, ne yapıyorsun?",
        "Okey oynayalım mı bu akşam?",
    ), called=False),
    Part("talk", "Bir dakika serbest konuşma", "Bir dakika boyunca günlük bir şey anlat ya da bir yazıyı sesli oku. "
         "\"Hey Halcyon\" deme. Yanında biri varsa sesi kaydedilmesin.",
         ("(bir dakika serbest konuşma)",), called=False, seconds=60.0),
)


@dataclass
class Take:
    file: str
    part: str
    said: str
    called: bool
    noticed: bool           # the voice loop's detector heard speech begin and end
    peak: float


def write_wav(path: Path, audio: np.ndarray) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(np.asarray(audio, dtype="<i2").tobytes())


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, SAMPLE_RATE):
            raise ValueError(f"{path.name} is not a 16 kHz mono recording")
        return np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(np.int16)


def load(folder: Path) -> list[Take]:
    """The takes recorded so far whose files are still there."""
    try:
        rows = json.loads((folder / LIST).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    return [Take(**row) for row in rows if (folder / row["file"]).is_file()]


def save(folder: Path, takes: list[Take]) -> None:
    """Written after every take, to a second file first, so stopping in the middle loses nothing."""
    part = folder / (LIST + ".part")
    part.write_text(json.dumps([asdict(t) for t in takes], ensure_ascii=False, indent=1), encoding="utf-8")
    part.replace(folder / LIST)


def record(frames: Iterable[np.ndarray], detector, seconds: float | None = None) -> tuple[np.ndarray, bool]:  # noqa: ANN001
    """
    One take from the microphone's frames: until the detector says the sentence ended and a little
    more, `LONGEST` at most, or exactly `seconds`. Returns the signal and whether speech was noticed.
    """
    from voice.vad import VADEvent

    detector.reset()
    kept: list[np.ndarray] = []
    limit = int((seconds or LONGEST) * SAMPLE_RATE / VAD_FRAME_SAMPLES)
    noticed = False
    for frame in frames:
        kept.append(frame)
        event, _ = detector.push(frame)
        if event is VADEvent.SPEECH_END:
            noticed = True
            if seconds is None:
                limit = min(limit, len(kept) + int(AFTER * SAMPLE_RATE / VAD_FRAME_SAMPLES))
        if len(kept) >= limit:
            break
    return (np.concatenate(kept) if kept else np.zeros(0, dtype=np.int16)), noticed


def problem(audio: np.ndarray, noticed: bool, part: Part) -> str:
    """What is wrong with a take in a way worth saying it once more for, or ""."""
    if part.seconds:
        return ""                # one loud word is no reason to talk for another minute
    peak = _peak(audio)
    if peak >= LOUD:
        return "ses patladı, biraz daha kısık söyle"
    # From far away or in music, a sentence that is not noticed is a result, not a mistake.
    if part.key in ("near", "other") and (not noticed or peak < QUIET):
        return "duyamadım"
    return ""


def _peak(audio: np.ndarray) -> float:
    return float(np.abs(audio.astype(np.int32)).max() / 32768) if len(audio) else 0.0


def beep(high: bool = True) -> None:
    import sounddevice as sd

    t = np.arange(int(0.12 * SAMPLE_RATE)) / SAMPLE_RATE
    tone = 0.25 * np.sin(2 * np.pi * (880 if high else 440) * t) * np.hanning(len(t))
    sd.play(tone.astype(np.float32), SAMPLE_RATE, blocking=True)


def run(folder: Path, parts: Iterable[Part], mic, detector, *, ask: Callable[[str], object] = input,  # noqa: ANN001
        say: Callable[[str], object] = print, signal: Callable[[bool], object] = beep,
        sleep: Callable[[float], object] = time.sleep) -> list[Take]:
    """Record every sentence that has no recording yet."""
    folder.mkdir(parents=True, exist_ok=True)
    takes = load(folder)
    done = {take.file for take in takes}
    for number, part in enumerate(parts, 1):
        missing = [(i, s) for i, s in enumerate(part.sentences, 1) if f"{part.key}-{i:02}.wav" not in done]
        if not missing:
            say(f"\n{part.title}: hazır, geçiyorum.")
            continue
        say(f"\n=== {number}. {part.title} ({len(missing)} kayıt) ===\n{part.ready}")
        ask("Hazır olunca Enter'a bas. Her bipten sonra konuş. ")
        if part.wait:
            say(f"{part.wait:.0f} saniye sonra başlıyor...")
            sleep(part.wait)
        for i, sentence in missing:
            for attempt in (1, 2):
                say(f"\n  [{i}/{len(part.sentences)}]  {sentence}")
                sleep(1.2)                      # time to read it
                signal(True)
                sleep(0.25)                     # the beep's own echo is not part of the take
                mic.drain()
                audio, noticed = record(mic.frames(), detector, part.seconds)
                wrong = problem(audio, noticed, part)
                if not wrong or attempt == 2:
                    break
                say(f"      {wrong}. Bir daha:")
            name = f"{part.key}-{i:02}.wav"
            write_wav(folder / name, audio)
            takes.append(Take(name, part.key, sentence, part.called, noticed, round(_peak(audio), 3)))
            save(folder, takes)
            say(f"      kaydedildi ({len(audio) / SAMPLE_RATE:.1f} sn)" + (f", ama {wrong}" if wrong else ""))
        signal(False)
    return takes


def check(mic, seconds: float = 4.0) -> bool:  # noqa: ANN001
    """Is the microphone giving anything at all? Windows gives silence when it is switched off for apps."""
    print(f"Mikrofon denemesi: {seconds:.0f} saniye bir şeyler söyle...")
    mic.drain()
    heard = []
    for frame in mic.frames():
        heard.append(frame)
        if len(heard) * VAD_FRAME_SAMPLES >= seconds * SAMPLE_RATE:
            break
    peak = _peak(np.concatenate(heard))
    print(f"En yüksek ses: %{peak * 100:.0f}")
    if peak >= QUIET:
        return True
    print("Mikrofondan ses gelmiyor. Windows Ayarları > Gizlilik ve güvenlik > Mikrofon: "
          "\"Masaüstü uygulamalarının mikrofona erişmesine izin ver\" açık olmalı.")
    return False


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--again", choices=[p.key for p in PARTS], action="append", default=[],
                        help="record this part anew; the old takes are replaced as you go")
    parser.add_argument("--check", action="store_true", help="only try the microphone")
    parser.add_argument("--device", help="microphone number or name (python -m sounddevice lists them)")
    args = parser.parse_args()
    device = int(args.device) if args.device and args.device.isdigit() else args.device

    from voice.audio import MicStream

    print("Halcyon ses kaydı. Kayıtlar yalnızca bu bilgisayarda kalır:")
    print(f"  {args.folder}")
    print("Yaklaşık 5 dakika sürer. Ctrl+C ile durabilirsin, sonra kaldığı yerden devam eder.\n")
    print("Hazırlanıyor...")
    from voice.vad import SpeechDetector

    detector = SpeechDetector()
    try:
        with MicStream(device=device) as mic:
            if not check(mic):
                return 1
            if args.check:
                return 0
            if args.again:
                save_without(args.folder, args.again)
            takes = run(args.folder, PARTS, mic, detector)
    except KeyboardInterrupt:
        print("\nDurdu. Tekrar çalıştırınca kaldığı yerden devam eder.")
        return 0
    print(f"\nBitti, {len(takes)} kayıt hazır. Teşekkürler! Claude'a \"kayıtlar hazır\" demen yeter.")
    return 0


def save_without(folder: Path, parts: list[str]) -> None:
    """Forget the takes of these parts, so they are asked for again; each file stays until replaced."""
    takes = load(folder)
    if takes:
        save(folder, [take for take in takes if take.part not in parts])


if __name__ == "__main__":
    sys.exit(main())

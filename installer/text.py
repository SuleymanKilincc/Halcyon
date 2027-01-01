"""What the installer says, in Turkish and English (the window's language rule: ui.app.system_language)."""

from __future__ import annotations

TEXT = {
    "title": ("Halcyon kurulumu", "Halcyon setup"),
    "python_bad": ("Bu kurulum Python 3.10, 3.11 ya da 3.12 ile çalışır; bu Python {version}.",
                   "Setup needs Python 3.10, 3.11 or 3.12; this is Python {version}."),
    "gpu": ("Ekran kartı: {name}, {total:.1f} GB (şu an {free:.1f} GB boş)",
            "Graphics card: {name}, {total:.1f} GB ({free:.1f} GB free right now)"),
    "no_gpu": ("NVIDIA ekran kartı bulunamadı: Halcyon işlemcide, küçük modelle çalışacak.",
               "No NVIDIA graphics card found: Halcyon will run on the processor, with the small model."),
    "choice": ("Seçilen kurulum: {profile} (dil modeli {llm}, konuşma tanıma Whisper {stt})",
               "Chosen setup: {profile} (language model {llm}, speech recognition Whisper {stt})"),
    "downloads": ("İndirilecekler:", "To download:"),
    "total": ("Toplam yaklaşık {gb:.1f} GB indirme, diskte {disk:.0f} GB yer ({free:.0f} GB boş).",
              "About {gb:.1f} GB to download, {disk:.0f} GB on disk ({free:.0f} GB free)."),
    "if_needed": ("gerekirse", "if needed"),
    "item.packages": ("Python paketleri (PyTorch ve diğerleri)", "Python packages (PyTorch and the rest)"),
    "item.ollama": ("Ollama (modelleri çalıştıran program)", "Ollama (the program that runs the models)"),
    "item.voices": ("Türkçe ve İngilizce konuşan ses (Supertonic 3)", "The voice, Turkish and English (Supertonic 3)"),
    "item.whisper": ("Konuşma tanıma modeli Whisper {name}", "Speech recognition model Whisper {name}"),
    "item.llm": ("Dil modeli {name}", "Language model {name}"),
    "note.driver": ("Uyarı: NVIDIA sürücüsü eski ({driver}). Ekran kartının kullanılması için 528.33 ya da "
                    "daha yenisini kurun; kurmazsanız Halcyon işlemcide çalışır.",
                    "Warning: the NVIDIA driver is old ({driver}). Install 528.33 or newer to use the "
                    "graphics card; without it Halcyon runs on the processor."),
    "note.gpu_too_small": ("Ekran kartının belleği hiçbir model için yetmiyor; işlemci kullanılacak.",
                           "The graphics card has too little memory for any model; the processor is used."),
    "note.webview2": ("Uyarı: Microsoft Edge WebView2 Runtime bulunamadı; Halcyon penceresi onunla çizilir. "
                      "Kurulumdan sonra https://developer.microsoft.com/microsoft-edge/webview2/ adresinden "
                      "kurun.",
                      "Warning: the Microsoft Edge WebView2 Runtime was not found; the Halcyon window is "
                      "drawn with it. Install it from https://developer.microsoft.com/microsoft-edge/webview2/ "
                      "after setup."),
    "note.no_winget": ("Ollama kurulu değil ve winget bulunamadı. Ollama'yı https://ollama.com adresinden "
                       "kurup bu kurulumu yeniden çalıştırın.",
                       "Ollama is not installed and winget was not found. Install Ollama from "
                       "https://ollama.com, then run this setup again."),
    "note.disk": ("Diskte yeterli yer yok.", "There is not enough free disk space."),
    "ask.go": ("Kurulum başlasın mı? [E/h] ", "Start the setup? [Y/n] "),
    "ask.ollama": ("Ollama winget ile kurulsun mu? [E/h] ", "Install Ollama with winget? [Y/n] "),
    "ask.launch": ("Halcyon şimdi açılsın mı? [E/h] ", "Open Halcyon now? [Y/n] "),
    "ask.remove": ("Kurulum klasöründeki Python ortamı ve kısayollar silinsin mi? [e/H] ",
                   "Remove the Python environment in the setup folder and the shortcuts? [y/N] "),
    "cancelled": ("Kurulum iptal edildi; hiçbir şey değiştirilmedi.", "Setup cancelled; nothing was changed."),
    "step": ("[{n}/{of}] {what}", "[{n}/{of}] {what}"),
    "step.venv": ("Python ortamı hazırlanıyor", "Preparing the Python environment"),
    "remove_failed": ("Kaldırılamadı: {what}. Halcyon açıksa kapatıp yeniden deneyin.",
                      "Could not remove: {what}. If Halcyon is open, close it and try again."),
    "textonly_skipped": ("Uyarı: {model} incelenemedi ({why}); yalnız metin kopyası yapılmadı. Halcyon yine "
                         "çalışır, yalnızca biraz daha yavaş. Kurulumu yeniden çalıştırmak bunu tekrar dener.",
                         "Warning: {model} could not be inspected ({why}), so no text-only copy was made. "
                         "Halcyon still works, only a little slower. Running setup again tries once more."),
    "step.textonly": ("Modelin yalnız metin kopyası hazırlanıyor", "Making a text-only copy of the model"),
    "step.pip": ("pip güncelleniyor", "Updating pip"),
    "step.torch": ("PyTorch kuruluyor ({kind})", "Installing PyTorch ({kind})"),
    "step.packages": ("Python paketleri kuruluyor", "Installing the Python packages"),
    "step.ollama": ("Ollama hazırlanıyor", "Preparing Ollama"),
    "step.model": ("Dil modeli indiriliyor: {name}", "Downloading the language model: {name}"),
    "step.speech": ("Konuşma modelleri indiriliyor", "Downloading the speech models"),
    "step.shortcut": ("Kısayollar oluşturuluyor", "Creating the shortcuts"),
    "step.check": ("Kurulum denetleniyor", "Checking the setup"),
    "already": ("  zaten hazır", "  already done"),
    "kind.cuda": ("ekran kartı için, CUDA 12.6", "for the graphics card, CUDA 12.6"),
    "kind.cpu": ("işlemci için", "for the processor"),
    "ollama_wait": ("  Ollama başlatılıyor...", "  Starting Ollama..."),
    "failed": ("Kurulum bu adımda durdu. Ayrıntılar: {log}\nSorunu giderip kurulumu yeniden çalıştırın: "
               "biten adımlar atlanır.",
               "Setup stopped at this step. Details: {log}\nFix the problem and run setup again: "
               "finished steps are skipped."),
    "done": ("Halcyon kuruldu. Başlat menüsünde ve masaüstünde \"Halcyon\" kısayolu var.",
             "Halcyon is installed. There is a \"Halcyon\" shortcut in the Start menu and on the desktop."),
    "removed": ("Kaldırıldı. Sohbetler ({chats}) ve Ollama modelleri duruyor. Modelleri silmek için: "
                "ollama rm {model}",
                "Removed. Chats ({chats}) and the Ollama models are kept. To delete a model: "
                "ollama rm {model}"),
}


def text(lang: str, key: str, **values) -> str:
    tr, en = TEXT[key]
    return (tr if lang == "tr" else en).format(**values)


def yes(answer: str, default: bool) -> bool:
    answer = answer.strip().lower()
    if not answer:
        return default
    return answer[0] in "ey"

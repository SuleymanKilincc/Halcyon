// The Halcyon page. Draws the events of ui/session.py and calls the Python bridge in ui/app.py.
// Opened in a plain browser (no pywebview), or with ?demo=1, it plays sample events and keeps
// sample chats in memory instead, so the design can be worked on without a model.
(function () {
  "use strict";

  // ---------------------------------------------------------------- words
  const TEXT = {
    en: {
      "status.loading": "Loading", "status.ready": "Ready", "status.listening": "Listening",
      "status.transcribing": "Hearing you", "status.thinking": "Thinking", "status.speaking": "Speaking",
      "status.error": "Something went wrong",
      "mode.general": "general mode", "mode.deep": "deep mode", "mode.research": "research mode",
      "mode.choose": "Choose the mode",
      "mode.to.general": "switching to general mode…", "mode.to.deep": "switching to deep mode…", "mode.to.research": "switching to research mode…",
      "mode.about.general": "Everyday questions, files on this computer, the web and smaller code.",
      "mode.about.deep": "Big coding jobs and long stories, on a larger model.",
      "mode.about.research": "Searches the web first and names its sources.",
      "mode.wait": "Takes about {s} seconds: one model is unloaded and another loaded.", "mode.range": "{a} to {b}",
      "mode.missing": "Its model is not on this computer{size}. To download it, run this in a terminal:",
      "mode.failed": "The switch did not work: Halcyon stays in {mode}.",
      "welcome.title": "Your assistant, on your own computer.",
      "welcome.hint": "Type below, or turn on the microphone and talk.",
      "input.placeholder": "Message Halcyon", "input.voice": "The microphone is on: talk to Halcyon",
      "mic.on": "Turn the microphone on", "mic.off": "Turn the microphone off", "send": "Send",
      "via.voice": "spoken", "interrupted": "interrupted", "cut.error": "cut short by an error",
      "busy": "Not sent: Halcyon is still busy. Your message is kept.",
      "busy.switch": "Halcyon is still busy: wait for the reply, or turn the microphone off first.",
      "chat.new": "New chat", "chats.label": "Chats", "chats.toggle": "Show or hide the chats",
      "chats.empty": "No chats yet. What you write is kept here.",
      "group.pinned": "Pinned", "group.today": "Today", "group.yesterday": "Yesterday",
      "group.week": "This week", "group.older": "Older",
      "action.pin": "Pin", "action.unpin": "Unpin", "action.rename": "Rename", "action.delete": "Delete",
      "action.export": "Save as Markdown", "export.saved": "Saved: {name}", "export.failed": "The chat could not be saved there.",
      "confirm.delete": "Delete?", "confirm.yes": "Delete", "confirm.no": "Keep",
      "history.local": "Chats are kept only on this computer.",
      "history.off": "Chats are not being saved.",
      "copy": "Copy", "copied": "Copied", "copy.failed": "Could not copy",
      "stop": "Stop the reply", "stopped": "stopped",
      "start.ollama_missing": "Ollama, the program that runs the models, is not on this computer. Halcyon's setup installs it, and asks first.",
      "start.ollama_silent": "Ollama, the program that runs the models, does not answer. Try again; if it stays like this, restart the computer.",
      "start.model_missing": "The language model this computer would use ({model}) has not been downloaded. Halcyon's setup downloads it, and asks first.",
      "start.other": "Halcyon could not start. Try again; if it stays like this, run the setup to repair it.",
      "start.retry": "Try again", "start.setup": "Open setup", "start.setup.failed": "The setup could not be opened: run install.bat in Halcyon's folder.",
      "no.bridge": "The window could not reach Halcyon. Close it and open Halcyon again; if this keeps happening, run install.bat to repair it.",
      "project.none": "No project", "project.none.about": "Chats that belong to no project",
      "project.new": "New project", "project.edit": "Project settings", "project.choose": "Choose a project",
      "project.name": "Name", "project.name.hint": "For example: My thesis", "project.folder": "Folder",
      "project.pick": "Choose", "project.unpick": "Remove", "project.nofolder": "No folder",
      "project.folder.note": "Halcyon reads files here by name, runs commands here and saves downloads here. It still asks before it changes anything.",
      "project.instructions": "Instructions", "project.instructions.hint": "For example: Answer briefly. The code is Python 3.10.",
      "project.move": "Move to a project", "project.moveTo": "Move to",
      "project.save": "Save", "project.delete": "Delete the project", "project.deleteSure": "Delete it? Its chats and files stay. Click again",
      "project.hint": "Ask about a file by its name, or type below to start.", "project.hint.plain": "Your instructions apply to every chat here.",
      "project.bad.name": "Give the project a name.", "project.bad.folder": "That folder is not there any more. Choose another.",
      "project.bad.long": "The instructions are too long: at most 2000 characters.", "project.bad.gone": "This project was deleted.",
      "project.bad.failed": "The project could not be saved.", "project.chats.empty": "No chats in this project yet.",
      "chats.search": "Search chats", "chats.none": "No chat contains that.",
      "settings.memory": "Memory", "memory.placeholder": "For example: My cat is called Pamuk.", "memory.add": "Add",
      "memory.note": "Halcyon knows these in every chat. Ask it to remember something, or write it here. They stay on this computer until you delete them, also when a chat is deleted.",
      "memory.off": "Halcyon is not remembering anything in this window.",
      "history.title": "Questions asked", "history.note": "The latest changes Halcyon asked about, newest first. The whole record is audit.jsonl in the chats' folder.",
      "history.none": "Nothing has been asked yet.", "history.open": "Show the record", "history.voice": "said",
      "history.refused": "Refused without asking", "history.result": "Result", "memory.forget": "Forget",
      "memory.forgetAll": "Forget everything", "memory.forgetSure": "Forget it all? Click again",
      "memory.known": "That is remembered already.", "memory.full": "The memory is full: delete something first.",
      "memory.long": "That is too long: one sentence of at most 200 characters.", "memory.failed": "It could not be saved.",
      "mcp.title": "Connected programs", "mcp.edit": "Add or change", "mcp.save": "Save and connect",
      "mcp.note": "Other programs can lend Halcyon their tools (MCP). Every use is shown first and waits for your click.",
      "mcp.off": "Programs cannot be connected in this window.",
      "mcp.how": "Paste what the program's page gives for mcp.json. Its command is started on this computer, so add only programs you trust; some download themselves at the first start.",
      "mcp.starting": "starting…", "mcp.failed": "not connected", "mcp.disabled": "switched off",
      "mcp.tools": "{n} tools", "mcp.short": "their descriptions were shortened to fit: it works better with fewer, named in \"tools\"",
      "mcp.left": "{n} more do not fit: name the ones you want in \"tools\"",
      "op.tool": "Use a connected program", "ask.title.tool": "Halcyon wants to use a connected program",
      "op.remember": "Remember this in every chat", "op.forget": "Forget this",
      "ask.title.remember": "Halcyon wants to remember something. Allow it?", "ask.title.forget": "Halcyon wants to forget something. Allow it?",
      "tool.remember": "Remembering", "tool.forget": "Forgetting",
      "address.title": "Form of address", "address.change": "Change", "address.ask": "How should Halcyon address you?",
      "address.note": "You can change this in the settings at any time.", "address.save": "Save",
      "address.plain": "Plain", "address.plain.eg": "“I found the file.”",
      "address.casual": "Casual", "address.casual.eg": "“Found it, here's your file.”",
      "address.formal": "Formal", "address.formal.eg": "“I found your file, sir.”",
      "address.name": "By name", "address.name.eg": "“I found your file, {name}.”", "address.someone": "Alex",
      "address.yourName": "Your name", "address.inEnglish": "In English", "address.failed": "This could not be saved.",
      "theme.title": "Appearance", "theme.toggle": "Light or dark", "theme.system": "Same as Windows", "theme.light": "Light", "theme.dark": "Dark",
      "settings.title": "Settings", "settings.close": "Close", "settings.chats": "Chats",
      "settings.folder": "Show the folder", "settings.deleteAll": "Delete all chats",
      "settings.deleteSure": "Delete them all? Click again", "settings.deleted": "All chats were deleted.",
      "settings.count": "{n} chats, kept only on this computer.", "settings.model": "Model",
      "settings.mic": "Microphone", "wake.label": "Answer only after “Hey Halcyon”", "status.asleep": "Say “Hey Halcyon”",
      "wake.note": "The microphone can then stay on while you talk to others. Speech is still written down on this computer to look for the call; whatever does not start with it is dropped, not shown or saved. Speak close to the microphone: from across the room or in noise the call can be missed.",
      "settings.keys": "Keyboard", "settings.version": "Halcyon {v} · MIT license · runs fully on this computer", "settings.releases": "New versions",
      "key.send": "Send", "key.newline": "New line", "key.new": "New chat", "key.search": "Search chats",
      "key.stop": "Stop the reply", "key.rename": "Rename the chat (in the list)", "key.settings": "Settings",
      "tool.read_file": "Reading", "tool.list_directory": "Looking in", "tool.search_files": "Searching files for",
      "tool.search_web": "Searching the web for", "tool.fetch_webpage": "Opening",
      "tool.get_system_stats": "Checking the system", "tool.other": "Using a tool",
      "tool.write_file": "Writing", "tool.append_to_file": "Adding to", "tool.delete_file": "Deleting",
      "ask.title": "Halcyon wants to change a file. Allow it?",
      "ask.title.command": "Halcyon wants to run a command. Read it, then allow it or not.", "ask.content": "New content", "ask.command": "The command, exactly as it will run",
      "op.create": "Create a file", "op.overwrite": "Replace a file", "op.append": "Add to a file",
      "op.delete": "Delete a file", "op.sensitive": "Write a sensitive file",
      "op.append.sensitive": "Add to a sensitive file", "op.command": "Run a command", "op.download": "Download a file", "op.extract": "Extract an archive", "ask.title.download": "Halcyon wants to download a file. Read the address and the site, then allow it or not.", "ask.refused": "Not asked, not done", "ask.refused.title": "A change Halcyon will not make",
      "ask.result": "Result", "ask.unrecorded": "This result could not be written to the record of changes.",
      "ask.failed.done": "Could not be recorded: nothing was changed",
      "ask.yes": "Allow", "ask.no": "Don't allow", "ask.always": "Allow in this chat",
      "ask.always.title": "Files are then made and added to without asking until you leave this chat. Deleting still asks.",
      "ask.allowed": "Allowed for this chat", "ask.allowed.title": "Halcyon is changing a file. You allowed this for this chat.", "ask.yes.done": "Allowed",
      "ask.no.done": "Not allowed: nothing was changed", "ask.none.done": "No answer in time: nothing was changed",
      "ask.stopped.done": "Stopped: nothing was changed", "ask.heard": "Heard",
      "ask.say": "You can also answer out loud: yes or no.",
      "attach.drop": "Drop files to attach them to your message",
      "attach.remove": "Remove",
      "attach.limit": "At most 10 files can go with one message.",
      "attach.none": "Those could not be attached: they were not found on this computer.",
    },
    tr: {
      "status.loading": "Yükleniyor", "status.ready": "Hazır", "status.listening": "Dinliyor",
      "status.transcribing": "Seni anlıyor", "status.thinking": "Düşünüyor", "status.speaking": "Konuşuyor",
      "status.error": "Bir sorun oluştu",
      "mode.general": "genel mod", "mode.deep": "derin mod", "mode.research": "araştırma modu",
      "mode.choose": "Modu seç",
      "mode.to.general": "genel moda geçiliyor…", "mode.to.deep": "derin moda geçiliyor…", "mode.to.research": "araştırma moduna geçiliyor…",
      "mode.about.general": "Günlük sorular, bu bilgisayardaki dosyalar, web ve küçük kod işleri.",
      "mode.about.deep": "Büyük kod işleri ve uzun hikâyeler, daha büyük bir modelle.",
      "mode.about.research": "Önce web'de arar ve kaynaklarını söyler.",
      "mode.wait": "Yaklaşık {s} saniye sürer: bir model boşaltılıp öteki yüklenir.", "mode.range": "{a} ile {b}",
      "mode.missing": "Modeli bu bilgisayarda yok{size}. İndirmek için terminalde şunu çalıştır:",
      "mode.failed": "Geçiş olmadı: {mode} sürüyor.",
      "welcome.title": "Asistanın, kendi bilgisayarında.",
      "welcome.hint": "Aşağıya yaz ya da mikrofonu açıp konuş.",
      "input.placeholder": "Halcyon'a yaz", "input.voice": "Mikrofon açık: Halcyon'la konuş",
      "mic.on": "Mikrofonu aç", "mic.off": "Mikrofonu kapat", "send": "Gönder",
      "via.voice": "sesli", "interrupted": "kesildi", "cut.error": "bir hata yüzünden yarım kaldı",
      "busy": "Gönderilmedi: Halcyon hâlâ meşgul. Mesajın duruyor.",
      "busy.switch": "Halcyon hâlâ meşgul: cevabı bekle ya da önce mikrofonu kapat.",
      "chat.new": "Yeni sohbet", "chats.label": "Sohbetler", "chats.toggle": "Sohbetleri göster ya da gizle",
      "chats.empty": "Henüz sohbet yok. Yazdıkların burada saklanır.",
      "group.pinned": "Sabitlenenler", "group.today": "Bugün", "group.yesterday": "Dün",
      "group.week": "Bu hafta", "group.older": "Daha eski",
      "action.pin": "Sabitle", "action.unpin": "Sabitlemeyi kaldır", "action.rename": "Yeniden adlandır",
      "action.export": "Markdown olarak kaydet", "export.saved": "Kaydedildi: {name}", "export.failed": "Sohbet oraya kaydedilemedi.",
      "action.delete": "Sil",
      "confirm.delete": "Silinsin mi?", "confirm.yes": "Sil", "confirm.no": "Vazgeç",
      "history.local": "Sohbetler yalnızca bu bilgisayarda saklanır.",
      "history.off": "Sohbetler kaydedilmiyor.",
      "copy": "Kopyala", "copied": "Kopyalandı", "copy.failed": "Kopyalanamadı",
      "stop": "Cevabı durdur", "stopped": "durduruldu",
      "start.ollama_missing": "Modelleri çalıştıran program olan Ollama bu bilgisayarda yok. Halcyon'un kurulumu, önce sana sorarak onu kurar.",
      "start.ollama_silent": "Modelleri çalıştıran program olan Ollama cevap vermiyor. Yeniden dene; düzelmezse bilgisayarı yeniden başlat.",
      "start.model_missing": "Bu bilgisayarın kullanacağı dil modeli ({model}) indirilmemiş. Halcyon'un kurulumu, önce sana sorarak onu indirir.",
      "start.other": "Halcyon başlatılamadı. Yeniden dene; düzelmezse onarmak için kurulumu çalıştır.",
      "start.retry": "Yeniden dene", "start.setup": "Kurulumu aç", "start.setup.failed": "Kurulum açılamadı: Halcyon klasöründeki install.bat'ı çalıştır.",
      "no.bridge": "Pencere Halcyon'a ulaşamadı. Kapatıp Halcyon'u yeniden aç; sürerse onarmak için install.bat'ı çalıştır.",
      "project.none": "Projesiz", "project.none.about": "Hiçbir projeye bağlı olmayan sohbetler",
      "project.new": "Yeni proje", "project.edit": "Proje ayarları", "project.choose": "Proje seç",
      "project.name": "Ad", "project.name.hint": "Örneğin: Tezim", "project.folder": "Klasör",
      "project.pick": "Seç", "project.unpick": "Kaldır", "project.nofolder": "Klasör yok",
      "project.folder.note": "Halcyon buradaki dosyaları adıyla okur, komutları burada çalıştırır, indirdiklerini buraya kaydeder. Bir şeyi değiştirmeden önce yine sorar.",
      "project.instructions": "Talimatlar", "project.instructions.hint": "Örneğin: Kısa cevap ver. Kod Python 3.10.",
      "project.move": "Projeye taşı", "project.moveTo": "Şuraya taşı",
      "project.save": "Kaydet", "project.delete": "Projeyi sil", "project.deleteSure": "Silinsin mi? Sohbetler ve dosyalar kalır. Tekrar tıkla",
      "project.hint": "Bir dosyayı adıyla sor ya da aşağıya yazarak başla.", "project.hint.plain": "Talimatların buradaki her sohbette geçerli.",
      "project.bad.name": "Projeye bir ad ver.", "project.bad.folder": "O klasör artık yerinde değil. Başka bir klasör seç.",
      "project.bad.long": "Talimatlar çok uzun: en fazla 2000 karakter.", "project.bad.gone": "Bu proje silinmiş.",
      "project.bad.failed": "Proje kaydedilemedi.", "project.chats.empty": "Bu projede henüz sohbet yok.",
      "chats.search": "Sohbetlerde ara", "chats.none": "Bunu içeren bir sohbet yok.",
      "settings.memory": "Hafıza", "memory.placeholder": "Örneğin: Kedimin adı Pamuk.", "memory.add": "Ekle",
      "memory.note": "Halcyon bunları her sohbette bilir. Bir şeyi hatırlamasını ondan iste ya da buraya yaz. Sen silene kadar bu bilgisayarda kalırlar, bir sohbeti silsen de.",
      "memory.off": "Halcyon bu pencerede hiçbir şeyi aklında tutmuyor.",
      "history.title": "İzin geçmişi", "history.note": "Halcyon'un değiştirmeden önce sorduğu son şeyler, en yenisi üstte. Kaydın tamamı sohbetlerin klasöründeki audit.jsonl dosyasında.",
      "history.none": "Henüz bir şey sorulmadı.", "history.open": "Kaydı göster", "history.voice": "sesle",
      "history.refused": "Sorulmadan reddedildi", "history.result": "Sonuç", "memory.forget": "Unut",
      "memory.forgetAll": "Hepsini unut", "memory.forgetSure": "Hepsi unutulsun mu? Bir daha tıkla",
      "memory.known": "Bunu zaten hatırlıyor.", "memory.full": "Hafıza dolu: önce bir şey sil.",
      "memory.long": "Bu çok uzun: en fazla 200 karakterlik tek bir cümle yaz.", "memory.failed": "Kaydedilemedi.",
      "mcp.title": "Bağlı programlar", "mcp.edit": "Ekle ya da değiştir", "mcp.save": "Kaydet ve bağlan",
      "mcp.note": "Başka programlar araçlarını Halcyon'a açabilir (MCP). Her kullanım önce gösterilir ve tıklamanı bekler.",
      "mcp.off": "Bu pencerede program bağlanamaz.",
      "mcp.how": "Programın sayfasında mcp.json için verilen metni yapıştır. Komutu bu bilgisayarda çalıştırılır, bu yüzden yalnızca güvendiğin programları ekle; bazıları ilk açılışta kendini indirir.",
      "mcp.starting": "başlatılıyor…", "mcp.failed": "bağlanamadı", "mcp.disabled": "kapalı",
      "mcp.tools": "{n} araç", "mcp.short": "sığsın diye açıklamaları kısaltıldı: \"tools\" içinde daha az araç yazarsan daha iyi çalışır",
      "mcp.left": "{n} araç daha sığmadı: istediklerini \"tools\" içinde yaz",
      "op.tool": "Bağlı bir programı kullan", "ask.title.tool": "Halcyon bağlı bir programı kullanmak istiyor",
      "op.remember": "Bunu her sohbette hatırla", "op.forget": "Bunu unut",
      "ask.title.remember": "Halcyon bir şeyi hatırlamak istiyor. İzin veriyor musun?", "ask.title.forget": "Halcyon bir şeyi unutmak istiyor. İzin veriyor musun?",
      "tool.remember": "Hatırlanıyor", "tool.forget": "Unutuluyor",
      "address.title": "Hitap", "address.change": "Değiştir", "address.ask": "Halcyon sana nasıl hitap etsin?",
      "address.note": "Bunu istediğin zaman ayarlardan değiştirebilirsin.", "address.save": "Kaydet",
      "address.plain": "Sade", "address.plain.eg": "“Dosyayı buldum, açabilirsiniz.”",
      "address.casual": "Samimi", "address.casual.eg": "“Dosyanı buldum, açabilirsin.”",
      "address.formal": "Resmî", "address.formal.eg": "“Dosyanızı buldum efendim.”",
      "address.name": "Adımla", "address.name.eg": "“Dosyanı buldum {name}.”", "address.someone": "Deniz",
      "address.yourName": "Adın", "address.inEnglish": "İngilizce konuşurken", "address.failed": "Bu kaydedilemedi.",
      "theme.title": "Görünüm", "theme.toggle": "Açık ya da koyu", "theme.system": "Windows gibi", "theme.light": "Açık", "theme.dark": "Koyu",
      "settings.title": "Ayarlar", "settings.close": "Kapat", "settings.chats": "Sohbetler",
      "settings.folder": "Klasörü göster", "settings.deleteAll": "Tüm sohbetleri sil",
      "settings.deleteSure": "Hepsi silinsin mi? Tekrar tıkla", "settings.deleted": "Tüm sohbetler silindi.",
      "settings.count": "{n} sohbet, yalnızca bu bilgisayarda saklanıyor.", "settings.model": "Model",
      "settings.mic": "Mikrofon", "wake.label": "Yalnızca “Hey Halcyon” deyince cevap ver", "status.asleep": "“Hey Halcyon” de",
      "wake.note": "Böylece başkalarıyla konuşurken mikrofon açık kalabilir. Seslenmeyi bulmak için konuşmalar bu bilgisayarda yine yazıya çevrilir; seslenmeyle başlamayanlar atılır, gösterilmez ve kaydedilmez. Mikrofona yakın konuş: uzaktan ya da gürültüde seslenmeyi kaçırabilir.",
      "settings.keys": "Klavye", "settings.version": "Halcyon {v} · MIT lisansı · tamamen bu bilgisayarda çalışır", "settings.releases": "Yeni sürümler",
      "key.send": "Gönder", "key.newline": "Yeni satır", "key.new": "Yeni sohbet", "key.search": "Sohbetlerde ara",
      "key.stop": "Cevabı durdur", "key.rename": "Sohbeti yeniden adlandır (listede)", "key.settings": "Ayarlar",
      "tool.read_file": "Okunuyor:", "tool.list_directory": "Klasöre bakılıyor:", "tool.search_files": "Dosyalarda aranıyor:",
      "tool.search_web": "Web'de aranıyor:", "tool.fetch_webpage": "Sayfa açılıyor:",
      "tool.get_system_stats": "Sistem durumuna bakılıyor", "tool.other": "Bir araç kullanılıyor:",
      "tool.write_file": "Yazılıyor:", "tool.append_to_file": "Ekleniyor:", "tool.delete_file": "Siliniyor:",
      "ask.title": "Halcyon bir dosyayı değiştirmek istiyor. İzin veriyor musun?",
      "ask.title.command": "Halcyon bir komut çalıştırmak istiyor. Önce oku, sonra karar ver.", "ask.content": "Yeni içerik", "ask.command": "Komut, tam çalışacağı haliyle",
      "op.create": "Dosya oluştur", "op.overwrite": "Dosyanın yerine yaz", "op.append": "Dosyaya ekle",
      "op.delete": "Dosya sil", "op.sensitive": "Hassas bir dosya yaz",
      "op.append.sensitive": "Hassas bir dosyaya ekle", "op.command": "Komut çalıştır", "op.download": "Dosya indir", "op.extract": "Arşivi aç", "ask.title.download": "Halcyon bir dosya indirmek istiyor. Adresi ve siteyi oku, sonra karar ver.", "ask.refused": "Sorulmadı, yapılmadı", "ask.refused.title": "Halcyon'un yapmayacağı bir değişiklik",
      "ask.result": "Sonuç", "ask.unrecorded": "Bu sonuç değişiklik kaydına yazılamadı.",
      "ask.failed.done": "Kaydedilemedi: hiçbir şey değişmedi",
      "ask.yes": "İzin ver", "ask.no": "İzin verme", "ask.always": "Bu sohbette hep izin ver",
      "ask.always.title": "Bu sohbetten çıkana kadar dosya oluşturma ve dosyaya ekleme bir daha sorulmaz. Silmek yine sorulur.",
      "ask.allowed": "Bu sohbet için izin verildi", "ask.allowed.title": "Halcyon bir dosyayı değiştiriyor. Bu sohbette buna izin verdin.", "ask.yes.done": "İzin verildi",
      "ask.no.done": "İzin verilmedi: hiçbir şey değişmedi", "ask.none.done": "Zamanında cevap gelmedi: hiçbir şey değişmedi",
      "ask.stopped.done": "Durduruldu: hiçbir şey değişmedi", "ask.heard": "Duyulan",
      "ask.say": "Sesle de cevap verebilirsin: evet ya da hayır.",
      "attach.drop": "Mesajına eklemek için dosyaları bırak",
      "attach.remove": "Kaldır",
      "attach.limit": "Bir mesaja en fazla 10 dosya eklenebilir.",
      "attach.none": "Eklenemedi: bu bilgisayarda bulunamadılar.",
    },
  };

  const params = new URLSearchParams(location.search);
  let demoMode = params.has("demo");     // or the window's --demo, which the bridge reports

  function storedGet(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
  function storedSet(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* private window */ } }

  // The language the user picked here, else the one Windows lists first (sent by ui/app.py), else
  // the web view's own, which follows the display language and was English for a Turkish user.
  function initialLanguage() {
    const picked = storedGet("halcyon.lang");
    if (picked === "tr" || picked === "en") return picked;
    const given = params.get("lang");
    if (given === "tr" || given === "en") return given;
    return (navigator.language || "en").toLowerCase().startsWith("tr") ? "tr" : "en";
  }
  let lang = initialLanguage();
  const t = (key) => (TEXT[lang] && TEXT[lang][key]) || TEXT.en[key] || key;

  // ---------------------------------------------------------------- elements
  const $ = (id) => document.getElementById(id);
  const conversation = $("conversation");
  const welcome = $("welcome");
  const input = $("input");
  const send = $("send");
  const mic = $("mic");
  const status = $("status");
  const statusLabel = $("status-label");
  const mode = $("mode");
  const modeMenu = $("mode-menu");
  const meta = $("meta");
  const chatList = $("chat-list");

  let current = null;       // the assistant bubble being written
  let currentText = "";
  let state = "loading";
  let stateDetail = "";
  let attached = [];        // files dropped on the window, for the next message: {path, name, folder, size}
  let modeKey = "general";
  let modeTo = "";          // the mode being entered, while its model loads
  let micOn = false;        // what the session says, not what was last clicked
  let wakeWord = storedGet("halcyon.wake") === "on";    // answer only after "Hey Halcyon"
  let awake = true;         // with it on: false while only the call is listened for
  let micPending = false;   // a microphone request is on its way
  let sending = false;      // a message is on its way
  let typing = false;       // a typed reply is being written (the send button is the stop button)
  let stopping = false;     // the stop button was pressed
  let frame = 0;            // a render scheduled for the next frame
  let chats = [];           // [{id, title, pinned, updated}]
  let activeId = null;      // the saved chat on screen
  let projects = [];        // [{id, name, folder, instructions}]
  let projectId = null;     // the one on screen, which new chats go into; null for none
  let editing = null;       // the chat being renamed
  let draft = null;         // what has been typed into its name so far
  let moving = null;        // the chat asking "which project?"
  let confirming = null;    // the chat asking "delete?"
  let historyOn = true;
  let found = null;         // search results, or null when not searching
  let windowSettings = {};  // from the bridge: data folder, version

  // ------------------------------------------------------------- language
  function applyLanguage() {
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
    document.querySelectorAll("[data-i18n-title]").forEach((el) => { el.title = t(el.dataset.i18nTitle); });
    document.querySelectorAll("[data-i18n-aria]").forEach((el) => { el.setAttribute("aria-label", t(el.dataset.i18nAria)); });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
    document.querySelectorAll(".lang button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.lang === lang ? "true" : "false"));
    $("privacy").textContent = historyOn ? t("history.local") : t("history.off");
    closeModes();
    drawMode();
    closeProjects();
    drawProject();
    setState(state, stateDetail);
    renderChats();
    renderAttached();
    drawAddress();
  }

  document.querySelectorAll(".lang button").forEach((b) => b.addEventListener("click", () => {
    lang = b.dataset.lang;
    storedSet("halcyon.lang", lang);
    applyLanguage();
    call("set_wake_word", wakeWord, lang);
  }));

  // ------------------------------------------------------ form of address
  // One dialog, for the first start and for the settings (core/address.py).
  const addressDialog = $("address-dialog");
  const addressKinds = [...document.querySelectorAll('input[name="address"]')];
  let address = null;       // {kind, name, lady}; null until it has been chosen
  let lady = false;

  function drawAddress() {
    const kind = (addressKinds.find((r) => r.checked) || {}).value || "plain";
    const called = $("address-name").value.trim() || t("address.someone");
    document.querySelector('[data-i18n="address.name.eg"]').textContent = t("address.name.eg").replace("{name}", () => called);
    if (lady && lang === "en") document.querySelector('[data-i18n="address.formal.eg"]').textContent = t("address.formal.eg").replace("sir", "ma'am");
    else document.querySelector('[data-i18n="address.formal.eg"]').textContent = t("address.formal.eg");
    $("address-name-field").hidden = kind !== "name";
    $("address-name").required = kind === "name";
    $("address-title-field").hidden = kind !== "formal";
    document.querySelectorAll("[data-lady]").forEach((b) => b.setAttribute("aria-pressed", (b.dataset.lady === "yes") === lady ? "true" : "false"));
    const now = address || { kind: "plain", name: "" };
    $("address-now").textContent = t(`address.${now.kind}`) + (now.kind === "name" ? `: ${now.name}` : "");
  }

  function askAddress() {
    const now = address || { kind: "plain", name: "", lady: false };
    addressKinds.forEach((r) => { r.checked = r.value === now.kind; });
    $("address-name").value = now.name;
    lady = now.lady;
    $("address-problem").textContent = "";
    drawAddress();
    if (!addressDialog.open) addressDialog.showModal();
  }

  async function setAddress(kind, name, isLady) {
    if (!(await call("set_address", kind, name, isLady))) return false;
    address = { kind, name: kind === "name" ? name : "", lady: kind === "formal" && isLady };
    drawAddress();
    return true;
  }
  addressKinds.forEach((r) => r.addEventListener("change", () => { drawAddress(); if (r.value === "name") $("address-name").focus(); }));
  $("address-name").addEventListener("input", drawAddress);
  document.querySelectorAll("[data-lady]").forEach((b) => b.addEventListener("click", () => { lady = b.dataset.lady === "yes"; drawAddress(); }));
  $("address-change").addEventListener("click", askAddress);
  $("address-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const kind = addressKinds.find((r) => r.checked).value;
    if (await setAddress(kind, $("address-name").value.trim(), lady)) addressDialog.close();
    else $("address-problem").textContent = t("address.failed");
  });
  // Closed with Esc on the first start: the plain one, and not asked again.
  addressDialog.addEventListener("close", () => { if (!address) setAddress("plain", "", false); });

  // ---------------------------------------------------------------- theme
  // "light", "dark" or "system", which follows Windows, also when that changes while the window is open.
  const systemDark = matchMedia("(prefers-color-scheme: dark)");
  let theme = storedGet("halcyon.theme");
  if (theme !== "light" && theme !== "dark") theme = "system";
  const isDark = () => theme === "dark" || (theme === "system" && systemDark.matches);

  function applyTheme() {
    document.documentElement.dataset.theme = isDark() ? "dark" : "light";
    document.querySelectorAll("[data-theme-choice]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.themeChoice === theme ? "true" : "false"));
    // The title bar is the window's, not the page's. Asked of the bridge itself, so --demo has it too.
    const bridge = api();
    if (bridge && bridge.set_theme) bridge.set_theme(isDark(), theme !== "system");
  }

  function pickTheme(choice) {
    theme = choice;
    storedSet("halcyon.theme", theme);
    applyTheme();
  }
  systemDark.addEventListener("change", applyTheme);
  $("theme").addEventListener("click", () => pickTheme(isDark() ? "light" : "dark"));
  document.querySelectorAll("[data-theme-choice]").forEach((b) => b.addEventListener("click", () => pickTheme(b.dataset.themeChoice)));

  // The conversation runs under the message box, which grows with what is typed and attached: its
  // last line must still come out above it, and stay in sight when it was.
  new ResizeObserver(() => {
    const atEnd = conversation.scrollHeight - conversation.scrollTop - conversation.clientHeight < 40;
    conversation.style.setProperty("--dock-height", `${$("dock").offsetHeight}px`);
    if (atEnd) conversation.scrollTo({ top: conversation.scrollHeight, behavior: "instant" });
  }).observe($("dock"));

  // ------------------------------------------------- text: safe, lightly formatted
  function escapeHtml(s) {
    return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  // The Markdown a model writes: code fences, headings, lists, tables, inline code, bold, italic
  // and links. Everything is escaped first: replies are text from a model, and a model can be
  // made to write HTML. Only http(s) addresses become links, and they open in the browser
  // (Bridge.open_link), never inside the window.
  function inline(s) {
    const codes = [];
    s = s.replace(/`([^`\n]+)`/g, (m, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
    // An address ends at a quote or a bracket, which arrive here escaped (&quot; &#39; &lt; &gt;).
    const url = "https?:\\/\\/(?:(?!&quot;|&#39;|&lt;|&gt;)[^\\s)])+";
    s = s
      .replace(new RegExp(`\\[([^\\]\\n]+)\\]\\((${url})\\)`, "g"), '<a class="link" href="$2">$1</a>')
      .replace(new RegExp(`(^|[\\s(])(${url})`, "g"), (m, pre, address) => {
        const tail = /[.,;:!?]+$/.exec(address);           // a full stop after a link is not part of it
        const clean = tail ? address.slice(0, -tail[0].length) : address;
        return `${pre}<a class="link" href="${clean}">${clean}</a>${tail ? tail[0] : ""}`;
      })
      .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
      // Italic only when the asterisks hug a word: "2 * 3 * 4" is arithmetic, not emphasis.
      .replace(/(^|[^*\w])\*(\S(?:[^*\n]*\S)?)\*(?!\w)/g, "$1<em>$2</em>");
    return s.replace(/\u0000(\d+)\u0000/g, (m, i) => `<code>${codes[Number(i)]}</code>`);
  }

  const isTableRow = (line) => /^\s*\|.*\|\s*$/.test(line);
  const isTableRule = (line) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);
  const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => inline(c.trim()));

  function blocks(part) {
    const lines = part.split("\n");
    const out = [];
    let paragraph = [];
    const flush = () => {
      if (paragraph.join("").trim()) out.push(`<p>${paragraph.map(inline).join("<br>")}</p>`);
      paragraph = [];
    };
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const heading = /^\s{0,3}(#{1,4})\s+(.+)$/.exec(line);
      if (!line.trim()) { flush(); continue; }
      if (heading) {
        flush();
        out.push(`<h${heading[1].length + 2}>${inline(heading[2])}</h${heading[1].length + 2}>`);
        continue;
      }
      if (isTableRow(line) && i + 1 < lines.length && isTableRule(lines[i + 1])) {
        flush();
        const head = cells(line).map((c) => `<th>${c}</th>`).join("");
        const rows = [];
        i += 2;
        while (i < lines.length && isTableRow(lines[i])) {
          rows.push(`<tr>${cells(lines[i]).map((c) => `<td>${c}</td>`).join("")}</tr>`);
          i++;
        }
        i--;
        out.push(`<div class="table"><table><thead><tr>${head}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`);
        continue;
      }
      const item = /^\s{0,3}([-*+]|\d{1,3}[.)])\s+(.+)$/.exec(line);
      if (item) {
        flush();
        const ordered = /\d/.test(item[1]);
        const items = [];
        while (i < lines.length) {
          const next = /^\s{0,3}([-*+]|\d{1,3}[.)])\s+(.+)$/.exec(lines[i]);
          if (next && /\d/.test(next[1]) === ordered) { items.push(inline(next[2])); i++; continue; }
          if (lines[i].trim() && /^\s{2,}\S/.test(lines[i]) && items.length) {
            items[items.length - 1] += "<br>" + inline(lines[i].trim());   // a wrapped item
            i++;
            continue;
          }
          break;
        }
        i--;
        const start = ordered ? Number.parseInt(item[1], 10) : 1;
        const tag = ordered ? "ol" : "ul";
        const attr = ordered && start !== 1 ? ` start="${start}"` : "";
        out.push(`<${tag}${attr}>${items.map((x) => `<li>${x}</li>`).join("")}</${tag}>`);
        continue;
      }
      paragraph.push(line);
    }
    flush();
    return out.join("");
  }

  function render(text) {
    const parts = escapeHtml(text).split(/```/);
    return parts.map((part, i) => {
      if (i % 2 === 1) {
        const code = part.replace(/^[\w+-]*\n/, "");
        return `<div class="code"><pre><code>${code.replace(/\n$/, "")}</code></pre></div>`;
      }
      return blocks(part);
    }).join("");
  }

  // A link in a reply opens in the user's browser: navigating the window itself would replace
  // the whole app with the page.
  document.addEventListener("click", (e) => {
    const link = e.target.closest && e.target.closest("a.link");
    if (!link) return;
    e.preventDefault();
    const url = link.getAttribute("href");
    if (live()) call("open_link", url);
    else window.open(url, "_blank", "noopener");
  });

  // ------------------------------------------------------------------- copy
  const COPY_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3h11a2 2 0 0 1 2 2v11h-2V5H8V3Zm-3 4h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2Zm0 2v10h10V9H5Z"/></svg>';

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (e) {
      // Older web views refuse the clipboard API on a file:// page; the old way still works.
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      let ok = false;
      try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
      area.remove();
      return ok;
    }
  }

  function flashCopied(button, ok) {
    const label = button.querySelector("span");
    if (!label) return;
    label.textContent = ok ? t("copied") : t("copy.failed");
    clearTimeout(button._timer);
    button._timer = setTimeout(() => { label.textContent = t("copy"); }, 1400);
  }

  // A copy button on every code block of a bubble (drawn again whenever the bubble is).
  function decorate(bubble) {
    bubble.querySelectorAll(".code").forEach((block) => {
      if (block.querySelector(".copy-code")) return;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "copy-code";
      button.innerHTML = `${COPY_ICON}<span>${escapeHtml(t("copy"))}</span>`;
      button.addEventListener("click", async () => {
        flashCopied(button, await copyText(block.querySelector("code").textContent));
      });
      block.appendChild(button);
    });
  }

  // ---------------------------------------------------------------- drawing
  function scrollDown() { conversation.scrollTop = conversation.scrollHeight; }

  function showWelcome(show) { welcome.hidden = !show; }

  const baseName = (path) => path.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || path;

  // The files sent with a message, as text nodes: a file name is never read as Markdown.
  function sentFiles(files) {
    const list = element("div", "sent-files");
    list.append(...files.map((path) => {
      const chip = element("span", "attachment", baseName(path));
      chip.title = path;
      return chip;
    }));
    return list;
  }

  function addMessage(role, text, via, files) {
    showWelcome(false);
    const wrap = document.createElement("div");
    wrap.className = `message ${role}`;
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.innerHTML = render(text);
    bubble._raw = text;
    decorate(bubble);
    if (files && files.length) {
      bubble.append(sentFiles(files));
      bubble._raw = [text, ...files].filter(Boolean).join("\n");     // what the copy button copies
    }
    wrap.appendChild(bubble);

    const tools = document.createElement("div");
    tools.className = "message-tools";
    if (via) {
      const small = document.createElement("span");
      small.className = "via";
      small.textContent = via;
      tools.appendChild(small);
      tools.classList.add("has-via");
    }
    const copy = document.createElement("button");
    copy.type = "button";
    copy.className = "icon-sm copy";
    copy.title = t("copy");
    copy.setAttribute("aria-label", t("copy"));
    copy.innerHTML = COPY_ICON;
    copy.addEventListener("click", async () => {
      const ok = await copyText(bubble._raw || bubble.innerText);
      let note = tools.querySelector(".copied");
      if (!note) { note = document.createElement("span"); note.className = "copied"; tools.appendChild(note); }
      note.textContent = ok ? t("copied") : t("copy.failed");
      clearTimeout(copy._timer);
      copy._timer = setTimeout(() => note.remove(), 1400);
    });
    if (role === "user") tools.prepend(copy); else tools.appendChild(copy);
    wrap.appendChild(tools);

    conversation.appendChild(wrap);
    scrollDown();
    return bubble;
  }

  function setState(next, detail) {
    state = next;
    stateDetail = detail || "";
    const asleep = next === "listening" && micOn && !awake;
    status.dataset.state = asleep ? "asleep" : next;
    statusLabel.textContent = asleep ? t("status.asleep") : detail && next === "loading" ? `${t("status.loading")}…` : t(`status.${next}`);
    status.title = detail || "";
    updateControls();
  }

  function updateControls() {
    const ready = state !== "loading" && state !== "error";
    const busy = ["thinking", "transcribing", "speaking"].includes(state) && !micOn;
    input.disabled = !ready || micOn || busy;
    // While a typed reply is written, or a spoken turn waits on a question, the send button
    // becomes the stop button.
    // A spoken turn running a command it was allowed counts too (found in review).
    const writing = (typing && !micOn) || (micOn && (Object.keys(questions).length > 0 || Object.keys(running).length > 0));
    send.classList.toggle("stop", writing);
    send.innerHTML = writing ? STOP_ICON : SEND_ICON;
    send.title = writing ? t("stop") : t("send");
    send.setAttribute("aria-label", send.title);
    send.disabled = writing ? stopping : (input.disabled || sending || (!input.value.trim() && !attached.length));
    // Off while a typed reply is written: the voice loop would use the same model (review).
    mic.disabled = micPending || (!micOn && (!ready || busy));
    // The same rule for the mode: it may swap the model a reply or the voice loop is using.
    mode.disabled = !ready || busy || typing || sending || micOn || micPending;
    if (mode.disabled) closeModes();
    mic.setAttribute("aria-pressed", micOn ? "true" : "false");
    mic.title = micOn ? t("mic.off") : t("mic.on");
    input.placeholder = micOn ? t("input.voice") : t("input.placeholder");
  }

  const SEND_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.4 20.4 21 12 3.4 3.6 3 10l12 2-12 2 .4 6.4Z"/></svg>';
  const STOP_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="2"/></svg>';

  // What the reply is doing right now ("Reading report.pdf"), above the text it is writing.
  // It stays afterwards as a short record of the steps, for this window only.
  function showActivity(tool, detail) {
    if (!current) { currentText = ""; current = addMessage("assistant", ""); current.classList.add("typing"); }
    const wrap = current.parentElement;
    let box = wrap.querySelector(".activity");
    if (!box) {
      box = document.createElement("div");
      box.className = "activity";
      wrap.insertBefore(box, current);
    }
    const label = TEXT[lang][`tool.${tool}`] || TEXT.en[`tool.${tool}`] ? t(`tool.${tool}`) : t("tool.other");
    const line = document.createElement("div");
    line.className = "activity-line";
    line.textContent = detail ? `${label} ${detail}` : label;
    box.appendChild(line);
    scrollDown();
  }

  // A question about a change (core/approval.py): what will change, and two buttons. The reply
  // waits for the answer; once it is given, or the question ends, the buttons give way to what
  // happened. Everything is set as text: a file's content comes from the model.
  const questions = {};
  const settled = {};   // answered cards, which still get the tool's result
  const running = {};   // allowed commands that have not reported back: the stop button stays
  const OPERATIONS = {
    "Create File": "op.create", "Overwrite File": "op.overwrite", "Append to File": "op.append",
    "Delete File": "op.delete", "Write Sensitive File": "op.sensitive",
    "Append to Sensitive File": "op.append.sensitive", "Run Command": "op.command",
    "Download File": "op.download", "Extract Archive": "op.extract",
    "Remember": "op.remember", "Forget": "op.forget", "Use Tool": "op.tool",
  };
  const SETTLED = { yes: "ask.yes.done", no: "ask.no.done", "no answer": "ask.none.done", stopped: "ask.stopped.done",
                    error: "ask.failed.done" };

  function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function showQuestion(q) {
    if (!current) { currentText = ""; current = addMessage("assistant", ""); current.classList.add("typing"); }
    const card = element("div", "question");
    card.setAttribute("role", "group");
    const title = q.refused ? "ask.refused.title" : q.allowed ? "ask.allowed.title"
      : ({ "Run Command": "ask.title.command", "Download File": "ask.title.download",
             "Remember": "ask.title.remember", "Forget": "ask.title.forget",
             "Use Tool": "ask.title.tool" }[q.operation] || "ask.title");
    card.setAttribute("aria-label", t(title));
    card.append(element("div", "question-title", t(title)),
                element("div", "question-what", OPERATIONS[q.operation] ? t(OPERATIONS[q.operation]) : q.operation));
    if (q.command !== undefined) {
      // The command in a box of its own, whole and never scrolled, apart from the shell, folder
      // and time limit, so no line of it can pass for one of them (found in review).
      card.append(element("div", "question-label", t("ask.command")),
                  element("pre", "question-command", q.command),
                  element("pre", "question-details", q.facts || ""));
      card.dataset.command = "1";
    } else {
      card.append(element("pre", "question-details", q.details || ""));
    }
    if (q.allowed) {
      // Allowed for the chat already (core/approval.py CHAT_ALLOWED): shown, not asked. Kept as
      // a settled card, so what the tool did is still added to it.
      card.append(element("div", "question-done yes", t("ask.allowed")));
      current.parentElement.insertBefore(card, current);
      settled[q.id] = card;
      scrollDown();
      return;
    }
    if (q.refused) {
      // Refused without asking (core/approval.py): no buttons, and the reason.
      card.append(element("div", "question-done no", `${t("ask.refused")}: ${q.refused}`));
      current.parentElement.insertBefore(card, current);
      scrollDown();
      return;
    }
    if (q.preview) {
      card.append(element("div", "question-label", t("ask.content")), element("pre", "question-preview", q.preview));
    }
    const buttons = element("div", "question-buttons");
    const yes = element("button", "question-yes", t("ask.yes"));
    const no = element("button", "question-no", t("ask.no"));
    const choices = [[yes, true, false], [no, false, false]];
    if (["Create File", "Overwrite File", "Append to File"].includes(q.operation)) {
      const always = element("button", "question-always", t("ask.always"));
      always.title = t("ask.always.title");
      choices.splice(1, 0, [always, true, true]);
    }
    for (const [button, answer, always] of choices) {
      button.type = "button";
      button.addEventListener("click", async () => {
        buttons.querySelectorAll("button").forEach((b) => { b.disabled = true; });
        if (!(await call("answer", q.id, answer, always)) && questions[q.id]) {
          buttons.querySelectorAll("button").forEach((b) => { b.disabled = false; });
        }
      });
    }
    buttons.append(...choices.map(([button]) => button));
    card.append(buttons);
    if (q.spoken) card.append(element("div", "question-say", t("ask.say")));
    current.parentElement.insertBefore(card, current);
    questions[q.id] = card;
    updateControls();
    scrollDown();
  }

  // What the microphone heard as an answer, so a misheard one can be seen.
  function questionHeard(id, text) {
    const card = questions[id];
    if (!card) return;
    let line = card.querySelector(".question-heard");
    if (!line) { line = element("div", "question-heard", ""); card.append(line); }
    line.textContent = `${t("ask.heard")}: “${text}”`;
  }

  // What the tool did after the answer: the card ends with it, not with "Allowed" (found in review).
  function questionResult(id, result, recorded) {
    const card = settled[id];
    if (!card) return;
    if (running[id]) { delete running[id]; updateControls(); }
    card.append(element("div", "question-result", `${t("ask.result")}: ${result}`));
    if (!recorded) card.append(element("div", "question-result no", t("ask.unrecorded")));
  }

  function settleQuestion(id, answer) {
    const card = questions[id];
    if (!card) return;
    delete questions[id];
    settled[id] = card;
    if (answer === "yes" && card.dataset.command) running[id] = true;   // until its result arrives
    card.querySelector(".question-say")?.remove();     // answered: no longer an invitation
    updateControls();
    const done = element("div", `question-done ${answer === "yes" ? "yes" : "no"}`, t(SETTLED[answer] || "ask.no.done"));
    card.querySelector(".question-buttons").replaceWith(done);
  }

  function addNote(text) {
    const note = document.createElement("div");
    note.className = "note";
    note.textContent = text;
    conversation.appendChild(note);
    scrollDown();
  }

  function flush() {
    frame = 0;
    if (current) {
      current.innerHTML = render(currentText);
      current._raw = currentText;
      decorate(current);
    }
    scrollDown();
  }

  // A saved conversation, drawn from scratch.
  function showConversation(messages) {
    if (frame) { cancelAnimationFrame(frame); frame = 0; }
    current = null;
    currentText = "";
    conversation.querySelectorAll(".message, .note").forEach((el) => el.remove());
    messages.forEach((m) => {
      addMessage(m.role, m.text, m.via === "voice" ? t("via.voice") : "", m.files);
      if (m.status === "interrupted") addNote(t("interrupted"));
      if (m.status === "error") addNote(t("cut.error"));
      if (m.status === "stopped") addNote(t("stopped"));
    });
    showWelcome(messages.length === 0);
    conversation.scrollTop = conversation.scrollHeight;
  }

  // ------------------------------------------------------------------ chats
  const ICONS = {
    pin: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 3l6 6-2 1-3 3 1 5-2 2-4-4-5 5-1-1 5-5-4-4 2-2 5 1 3-3 1-2Z"/></svg>',
    rename: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 17.2V20h2.8l8.3-8.3-2.8-2.8L4 17.2Zm13.7-7.6a1 1 0 0 0 0-1.4l-1.9-1.9a1 1 0 0 0-1.4 0l-1.4 1.4 2.8 2.8 1.9-1.9Z"/></svg>',
    export: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 4h2v8.2l3.3-3.3 1.4 1.4L12 16l-5.7-5.7 1.4-1.4 3.3 3.3V4ZM5 18h14v2H5v-2Z"/></svg>',
    move: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h6l2 2h8a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1Zm8 4v3H8v2h4v3l4-4-4-4Z"/></svg>',
    delete: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 3h6l1 2h4v2H4V5h4l1-2Zm-3 6h12l-1 12H7L6 9Zm4 2v8h2v-8h-2Zm4 0v8h2v-8h-2Z"/></svg>',
  };

  function groupOf(chat) {
    if (chat.pinned) return "pinned";
    const day = new Date(); day.setHours(0, 0, 0, 0);
    const when = chat.updated * 1000;
    if (when >= day.getTime()) return "today";
    if (when >= day.getTime() - 86400000) return "yesterday";
    if (when >= day.getTime() - 6 * 86400000) return "week";
    return "older";
  }

  function iconButton(kind, title, onClick, extra) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `icon-sm ${extra || ""}`;
    button.title = title;
    button.setAttribute("aria-label", title);
    button.innerHTML = ICONS[kind];
    button.addEventListener("click", (e) => { e.stopPropagation(); onClick(); });
    return button;
  }

  async function exportChat(id) {
    const done = (await call("export_chat", id, lang)) || { result: "failed" };
    if (done.result === "saved") addNote(t("export.saved").replace("{name}", () => done.name));
    else if (done.result === "failed") addNote(t("export.failed"));
  }

  function renderChats() {
    chatList.innerHTML = "";
    const shown = found || chats.filter((chat) => (chat.project || null) === projectId);
    if (!shown.length) {
      const empty = document.createElement("p");
      empty.className = "empty-list";
      empty.textContent = found ? t("chats.none") : historyOn ? t(projectId === null ? "chats.empty" : "project.chats.empty") : t("history.off");
      chatList.appendChild(empty);
      return;
    }
    let group = null;
    shown.forEach((chat) => {
      const g = groupOf(chat);
      if (g !== group) {
        group = g;
        const label = document.createElement("p");
        label.className = "group-label";
        label.textContent = t(`group.${g}`);
        chatList.appendChild(label);
      }
      chatList.appendChild(chatItem(chat));
    });
  }

  function chatItem(chat) {
    const item = document.createElement("div");
    item.className = "chat-item";
    item.tabIndex = 0;
    item.setAttribute("role", "button");
    item.dataset.id = chat.id;
    if (chat.id === activeId) item.setAttribute("aria-current", "true");

    if (editing === chat.id) {
      const field = document.createElement("input");
      field.className = "chat-rename";
      // The list is drawn again whenever a reply is saved; what was typed so far survives it,
      // where before it was replaced by the old name mid-edit (found in review).
      const resumed = draft !== null;
      field.value = resumed ? draft : chat.title;
      field.maxLength = 120;
      field.addEventListener("input", () => { draft = field.value; });
      let done = false;
      const finish = (save) => {
        if (done) return;
        done = true;
        editing = null;
        draft = null;
        const title = field.value.trim();
        if (save && title && title !== chat.title) call("rename_chat", chat.id, title);
        renderChats();
      };
      field.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); finish(true); }
        if (e.key === "Escape") { e.preventDefault(); finish(false); }
        e.stopPropagation();
      });
      // Drawing the list again removes the field, which blurs it: that is not the user leaving.
      field.addEventListener("blur", () => { if (field.isConnected) finish(true); });
      field.addEventListener("click", (e) => e.stopPropagation());
      item.appendChild(field);
      setTimeout(() => {
        field.focus();
        if (resumed) field.setSelectionRange(field.value.length, field.value.length);
        else field.select();
      }, 0);
      return item;
    }

    const title = document.createElement("span");
    title.className = "chat-title";
    title.textContent = chat.title;
    title.title = chat.title;
    item.appendChild(title);
    // A search looks in every project: a chat from another one says which.
    const owner = found && (chat.project || null) !== projectId && projects.find((p) => p.id === chat.project);
    if (owner) item.appendChild(element("span", "chat-project", owner.name));

    if (confirming === chat.id) {
      item.classList.add("confirming");
      const box = document.createElement("span");
      box.className = "confirm";
      const ask = document.createElement("span");
      ask.textContent = t("confirm.delete");
      const yes = document.createElement("button");
      yes.type = "button"; yes.className = "yes"; yes.textContent = t("confirm.yes");
      const no = document.createElement("button");
      no.type = "button"; no.textContent = t("confirm.no");
      yes.addEventListener("click", async (e) => {
        e.stopPropagation();
        confirming = null;
        if (!(await call("delete_chat", chat.id))) addNote(t("busy.switch"));
        renderChats();
      });
      no.addEventListener("click", (e) => { e.stopPropagation(); confirming = null; renderChats(); });
      box.append(ask, yes, no);
      item.appendChild(box);
      return item;
    }

    if (moving === chat.id) {
      item.classList.add("moving");
      const list = element("span", "move-list");
      list.setAttribute("role", "group");
      list.setAttribute("aria-label", t("project.moveTo"));
      const done = () => { moving = null; renderChats(); };
      [{ id: null, name: t("project.none") }, ...projects].filter((p) => p.id !== (chat.project || null)).forEach((p) => {
        const to = element("button", "", p.name);
        to.type = "button";
        to.addEventListener("click", async (e) => {
          e.stopPropagation();
          if (!(await call("move_chat", chat.id, p.id))) addNote(t("busy.switch"));
          done();
          if (found) runSearch();
        });
        list.append(to);
      });
      item.addEventListener("click", (e) => { e.stopPropagation(); done(); });
      item.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(); } });
      item.append(list);
      setTimeout(() => { if (list.firstElementChild) list.firstElementChild.focus(); }, 0);
      return item;
    }

    if (chat.pinned) {
      const mark = document.createElement("span");
      mark.innerHTML = ICONS.pin;
      mark.firstChild.classList.add("pin-mark");
      item.appendChild(mark.firstChild);
    }
    const actions = document.createElement("span");
    actions.className = "chat-actions";
    actions.append(
      iconButton("pin", chat.pinned ? t("action.unpin") : t("action.pin"), () => call("pin_chat", chat.id, !chat.pinned)),
      iconButton("rename", t("action.rename"), () => { editing = chat.id; draft = null; confirming = moving = null; renderChats(); }),
      iconButton("export", t("action.export"), () => exportChat(chat.id)),
      ...(projects.length ? [iconButton("move", t("project.move"), () => { moving = chat.id; editing = confirming = null; renderChats(); })] : []),
      iconButton("delete", t("action.delete"), () => { confirming = chat.id; editing = moving = null; renderChats(); }, "danger"),
    );
    item.appendChild(actions);

    const open = async () => {
      if (chat.id === activeId) { closeSideOnNarrow(); return; }
      if (await call("open_chat", chat.id)) closeSideOnNarrow();
      else addNote(t("busy.switch"));
    };
    item.addEventListener("click", open);
    item.addEventListener("keydown", (e) => {
      if (e.target !== item) return;
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
      if (e.key === "F2") { e.preventDefault(); editing = chat.id; draft = null; renderChats(); }
      if (e.key === "Delete") { e.preventDefault(); confirming = chat.id; renderChats(); }
    });
    return item;
  }

  $("new-chat").addEventListener("click", async () => {
    if (activeId === null && !conversation.querySelector(".message")) { closeSideOnNarrow(); input.focus(); return; }
    if (await call("new_chat")) { closeSideOnNarrow(); input.focus(); }
    else addNote(t("busy.switch"));
  });

  // ---------------------------------------------------------------- sidebar
  const narrow = () => window.matchMedia("(max-width: 760px)").matches;

  function closeSideOnNarrow() { if (narrow()) document.body.classList.remove("side-open"); }

  $("toggle-side").addEventListener("click", () => {
    if (narrow()) {
      document.body.classList.toggle("side-open");
    } else {
      const hidden = document.body.classList.toggle("side-hidden");
      storedSet("halcyon.side", hidden ? "hidden" : "shown");
    }
  });
  $("scrim").addEventListener("click", () => document.body.classList.remove("side-open"));
  if (storedGet("halcyon.side") === "hidden") document.body.classList.add("side-hidden");

  // ------------------------------------------------------------------- mode
  function drawMode() { $("mode-label").textContent = t(modeTo ? `mode.to.${modeTo}` : `mode.${modeKey}`); }

  let modesAsked = 0;       // an answer that comes after the menu was closed again is dropped

  function closeModes() {
    modesAsked++;
    modeMenu.hidden = true;
    mode.setAttribute("aria-expanded", "false");
  }

  // What this computer has is asked each time: a model can be downloaded while Halcyon is open.
  async function openModes() {
    const mine = ++modesAsked;
    const found = await call("modes");
    if (mine !== modesAsked || mode.disabled || !Array.isArray(found) || !found.length) return;
    modeMenu.replaceChildren(...found.map(modeChoice));
    modeMenu.hidden = false;
    mode.setAttribute("aria-expanded", "true");
    (modeMenu.querySelector("[aria-checked=true]") || modeMenu.firstElementChild).focus();
  }

  function modeChoice(choice) {
    const item = element(choice.available ? "button" : "div", "mode-choice");
    if (choice.available) item.type = "button";
    else { item.setAttribute("aria-disabled", "true"); item.tabIndex = -1; }
    item.setAttribute("role", "menuitemradio");
    item.setAttribute("aria-checked", choice.current ? "true" : "false");
    item.append(element("span", "mode-name", t(`mode.${choice.key}`)), element("span", "mode-about", t(`mode.about.${choice.key}`)));
    if (!choice.available) {
      const size = choice.download_gb ? ` (${choice.download_gb.toLocaleString(lang)} GB)` : "";
      item.append(element("span", "mode-wait", t("mode.missing").replace("{size}", size)),
        element("code", "", `ollama pull ${choice.model}`));
      return item;
    }
    if (!choice.current && choice.seconds.length) {
      const [a, b] = choice.seconds;
      item.append(element("span", "mode-wait", t("mode.wait").replace("{s}", b ? t("mode.range").replace("{a}", a).replace("{b}", b) : a)));
    }
    item.addEventListener("click", async () => {
      closeModes();
      mode.focus();
      if (!choice.current && !(await call("set_mode", choice.key))) addNote(t("busy.switch"));
    });
    return item;
  }

  mode.addEventListener("click", () => { if (modeMenu.hidden) openModes(); else closeModes(); });
  menuKeys($("mode-box"), modeMenu, mode, closeModes);

  // A menu closes when the user goes elsewhere, and is walked with the arrow keys.
  function menuKeys(box, menu, opener, close) {
    document.addEventListener("pointerdown", (e) => { if (!box.contains(e.target)) close(); });
    box.addEventListener("focusout", (e) => { if (e.relatedTarget && !box.contains(e.relatedTarget)) close(); });
    box.addEventListener("keydown", (e) => {
      if (menu.hidden) return;
      const items = [...menu.children];
      const at = items.indexOf(document.activeElement);
      const go = { ArrowDown: at + 1, ArrowUp: at < 0 ? -1 : at - 1, Home: 0, End: -1 }[e.key];
      if (go !== undefined) { e.preventDefault(); items.at(go % items.length).focus(); }
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); opener.focus(); }
    });
  }

  // --------------------------------------------------------------- projects
  const projectButton = $("project");
  const projectMenu = $("project-menu");
  const projectDialog = $("project-dialog");
  const projectDelete = $("project-delete");
  let editingProject = null;      // the project in the dialog; null for a new one
  let projectFolder = "";
  let projectDeleteArmed = false;

  const openProject = () => projects.find((p) => p.id === projectId) || null;

  function drawProject() {
    const project = openProject();
    $("project-box").hidden = !historyOn;
    $("project-label").textContent = project ? project.name : t("project.none");
    projectButton.classList.toggle("open", !!project);
    projectButton.title = project && project.folder ? project.folder : "";
    $("project-edit").hidden = !project;
    $("welcome-title").textContent = project ? project.name : t("welcome.title");
    $("welcome-hint").textContent = t(!project ? "welcome.hint" : project.folder ? "project.hint" : "project.hint.plain");
  }

  function closeProjects() {
    projectMenu.hidden = true;
    projectButton.setAttribute("aria-expanded", "false");
  }

  function projectChoice(name, about, current, onClick, extra) {
    const item = element("button", `mode-choice ${extra || ""}`);
    item.type = "button";
    item.setAttribute("role", extra ? "menuitem" : "menuitemradio");
    if (!extra) item.setAttribute("aria-checked", current ? "true" : "false");
    item.append(element("span", "mode-name", name));
    if (about) item.append(element("span", "mode-about", about));
    item.addEventListener("click", () => { closeProjects(); projectButton.focus(); onClick(); });
    return item;
  }

  async function chooseProject(id) {
    if (id === projectId) return;
    if (await call("open_project", id)) input.focus();
    else addNote(t("busy.switch"));
  }

  function showProjects() {
    projectMenu.replaceChildren(
      projectChoice(t("project.none"), t("project.none.about"), projectId === null, () => chooseProject(null)),
      ...projects.map((p) => projectChoice(p.name, p.folder ? baseName(p.folder) : "", p.id === projectId, () => chooseProject(p.id))),
      projectChoice(t("project.new"), "", false, () => editProject(null), "new-project"));
    projectMenu.hidden = false;
    projectButton.setAttribute("aria-expanded", "true");
    projectMenu.querySelector("[aria-checked=true]").focus();
  }

  function drawFolder() {
    $("project-folder").textContent = projectFolder || t("project.nofolder");
    $("project-unpick").hidden = !projectFolder;
  }

  function editProject(project) {
    editingProject = project;
    projectFolder = project ? project.folder : "";
    projectDeleteArmed = false;
    $("project-title").textContent = t(project ? "project.edit" : "project.new");
    $("project-name").value = project ? project.name : "";
    $("project-instructions").value = project ? project.instructions : "";
    $("project-problem").textContent = "";
    projectDelete.hidden = !project;
    projectDelete.textContent = t("project.delete");
    drawFolder();
    projectDialog.showModal();
    $("project-name").focus();
  }

  projectButton.addEventListener("click", () => { if (projectMenu.hidden) showProjects(); else closeProjects(); });
  $("project-edit").addEventListener("click", () => editProject(openProject()));
  $("close-project").addEventListener("click", () => projectDialog.close());
  $("project-pick").addEventListener("click", async () => {
    const picked = await call("pick_folder", projectFolder);
    if (!picked) return;
    projectFolder = picked;
    if (!$("project-name").value.trim()) $("project-name").value = baseName(picked).slice(0, 60);
    $("project-problem").textContent = "";
    drawFolder();
  });
  $("project-unpick").addEventListener("click", () => { projectFolder = ""; drawFolder(); });
  $("project-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const done = (await call("save_project", editingProject && editingProject.id, $("project-name").value,
      projectFolder, $("project-instructions").value)) || { ok: false, reason: "failed" };
    if (done.ok) { projectDialog.close(); input.focus(); return; }
    const known = ["name", "folder", "long", "gone"].includes(done.reason) ? done.reason : "failed";
    $("project-problem").textContent = done.reason === "busy" ? t("busy.switch") : t(`project.bad.${known}`);
  });
  projectDelete.addEventListener("click", async () => {
    if (!projectDeleteArmed) { projectDeleteArmed = true; projectDelete.textContent = t("project.deleteSure"); return; }
    if (await call("delete_project", editingProject.id)) projectDialog.close();
    else $("project-problem").textContent = t("busy.switch");
  });
  menuKeys($("project-box"), projectMenu, projectButton, closeProjects);

  // ------------------------------------------------------------- events in
  function receive(event) {
    switch (event.type) {
      case "state":
        if (event.state === "loading") clearStartProblem();      // being tried again
        modeTo = (event.state === "loading" && event.mode) || "";
        drawMode();
        setState(event.state, event.detail);
        break;
      case "info":
        if (event.mode) { modeKey = event.mode; drawMode(); }
        // The speech model is named once the microphone has chosen it (large or small Whisper).
        meta.textContent = [event.model, event.speech && `Whisper ${event.speech}`, event.hardware]
          .filter(Boolean).join(" · ");
        if ("history" in event) { historyOn = !!event.history; applyLanguage(); }
        break;
      case "attach":
        attach(event.files);
        break;
      case "chats":
        chats = event.chats || [];
        if (search.value.trim()) runSearch(); else renderChats();
        break;
      case "projects":
        projects = event.projects || [];
        projectId = event.current;
        drawProject();
        renderChats();
        break;
      case "chat":
        activeId = event.id;
        renderChats();
        break;
      case "conversation":
        // Files waiting for a message belong to the chat they were dropped on (found in review).
        if (event.id !== activeId || event.id === null) clearAttached();
        activeId = event.id;
        projectId = event.project || null;
        drawProject();
        showConversation(event.messages || []);
        if (startEvent) showStartProblem(startEvent);
        renderChats();
        break;
      case "user":
        // Set here, not when send() returns: the reply can finish before that promise does,
        // and the button would stay a stop button. Events arrive in order.
        if (event.via !== "voice") { typing = true; updateControls(); }
        addMessage("user", event.text, event.via === "voice" ? t("via.voice") : "", event.files);
        if (event.via === "voice" && event.files && event.files.length) {
          attached = attached.filter((file) => !event.files.includes(file.path));
          renderAttached();
        }
        break;
      case "assistant_start":
        currentText = "";
        current = addMessage("assistant", "");
        current.classList.add("typing");
        break;
      case "delta":
        if (!current) { currentText = ""; current = addMessage("assistant", ""); }
        currentText += event.text;
        current.classList.add("typing");
        // Drawn once a frame, not once a fragment: rebuilding a long answer on every fragment
        // made the work grow with the square of its length (found in review).
        if (!frame) frame = requestAnimationFrame(flush);
        break;
      case "mic":
        micOn = !!event.on;
        micPending = false;
        awake = true;
        updateControls();
        break;
      case "awake":
        awake = !!event.awake;
        setState(state, stateDetail);
        break;
      case "assistant_done":
        if (frame) { cancelAnimationFrame(frame); flush(); }
        if (current) {
          current.classList.remove("typing");
          // An empty reply leaves nothing to show, except a question it asked: what was decided stays.
          if (!currentText.trim()) {
            if (current.parentElement.querySelector(".question")) current.remove();
            else current.parentElement.remove();
          }
        }
        current = null;
        typing = false;
        stopping = false;
        updateControls();
        if (event.status === "interrupted") addNote(t("interrupted"));
        else if (event.status === "stopped") addNote(t("stopped"));
        else if (event.status) {
          const match = /mode: (\w+)/.exec(event.status);
          if (match) { modeKey = match[1]; drawMode(); }
        }
        break;
      case "connections":
        showServers(event.servers);
        break;
      case "activity":
        showActivity(event.tool, event.detail);
        break;
      case "confirm":
        showQuestion(event);
        break;
      case "confirm_result":
        questionResult(event.id, event.result, event.recorded);
        break;
      case "confirm_heard":
        questionHeard(event.id, event.text);
        break;
      case "confirm_done":
        settleQuestion(event.id, event.answer);
        break;
      case "mode_failed":
        addNote(t("mode.failed").replace("{mode}", t(`mode.${modeKey}`)));
        break;
      case "start_failed":
        showStartProblem(event);
        break;
      case "error": {
        const bubble = addMessage("assistant", event.message);
        bubble.parentElement.classList.add("error");
        break;
      }
    }
  }

  // Halcyon could not start: what is wrong in the user's language, and what can be done about it.
  // The message goes when it is tried again, so a second failure does not stack under the first.
  // It is drawn again under a saved chat that is opened meanwhile: it holds the only way on.
  let startProblem = null;      // the message
  let startEvent = null;        // what it says, until it is tried again
  function clearStartProblem() {
    if (startProblem) startProblem.remove();
    startProblem = startEvent = null;
  }
  function showStartProblem(event) {
    clearStartProblem();
    startEvent = event;
    const reason = ["ollama_missing", "ollama_silent", "model_missing"].includes(event.reason) ? event.reason : "other";
    const bubble = addMessage("assistant", "");
    startProblem = bubble.parentElement;
    startProblem.classList.add("error");
    bubble.append(element("p", "", t(`start.${reason}`).replace("{model}", event.model || "")));
    if (reason === "other" && event.detail) bubble.append(element("p", "start-detail", event.detail));
    bubble._raw = bubble.innerText;
    const buttons = element("div", "question-buttons");
    const retry = element("button", "question-yes", t("start.retry"));
    retry.type = "button";
    retry.addEventListener("click", async () => {
      retry.disabled = true;
      if (!(await call("retry"))) retry.disabled = false;
    });
    buttons.append(retry);
    if (reason !== "ollama_silent") {
      const setup = element("button", "", t("start.setup"));
      setup.type = "button";
      setup.addEventListener("click", async () => { if (!(await call("open_setup"))) addNote(t("start.setup.failed")); });
      buttons.append(setup);
    }
    bubble.append(buttons);
    scrollDown();
  }

  // ------------------------------------------------------------ actions out
  const api = () => (window.pywebview && window.pywebview.api) || null;
  const live = () => !demoMode && !!api();

  // A call to the bridge; false when it refuses or fails. In the demo, the in-memory one.
  async function call(name, ...args) {
    const target = live() ? api() : demoApi;
    try {
      return await target[name](...args);
    } catch (e) {
      return false;
    }
  }

  // ---------------------------------------------------------------- attached files
  // A web page is not told where a dropped file lives, only its name: ui/app.py reads the full
  // paths and sends them as an "attach" event. They are sent beside the text, never inside it
  // (core/attachments.py says why), and the saved chat keeps them beside it too.
  const ATTACH_LIMIT = 10;
  const REMOVE_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6.4 5 5.6 5.6L17.6 5 19 6.4 13.4 12l5.6 5.6-1.4 1.4-5.6-5.6L6.4 19 5 17.6l5.6-5.6L5 6.4 6.4 5Z"/></svg>';

  function fileSize(bytes) {
    if (!bytes) return "";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  function renderAttached() {
    const box = $("attachments");
    box.replaceChildren(...attached.map((file) => {
      const chip = element("span", "attachment");
      chip.title = file.path;
      chip.append(element("span", "attachment-name", file.folder ? `${file.name}/` : file.name));
      const size = fileSize(file.size);
      if (size) chip.append(element("span", "attachment-size", size));
      const remove = element("button", "attachment-remove");
      remove.type = "button";
      remove.title = `${t("attach.remove")}: ${file.name}`;
      remove.setAttribute("aria-label", remove.title);
      remove.innerHTML = REMOVE_ICON;
      remove.addEventListener("click", () => {
        attached = attached.filter((other) => other !== file);
        renderAttached();
        input.focus();
      });
      chip.append(remove);
      return chip;
    }));
    box.hidden = attached.length === 0;
    if (live()) call("set_attached", attached.map((file) => file.path));    // a spoken message takes them too
    updateControls();
  }

  function attach(files) {
    const given = (Array.isArray(files) ? files : []).filter((file) => file && typeof file.path === "string" && file.path);
    if (!given.length) { addNote(t("attach.none")); return; }
    let full = false;
    for (const file of given) {
      if (attached.some((other) => other.path === file.path)) continue;
      if (attached.length >= ATTACH_LIMIT) { full = true; break; }
      attached.push({ path: file.path, name: String(file.name || file.path), folder: !!file.folder, size: Number(file.size) || 0 });
    }
    if (full) addNote(t("attach.limit"));
    renderAttached();
    if (!input.disabled) input.focus();
  }

  function clearAttached() { attached = []; renderAttached(); }

  // The hint while files are dragged over the window. Dragged text is not files: no hint.
  let dragDepth = 0;
  const draggingFiles = (e) => !!(e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files"));
  document.addEventListener("dragenter", (e) => {
    if (!draggingFiles(e)) return;
    dragDepth += 1;
    document.body.classList.add("dropping");
  });
  document.addEventListener("dragleave", (e) => {
    if (!draggingFiles(e)) return;
    dragDepth = Math.max(0, dragDepth - 1);
    if (!dragDepth) document.body.classList.remove("dropping");
  });
  document.addEventListener("dragover", (e) => { if (draggingFiles(e)) e.preventDefault(); });
  document.addEventListener("drop", (e) => {
    dragDepth = 0;
    document.body.classList.remove("dropping");
    if (!draggingFiles(e)) return;
    e.preventDefault();            // never open the file in place of the page
    // In a plain browser there is no bridge to read the paths: the names stand in, for design work.
    if (!live()) attach(Array.from(e.dataTransfer.files).map((file) => ({ path: file.name, name: file.name, size: file.size })));
  });

  async function submit() {
    const text = input.value.trim();
    if ((!text && !attached.length) || input.disabled || sending) return;
    const sent = attached.slice();
    const paths = sent.map((file) => file.path);
    if (!live()) {
      input.value = "";
      clearAttached();
      autosize();
      demoReply(text, paths);
      return;
    }
    sending = true;
    updateControls();
    const accepted = await call("send", text, paths, lang);
    sending = false;
    // Cleared only once the session has taken it; a rejected message stays in the box (review).
    if (accepted) {
      if (input.value.trim() === text) input.value = "";
      attached = attached.filter((file) => !sent.includes(file));
      renderAttached();
    } else {
      addNote(t("busy"));
    }
    autosize();
  }

  function autosize() {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 180)}px`;
    input.style.overflowY = input.scrollHeight > 180 ? "auto" : "hidden";
    updateControls();
  }

  send.addEventListener("click", async () => {
    if (!send.classList.contains("stop")) { submit(); return; }
    stopping = true;
    updateControls();
    if (!(await call("stop"))) { stopping = false; updateControls(); }
  });
  input.addEventListener("input", autosize);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); }
  });
  mic.addEventListener("click", async () => {
    const want = !micOn;
    if (!live()) {
      receive({ type: "mic", on: want });
      if (want && wakeWord) receive({ type: "awake", awake: false });
      receive({ type: "state", state: want ? "listening" : "ready" });
      return;
    }
    micPending = true;
    updateControls();
    const ok = await call("mic", want);
    // The session's "mic" event is what turns the button on or off; a refused request only
    // releases it (found in review: the page stayed "on" after a refused or failed start).
    if (!ok) micPending = false;
    updateControls();
  });

  // ----------------------------------------------------------------- search
  const search = $("chat-search");
  let searchTimer = 0;
  let searchSeq = 0;

  async function runSearch() {
    const query = search.value.trim();
    // Counted for an empty box too, so a search still on its way cannot fill it again (review).
    const mine = ++searchSeq;
    if (!query) { found = null; renderChats(); return; }
    const result = await call("search_chats", query);
    if (mine !== searchSeq) return;               // a newer search has started
    found = Array.isArray(result) ? result : [];
    renderChats();
  }

  search.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(runSearch, 150);
  });
  search.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      // Leaving the search is not "stop the reply" (found in review).
      e.stopPropagation();
      clearTimeout(searchTimer);
      search.value = "";
      runSearch();
      search.blur();
    }
  });

  // --------------------------------------------------------------- settings
  const dialog = $("settings");
  const deleteAll = $("delete-all");
  let deleteArmed = false;

  function fillSettings() {
    const folder = windowSettings.data_folder || "";
    const note = $("settings-chats");
    note.textContent = historyOn ? t("settings.count").replace("{n}", chats.length) : t("history.off");
    if (historyOn && folder) {
      const path = document.createElement("code");
      path.className = "settings-path";
      path.textContent = folder;
      note.append(document.createElement("br"), path);
    }
    $("open-folder").hidden = !folder || !live();
    $("wake-word").checked = wakeWord;
    deleteAll.hidden = !historyOn || !chats.length;
    deleteArmed = false;
    deleteAll.textContent = t("settings.deleteAll");
    $("settings-model").textContent = meta.textContent || "-";
    $("settings-version").textContent = t("settings.version").replace("{v}", windowSettings.version || "dev");
    const keys = [["Enter", "key.send"], ["Shift+Enter", "key.newline"], ["Ctrl+N", "key.new"],
      ["Ctrl+K", "key.search"], ["Esc", "key.stop"], ["F2", "key.rename"], ["Ctrl+,", "key.settings"]];
    const list = $("settings-keys");
    list.innerHTML = "";
    keys.forEach(([key, what]) => {
      const dt = document.createElement("dt");
      const kbd = document.createElement("kbd");
      kbd.textContent = key;
      dt.appendChild(kbd);
      const dd = document.createElement("dd");
      dd.textContent = t(what);
      list.append(dt, dd);
    });
  }

  // What is remembered. Asked for each time: the assistant can add to it during a chat.
  $("wake-word").addEventListener("change", () => {
    wakeWord = $("wake-word").checked;
    storedSet("halcyon.wake", wakeWord ? "on" : "off");
    call("set_wake_word", wakeWord, lang);
  });

  const forgetAll = $("forget-all");
  let forgetArmed = false;

  // What was asked before a change, and the answers (core/approval.py AuditLog.recent). Paths and
  // results come from the computer: set as text.
  async function fillHistory() {
    const records = live() ? ((await call("approval_history")) || []) : demoHistory();
    $("history-note").textContent = records.length ? t("history.note") : t("history.none");
    $("approvals").replaceChildren(...records.map((r) => {
      const item = element("li", "approval", "");
      const when = String(r.time || "").replace("T", " ").slice(0, 16);
      const answer = r.answer === "refused" ? t("history.refused")
        : r.via === "allowed for this chat" ? t("ask.allowed")
        : t(SETTLED[r.answer] || "ask.none.done") + (r.via === "voice" ? ` (${t("history.voice")})` : "");
      const head = element("div", "approval-head", "");
      head.append(element("span", "approval-what", OPERATIONS[r.operation] ? t(OPERATIONS[r.operation]) : r.operation),
                  element("span", `approval-answer ${r.answer === "yes" ? "yes" : "no"}`, answer),
                  element("span", "approval-time", when));
      item.append(head, element("div", "approval-details", String(r.details || "")));
      if (r.result) item.append(element("div", "approval-result", `${t("history.result")}: ${r.result}`));
      return item;
    }));
  }
  function demoHistory() {
    return [
      { time: "2026-12-18T11:03:02", operation: "Run Command", details: "Command: python deneme.py\nShell: PowerShell", answer: "yes", via: "screen", result: "✓ The command finished." },
      { time: "2026-12-18T11:02:54", operation: "Create File", details: "Path: C:/Users/me/Desktop/deneme.py\nSize: 387 bytes", answer: "yes", via: "voice", result: "✓ File written successfully" },
      { time: "2026-12-18T10:58:10", operation: "Delete File", details: "Path: C:/Users/me/notes.txt", answer: "no", via: "screen", result: "" },
    ];
  }
  $("open-record").addEventListener("click", () => call("open_data_folder"));

  async function fillFacts() {
    const on = !!windowSettings.memory || !live();
    $("memory-box").hidden = !on;
    $("memory-note").textContent = on ? t("memory.note") : t("memory.off");
    if (!on) return;
    const facts = (await call("facts")) || [];
    $("facts").replaceChildren(...facts.map((fact) => {
      const item = element("li", "", "");
      const forget = iconButton("delete", t("memory.forget"), async () => { await call("delete_fact", fact.id); fillFacts(); }, "danger");
      item.append(element("span", "", fact.text), forget);
      return item;
    }));
    forgetAll.hidden = !facts.length;
    forgetArmed = false;
    forgetAll.textContent = t("memory.forgetAll");
  }

  $("fact-add").addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = $("fact-text").value.trim();
    if (!text) return;
    const done = (await call("add_fact", text)) || { ok: false, reason: "failed" };
    const known = ["known", "full", "long"].includes(done.reason) ? done.reason : "failed";
    $("fact-problem").textContent = done.ok ? "" : t(`memory.${known}`);
    if (done.ok) { $("fact-text").value = ""; fillFacts(); }
  });
  forgetAll.addEventListener("click", async () => {
    if (!forgetArmed) { forgetArmed = true; forgetAll.textContent = t("memory.forgetSure"); return; }
    await call("delete_all_facts");
    fillFacts();
  });

  // Programs that lend their tools (core/mcp.py). Names and problems come from them: set as text.
  function showServers(servers) {
    $("mcp-servers").replaceChildren(...servers.map((s) => {
      const item = element("li", "", "");
      const state = s.state === "on" ? t("mcp.tools").replace("{n}", s.tools.length)
        : s.state === "starting" ? t("mcp.starting") : s.state === "off" ? t("mcp.disabled")
        : `${t("mcp.failed")}: ${s.problem}`;
      const more = s.left_out ? ` · ${t("mcp.left").replace("{n}", s.left_out)}` : s.shortened ? ` · ${t("mcp.short")}` : "";
      const line = element("span", s.state === "failed" ? "failed" : "", `${s.name}: ${state}${more}`);
      line.title = s.tools.join(", ");
      item.append(line);
      return item;
    }));
  }
  async function fillConnections() {
    const found = (await call("connections")) || { on: false, text: "", problem: "", servers: [] };
    $("mcp-note").textContent = t(found.on ? "mcp.note" : "mcp.off");
    $("mcp-edit").hidden = !found.on;
    $("mcp-text").value = found.text || '{\n  "mcpServers": {\n  }\n}';
    $("mcp-problem").textContent = found.problem;
    showServers(found.servers);
  }
  $("mcp-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const done = (await call("save_connections", $("mcp-text").value)) || { ok: false, problem: "" };
    $("mcp-problem").textContent = done.ok ? "" : done.problem;
  });

  function openSettings() { fillHistory(); fillConnections(); fillSettings(); $("fact-problem").textContent = ""; fillFacts(); if (!dialog.open) dialog.showModal(); }

  $("open-settings").addEventListener("click", openSettings);
  $("close-settings").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });   // the backdrop
  $("open-folder").addEventListener("click", () => call("open_data_folder"));
  deleteAll.addEventListener("click", async () => {
    // Two clicks: the first arms it and says so; the second deletes everything.
    if (!deleteArmed) { deleteArmed = true; deleteAll.textContent = t("settings.deleteSure"); return; }
    if (await call("delete_all_chats")) {
      search.value = "";
      found = null;
      dialog.close();
      addNote(t("settings.deleted"));
    } else {
      dialog.close();
      addNote(t("busy.switch"));
    }
  });

  // --------------------------------------------------------------- keyboard
  document.addEventListener("keydown", (e) => {
    const mod = e.ctrlKey || e.metaKey;
    if (mod && (projectDialog.open || addressDialog.open)) return;       // half-written: a shortcut must not act behind it
    if (mod && e.key.toLowerCase() === "n") { e.preventDefault(); $("new-chat").click(); }
    else if (mod && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (narrow()) document.body.classList.add("side-open");
      document.body.classList.remove("side-hidden");
      search.focus();
      search.select();
    } else if (mod && e.key === ",") { e.preventDefault(); openSettings(); }
    else if (e.key === "Escape" && send.classList.contains("stop") && !document.querySelector("dialog[open]")) { e.preventDefault(); send.click(); }
  });

  window.halcyon = { receive };

  // ------------------------------------------------------------------ demo
  // Sample chats in memory, answering like the bridge does, so every control can be tried.
  const demoStore = { next: 4, chats: [], messages: {}, facts: [], projects: [] };
  const demoApi = {
    chats: () => demoStore.chats,
    new_chat: () => demoApi.open_project(projectId),
    open_chat: (id) => {
      if (!demoStore.messages[id]) return false;
      const chat = demoStore.chats.find((c) => c.id === id);
      receive({ type: "conversation", id, messages: demoStore.messages[id], project: chat.project || null });
      return true;
    },
    open_project: (id) => { receive({ type: "conversation", id: null, messages: [], project: id }); return true; },
    pick_folder: () => "C:/Users/demo/Documents/robot-kol",
    save_project: (id, name, folder, instructions) => {
      if (!name.trim()) return { ok: false, reason: "name" };
      const fields = { name: name.trim(), folder, instructions };
      if (id === null) {
        id = demoStore.next++;
        demoStore.projects.push({ id, ...fields });
        demoApi.open_project(id);
      } else Object.assign(demoStore.projects.find((p) => p.id === id), fields);
      receive({ type: "projects", projects: demoStore.projects, current: projectId });
      return { ok: true, id };
    },
    move_chat: (id, project) => {
      demoStore.chats.find((c) => c.id === id).project = project;
      receive({ type: "projects", projects: demoStore.projects, current: id === activeId ? project : projectId });
      demoChats();
      return true;
    },
    delete_project: (id) => {
      demoStore.projects = demoStore.projects.filter((p) => p.id !== id);
      demoStore.chats.forEach((c) => { if (c.project === id) c.project = null; });
      receive({ type: "projects", projects: demoStore.projects, current: projectId === id ? null : projectId });
      demoChats();
      return true;
    },
    search_chats: (q) => {
      const words = q.toLocaleLowerCase("tr").split(/\s+/).filter(Boolean);
      return demoStore.chats.filter((c) => {
        const body = [c.title, ...(demoStore.messages[c.id] || []).map((m) => m.text)].join(" ").toLocaleLowerCase("tr");
        return words.every((w) => body.includes(w));
      });
    },
    delete_all_chats: () => {
      demoStore.chats = [];
      demoStore.messages = {};
      receive({ type: "conversation", id: null, messages: [], project: projectId });
      demoChats();
      return true;
    },
    open_data_folder: () => false,
    set_address: (kind, name) => kind !== "name" || !!name,
    set_wake_word: (on) => { if (micOn) receive({ type: "awake", awake: !on }); return true; },
    facts: () => demoStore.facts,
    connections: () => ({ on: true, text: demoStore.mcp || "", problem: "", servers: demoStore.servers || [] }),
    save_connections: (text) => {
      let found;
      try { found = JSON.parse(text).mcpServers || {}; } catch (e) { return { ok: false, problem: String(e.message) }; }
      demoStore.mcp = text;
      demoStore.servers = Object.keys(found).map((name) => ({ name, state: "on", problem: "", tools: ["example"], left_out: 0 }));
      receive({ type: "connections", servers: demoStore.servers });
      return { ok: true, problem: "" };
    },
    add_fact: (text) => {
      if (demoStore.facts.some((f) => f.text === text)) return { ok: false, reason: "known" };
      demoStore.facts.push({ id: demoStore.next++, text });
      return { ok: true };
    },
    delete_fact: (id) => { demoStore.facts = demoStore.facts.filter((f) => f.id !== id); return true; },
    delete_all_facts: () => { demoStore.facts = []; return true; },
    export_chat: () => ({ result: "cancelled" }),
    stop: () => demoStop(),
    modes: () => [
      { key: "general", available: true, model: "mimo-v2.6:9b", download_gb: 0, seconds: modeKey === "deep" ? [15, 30] : [] },
      { key: "deep", available: !params.has("nodeep"), model: "gemma4:26b-a4b", download_gb: 18, seconds: modeKey === "deep" ? [] : [30, 120] },
      { key: "research", available: true, model: "mimo-v2.6:9b", download_gb: 0, seconds: modeKey === "deep" ? [15, 30] : [] },
    ].map((m) => ({ ...m, current: m.key === modeKey })),
    set_mode: (key) => {
      receive({ type: "state", state: "loading", detail: "Changing the mode", mode: key });
      setTimeout(() => {
        receive({ type: "info", model: key === "deep" ? "gemma4:26b-a4b" : "mimo-v2.6:9b", hardware: "NVIDIA GeForce RTX 4060 Laptop GPU", mode: key });
        receive({ type: "state", state: "ready" });
      }, 1200);
      return true;
    },
    rename_chat: (id, title) => demoEdit(id, (c) => { c.title = title; }),
    pin_chat: (id, pinned) => demoEdit(id, (c) => { c.pinned = pinned; }),
    delete_chat: (id) => {
      demoStore.chats = demoStore.chats.filter((c) => c.id !== id);
      delete demoStore.messages[id];
      if (id === activeId) receive({ type: "conversation", id: null, messages: [], project: projectId });
      demoChats();
      return true;
    },
  };

  function demoEdit(id, change) {
    const chat = demoStore.chats.find((c) => c.id === id);
    if (!chat) return false;
    change(chat);
    demoChats();
    return true;
  }

  function demoChats() {
    const sorted = demoStore.chats.slice().sort((a, b) => (b.pinned - a.pinned) || (b.updated - a.updated));
    receive({ type: "chats", chats: sorted });
  }

  function demoReply(text, files) {
    let id = activeId;
    if (id === null) {
      id = demoStore.next++;
      demoStore.chats.push({ id, title: (text || baseName(files[0])).slice(0, 48), pinned: false, updated: Date.now() / 1000, project: projectId });
      demoStore.messages[id] = [];
      receive({ type: "chat", id });
    }
    const answer = lang === "tr"
      ? "Bu bir **önizleme**: model bağlı değil. Gerçek pencereyi `python -m ui` ile aç."
      : "This is a **preview**: no model is connected. Open the real window with `python -m ui`.";
    const reply = { role: "assistant", text: "", via: "text", status: "" };
    demoStore.messages[id].push({ role: "user", text, via: "text", status: "", files }, reply);
    const chat = demoStore.chats.find((c) => c.id === id);
    if (chat) chat.updated = Date.now() / 1000;
    const steps = [
      () => receive({ type: "user", text, via: "text", files }),
      () => receive({ type: "state", state: "thinking" }),
      () => receive({ type: "assistant_start" }),
    ];
    answer.split(/(?<= )/).forEach((w) => steps.push(() => { reply.text += w; receive({ type: "delta", text: w }); }));
    steps.push(() => demoFinish(`mode: ${modeKey} | request: chat tier 0`));
    demoReplying = { reply };
    demoTimers = steps.map((step, i) => setTimeout(step, 60 * i));
  }

  // The stop button in the preview: the rest of the scheduled reply is dropped, the part shown stays.
  let demoTimers = [];
  let demoReplying = null;

  function demoFinish(status) {
    if (!demoReplying) return false;
    demoTimers.forEach(clearTimeout);
    demoTimers = [];
    demoReplying.reply.status = status;
    demoReplying = null;
    receive({ type: "assistant_done", status });
    receive({ type: "state", state: "ready" });
    demoChats();
    return true;
  }

  function demoStop() { return demoFinish("stopped"); }

  function demo() {
    const tr = lang === "tr";
    const now = Date.now() / 1000;
    const log = [
      { role: "user", text: tr ? "logs klasöründeki server.log dosyasında en son hata ne?" : "What was the last error in logs/server.log?", via: "text", status: "" },
      { role: "assistant", text: tr ? "Son hata 2951. satırda: **disk kotası aşılmış**, `/var/data` klasörüne yazılamamış." : "The last error is on line 2951: the **disk quota was exceeded**, so nothing could be written to `/var/data`.", via: "text", status: "" },
    ];
    const code = [
      { role: "user", text: tr ? "calc.py'deki average fonksiyonunda hata ne?" : "What is wrong with average() in calc.py?", via: "voice", status: "" },
      { role: "assistant", text: tr ? "Döngü 1'den başlıyor, bu yüzden ilk eleman toplanmıyor:\n\n```python\nfor i in range(1, len(values)):\n    total += values[i]\n```\n\n`range(len(values))` olmalı." : "The loop starts at 1, so the first value is never added:\n\n```python\nfor i in range(1, len(values)):\n    total += values[i]\n```\n\nIt should be `range(len(values))`.", via: "voice", status: "" },
    ];
    const dict = [
      { role: "user", text: tr ? "Python'da dict nedir?" : "What is a dict in Python?", via: "text", status: "" },
      { role: "assistant", text: tr ? "Anahtar-değer çiftlerini tutan bir yapı: `{\"a\": 1}`." : "A structure of key-value pairs: `{\"a\": 1}`.", via: "text", status: "" },
    ];
    demoStore.chats = [
      { id: 1, title: tr ? "Sunucu günlüğündeki son hata" : "The last error in the server log", pinned: true, updated: now - 3 * 86400 },
      { id: 2, title: tr ? "average fonksiyonundaki hata" : "The bug in average()", pinned: false, updated: now - 600 },
      { id: 3, title: tr ? "Python'da dict" : "Dicts in Python", pinned: false, updated: now - 30 * 3600 },
      { id: 4, title: tr ? "Servo motorların ayarı" : "Tuning the servo motors", pinned: false, updated: now - 7200, project: 103 },
    ];
    demoStore.next = 200;
    demoStore.projects = [{ id: 103, name: tr ? "Robot kol" : "Robot arm", folder: "C:/Users/demo/Projects/robot-arm", instructions: tr ? "Kısa cevap ver. Kod MicroPython." : "Answer briefly. The code is MicroPython." }];
    receive({ type: "projects", projects: demoStore.projects, current: null });
    demoStore.facts = [{ id: 101, text: tr ? "Kullanıcının tezi sualtı robotları hakkında." : "The user's thesis is about underwater robots." },
      { id: 102, text: tr ? "Kullanıcı Python 3.10 kullanıyor." : "The user uses Python 3.10." }];
    demoStore.messages = { 1: log, 2: code, 3: dict, 4: dict };
    receive({ type: "info", model: "mimo-v2.6:9b", hardware: "NVIDIA GeForce RTX 4060 Laptop GPU", mode: "general" });
    receive({ type: "state", state: "ready" });
    demoChats();
    receive({ type: "conversation", id: 2, messages: code });
  }

  // ------------------------------------------------------------------ start
  applyLanguage();
  setState("loading");
  let started = false;
  const BRIDGE_WAIT_MS = 30000;
  // The window's settings come from the bridge, not the address: WebView2 could not open
  // index.html?demo=1 at all ("File not found"). A browser preview still uses ?demo and ?lang.
  let noBridge = null;      // the message shown when the bridge was late; removed if it comes after all
  async function begin() {
    if (started) return;
    started = true;
    if (noBridge) { noBridge.remove(); noBridge = null; setState("loading"); }
    applyTheme();
    if (!api()) { demo(); return; }
    let settings = {};
    try { settings = (await api().settings()) || {}; } catch (e) { settings = {}; }
    if (!storedGet("halcyon.lang") && (settings.language === "tr" || settings.language === "en")) {
      lang = settings.language;
      applyLanguage();
    }
    if (settings.demo) demoMode = true;
    windowSettings = settings;
    address = settings.address || null;
    drawAddress();
    if (live() && !address) askAddress();
    if (live()) { call("set_wake_word", wakeWord, lang); api().ready(); } else demo();
  }
  window.addEventListener("pywebviewready", begin);
  // The window is Edge WebView2, which gives every page window.chrome.webview; a browser does not,
  // whether it opens the page over http or as a file, and plays the demo. The window waits for
  // its bridge however long it takes: a timer there would turn a slow start into the demo, with
  // sample chats that looked real. If the bridge never comes, it says so instead, and takes the
  // message back if the bridge comes after all.
  const inWindow = !!(window.chrome && window.chrome.webview);
  if (api() && typeof api().ready === "function") begin();   // the bridge came before this script
  else if (!inWindow) setTimeout(() => { if (!window.pywebview) begin(); }, 300);
  else setTimeout(() => {
    if (started) return;
    setState("error");
    noBridge = addMessage("assistant", t("no.bridge")).parentElement;
    noBridge.classList.add("error");
  }, BRIDGE_WAIT_MS);
})();

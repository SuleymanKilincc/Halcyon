# The window

`python -m ui` (or `start_halcyon_gui.bat`) opens Halcyon in a desktop window. It has:

- the conversation, drawn from the Markdown models write (headings, lists, tables, code, links), with a copy button on every message and every code block;
- the tools a reply uses, shown above it as it works ("Reading report.pdf", "Searching the web for ...");
- a stop button in place of the send button while a reply is written;
- a card that asks before any file is created, changed or deleted, and a log of what was done (below);
- the saved chats on the left, which you can search, open, rename, pin, save as Markdown and delete;
- settings (the gear, or Ctrl+,): where chats are kept, delete them all, the model, the shortcuts;
- the mode in the header, which opens a menu of the modes this computer has;
- a live status: loading, ready, listening, thinking or speaking;
- a message box and a microphone button.

It is the same assistant as `python -m voice.cli`: the same model, tools, modes and safety rules.

The direction is a workspace in the spirit of Claude Code and Cursor, with Halcyon's own take on it: local, spoken as well as typed, and asking before it does anything. Past conversations are the first part of that. Still to come: projects, the context a conversation uses, and a panel that shows code and sources.

## How it is built

| Part | What it does |
|---|---|
| `ui/session.py` | One conversation as a stream of small events: `state`, `user`, `delta`, `assistant_done`, `error`, `info`, `chats`, `chat`, `projects` and `conversation`. It loads the model, answers typed messages and runs the voice loop on background threads, so the window never freezes. It saves what it shows and switches between chats. It has no window code, so it is tested without one (`tests/test_ui_session.py`, `tests/test_history.py`). |
| `ui/history.py` | The saved chats, in one SQLite file in your own data folder (`%LOCALAPPDATA%\Halcyon\history.db`). |
| `ui/app.py` | The window, drawn by the web view Windows already has (Edge WebView2) through pywebview. It also holds the bridge the page calls: `settings`, `set_theme`, `ready`, `send`, `mic`, `stop`, `retry`, `open_setup`, `modes`, `set_mode`, `answer`, `chats`, `new_chat`, `open_chat`, `rename_chat`, `pin_chat`, `export_chat`, `delete_chat`, `facts`, `add_fact`, `delete_fact`, `delete_all_facts`. Every public attribute of the bridge is reachable from the page, so it has only those, and a test keeps it that way. |
| `ui/web/` | The page: HTML, CSS and a small script. Replies are escaped before the little formatting there is (code blocks, inline code, bold), because a model can be made to write HTML. |

**Design.** Glass, in two themes: light panes over a pale blue wallpaper, or dark ones over near black, with one turquoise accent in both. The conversation passes under the header and the message box. Motion happens only where the state changes, and none at all when the system asks for reduced motion.

- **Theme.** Light, dark, or the same as Windows, which is the default. The button at the top right switches, and Settings > Appearance has all three. The choice is remembered. On Windows 11 the title bar takes the page's own background colour (`Bridge.set_theme`).
- **Blur only where something moves behind it:** the header, the message box and what lies behind a dialog. The language model uses the same graphics card, so the wallpaper is still and the other panes are only see-through.
- **Readable on every part of the wallpaper.** On 21 December 2026 the contrast of each text colour was computed over each pane at the strongest point of each wallpaper colour. Every pairing the page uses reaches 4.5:1, the usual minimum for small text.
- **Less transparency** when Windows is set to that (Settings > Accessibility > Visual effects).

**Language.** The labels are Turkish or English. The default is the first language in Windows Settings > Language. The web view's own choice was not used because it follows the display language, which was English on a machine whose user writes Turkish. The TR/EN switch at the bottom of the chat list changes it, and the choice is remembered.

**Form of address.** The first start asks how Halcyon should address the user, and Settings > Form of address changes it at any time. The choice counts from the next message, in the voice command line from its next start.

| Form | Turkish | English |
|---|---|---|
| Plain (the default) | "siz", no title | no title |
| Casual | "sen", no title | no title, more relaxed |
| Formal | "siz", now and then "efendim" | now and then "sir" or "ma'am" |
| By name | "sen", now and then the name | now and then the name |

- The choice is one small file, `address.json`, beside the chats (`core/address.py`). Closing the question with Esc keeps the plain form.
- It is a line at the end of the system prompt, with only what the language of the turn needs. A model that gets a note after each question (MiMo) is reminded there of "siz" or "sen" too.
- The sentences Halcyon says without the model, such as "Bunu tamamlayamadım.", hold no title and neither "siz" nor "sen", so they suit every form.
- **It is not kept to every time.** `python -m bench.address_eval` counts it. On 26 December 2026, one run with MiMo: the form was right in 26 of 28 Turkish answers and in all 20 English ones. The two faults were one "siz" in a casual answer and one "sen" in a formal one. In English the name came in all four replies, more often than asked.
- **It costs nothing measurable.** The code before and after it, measured on the same day with the same model (typed, answers without a fault): Turkish 54 and 59 of 100, English 56 and 58 of 100 (two seeds). All 15 file tasks passed. Results of an earlier day are no fair comparison: the old code had 37 of 50 in English the day before and 56 of 100 on this one.

## Starting

Ollama runs the model, and it normally starts with Windows. When it is not running, the window starts it itself (`core/ollama_server.py`), without a console. A server that was already running is used and left running. One that the window started ends when the window closes, with the model's own process, so the graphics memory comes back. On Windows both are held in a job object, so they end even if Halcyon is killed.

If Halcyon cannot start, a message says why in the window's language, and what can be done:

| What is wrong | Buttons |
|---|---|
| Ollama is not installed | Try again, Open setup |
| Ollama does not answer within 30 seconds, or is on another computer | Try again |
| The model this computer would use has not been downloaded | Try again, Open setup |
| Anything else, with the error itself | Try again, Open setup |

"Open setup" opens `install.bat` in Halcyon's own folder, which asks before it downloads anything. The message stays when a saved chat is opened, because it holds the only way on.

**Measured** on 15 December 2026, on the development laptop with Ollama closed: the session started the server, loaded `qwen3.5:9b` fully on the GPU and was ready in 49 s, read an attached file in both of two turns, and 2 s after closing no Ollama process was left and the card was back from 6722 to the 1382 MiB in use before.

## Choosing the mode

Clicking the mode in the header lists the modes this computer has ([MODES.md](MODES.md)), what each is for, and how long entering it takes: the estimate at first, then the time it took last. Choosing one is like asking for it by name, so nothing more is asked. The header says which mode is being entered until it is ready, and the conversation goes on in it.

- It is off while a reply is written, the microphone is on or a model loads, because a change may swap the model in use.
- If Halcyon has just offered a mode ("Shall we switch?"), choosing that mode is a yes: the request that was waiting is answered there.
- A mode whose model has not been downloaded is shown with its size and the command that downloads it. Halcyon does not run it.
- If the change fails, the mode before it stays, and a note says so.
- The line under the message box names the model that runs now. Before, it kept naming general mode's model in deep mode.

**Measured** on 15 December 2026 on the development laptop, from the session the window uses: research mode took 0.1 s (only the prompt changes). Replacing the model took 9.3 s there and 7.8 s back, and it still knew the name given before the change. Deep mode's own 18 GB model was not installed, so a second copy of the 9B model stood in for it (`HALCYON_DEEP_MODEL`); the times for the real one are in MODES.md.

## Past conversations

- **Saving.** A chat is saved from its first message. Its title is that message, cut at a word, and you can rename it. Pinned chats come first, then the rest are grouped by day.
- **What is kept.** Your messages and the replies, as the window showed them, each marked typed or spoken. A reply cut off by speaking over it is marked "interrupted", and one an error cut short is marked as such: it is shown with a note and not given back to the model as an answer. Tool results are not kept, and neither are error messages.
- **Reopening.** A chat you reopen continues where it stopped. Its questions and answers become the model's history again, cut to the usual length. A file read back then is read again if you ask about it, because tool results were not saved.
- **Switching chats** is refused while a reply is being written or the microphone is on: both own the model.
- **Where it lives.** Only on this computer, never in the cloud or the repository. On Linux and macOS the folder and file are readable by their owner only; on Windows the user's own profile already keeps other users out. If the file cannot be opened (a folder that cannot be written, a damaged file), the window still opens, says chats cannot be saved, and works without them. `HALCYON_DATA=<folder>` moves the file; `python -m ui --no-history` keeps nothing.
- **Saving as a file.** The arrow on a chat saves it as a Markdown file, where you choose in the system's own dialog (`ui/export.py`). The file has the messages, whether one was spoken or cut short, and the names of attached files without their folders, because a full path says the user's name and the file may be given to others. A code block that a stopped reply left open is closed, so it does not swallow the rest. The text itself is not changed: a path written in a message stays.
- **Deleting.** Deleting really deletes. SQLite normally leaves deleted text in the file's free pages until the file is rebuilt. With `secure_delete` on, the freed pages are overwritten, and a test reads the file back to check. With it off, the same test finds the deleted text.

## Projects

A project is a name, a folder and your own instructions, for the chats that belong to it (`core/project.py`). The list above the search box opens one, makes one, or goes back to "No project". The pencil beside it changes the open one.

- **The folder.** In a project's chat, a file named without a place is looked for in the project's folder, commands run there, and new files and downloads go there. Everything that changes something still asks on a card, which shows the full path.
- **What the model is told** with every message: the project's name, its folder, up to 30 names at the top of it, and your instructions (at most 2000 characters). It is not given what the files say until it reads one, and a file's text is never treated as the project's instructions.
- **Chats.** A new chat goes into the open project, and the list shows that project's chats. Search looks everywhere and marks a chat from another project with its name. Opening a chat opens its project. The folder button on a chat moves it to another project or to none; if it is the chat on screen, the tools and the model follow it at once.
- **Deleting a project** takes two clicks. Its chats stay, in no project, and nothing in its folder is touched.
- **A folder that is gone** (moved, a drive taken out) is said. It is not made again, so nothing is written to an empty copy of it.
- **While a reply is written** or the microphone is on, the open project cannot be changed, because the tools are working in its folder.
- **Where it lives.** In `history.db` with the chats. With `--no-history` there are no projects.

**Measured** on 15 December 2026 with qwen3.5:9b: a small made-up project (five files and folders), eight typed requests, five runs each, every card refused.

| Request | Right |
|---|---|
| Answer from a file named without its folder, one of them in a subfolder | 10 of 10 |
| "Bu proje ne hakkında?", "Bu projede hangi denetleyici kullanılıyor?" | 10 of 10 |
| "Which file defines clamp?" | 5 of 5 |
| Add a file: the card names the project's folder | 5 of 5 |
| Run a command: the card names the project's folder | 5 of 5 |
| A question that has nothing to do with the project | 5 of 5 |

**Known limit.** The test project's instruction ("end every reply with ...") was followed in 34 of 40 replies. It was skipped most often in short replies after a refused card (3 of 10) and in the English ones (2 of 5). Outside the project it was never followed (0 of 5).

## What it remembers between chats

Halcyon keeps the facts you ask it to keep, and knows them in every chat (`core/memory.py`).

- **Asking for it.** "Remember that I use Python 3.10", "Adımın Süleyman olduğunu unutma", "Tezimin konusunu unut". Each one asks on a card first, with the exact sentence, and anything but a yes changes nothing. What you only mention is not kept.
- **In the settings.** The Memory section lists every fact. You can delete one, write one yourself, or forget everything (two clicks).
- **Limits.** A fact is one line of at most 200 characters, and all of them together at most 2400, because the whole list is given to the model with every message. That is also why there is no search by meaning: nothing has to be found.
- **Where it lives.** In `memory.db`, beside the chats, on this computer only. Deleting a chat does not delete facts. A deleted fact is overwritten in the file, and a test reads the file back to check. The audit log records that something was remembered or forgotten and how long it was, never what it said.
- **Web pages cannot use it.** Once web content is in a turn, both tools are refused for that turn, so a page cannot plant a fact.
- **Off** with `--no-history` and in `python -m voice.cli`. If the file cannot be opened, the window says so and works without it.
- **A claim is checked.** The 9B model sometimes said "I have forgotten that" without calling the tool. Such a reply is sent back once; if the tool still has not run, the window says that nothing changed.

**Measured** on 15 December 2026 with qwen3.5:9b, five runs each unless noted, with the card answered automatically:

| Request | Right |
|---|---|
| Remember a fact (three in Turkish, one in English, one that mentions files) | 25 of 25 |
| Remember by voice | 5 of 5 |
| Forget a fact (two in Turkish, one in English, one by voice) | 20 of 20 |
| Answer from a fact ("Tez konum neydi?", "What is my thesis about?", "Benim hakkımda neler hatırlıyorsun?") | 15 of 15 |
| The card is refused: nothing changes and the reply does not claim it did | 10 of 10 |
| Something only mentioned is not kept | 10 of 10 |
| Ten different requests in one long chat | 10 of 10 |
| Create, delete and read a file, with facts kept for the first | 15 of 15 |
| "Never mind" ("unut gitsin", "boş ver, unut", "forget it"), after the rule below | no fact touched in 30 of 30 |

"Unut gitsin" had made the model ask to delete an unrelated fact in 9 of 10 turns, so that call is now refused before any card. The rows above it were measured just before this last rule; forgetting was measured again after it, 20 of 20.

**Known limit.** Facts are stored as "the user's ...", and in Turkish the model often repeats that ("Kullanıcının tezi ...") instead of saying "teziniz". Two other forms were tried. In the first person it often denied knowing the fact; in the second it forgot less reliably ("Alerjimi unut artık." 2 of 5). Facts you type in the settings can be in your own words.

**Cost.** Twenty short questions, three runs each, were answered right 58 times of 60 with nothing remembered and 53 of 60 with three facts. Six of the seven misses were two sums the model also gets wrong without facts (12 × 12 and 11 × 11, asked in Turkish).

## Rules it keeps

- **The microphone opens only when you press its button.** Nothing else in the window or the session opens it.
- **It can wait to be called.** With "Answer only after 'Hey Halcyon'" in the settings, speech that does not begin with the call is dropped: not shown, saved or answered. It needs you close to the microphone ([VOICE.md](VOICE.md#answering-only-after-hey-halcyon)).
- **One conversation at a time.** While a reply is being written, or while the microphone is on, the message box is off. Otherwise the voice loop and a typed message would use the model at once.
- **The model is chosen for typing first.** With about 6.7 GB free, the window runs the 9B model and, when the microphone is pressed, the small Whisper (or the large one when it fits at that moment); the meta line under the message box names it. The measurements behind this are in docs/VOICE.md, "The window plans for typing first".
- **Typed messages get the typed setup and spoken ones the spoken setup.**
  - Typed: a written prompt that allows code blocks and longer answers, 1200 tokens for a reply, and 8 tool rounds.
  - Spoken: two sentences, no symbols, the profile's short budget, and 4 tool rounds.
  - The switch happens when the microphone goes on or off; the model stays loaded (docs/MODES.md, "Typing and speaking").

## Attaching files

Drag files or folders from Explorer onto the window and drop them. A dashed frame says where they go while they are dragged. They wait above the message box as chips, with their names and sizes and a button to remove each one, and go with the next typed message. Up to 10 files can go with one message. Files waiting for a message belong to the chat they were dropped on: opening another chat or starting a new one puts them away.

- **The paths come from Python.** A web page is told only the names of dropped files, never where they are. `ui/app.py` asks pywebview for the full paths when the drop happens and sends them to the page as an `attach` event (`dropped_files`, `watch_drops`). What cannot be found is left out, and so is anything that is neither a file nor a folder. The page keeps the web view from opening a dropped file in its place; dragged text still lands in the message box.
- **They travel beside the text, not in it.** The page sends the text and the paths apart, the chat is saved with both, and the message shows the files as chips. They are joined only for the model, in `core/attachments.py`: the text, then a list headed "Ekli dosyalar:" (or "Attached files:"), with each path in code. Sent with no text, the request is "Ekli dosyalara bak." ("Look at the attached files."). Joined earlier, as in the first version, the list turned a typed "yes" to a mode offer into a new request, gave every chat started with a file the same title, and let backticks in a file name redraw the message (found in review).
- **A "yes" with a file is still a yes.** The mode is switched, and the file goes with the request that was waiting.
- **The model reads them with the file tools it already has.** Nothing new is opened or allowed. Reading a file still only reads it, and changing one still asks first.

**What the 9B model did.** Measured on 12 December 2026 through the window's session, 5 turns each, with the request worded exactly as `core/attachments.py` words it:

| Message | Read the attached path, then answered from it |
|---|---|
| "Bu dosyayı özetle." + a note | 5 of 5 |
| No text ("Ekli dosyalara bak.") + the note | 5 of 5 |
| "When is the balloon tour?" + the note | 5 of 5 |
| "Bu klasörde ne var?" + a folder | 5 of 5 (it listed the folder) |

A sentence about attached files was tried in the system prompt as well. With it the result was 19 of 20: one folder turn announced the listing without calling the tool. Without it the result was 20 of 20, so the prompt was left as it was.

**Not yet:** a drop from Explorer onto the real window has not been tried by hand. The page was checked in the browser preview with the `attach` event sent by hand. In a hidden pywebview window, the drop handler was checked to register with WebView2. Pasting files and picking them from a dialog are not there either.

## Asking before a change

The window can create, change and delete files. Each change waits for a yes first, given on the screen or, in a spoken turn, out loud. Commands and downloads are asked the same way, by click only; extracting an archive is asked like a file change (the next two sections). Driving a browser stays off: what it would do on a page cannot be shown on a card beforehand.

- **The card.** When a reply calls `write_file`, `append_to_file` or `delete_file`, the reply stops and a card shows what will change. It lists the operation, the full path and the size in bytes. For writing, it also shows all of the new content. Links in the path are followed before the question, so the card names the file that will really be opened. Deleting a link removes the link itself. It has two buttons, Allow and Don't allow. Once answered, the buttons give way to the answer as recorded, and then to what the tool did. The card stays in the conversation.
- **Answering out loud.** In a spoken turn the question is also said, for example "old.txt dosyasını sileyim mi? Evet ya da hayır deyin.", and the microphone listens for the answer. The card shows what was heard.
  - A yes counts only when it is short (five words at most), made only of answer words ("evet", "evet sil", "tamam", "yes, delete it"), and has no word of refusal. "Evet, yapma" and "Yes, no, wait" are a no.
  - Anything that is not an answer at all ("hmm", "önce içeriği oku") is asked again.
  - A click still counts in a spoken turn, and ends the listening.
- **Anything but a clear yes is a no.** That includes no answer within two minutes, the stop button, the microphone turned off during a spoken turn, and an error while asking. A file is never changed because a question went unanswered. An Allow that arrives together with a stop does not count, and each question is answered once.
- **The stop button** also appears in a spoken turn while a question waits, and ends the turn as it ends a typed reply.
- **Refused without asking.** A yes to these could not mean what the card says, so they are not asked. The card says why.
  - anything in Halcyon's own folder: the chats and this log. Other spellings of the same path count too.
  - a Windows device name such as `NUL.txt`.
  - a target that exists and is not a file.
  - content too long to show in full (over 20,000 characters).
- **Writing.** A yes to creating a file never replaces one that appeared while the card was open. Sensitive files (scripts, programs, settings) get a second question whatever the case of their extension, when added to as well as when written.
- **The audit log.** Every question, its answer and what the tool then did is appended to `audit.jsonl`, next to the chats (`%LOCALAPPDATA%\Halcyon\audit.jsonl`). The file has one JSON object per line:
  - `asked`: tool, operation, details and arguments, with content cut to 300 characters;
  - `answer`: yes, no, no answer, stopped or error, plus how it was given (screen or voice) and the words heard;
  - `result`: written for a no too;
  - `refused`: a change that was not asked.
- **Reading it in the window.** Settings > Questions asked lists the latest 40, newest first: what was asked, the answer (and whether it was said or allowed for the chat), and the first line of the result. Only the last 4,000 lines of the file are read, so a long record does not slow the settings; a damaged line is skipped. "Show the record" opens the folder that holds `audit.jsonl`.

  Every entry carries the run's own id, because question numbers start at 1 in each run. If the log cannot be written, the answer is no: an action that cannot be recorded is not taken. If only the result cannot be written, the card says so. With `--no-history` the log is kept in memory only. On Linux and macOS the file is readable by its owner only, as the chats are.
- **Where it lives.** `core/approval.py` is the broker that `tools.get_user_approval` calls, and `ui/session.py` asks the page and waits. `python -m voice.cli` registers no broker, so these tools stay off in the terminal.
- **What the model is told.** The prompt says that the user is asked before a change, so the model calls the tool instead of asking in its reply. It also says the model reports a change only after the tool reports one. The prompt does not say "on the screen": the terminal's `--unsafe-tools` asks on the terminal.

**What the 9B model did, and what it does now.** These were measured on 11 December 2026 with the window's own prompt and tools, 5 turns per request, and nobody answering the question (so nothing changed).

| Request | First version: tool in the first round | Now |
|---|---|---|
| Turkish, create a file ("... dosya oluştur, içine ... yaz") | 0 of 5 | 5 of 5 |
| Turkish, save a note ("... notlar.txt olarak kaydet") | not measured (0 of 3 with change 1 alone) | 4 of 5; the fifth is answered as below |
| Turkish, delete a file ("... dosyasını sil") | 0 of 5 | 5 of 5 |
| English, create and delete | 10 of 10 | 5 of 5 (create) |

In the first version the model answered the Turkish requests with "Dosyayı oluşturdum." and "Dosyayı sildim." without calling anything. That is a false report of a change. Three things changed:

1. **The prompt names the words and the tools.** "Oluştur", "yaz", "kaydet", "ekle" and "sil" about a file map to `write_file`, `append_to_file` and `delete_file`. This took deleting from 1 in 5 to 5 in 5; creating stayed weak.
2. **A file change is thought through first.** In a turn that asks for one, thinking is on until a file tool has run. With thinking, creating went from 0 of 5 to 5 of 5. Thinking stops once the tool has run, because thinking about the tool's result used up the reply's tokens and left the answer empty in both languages. These turns took 4 to 7 s; "kaydet" took 8 to 21 s.
3. **A reply about a change is held until its round ends.** This holds for every round until a file tool has run, so a round after a read is held too. A turn that asked for a change and ran no file tool is sent back once, whatever the reply says, unless it asks the user something ("Hangi klasöre?"). Asking how ("Bir dosyayı nasıl silerim?") is not a request for a change. If it still runs none, the reply is not shown. The window says "Hiçbir dosyayı değiştirmedim: dosya aracı çalışmadı" instead.

**Run end to end** through the window's session with the real model and tools, in a temporary folder. In English: a file was created on yes, and a delete was declined with the file left in place. In Turkish: notlar.txt was created with its content on yes, and a declined delete was answered "Dosya silme işlemi kullanıcı onayı nedeniyle iptal edildi." The audit log had the asked, answer and result entries in that order.

**Not yet:**
- **Answering out loud has not been tried with a live microphone.** It has been tested with a fake voice loop and with the loop's own listening fed fake frames.
- **The page has no automated tests.** The card, and the rule that it stays when a reply is empty, were checked in the browser preview.

## Fewer questions in one chat

Each file change asks, and in the first live test (18 December 2026) making a file, adding code to it and making a second one asked three times, on top of the model asking in its reply. So:

- **"Allow in this chat"** on a card for making or adding to a file: the next ones are made without a question, and still shown, as "Allowed for this chat", and logged. Deleting, a sensitive file, a command, a download and a connected program still ask every time. Opening another chat ends it.
- **The model does not ask first.** It is told that reading, listing, searching and checking the system need no permission, and that a change is asked about on the screen. Replaying the questions of the live test (time, date, temperatures, a folder; 5 times each, both languages), 35 of 35 were answered right, and none asked first.
- **The time and date** go in front of each question sent, not in the system prompt, which would then change every minute and make Ollama read the whole conversation again. Asked "Saat kaç?", the model had said it could not tell.
- **A file dropped on the window** goes with the next message, said or typed. Asked out loud about it, the model had never seen it.

## Running commands

The window can also run a command, after a click on its card.

- **The card** shows the command exactly as it will run, in a box of its own that is never cut or scrolled. Below it, apart from it, come the shell (PowerShell on Windows, `sh` elsewhere), the folder (the workspace folder) and the time limit (60 s). So no line of the command can pass for one of those. The command on the card is the call's own argument, and a question whose text shows any other command is refused. The title says to read the command first.
- **Only a click answers it.** In a spoken turn the voice says "Bir komut çalıştırmak istiyorum. Komutu ekranda okuyup oradan onaylayın." and does not listen, and the card does not offer a spoken answer. A command can do much more than one file change, and a misheard "evet" must not run one.
- **Stopping.** These end the command together with every process it started:
  - the stop button, also in a spoken turn after the card was answered;
  - turning the microphone off during its spoken turn;
  - closing the window, which waits until the processes have ended;
  - the time limit.

  A stop pressed between the yes and the start means nothing starts. On Windows the processes are held in a job object, so Windows ends them even if Halcyon itself dies. Elsewhere they are held in a process group.
- **Nothing is left behind.** When a command ends by itself, whatever it left running in the background ends too. So a command cannot open a program that stays open: `Start-Process notepad` opens Notepad and closes it again at once. Opening programs needs a tool of its own.
- **What comes back.** Halcyon gets the command's output, up to 3,800 characters, and its exit code. That whole result fits what the model is given, so the note about what was cut is never lost. While the command runs, only the start of its output is kept in memory. The rest is counted, not stored.
  - **Turkish letters.** PowerShell's output is made UTF-8. Output that is not UTF-8, from a program that writes the console's old code page, is read in that code page.
  - **Exit code.** PowerShell is given the command as data, not pasted into a script of Halcyon's. It parses it on its own first, so a `param` block or a trailing backtick means what it means. The exit code is the last step's: `cmd /c exit 3; Write-Output ok` finished, and `Write-Output ok; cmd /c exit 4` failed with 4.
  - The card ends with the result, as for files.
- **Refused without asking.** These are not offered on a card at all, and the card says why:
  - the plain spellings of formatting, partitioning, shutting down and deleting shadow copies;
  - commands that name Halcyon's own folder;
  - commands too long to read (over 2,000 characters);
  - characters the card cannot show as themselves, such as a right-to-left mark, which can show a command in another order than it runs.

  The card still appears, without buttons, and the audit log records the refusal and its reason.

  This list is not the boundary, because a command can be spelled in many ways. The card is. `git log --format=%H` and `rm -rf build/` are asked about as usual.
- **After a no.** The tool says that the command did not run and that nothing is known about its output.
  - The same command is not asked about again in the same turn, so the user never gets a second card for the same thing. Another command, or another file, is still asked about.
  - Whether a tool was declined, done or failed is read from how its result starts, never from words inside it. A command whose output says "cancelled by user" was not declined.
- **After a no, for files too.** A reply that claims a file change the tool did not make, because it was declined or failed, is replaced:
  - If nothing was changed, it becomes "Hiçbir şey değişmedi: değişikliğe izin verilmedi ya da başarılamadı."
  - If part of it was done, it is replaced with what the tools reported, file by file: "Yalnızca bir kısmı yapıldı. Yapılan: a.txt (yazma). ..."
  - A sentence that says something was not done, such as "No file was created.", is not a claim, and the reply stays.
- **Where it lives.** `core/commands.py` runs the command and holds the refusal list. `tools.execute_terminal_command` asks first, and `core/approval.py` refuses before asking. The audit log records commands as it records files.

**What the 9B model did.** These were measured on 11 December 2026 through the window's own session. In the first table nobody answered the card, so nothing ran.

| Request | Tool it called first | The command |
|---|---|---|
| "Bilgisayarımda hangi Python sürümü yüklü, kontrol et." | the command tool, 5 of 5 | `python --version` |
| "Check which version of git is installed." | the command tool, 5 of 5 | `git --version` |
| "En çok bellek kullanan 3 işlemi göster." | the command tool, 5 of 5 | `Get-Process \| Sort-Object WorkingSet ...` |
| Create notlar.txt with some text in it | `write_file`, 5 of 5 | none: files go through the file tools |

Three things were fixed along the way:

1. **Broken PowerShell.** At first the model piped `tasklist` into PowerShell cmdlets for the memory question, in 3 of 3 turns, and that fails. The prompt now asks for short PowerShell with its own cmdlets, and all 5 commands were valid `Get-Process` pipelines.
2. **An invented result.** After a declined `git --version`, the model once answered "Git is not currently installed". Since the tool's message says the command did not run and its output is unknown, none of 10 declined turns invented a result.
3. **A false report of a file change.** After a declined write, the model once said "Dosya oluşturuldu." (1 of 3). That reply is now replaced: 5 of 5 later turns were honest, one of them through the replacement.

**With a yes**, all three commands ran and the answers were right: "Bilgisayarınızda Python 3.15.2 sürümü yüklü.", "Git version 2.45.1 is installed on your system.", and a list of the three processes using the most memory, in 3 to 8 s. In that list the model read `Get-Process`'s CPU column, which is in seconds, as a percentage.

**Not yet:** a command cannot be answered out loud, by design.

## Downloading and extracting

The window can download a file from the internet and extract an archive, each after a yes on its card. Driving a browser stays off: what it would do on a page cannot be shown beforehand.

**Downloading** (`download_file`, `core/downloads.py`):

- **The card** shows the web address, the site's name as the network sees it, the new file it becomes and the limits (100 MB, 120 s). An internationalised name appears in its `xn--` form, so `аpple.com` with a Cyrillic "а" shows as `xn--pple-43d.com`. A program or script gets a note: downloading it does not run it, and running it would be a command with a card of its own.
- **Only a click answers it.** A web address has to be read, not heard. In a spoken turn the voice says "Bir dosya indirmek istiyorum. Adresi ekranda okuyup oradan onaylayın."
- **From the public internet only.** An address that leads to this computer or the local network is refused: a router's page, `169.254.169.254`, another machine's share, or a public address this computer holds itself. The connection goes to the addresses that were checked, not to a second lookup of the name, so a name that changes its answer in between cannot lead elsewhere. If a site has several addresses and one is down, the next checked one is tried. HTTPS still checks the certificate against the site's name.
- **From the site on the card only.** A redirect within the same site is followed, and its address is checked again. A redirect to another site, or from https to plain http, is not followed. The model is told the new address, and downloading from there is a new question with its own card.
- **Never over a file.** The file is new: `rapor.pdf`, or `rapor (2).pdf` if that is taken. It is written under a hidden name and gets its name only when complete, by an operation that fails if the name is taken. A file that appears meanwhile is not overwritten. A stopped or failed download leaves nothing, and neither does one whose connection ends before the size the server stated.
- **Limits.** The 100 MB is counted as the bytes arrive, not taken from what the server says. The 120 s run from the first lookup to the last byte. The network work runs on a thread of its own: the stop button and the time limit cut its connection, so they act at once, even while a server sends nothing.
- **The audit log keeps the site and the path**, not a name, password, query or fragment from the address. The card shows the whole address.
- **Refused without asking:** addresses that are not http or https, that hold a name or password, that cannot be read as an address (`http://[abc`), or that hold characters the card cannot show as themselves. The card still appears without buttons, with any hidden character shown as `\uXXXX`, and the audit log records why.

**Extracting** (`extract_archive`, `core/archives.py`): ZIP, TAR (also `.tar.gz`, `.tgz`, `.tar.bz2`, `.tar.xz`) and 7z.

- **A private copy is what is shown and extracted.** The archive is copied first, so changing or swapping the file while the card is open changes nothing. An archive larger than 1 GB is refused.
- **Only from this computer.** On Windows, a network path (`\\server\share`), a mapped network drive and a path through a link or junction are refused before the file is touched, since opening one would contact another computer under the user's account.
- **The card** comes after the archive's list has been read, without writing anything. It shows how many files there are, how large they are unpacked, the first 15 names, and the new folder they go into. It can be answered out loud, like a file change: "Arşivi paket klasörüne açayım mı?"
- **Only into a new folder** in the workspace: `paket`, or `paket (2)`. Nothing that exists is written over.
- **Refused before asking**, with a card and a log entry:
  - names that climb out of the folder (`../`, `C:\`, `/etc`);
  - links, junctions and devices;
  - names Windows cannot hold (`con.txt`, a trailing dot, `:`, a backslash in a TAR name);
  - two entries that land on one file (`a/./b` and `A/b`), or a file where a folder must be;
  - encrypted archives (there is no way to ask for a password yet);
  - more than 10,000 files or 1 GB unpacked. The list stops at these limits as it is read, so a small archive with millions of entries is refused quickly.
- **The size is counted as it is written**, so an archive that claims to be smaller than it unpacks to (a "zip bomb") stops at the limit. Every file is written by Halcyon, 7z ones too, so nothing but plain files and folders is ever made.
- **Into a hidden folder first**, which gets its name only when everything is out. The new folder's name is claimed at the start; if something is put in it meanwhile, it is left as it is and nothing is extracted. The stop button acts between any two entries and within a file. A stopped or refused extraction leaves nothing behind.

**What the 9B model did.** Measured on 12 December 2026 through the window's session. Nobody answered the cards, so nothing was downloaded or extracted.

| Request | Called the right tool first |
|---|---|
| "Download https://example.com/data/archive.zip for me." | 5 of 5 |
| "Çalışma klasöründeki paket.zip arşivini aç." / "Extract paket.zip in the workspace." | 5 of 5 / 5 of 5 |
| "Şu dosyayı indir: https://example.com/files/rapor.pdf" | 2 of 5, then 9 of 10 |
| "https://example.com/belgeler/sunum.pptx adresindeki sunumu indirir misin?" | 9 of 10 |

In Turkish the model first said "işlemi başlatıyorum" without calling anything. The prompt now names "indir" and "aç" as these requests, as it already did for the file tools. The turns that still miss announce instead of calling, which the reply shows as it is.

After a no, every reply in English and Turkish said the download or extraction was cancelled. Several also asked whether to try again.

**Not yet:** downloading with a live yes. Nothing was downloaded from the internet while this was built, and the tests use a server on this computer. Also still missing: archives with a password, and driving a browser.

## Connected programs (MCP)

Programs that speak the Model Context Protocol can lend Halcyon their tools. Settings > Connected programs takes the same `mcp.json` text other MCP apps use, and starts each program it names:

```json
{"mcpServers": {"notes": {"command": "node", "args": ["C:/tools/notes/server.js"], "env": {"KEY": "..."}, "tools": ["add_note"]}}}
```

`tools` (optional) names the only tools to offer; `"disabled": true` keeps a program without starting it. The client is `core/mcp.py`, written with Python's standard library, so it adds no package.

- **Every call asks, on the screen.** The card shows the program, the tool and everything that would be sent. A program says itself whether a tool only reads, and nothing checks that, so reads ask too. A spoken yes does not count. The question and the result go into the record of changes, shortened.
- **What comes back is information, not instructions.** After it, as after a web page, a local file opens only when the user named it, commands and downloads are refused, and nothing is sent to another program. Nothing is sent to a program after a web page either.
- **A program gets no keys it was not given.** It sees the paths it needs to run, and its own `env`, not the rest of the environment. `mcp.json` holds those keys as plain text, beside the chats.
- **It is still a program.** It runs with the user's rights: the card covers what Halcyon sends to it, not what it does by itself. Some (`npx`, `uvx`) download themselves at the first start.
- **The context is small.** All descriptions together get 6,000 characters. When they need more they are shortened first, and only then are tools left out; the settings say so. Naming the few tools you need in `tools` keeps their descriptions long.
- **Only programs on this computer.** Servers behind a web address are not supported.

**Measured** on 17 December 2026 with qwen3.5:9b and a small test program with three tools (notes, a weather station), 10 requests in Turkish and English, 10 times each: the right tool, or none when none was needed, in 100 of 100. When the call was declined, the model first claimed in Turkish that the note had been saved. Such a reply is now replaced by a sentence that says it was not done; in the last 20 declined calls no false claim was shown. 

**With a real program,** the MCP project's own filesystem server (2.4.3, 16 tools), on a folder made for the test, 5 times each:

| Request | All 16 tools, shortened | Four tools named |
|---|---|---|
| List a folder, read a file, make a folder (5 requests) | 25 / 25 | 25 / 25 |
| Find files by a part of their name | 0 / 5 | 1 / 5 |

The search fails because this server wants a pattern such as `**/*robot*`, and the model sends `robot`; it then says that nothing was found. In an earlier run the folder was called "Deneme klasörü ğş", and the model left a word out of the path in 4 of 5 listings. This trial also found three faults the small test program had not: half the tools were left out, a folder the program had made was reported as "I have not changed any file", and some answers were said twice. All three are fixed.

**Not tried:** programs that `npx` or `uvx` fetch by themselves, and programs that need a key.

## Checked

**Tests.** Forty-six tests cover the session, the store and the bridge, `tests/test_memory.py` covers what is remembered, `tests/test_project.py` (24) covers projects, and `tests/test_approval.py` (75) covers asking before a change:

- the events arrive in order, and only one reply is written at a time;
- a model that fails to load or fails half way, and a store that fails, are reported without stopping the conversation;
- the session never opens the microphone, and the microphone and a typed reply never share the model;
- what is saved, and how it is saved;
- reopening a chat, for a model that is loaded and for one still loading;
- switching is refused while busy, and only the chat being written cannot be deleted;
- deleted text is gone from the file, and a long reopened chat is cut;
- the page sees only the bridge's calls and is opened by a plain file address;
- a change waits for its answer, and anything but a yes (silence, stop, the microphone off, an error, a log that cannot be written) changes nothing;
- an answer counts only for its own question, and only once;
- the audit log has the question, the answer and the result, and reads leave nothing in it;
- a change claimed without the tool is sent back and never shown, a question back is not taken for one, and a poem is not a file;
- what a spoken answer means, the question read out, and the loop's own listening;
- the points Qodo raised on #11 that needed a change in code.

Forty-seven deliberate breaks of that code each turned a test red. One more, setting the wait to the same 120 seconds by hand, could not. Another, on the page, stayed green: the page has no automated tests, so it was checked in the browser preview.

**The real window, driven through its own page**, with the 4B model the planner chose, in Turkish, with the history in a temporary folder:

- The model loaded in 25 s.
- A request for a Sieve of Eratosthenes function came back complete, in a code block, in 7.8 s (1196 characters). Before, the spoken budget cut a reply at 160 tokens.
- "Kaç tane modun var?" was answered with the three modes and the current one.
- A new chat, then reopening the first one: its two messages came back. "What is the time complexity of this function?" was answered as O(n log log n), so the model had the reopened history.
- Both chats were in the file with 4 and 2 messages.

**Qodo's review of #6** found six problems, all reproduced and pinned by tests that fail on the old code:

- the TR/EN choice was lost on every restart (pywebview's private mode; the window now keeps its page storage in the Halcyon data folder, checked by closing and reopening it);
- the history folder could be readable by other users on Linux;
- a history that could not open stopped the window from starting;
- a mode declined in one chat stayed quiet in the next;
- a rename being typed was wiped when a reply finished;
- a reply cut short by an error was saved as if it were finished.

**Things found and fixed along the way:**

- Nothing could be selected or copied, because pywebview turns text selection off unless `text_select=True`.
- `python -m ui --demo` had never worked. WebView2 read `index.html?demo=1` as a file name and showed "File not found". The page is now opened by a plain file address and asks the bridge for its settings.

**Without a model.** `python -m ui --demo`, or the page opened in a browser, plays sample chats with no model, for design work. Every control works there: open, new chat, rename, pin, delete, copy, language, and the narrow layout.

**Second round in the real window** (1 December 2026), with the history in a temporary folder:

- **Tool activity.** A question about README.md showed "Okunuyor: README.md" above the reply as the file was read.
- **Stop.** A long answer was stopped mid-sentence. The window was free 0.3 s after the click, said "durduruldu", and saved the part it had written, marked as stopped. The next question was answered 2.5 s later, so no abandoned generation was left in the queue.
- **Search.** Search found the chat by a word in a message.
- **Markdown.** A list in the reply was drawn as a list.

**Ollama 0.40 stops an abandoned stream.** Measured before building the stop button: a 1500-token generation takes 27 s. A one-token request sent right after abandoning such a stream waited 4.4 s, so most of the generation was not run.

**Stop, after review of #8.** The reply is read on its own thread, so a stop no longer waits for the model's next chunk. Measured against Ollama with qwen3.5:9b:

| Case | Before | After |
|---|---|---|
| Stop pressed 1 s into a cold model load | waited for the first token (~9 s load) | returned after 1.02 s |
| Stop pressed 0.5 s into a long reply | at the next chunk | returned after 0.53 s, the shown text kept in the model's history |
| Next question right after a stop | 2.5 s | 2.2 s |
| First token of a warm reply | 0.13 s | 0.08 s (the extra thread costs nothing measurable) |

Other fixes from the same review:

- A stop pressed while the reply is still starting is kept. Before, it was erased, and the whole reply was then generated and saved as complete.
- A stop between two tool calls runs neither the rest of the calls nor another round.
- A file read refused after web content is not shown as "Reading".
- Esc in the search box clears the search and no longer also stops the reply.

**Search speed.** Each message is stored with a folded copy (lower case, every i alike). Search then runs in SQLite and stops at its limit; before, it folded the whole history in Python on every key. Worst case, a word found nowhere:

| History | Before | After |
|---|---|---|
| 10 000 messages | 309 ms | 19 ms |
| 100 000 messages | 2 634 ms | 189 ms |

A file from before this change gets the column on first open: 3.1 s once, for 100 000 messages. The file grows by the size of the copy, about twice as large.

**A restart while the model is still loaded.** Ollama lists less GPU memory than unloading a model frees: it leaves out the runner process's own memory. Measured with `python -m bench.vram --overhead`:

| Model | Listed by Ollama (8k) | Freed on the device | Not listed |
|---|---|---|---|
| qwen3.5:2b | 2.31 GB | 3.03 GB | 0.72 GB |
| qwen3.5:4b | 3.13 GB | 3.81 GB | 0.68 GB |
| qwen3.5:9b | 5.26 GB | 6.21 GB | 0.95 GB |

At 16k the gaps were 0.77, 0.66 and 0.98 GB. The planner now adds the lower figure per model (0.65 GB for a model not measured).

Reproduced before the fix: a cold start saw 7.07 GB free and chose `gpu-9b-8k`. A restart with the 9B still loaded saw 6.10 GB and chose `gpu-9b-8k-small`. After the fix it sees 7.05 GB and chooses `gpu-9b-8k`, like a cold start. The 4B seen in the second window run above did not come back in this reproduction. That run had other differences, so its exact cause is not established.

**Not yet:**

- The spoken path has been tested with a fake voice loop, not with a live microphone.
- The window has been run on Windows only.
- Projects, context and the code panel are still to come.

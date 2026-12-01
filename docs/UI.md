# The window

`python -m ui` (or `start_halcyon_gui.bat`) opens Halcyon in a desktop window. It has:

- the conversation, drawn from the Markdown models write (headings, lists, tables, code, links), with a copy button on every message and every code block;
- the tools a reply uses, shown above it as it works ("Reading report.pdf", "Searching the web for ...");
- a stop button in place of the send button while a reply is written;
- the saved chats on the left, which you can search, open, rename, pin and delete;
- settings (the gear, or Ctrl+,): where chats are kept, delete them all, the model, the shortcuts;
- a live status: loading, ready, listening, thinking or speaking;
- a message box and a microphone button.

It is the same assistant as `python -m voice.cli`: the same model, tools, modes and safety rules.

The direction is a workspace in the spirit of Claude Code and Cursor, with Halcyon's own take on it: local, spoken as well as typed, and asking before it does anything. Past conversations are the first part of that. Still to come: projects, the context a conversation uses, and a panel that shows code and sources.

## How it is built

| Part | What it does |
|---|---|
| `ui/session.py` | One conversation as a stream of small events: `state`, `user`, `delta`, `assistant_done`, `error`, `info`, `chats`, `chat` and `conversation`. It loads the model, answers typed messages and runs the voice loop on background threads, so the window never freezes. It saves what it shows and switches between chats. It has no window code, so it is tested without one (`tests/test_ui_session.py`, `tests/test_history.py`). |
| `ui/history.py` | The saved chats, in one SQLite file in your own data folder (`%LOCALAPPDATA%\Halcyon\history.db`). |
| `ui/app.py` | The window, drawn by the web view Windows already has (Edge WebView2) through pywebview. It also holds the bridge the page calls: `settings`, `ready`, `send`, `mic`, `chats`, `new_chat`, `open_chat`, `rename_chat`, `pin_chat`, `delete_chat`. Every public attribute of the bridge is reachable from the page, so it has only those, and a test keeps it that way. |
| `ui/web/` | The page: HTML, CSS and a small script. Replies are escaped before the little formatting there is (code blocks, inline code, bold), because a model can be made to write HTML. |

**Design.** Calm and plain: the colours of a dark sea with one turquoise accent. Motion happens only where the state changes, and none at all when the system asks for reduced motion.

**Language.** The labels are Turkish or English. The default is the first language in Windows Settings > Language. The web view's own choice was not used because it follows the display language, which was English on a machine whose user writes Turkish. The TR/EN switch at the bottom of the chat list changes it, and the choice is remembered.

## Past conversations

- **Saving.** A chat is saved from its first message. Its title is that message, cut at a word, and you can rename it. Pinned chats come first, then the rest are grouped by day.
- **What is kept.** Your messages and the replies, as the window showed them, each marked typed or spoken. A reply cut off by speaking over it is marked "interrupted", and one an error cut short is marked as such: it is shown with a note and not given back to the model as an answer. Tool results are not kept, and neither are error messages.
- **Reopening.** A chat you reopen continues where it stopped. Its questions and answers become the model's history again, cut to the usual length. A file read back then is read again if you ask about it, because tool results were not saved.
- **Switching chats** is refused while a reply is being written or the microphone is on: both own the model.
- **Where it lives.** Only on this computer, never in the cloud or the repository. On Linux and macOS the folder and file are readable by their owner only; on Windows the user's own profile already keeps other users out. If the file cannot be opened (a folder that cannot be written, a damaged file), the window still opens, says chats cannot be saved, and works without them. `HALCYON_DATA=<folder>` moves the file; `python -m ui --no-history` keeps nothing.
- **Deleting.** Deleting really deletes. SQLite normally leaves deleted text in the file's free pages until the file is rebuilt. With `secure_delete` on, the freed pages are overwritten, and a test reads the file back to check. With it off, the same test finds the deleted text.

## Rules it keeps

- **The microphone opens only when you press its button.** Nothing else in the window or the session opens it.
- **One conversation at a time.** While a reply is being written, or while the microphone is on, the message box is off. Otherwise the voice loop and a typed message would use the model at once.
- **The model is chosen for typing first.** With about 6.7 GB free, the window runs the 9B model and, when the microphone is pressed, the small Whisper (or the large one when it fits at that moment); the meta line under the message box names it. The measurements behind this are in docs/VOICE.md, "The window plans for typing first".
- **Typed messages get the typed setup and spoken ones the spoken setup.**
  - Typed: a written prompt that allows code blocks and longer answers, 1200 tokens for a reply, and 8 tool rounds.
  - Spoken: two sentences, no symbols, the profile's short budget, and 4 tool rounds.
  - The switch happens when the microphone goes on or off; the model stays loaded (docs/MODES.md, "Typing and speaking").

## Checked

**Tests.** Forty-six tests cover the session, the store and the bridge:

- the events arrive in order, and only one reply is written at a time;
- a model that fails to load or fails half way, and a store that fails, are reported without stopping the conversation;
- the session never opens the microphone, and the microphone and a typed reply never share the model;
- what is saved, and how it is saved;
- reopening a chat, for a model that is loaded and for one still loading;
- switching is refused while busy, and only the chat being written cannot be deleted;
- deleted text is gone from the file, and a long reopened chat is cut;
- the page sees only the bridge's calls and is opened by a plain file address.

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

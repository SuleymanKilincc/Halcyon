# Training examples

Halcyon's small model works well with tools and is weaker at everyday Turkish. These programs write the
examples it can be trained on further. They are not part of the installed application.

| Program | What it writes |
|---|---|
| `python -m training.talk --out talk.jsonl --count 40` | Everyday conversations in Turkish and English, in the four forms of address |
| `python -m training.tasks --out tasks.jsonl --count 20` | Work with files through Halcyon's own tool loop, in small folders made for it |
| `python -m training.lessons --talk talk.jsonl --tasks tasks.jsonl --out lessons.jsonl` | The lessons: each example inside exactly what Halcyon sends its model |
| `python -m training.train --lessons lessons.jsonl --out DIR` | A LoRA of the model, and with `--merge` the whole model |

Running a program again with the same file goes on where it stopped; `--report` shows what is in a file.
`colab/talk.ipynb` runs the conversations on a larger card, `colab/train.ipynb` the training. The second has not
been run yet: the training program has been tried from end to end only on a tiny model with random weights.

- **The teacher** is `gemma4:26b-a4b` (Apache-2.0, so its answers may be trained on). A person compared it
  with `qwen3.5:27b` without knowing which was which, and preferred it 18 to 4.
- **The exams stay out.** A message close to a question of `bench/turkish_questions.txt` or
  `bench/english_questions.txt` is thrown away, and the file tasks share no file, name or question with
  `bench/task_eval.py`.
- **What is kept.** A conversation passes the rules a program can check and a strict second reading by the
  teacher. Answers that state facts are read once more for what may be untrue. A file task is kept only when the answer holds the known fact and the folder is as it should be.
- **Tools stay in use.** An example is no lesson when the tool loop would have asked the model again, or when the
  answer says Halcyon cannot know what it could look up, or sends the user to a book. `--leave-out` takes a list
  of lessons that a reader found wrong.
- **People read samples.** The first sample of 21 Turkish conversations was read as 11 good, 8 passable and
  2 bad, and the rules were changed after it. Of 19 new ones after two rounds of changes, 13 were good, 6 passable
  and none bad, and the same again in a fourth set. Then the whole set was written on a rented card: 2,007 conversations
  and 400 file tasks. Of 25 conversations from it, 22 were good, 3 passable and none bad. The assistant that wrote
  the program then read every explanation and the Turkish practical advice, and 37 conversations were left out,
  most for a wrong fact. The other English conversations were read only in samples, by that assistant. Passing
  the checks is not proof that an answer sounds natural.

No model trained on these examples exists yet.

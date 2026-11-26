# Japanese Study Hub — N3 revision

A small local app for the last month before JLPT N3: grammar, vocabulary and kanji in context, and short reading passages, with one shared spaced-review queue. Django + SQLite, server-rendered pages, runs offline on your PC.

Open it, press **Start today**, and work through a mix of due reviews, a few new grammar points and words, one reading passage, and earlier mistakes.

## Launch (Windows PowerShell)

From the project folder:

```powershell
.\.venv\Scripts\python manage.py runserver 127.0.0.1:8000
```

Then open <http://127.0.0.1:8000/>. It only listens on your own computer. Stop with `Ctrl+C`.

### First-time setup (only if `.venv` doesn't exist yet)

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py import_grammar_lists
.\.venv\Scripts\python manage.py load_n3_content
```

`createsuperuser` is only needed for the content admin (`/admin/`).

## What's in the app

| Page | What it does |
| --- | --- |
| **Today** | One *Start today* button. Builds a session within your daily budget (default 45 min): due reviews first (open mistakes at the front), one reading passage, then up to 3 new grammar points and 10 new words. New items shrink when many reviews are due. Also an 8-minute timed drill and an honest coverage summary. |
| **Grammar** | The syllabus from your two N3 lists, with counts of listed / prepared / practised / not-prepared points. Prepared points have meaning, formation, nuance, examples with furigana and translations, a contrast with a similar pattern, and a labelled memory aid. |
| **Words & Kanji** | Every matching word on one page as a large tile (Japanese only). Tap a tile to open its reading, meaning and an example in a panel on the same page, so you never lose your place. Mark each word **Know it** or **Don't know** (keys K / J, arrows to move); *To learn* hides the words you know. **Quiz me** hides the answer until you press Space. *Reset marks* clears the marks of the words in the current list. *Spaced review* runs due word cards and word questions. |
| **Reading** | Short passages. You answer first; afterwards the supporting sentence is highlighted, the reasoning and a strategy are explained, and each wrong choice says why it fails. You can save unfamiliar words. |
| **Mistakes** | Everything you got wrong, plus accuracy by topic and question type (unaided, with a hint, and timed shown separately). |

*More* (sidebar): Export to Anki, Import words, Settings (daily limits), Online practice links, Edit content (admin).

### How reviewing works

- Question types: sentence gap, meaning in context, sentence order (★), similar-pattern contrast, kanji → reading, kana → kanji, word gap, paraphrase, correct usage, and reading comprehension.
- Recall cards are rated **Again / Hard / Good / Easy**. For questions: a wrong answer counts as *Again*; a right answer lets you pick Hard / Good / Easy; a right answer after *Show hint* counts as *Hard* and is recorded as aided.
- *Again* shows the item again after a few other questions (Settings → retry gap, default 4) and makes it due the next day. It stays in **Mistakes** until you get it right on a **later day**.
- Labels: **New**, **Learning**, **Review due**, **Stable**. Stable needs successful recall on at least 3 different days and an interval of 14+ days; one right answer never makes an item stable.
- Word marks are separate from spaced review: words marked *Know it* are not taught again as new words in *Today*, and words marked *Don't know* are taught first. *Export to Anki → words* can export by mark (for example only *Don't know*).
- Examples: a word's own example is shown; otherwise up to two sentences from the app's own grammar examples and passages that use the word, labelled with where they come from. Many exam words have no example yet.
- Timed drill: the deadline is stored in the database, so refreshing doesn't reset it. Answers after the deadline aren't accepted. No hints; explanations at the end. Results are raw accuracy, not a JLPT score.

## Where things are stored

| What | Where | In Git? |
| --- | --- | --- |
| Your progress (review cards, answer history, sessions, settings) and all content | `private_data\db.sqlite3` | No |
| Small text caches (exam answer-key text, parsed grammar lists) | `private_data\cache\` | No |
| Backups | `private_data\backups\` | No |
| Original practice content (grammar explanations, questions, passages, word meanings) | `study\content\*.json` | Yes |
| Your exam + Tango word list (about 1,575 words with meanings) | `private_data\content\wordlist.json` | No |
| Your exam PDFs, MP3s and grammar lists | `exams\` (read only, never changed) | No |

## Adding content

- **Words**: *More → Import words* takes a UTF-8 CSV/TSV (`level, word, reading, meaning_en, example_ja, example_en, tags`), shows a preview and duplicates, and never touches your progress. See `docs/content-format.md`.
- **Grammar, questions, passages**: add them in *Edit content (admin)*, or add entries to `study\content\grammar.json`, `vocab.json` or `reading.json`, then run:

  ```powershell
  .\.venv\Scripts\python manage.py load_n3_content
  ```

  The loader validates every question (exactly one correct choice, a reason for every choice, a （　） or ★ where needed, no furigana on a reading-test target, reading evidence found verbatim in the passage). Anything that fails is saved as a hidden draft and listed. Re-running updates entries in place, never duplicates them, and never changes progress.
- **Exam + Tango word list**: `load_n3_content` also reads `private_data\content\wordlist.json` (kept out of Git). It adds each word once — a word already in your library, at any level, is only tagged — and never changes words you added or edited yourself. Tags: `exam-n3` (seen in the N3 past papers), `exam-3plus` (seen in 3 or more papers), `tango` (from your Tango list). *Today* teaches these first, most frequent first. To export one group to Anki, pick the tag on *Export to Anki → words*.
- **Grammar lists**: `import_grammar_lists` re-reads `exams\N3\JLPT Grammar.xlsx` and `passjapanesetest.com_N3_Grammar.pdf`. Safe to re-run.

## Words on your phone (offline)

On *Words & Kanji*, filter the words you want (for example tag `exam-3plus`), then press **Phone version**. You get one file, e.g. `japanese-words-20261124-2016.html` (about 650 KB for all words), with the same large tiles, word details with examples, *Know it / Don't know* marks, *Quiz me* and a shuffled quiz. It needs no internet and no server.

1. Copy the file to your phone: USB cable, email it to yourself, or a cloud drive (Google Drive, OneDrive).
2. Open it in the phone's browser. **Android:** open it from the Files app with Chrome. **iPhone:** the Files preview does not run the page's buttons; open it in a browser instead (for example save it to Files, then share it to a browser app that can open local files).
3. The file starts with the app's marks. Marks you make on the phone stay in the phone's browser and are **not** sent back to the app on your PC. A newer file you download later keeps the phone's marks (they're matched by each word's stable ID).

The file contains your private word list: don't upload it anywhere public.

## Anki export

*More → Export to Anki* offers four UTF-8 TSV files: **words & kanji**, **grammar recall**, **grammar cloze**, and **mistakes only**.

1. In Anki: *File → Import* and choose a file.
2. Basic files (words, grammar, mistakes): note type *Basic* (or your own). Map the first content column (Word / Pattern / Front) to *Front* and the rest to *Back* or to your own fields. The last column is *Tags*.
3. Cloze file: import it separately and choose note type **Cloze**. The file declares `#notetype:Cloze`. Map *Text* → Text and *Back Extra* → Back Extra. Each note hides one grammar target with `{{c1::…}}`.
4. Duplicates: column 1 is a stable ID declared as `#guid column:1`. Re-importing a newer file with *Existing notes: Update* updates those notes instead of adding copies.

Text is HTML-escaped, line breaks become `<br>`, tabs become spaces, and furigana is written as 漢字（かんじ）. This is a one-way export: reviews in Anki and in this app are separate, and nothing is synchronized.

## Backup

While the app runs or not:

```powershell
.\.venv\Scripts\python manage.py backup_db
```

That writes `private_data\backups\db-YYYYMMDD-HHMMSS.sqlite3`. Copy it somewhere safe (cloud drive or USB). To restore: stop the server, copy the backup over `private_data\db.sqlite3`, then run `migrate`.

## Tests

```powershell
.\.venv\Scripts\python manage.py test
```

## Not in this sprint

Listening practice (your MP3s are untouched), PDF/OCR import, past-exam questions (the papers are scanned images), handwriting and stroke order. Old tables from earlier versions (practice attempts, listening references, the 2024-12 drafts) are kept in the database but no longer have screens. See `ROADMAP.md`.

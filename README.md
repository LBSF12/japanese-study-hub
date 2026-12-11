# Japanese Study Hub — N3 and N2 revision

A small local app for JLPT N3 and N2 revision: grammar, vocabulary and kanji in context, and short reading passages, with one shared spaced-review queue. Django + SQLite, server-rendered pages, runs offline on your PC.

Pick your level with the **N3 / N2** switch at the top of every page. Everything — Today, Grammar, Words & Kanji, Reading, Mistakes and the Anki export — then shows that level only. Progress is kept per item, so switching back and forth loses nothing; Today mentions reviews that are due at the other level.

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
| **Grammar** | The syllabus for the chosen level (N3: your two N3 lists; N2: the N2 sheet of `JLPT Grammar.xlsx`), with counts of listed / prepared / practised / not-prepared points. Prepared points have meaning, formation, nuance, examples with furigana and translations, a contrast with a similar pattern, and a labelled memory aid. All 195 N2 points are prepared. |
| **Words & Kanji** | Every matching word on one page as a large tile (Japanese only). Tap a tile to open its reading, meaning and an example in a panel on the same page, so you never lose your place. Mark each word **Know it** or **Don't know** (keys K / J, arrows to move); *To learn* hides the words you know. **Quiz me** hides the answer until you press Space. *Reset marks* clears the marks of the words in the current list. *Spaced review* runs due word cards and word questions. |
| **Reading** | Short passages. You answer first; afterwards the supporting sentence is highlighted, the reasoning and a strategy are explained, and each wrong choice says why it fails. You can save unfamiliar words. |
| **Mistakes** | Everything you got wrong, plus accuracy by topic and question type (unaided, with a hint, and timed shown separately). |
| **Past papers** | Your own JLPT past papers in four parts (Vocabulary · Grammar · Reading · Listening with the original audio). *Practice* marks each answer at once; *Test* is timed. Estimated JLPT score per section with the pass marks. Answer key, transcript and *Ask AI why* on every question. Import once under *Tools → Import past papers*. |
| **Talk practice** | A real-time voice call with あおい (Gemini Live): talk naturally, interrupt any time, or type instead. Live transcript (can be hidden), hints, readings and English per line. *End & review* gives corrections, useful phrases and an estimated JLPT level. |
| **Ask AI** | The chat button on every page: ask any Japanese question. |

*More* (sidebar): Export to Anki, Import words, Settings (daily limits), Online practice links, Edit content (admin).

### How reviewing works

- Question types: sentence gap, meaning in context, sentence order (★), similar-pattern contrast, kanji → reading, kana → kanji, word gap, paraphrase, correct usage, and reading comprehension.
- Recall cards are rated **Again / Hard / Good / Easy**. For questions: a wrong answer counts as *Again*; a right answer lets you pick Hard / Good / Easy; a right answer after *Show hint* counts as *Hard* and is recorded as aided.
- *Again* shows the item again after a few other questions (Settings → retry gap, default 4) and makes it due the next day. It stays in **Mistakes** until you get it right on a **later day**.
- Labels: **New**, **Learning**, **Review due**, **Stable**. Stable needs successful recall on at least 3 different days and an interval of 14+ days; one right answer never makes an item stable.
- Word marks are separate from spaced review: words marked *Know it* are not taught again as new words in *Today*, and words marked *Don't know* are taught first. *Export to Anki → words* can export by mark (for example only *Don't know*).
- Examples: a word's own example is shown; otherwise up to two sentences from the app's own grammar examples and passages that use the word, labelled with where they come from. Many exam words have no example yet.
- Timed drill: the deadline is stored in the database, so refreshing doesn't reset it. Answers after the deadline aren't accepted. No hints; explanations at the end. Results are raw accuracy, not a JLPT score.

## AI assistant (free)

*Ask AI why*, Speaking and the past-paper importer use Google Gemini's free tier — nothing is installed. Create a key at aistudio.google.com/apikey and paste it in *More → AI assistant*; it is kept in `private_data\ai.json` (or set `GEMINI_API_KEY`). What you send is processed by Google. Voice input/output uses the browser's built-in speech (best in Edge or Chrome). Past papers are read in place from `exams\`; only the extracted text is saved, in `private_data\exams\` (never committed). Command line: `manage.py import_exams --list`, `manage.py import_exams --level N2`, `manage.py load_mock_exams`. See `docs/architecture.md`.

## Where things are stored

| What | Where | In Git? |
| --- | --- | --- |
| Your progress (review cards, answer history, sessions, settings) and all content | `private_data\db.sqlite3` | No |
| Small text caches (exam answer-key text, parsed grammar lists) | `private_data\cache\` | No |
| Backups | `private_data\backups\` | No |
| Original practice content (grammar explanations, questions, passages, word meanings) | `study\content\*.json` (N3) and `study\content\n2\*.json` (N2) | Yes |
| Your exam + Tango word list (about 1,575 words with meanings) | `private_data\content\wordlist.json` | No |
| Your N2 vocabulary-book word list (about 2,220 words with meanings) | `private_data\content\wordlist_n2.json` | No |
| Your exam PDFs, MP3s and grammar lists | `exams\` (read only, never changed) | No |

## Adding content

- **Words**: *More → Import words* takes a UTF-8 CSV/TSV (`level, word, reading, meaning_en, example_ja, example_en, tags`), shows a preview and duplicates, and never touches your progress. See `docs/content-format.md`.
- **Grammar, questions, passages**: add them in *Edit content (admin)*, or add entries to `study\content\grammar.json`, `vocab.json` or `reading.json` (N2: the same files in `study\content\n2\`), then run:

  ```powershell
  .\.venv\Scripts\python manage.py load_n3_content
  ```

  It loads both levels; add `--level N2` (or `N3`) for one. The loader validates every question (exactly one correct choice, a reason for every choice, a （　） or ★ where needed, no furigana on a reading-test target, reading evidence found verbatim in the passage). Anything that fails is saved as a hidden draft and listed. Re-running updates entries in place, never duplicates them, and never changes progress.
- **Exam + Tango word list**: `load_n3_content` also reads `private_data\content\wordlist.json` (kept out of Git). It adds each word once — a word already in your library, at any level, is only tagged — and never changes words you added or edited yourself. Tags: `exam-n3` (seen in the N3 past papers), `exam-3plus` (seen in 3 or more papers), `tango` (from your Tango list). *Today* teaches these first, most frequent first. To export one group to Anki, pick the tag on *Export to Anki → words*.
- **N2 word list**: `load_n3_content` also reads `private_data\content\wordlist_n2.json` (kept out of Git), built from the index of the N2 vocabulary book in `exams\N2\` (about 2,220 words; English meanings and example sentences written for the app). Tag `book-n2`. Words already in your library at N3 (about 320) stay at N3 and are only tagged, so the N2 *Words & Kanji* page shows the about 1,900 words that are new at N2.
- **Grammar lists**: `import_grammar_lists` re-reads `exams\N3\JLPT Grammar.xlsx` and `passjapanesetest.com_N3_Grammar.pdf` for N3, and the N2 sheet of `exams\N2\JLPT Grammar.xlsx` for N2 (195 points). Add `--level N2` for one level. Safe to re-run.

## Words on your phone (offline)

On *Words & Kanji*, filter the words you want (for example tag `exam-3plus`), then press **Phone version**. You get one file, e.g. `japanese-words-20261124-2016.html` (about 650 KB for all words), with the same large tiles, word details with examples, *Know it / Don't know* marks, *Quiz me* and a shuffled quiz. It needs no internet and no server.

1. Copy the file to your phone: USB cable, email it to yourself, or a cloud drive (Google Drive, OneDrive).
2. Open it in the phone's browser. **Android:** open it from the Files app with Chrome. **iPhone:** the Files preview does not run the page's buttons; open it in a browser instead (for example save it to Files, then share it to a browser app that can open local files).
3. The file starts with the app's marks. Marks you make on the phone stay in the phone's browser and are **not** sent back to the app on your PC. A newer file you download later keeps the phone's marks (they're matched by each word's stable ID).

The file contains your private word list: don't upload it anywhere public.

## Anki export

*More → Export to Anki* offers four UTF-8 TSV files for the level you are studying (file names start `jsh-n3-` or `jsh-n2-`; cards are tagged `N3` or `N2`): **words & kanji**, **grammar recall**, **grammar cloze**, and **mistakes only**.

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

Exam-frequency tags for N2 words (`exam-n2`; needs a read of the 31 scanned N2 papers), handwriting and stroke order. Old tables from earlier versions (practice attempts, listening references, the 2024-12 drafts) are kept in the database but no longer have screens. See `ROADMAP.md`.

# Technical decisions

## Stack

- **Django 5.2 LTS** (5.2.19 installed) — long-term support until April 2028 and compatible with the installed Python 3.13.9. Django 6.0 would also work but has a shorter support window.
- **SQLite** in `private_data/` — a single file, easy to back up (`manage.py backup_db` uses SQLite's online backup API).
- **Server-rendered Django templates + Bootstrap 5.3.8**, vendored in `static/vendor/` with its MIT licence so the app works offline. A small `app.js` adds the theme toggle, keyboard shortcuts and auto-submit; all core flows also work without JavaScript (the flashcard answer uses a native `<details>` element).
- **Fonts**: system font stacks (Yu Gothic UI / Meiryo / Hiragino / Noto Sans JP; Yu Mincho for large flashcard words). No web fonts are downloaded.
- **Only dependency: Django** (plus its `asgiref`, `sqlparse`, `tzdata`). `.env` is read by a 10-line loader in `settings.py` instead of adding `python-dotenv`.

## Single learner, no login for study pages

This is a personal app bound to `127.0.0.1`. Study pages need no login; the Django admin requires a superuser. Progress tables have no user column. Adding multiple users later means adding a user foreign key to `ReviewState`, `ReviewLog`, `SavedWord`, `StudySession` and `LearnerPreference`.

## Content vs. progress

- Content: `Vocabulary`, `Tag`, `ImportBatch` — replaceable by imports.
- Progress: `ReviewState` (one per word), `ReviewLog` (every rating), `SavedWord`, `StudySession`, `LearnerPreference`.
- Imports update content in place, matched by `(level, word, reading)` (a database unique constraint). They never delete words, so progress is never lost by re-importing.
- Every word has a random `uid` (UUID) generated once, used as the stable ID in exports (`jsh-vocab-<uuid>`). A hash of word+reading was rejected because fixing a typo in the reading would change the ID.

## Import safety

- Uploads are checked for extension (`.csv/.tsv/.txt`), size (`JSH_MAX_UPLOAD_MB`), NUL bytes and strict UTF-8.
- The decoded text is stored in `ImportBatch.raw_text`. Nothing is written to disk, so the uploaded filename can never become a path (it is reduced to its last component and used only as a label). This removes path-traversal risk.
- Preview is recomputed on apply, inside a transaction with a row lock on the batch, and a batch can be applied only once.

## Spaced repetition (simplified SM-2)

Per word: ease (start 2.5, minimum 1.3), interval in days, successful repetitions, lapses.

| Rating | Ease | Next interval |
| --- | --- | --- |
| Again | −0.20 | 10 minutes; repetitions reset to 0; lapse +1; enters the mistake notebook |
| Hard | −0.15 | first success: 1 day; otherwise max(interval + 1, interval × 1.2) |
| Good | — | 1st: 1 day; 2nd: 3 days; then max(interval + 1, interval × ease) |
| Easy | +0.15 | first success: 4 days; otherwise max(interval + 1, interval × ease × 1.3) |

Intervals are rounded and capped at 365 days. Queue order in a session: cards due now (oldest first) → new cards up to the session's limit → cards due within the next 20 minutes (so “Again” cards come back in the same sitting). Each rating is checked against the current card, so a resubmitted form is ignored rather than counted twice. Implementation: `vocab/scheduling.py`, `vocab/queries.py`.

“Recall rate” on the dashboard = ratings other than Again ÷ all ratings in the last 30 days. It is flashcard self-assessment, not exam accuracy.

## Mistake notebook

A word is in the notebook when `last_lapse_at` is set and is later than `mistake_resolved_at` (set by “Mark learned”). Forgetting it again brings it back.

## Anki export

Plain-text TSV with Anki's file headers (`#separator:tab`, `#html:true`, `#columns`, `#tags column`). HTML mode was chosen so line breaks can be represented as `<br>` while every note stays on one line; all text is therefore HTML-escaped. Tabs become spaces. Optional spreadsheet-formula protection prefixes `'` to fields starting with `= + - @`. The stable ID is the first column because Anki's duplicate check and “update existing notes” use the first field.

## External links

- Jisho search URLs use `urllib.parse.quote(text, safe="")`.
- Bunpro: only `https://bunpro.jp/` URLs are accepted; a `bunpro_verified` flag is set by the learner after checking a link. When no URL is stored, the app links to `https://bunpro.jp/search` (checked to exist on 2026-11-05) labelled as a general page. No Bunpro URLs are generated, no content is scraped or copied, and there is no account sync.
- External links use `target="_blank" rel="noopener noreferrer"`; the app sends `Referrer-Policy: same-origin`.

## Security basics

CSRF on every POST, Django auto-escaping (tested), `X-Frame-Options: DENY`, `nosniff`, safe `next` redirects via `url_has_allowed_host_and_scheme`, `ALLOWED_HOSTS` limited to localhost, secret key generated into `private_data/`. Private media is under `private_data/media`, never inside `static/`.

## Source materials

The supplied folders are at the project root (`exams/`, `vocabulary/`, `reference_ui/`), not under `source_materials/` as originally described. They are left untouched and all are git-ignored. Phase 4 will read from a configurable path.

## Practice engine (Phase 2)

- **Content vs. progress.** `ExamSession`, `Section`, `Passage`, `Question` and `Choice` are content; `Attempt` and `Answer` are progress. `Answer` uses `PROTECT` on questions and choices, so deleting content that has history fails loudly instead of erasing results. Every content row has a UUID for future re-imports.
- **Fixed question list.** An attempt stores its ordered `question_ids` at start, so later edits or newly reviewed questions don't change an attempt in progress. Retries and mistake reviews are attempts with a subset.
- **Server-owned deadline.** `deadline_at = started_at + limit` is saved when a timed attempt starts. Every question view, answer save, results view and the dashboard calls `expire_if_needed`. The browser timer is only a display: it counts down from the server-computed remaining seconds (so the PC clock doesn't matter) and submits once the deadline has passed by 0.5 s. Answers arriving after the deadline are rejected (HTTP 409); there is no grace period.
- **Finalize once.** `finalize()` locks the attempt row in a transaction and returns unchanged if `finished_at` is set. It grades saved answers, records unanswered questions as blank and incorrect, and sets `finished_at` to the deadline when time expired. A submit after the deadline is recorded as “Time expired”.
- **No early answer leaks.** In timed practice the question template never receives the correct choice or explanation (tests check the HTML and the JSON autosave reply), and `?explain=1` is ignored. Results are served only after finalization.
- **Learning mode** grades a question only when you press *Check*; explanations are rendered only after *Show answer & explanation* (stored as `explanation_viewed`).
- **Raw accuracy only.** Results show correct ÷ total. Official JLPT scores are scaled per section, so the app makes no score or pass prediction.
- **Question mistakes** = reviewed questions whose most recent graded answer (from a finished attempt) is wrong or blank.

## Reading tools

- **Furigana** comes only from explicit `{漢字|かんじ}` markup entered by a person. There is no automatic reading generation, so nothing is guessed. The toggle hides readings with CSS and remembers the choice in the browser.
- **Dictionary lookup** searches local vocabulary (exact word or reading first, then partial matches) and offers a Jisho link. Selected text is copied into the search box rather than looked up directly, because a browser selection isn't a reliably segmented Japanese word; you can edit it first. The panel appears in learning mode only, so timed practice stays close to exam conditions.
- **Quick add** creates a vocabulary entry only from what you type (word, optional reading, meaning) and saves it. Nothing is auto-filled.
- On phones the countdown floats in the bottom-right corner so it stays visible while you read.

## Listening (Phase 3)

- **Reference, don't copy.** A registered track stores a root key (`exams`, `source_materials`, `uploads`) and a relative path. Supplied MP3s stay in place and untouched, so 3 GB of exam audio isn't duplicated and nothing ends up in `static/` or Git. Roots are configured in `settings.JSH_AUDIO_ROOTS` (base folder from `JSH_SOURCE_DIR`).
- **Path safety.** Registration accepts only (root, path) pairs found by the server-side scan, never a typed path. Every request re-resolves the path and checks it is inside its root, ends in `.mp3` and is a regular file, so a tampered database row can't read other files.
- **Uploads** must end in `.mp3`, start with an ID3 tag or MPEG frame sync, and fit `JSH_MAX_AUDIO_UPLOAD_MB`. They're saved under a random name in `private_data/media/audio/`.
- **Range requests.** Browsers need `206 Partial Content` to seek inside a long MP3 served by Django; `practice/audio.py` implements single-range responses (and `416` for impossible ranges). Fine for one local user; a real web server would do this in production.
- **Clips are human-verified.** A clip button appears only when start < end and *verified* is ticked. Saving a row without the tick stores it unverified. Clip playback seeks to the start and pauses at the end in JavaScript (accurate to about 0.25 s, the browser's `timeupdate` interval). No transcription, speech detection or alignment is attempted.
- **Transcript visibility.** Learning mode renders the transcript inside a collapsed “Show transcript” section. Timed practice doesn't render it at all; it appears on the results page.
- **Replays in practice** aren't limited. A “play once” option enforced only in the browser would be easy to get around, so it was left out rather than presented as exam-like.
- **Metadata guesses** (year, month, level from paths like `2019年07月…N3…`) are only defaults, editable in the admin.

## Exam PDF import (Phase 4)

- **Libraries:** `pypdf` (text layer, BSD) and `pypdfium2` (page rendering, Apache/BSD) — pure wheels, no system installs; `Pillow` to write PNGs. No OCR library: Tesseract isn't installed, so OCR isn't offered rather than shipped untested.
- **What the files are:** a survey of all N3 PDFs found almost all of them are scans. Only the cover and a final answer-table page of most exam papers, the 2024-12 explanations and the 2025-12 listening script have text. The design therefore treats “text” as optional and makes page images + manual entry the main path.
- **Inventory** is a separate `sources` app: `SourceFile` (path reference + guessed type/level/year/month, editable, `classification_confirmed` protects corrections), `ExtractedPage` (text per page, stored as content and shown escaped, never acted on), `ImportRun` (log). Paths are resolved inside the same roots as audio, so a bad row can't read other files.
- **Text check:** a page “has text” with ≥ 30 non-space characters; file status is text (all pages), partial (some), scanned (none) or error. Damaged pages don't stop the file.
- **Answer tables** are parsed by structure (parenthesised numbers, 问题/問題 headings, part headings 文字词汇/语法/阅读/听解). Digits are matched to numbers in reading order only when the counts match exactly; a part that doesn't add up, or contains a digit outside 1–4, is skipped and reported. This was checked on 26 sessions (all parts matched) and spot-checked against a scanned page, but the review screen still shows the key page so you can confirm.
- **Explanations** are parsed from `N. 正解 X` lines under 問題 headings; the text up to the next entry becomes the explanation. For N3–N5 the 文法・読解 booklet is split into grammar (問題1–3) and reading (問題4+) by the standard paper structure; other levels aren't split automatically. Gaps and duplicates are reported, not filled.
- **Drafts** carry `answer_key_label`, `answer_key_source` (file + page) and an `extraction_note` saying what wasn't extracted and why. No choices are created until you type them, so nothing appears to exist that wasn't in the source. Review requires text for every choice and a correct choice that matches the key.
- **Re-runs** are idempotent: questions are matched by section + group + number, and only empty fields are filled.

## N3 revision sprint (2026-11-06)

- **Focused refactor, not a rewrite.** Kept Django, SQLite, the styling, the vocabulary importer and Anki word export. Removed the screens for dashboard, old flashcards, section practice, listening/audio and PDF import. Their models and tables stay (except `sources`, whose regenerable inventory was dropped after caching its extracted text), so no progress is deleted. Pre-change source tree: Git ref `refs/checkpoints/before-n3-refocus` (a tree object, because Git has no user name configured for commits).
- **Dependencies** cut to Django (+ asgiref, sqlparse, tzdata) and pypdf (reads the grammar PDF). Pillow and pypdfium2 (page images) were uninstalled from the project-only `.venv`.
- **One review queue.** `study.Card` holds SM-2-style state for a grammar point, a word or a question; `ReviewEvent` logs every answer with topic, question type, hinted and timed flags. Old `vocab.ReviewState/ReviewLog` rows were copied by a migration and left in place.
- **Mistakes** open on "Again" and close only after a correct answer on a later calendar day. "Again" makes an item due the next day; within a session it returns after `retry_gap` other items (once per session).
- **Stable** = successful recall on ≥ 3 distinct days and an interval ≥ 14 days.
- **Today planner**: due cards first (open mistakes first), reserving time for one passage, then new grammar/word units whose checks are placed 3+ items after the intro. New items are halved above half the backlog limit and stop above it. Minutes per item are rough estimates.
- **Syllabus merge rules**: identical normalised keys merge; other equivalences only through a hand-written alias table; different senses stay separate (によって ×3, ということだ ×2). PDF entries are listed by hand (its table text is jumbled) and each is verified against its page text at import; unverifiable ones are skipped and reported.
- **Content provenance**: grammar explanations, examples, all questions and passages are original. Words and readings in the first batch come from the 2024-12 answer explanations; meanings and examples are original. Nothing from the scanned papers, the jlptsensei list or the passjapanesetest PDF is reproduced beyond pattern names and short glosses shown as "list gloss".
- **Answer visibility**: question pages render choices only; explanations, the correct mark, hints and reading evidence are sent only after the relevant POST (answer / hint / submit). Tests compare against HTML-escaped text so they can't pass by accident.
- **Anki**: every export uses `#guid column:1` with a stable ID; the cloze file uses `#notetype:Cloze` and exactly one `{{c1::…}}` per note, skipping sentences where the target would appear twice.

# Vocabulary import format

Files must be **UTF-8** (`.csv`, `.tsv` or `.txt`, up to 5 MB by default). A UTF-8 byte-order mark is fine. Excel: *Save As → CSV UTF-8*. Google Sheets: *Download → CSV* is already UTF-8.

- `.tsv` files are read as tab-separated. For `.csv`/`.txt` the delimiter is a comma unless the first line has more tabs than commas.
- Standard CSV quoting is supported: put a field in double quotes if it contains commas, line breaks or quotes (`""` for a literal quote).
- Blank lines are ignored. Line numbers in error messages are physical lines in the file.

## Fields

| Field | Required | Rules |
| --- | --- | --- |
| `level` | Yes, unless you choose a default level | `N5`–`N1` (also accepts `n3`, `3`, full-width `Ｎ3`) |
| `word` | Yes | Up to 100 characters |
| `reading` | No | Kana reading, up to 100 characters. Part of the duplicate key |
| `meaning_en` | Yes | Up to 500 characters |
| `example_ja` | No | Up to 2000 characters |
| `example_en` | No | Up to 2000 characters |
| `tags` | No | Separated by commas, semicolons, spaces or `、`; each up to 50 characters |
| `bunpro_url` | No | Must start with `https://bunpro.jp/` (or `www.bunpro.jp`) |

Headers are matched case-insensitively, and some common alternatives are recognised (e.g. `kanji`/`vocab` → word, `kana`/`furigana` → reading, `english`/`meaning` → meaning_en, `jlpt` → level). You can always change the mapping on the mapping screen. A column can be mapped to only one field.

All text is Unicode-normalised (NFC) and trimmed, so visually identical kana typed in different ways match.

## Duplicates and updates

Rows are matched to existing words by **level + word + reading**.

| Preview status | Meaning | On apply |
| --- | --- | --- |
| New | No match | Created |
| Update | Match with different non-blank values | Updated (you can untick “apply updates”) |
| Unchanged | Match, nothing new | Skipped |
| Duplicate | Same key as an earlier row in the file | Skipped |
| Error | Failed validation | Not imported; fix the file and upload again |

- Blank cells never erase existing data. Tags are added, never removed.
- Changing a word's `bunpro_url` resets its *verified* flag.
- A warning (not an error) is shown when the same word exists at the same level with a different reading, or appears in the file with different readings — these are often the same entry with a typo.
- Review progress and saved words are separate from content and are never changed by an import. Each word keeps its stable ID (`jsh-vocab-<uuid>`).

## Example

```csv
level,word,reading,meaning_en,example_ja,example_en,tags,bunpro_url
N3,経験,けいけん,experience,海外で働いた経験があります。,I have experience working abroad.,noun,
N3,届く,とどく,"to reach, to arrive",昨日注文した本がもう届いた。,The book I ordered yesterday has already arrived.,verb,
N3,普段,ふだん,usually,,,adverb,
```

Minimal file (choose a default level on the upload screen):

```csv
word,meaning_en
準備,preparation
```

The full original demo list is in `demo_content/demo_vocabulary_n3.csv`. It is written for this project and is not taken from any exam or textbook.

## Source and licensing notes

The upload form has an optional *Source / licensing note* (e.g. “My own list, private use only”). It is stored with the import batch and on created words. Keep lists you didn't write out of Git; `.gitignore` excludes `*.csv` and `*.tsv` except the demo folder.

# Questions and passages

Entered in the Django admin for now (Phase 4 adds PDF draft import).

| Model | Key fields |
| --- | --- |
| Exam session | title, level, year/month (optional), source kind (demo / supplied past exam / own / other), source and licensing note |
| Section | kind (vocabulary, grammar, reading, listening), title, instructions, order, default time limit |
| Passage | section, order, title, Japanese text, optional English translation (+ whether it is original or from the source), source file and page |
| Question | section, optional passage, group label as printed (e.g. `問題5`), number as printed (e.g. `28`), order, text, explanation (+ original or from source), status, source file and page |
| Choice | label as printed (`1`–`4`), text, correct flag |

Rules:

- **Drafts are hidden.** Only questions with status *Reviewed* are used in learning or practice. A question can be reviewed only with at least two choices and exactly one correct choice.
- Keep the printed numbering in `number` and `group_label`; `order` controls the sequence.
- Leave explanations or translations blank when you don't have them. The app then shows “No explanation has been entered”.
- Explanations are labelled *Original* (written by you or this app) or *From the supplied source document*.

## Text markup

Used in passages, question text, choices and explanations. All text is HTML-escaped first.

| Markup | Result |
| --- | --- |
| `{漢字\|かんじ}` | furigana over 漢字 (add only readings you have checked) |
| `[[word]]` | underlined target word |
| blank line (passages) | new paragraph |

Example question text: `大きな犬が[[{走|はし}って]]います。`

## Listening fields

| Field | Where | Notes |
| --- | --- | --- |
| Track | Section (full recording) or Question (override) | Register the MP3 on the *Listening audio* page first |
| Clip start / end | Question | Seconds; set them in the timestamp editor (accepts `83.5` or `1:23.5`) |
| Timestamps verified | Question | Tick only after listening to the clip. Without it, learners get the full track |
| Transcript | Question | Listening script for that question, same markup as passages; labelled *original* or *from the supplied listening script* |

A listening question can't be marked reviewed without a track. Leave the transcript blank if you don't have it.

## Draft import fields

| Field | Meaning |
| --- | --- |
| Answer key | Correct choice label as given in the source key. The correct choice you tick must match it (edit it if the source is wrong) |
| Answer key source | File and page the key came from, e.g. `2024年12月N3答案解析.pdf p.3` |
| Extraction note | What couldn't be extracted, e.g. “scanned PDF, would need OCR” |
| Source file / page | Where the question itself is printed; set with *Use as source* on the review screen |

# Revision content files (study/content/*.json)

N3 content is in `study/content/`, N2 content in `study/content/n2/` (same file names and formats). Loaded with `manage.py load_n3_content` (both levels; `--level N2` for one); re-running updates in place. Every item takes the level of its folder. Grammar `key`s are unique per level, so the same pattern can exist at N3 and N2. N2 slugs start `n2-` (`n2-g-…`, `n2-r-…`).

**grammar.json** — `points`: `key` (matches the syllabus key, e.g. `に違いない`), `pattern`, `pattern_reading`, `meaning_en`, `formation`, `nuance`, `contrast_note`, `memory_cue`, `order`, `examples` (`ja` with `{漢字|かな}` and one `[[target]]`, `en`), `exercises`.

**Exercise** fields: `slug` (stable ID), `kind` (`gap`, `meaning`, `order`, `distinguish`, `vocab_reading`, `vocab_kanji`, `vocab_gap`, `paraphrase`, `usage`, `reading`), `instruction`, `prompt`, `hint` (learning mode only), `clue` (why the answer is right), `alt_context_note` (when another option would work elsewhere), `full_sentence` (order questions), `choices` (`label`, `text`, `correct`, `why`). Reading questions add `evidence` (exact passage text, one span per line) and `strategy`.

**vocab.json** — `words` (`word`, `reading`, `meaning_en`, `example_ja`, `example_en`, `kanji_note`, plus `q`/`page` for the source reference) and `exercises` (with `word`).

**wordlist.json** (personal, in `private_data/content/`, not committed) — `words`: `word`, `reading`, `meaning_en`, `sessions` (past-paper sessions the word appears in, e.g. `2019-07`), `parts` (letters: `V` vocabulary, `G` grammar, `R` reading, `L` listening script), `tango` (true if on the personal Tango list), `note`, optional `example_ja` (furigana markup, one `[[target]]`) and `example_en`. An example is set on words this loader created, or on other words only if they have no example yet. Matched to existing words by spelling, same level first, then any level; words not created by this loader for this level are only tagged. List the most frequent words first: the planner teaches new words in that order.

**wordlist_n2.json** (personal, in `private_data/content/`, not committed) — same fields; `book: true` marks words from the N2 vocabulary book (tag `book-n2`). `sessions` adds `exam-n2` / `exam-n2-3plus` once the N2 papers are read.

**reading.json** — `passages` (`slug`, `title`, `kind`, `difficulty`, `text_ja`, `translation_en`, `questions`).

Validation: 2–4 choices, exactly one correct, a `why` for each, a clue; （　） once in gap prompts; ★ once in order prompts; no furigana on the target of a reading question; evidence must appear verbatim in the passage. Failing items are saved as hidden drafts and reported.

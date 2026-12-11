# Roadmap

## Current: N3 revision sprint (started 2026-11-06, exam in about a month)

Done:
- Five destinations (Today, Grammar, Words & Kanji, Reading, Mistakes) plus a small *More* menu
- Shared spaced-review queue for grammar, words and questions; daily budget, backlog limit, in-session retry, later-day mistake closing, New / Learning / Review due / Stable labels
- Syllabus from the two supplied grammar lists (182 xlsx rows + 89 PDF rows → 220 points), with source locations
- First checked content batch (original): 12 grammar points with 26 questions; 29 exam words (from the 2024-12 answer explanations) with 23 questions; 4 reading passages with 10 questions
- Batch 2 (2026-11-06): 8 grammar points as pairs — ために/ように, おかげで/せいで, はずがない/わけがない, がち/気味 — with 17 questions; 2 passages (a course notice for information lookup, an opinion essay with concession and conclusion) with 6 questions. Totals: 20 prepared points, 6 passages, 82 checked questions.
- Timed drill with a stored deadline
- Anki TSV exports: words, grammar recall, grammar cloze, mistakes
- Earlier word progress carried over (11 cards, 19 reviews)
- Exam + Tango word list (2026-11-24): kanji words read from all 29 N3 sessions 2010-07 to 2025-12 (vocabulary, grammar, reading and listening-script pages), merged with the Tango list and deduplicated → 1,575 words (1,538 new), each with reading, English meaning and the papers it appears in. Tags `exam-n3`, `exam-3plus`, `tango`; taught most frequent first. Example sentences and kanji notes not written yet.
- Phone version (2026-11-24): one offline HTML file of the filtered words with tiles, details, marks and quiz; phone marks stay on the phone
- Example sentences for every word in the library (2026-11-24): all 1,475 exam words (404 seen in 3+ papers, 387 in two, 666 in one; 18 already had one) and the 99 Tango-only words: one original sentence each, with furigana on every kanji and the word underlined, plus an English translation. Checked automatically (target spelling and reading, furigana on all kanji); not reviewed by a teacher.
- Word grid (2026-11-24): all words on one page as large tiles, details in a panel without leaving the page, Know it / Don't know marks with reset, quiz mode, export by mark; Today skips known words and teaches Don't-know words first.

### N2 (started 2026-12-08)

Done:
- Level switch (N3 / N2) on every page; Today, Grammar, Words & Kanji, Reading, Mistakes and Anki exports follow it. Progress is per item, so nothing is lost when switching.
- N2 grammar syllabus: 195 points from the N2 sheet of `exams\N2\JLPT Grammar.xlsx`.
- First N2 grammar batch (original): 16 points — あげく, 末に, ばかりか, どころか, だけあって, かねない, かねる, からには, ことなく, ものの, に限らず, にわたって, に伴って, をめぐって, を問わず, ざるを得ない — each with 3 examples and 2 questions.
- 4 original N2 reading passages (a notice, two essays, an A/B comparison) with 10 questions.
- N2 word list from the index of the N2 vocabulary book (`exams\N2\0-0001-03-363200-1.pdf`): about 2,220 words with readings and English meanings, tag `book-n2`; 1,899 new at N2, words already at N3 only tagged.
- Example sentences (original, with furigana and English) for all 1,899 N2 words, kept in the private word list.
- All 195 N2 grammar points prepared: the other 179 now have meaning, formation, nuance, a contrast note, a memory aid, 3 examples and 1 gap question each (orders 170–1950).

### Platform (2026-12-09)
- New structure: Learn (Today, Grammar, Words) and Practise (Reading, Mock exams, Speaking, Mistakes); see docs/architecture.md.
- AI assistant (Google Gemini free tier): Ask AI why on app questions and mock-exam questions, cached.
- Mock exams: importer for the 58 N2/N3 past papers (Gemini reads the scans), Bunpro-style timed runner, results with key, transcript and AI explanations.
- Speaking practice with an AI partner: voice or text, transcript toggle, four modes incl. level check, feedback with estimated level.
- Next: run the import for all papers; per-question audio timestamps for listening review; feed mock-exam mistakes into Mistakes / spaced review.

Next N2 batches (in order):
1. Read the 31 scanned N2 past papers (2010-07 onwards) to tag words `exam-n2` / `exam-n2-3plus` and teach the most frequent first
2. A second question for each of the 179 newer grammar points, focused on confusable pairs (に応じて/に応えて, に際して/にあたって, 以上は/上は/からには)
3. 2–3 more N2 reading passages per batch, including longer integrated and information-lookup texts

### N3 next small batches (in order):
1. 6–9 more grammar points per batch, chosen as confusable pairs from the "not prepared" list (next: ことはない/ないことはない, によって senses, ばかり senses, としたら/とすれば, っぽい, ないうちに, くせに)
2. 2–3 more reading passages per batch (information lookup, opinion with contrast, longer essay)
3. Kanji notes for the `exam-3plus` words
4. Words met in passages and in your mistakes

## Paused (kept, not developed this sprint)

- Listening: your MP3s are untouched; listening screens were removed. Model tables remain.
- Exam PDF import: almost all supplied PDFs are scanned images. Answer-key and explanation text that was extracted earlier is cached in `private_data\cache\exam_text.json`. OCR would need a new local install (Tesseract) — not installed; your decision.
- Earlier practice engine (section attempts, timed mock sections) — replaced by Today, Reading and the drill.

## Earlier phases (history)

Phases 1–4 (2026-11-05) built the vocabulary importer, flashcards, Anki word export, a section-based question engine, listening with timestamp editing, and a PDF inventory/draft importer. The N3 sprint kept the importer, export, styling and data, and removed the rest of the UI to keep the app small. The source tree before the change is saved at the Git ref `refs/checkpoints/before-n3-refocus`.

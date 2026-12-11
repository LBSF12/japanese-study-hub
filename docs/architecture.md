# Architecture

One Django project, SQLite, server-rendered pages with small vanilla-JS enhancements.
No build step and no heavy dependencies: the whole app (plus its virtualenv) stays well under 100 MB.

| App | What it does |
|---|---|
| `core` | Learner preferences (current level N3/N2), level switch, shared template context |
| `study` | Grammar syllabus and explanations, app-written exercises, reading passages, spaced review (Today), Mistakes, Anki export |
| `vocab` | Word library (words & kanji), marks, word import/export |
| `mock` | Past papers the learner owns: four sections (Vocabulary · Grammar · Reading · Listening), each in Practice mode (instant marking) or Test mode (timed), an estimated JLPT score (`mock/scoring.py`), results with answer key, transcript and AI explanations |
| `talk` | Real-time spoken conversation (Gemini Live) or typed chat with an AI partner, then corrections and an estimated JLPT level |
| `ai` | The only place that talks to an AI service (Google Gemini, free tier): settings, client, cached explanations, the floating *Ask AI* chat |
| `practice` | Tables from earlier versions, kept for their data; no screens |

## Data and disk

| Data | Where | In Git |
|---|---|---|
| Code, original seed content | repository | yes |
| Database, word lists, backups | `private_data\` | no |
| Gemini API key | `private_data\ai.json` or `GEMINI_API_KEY` | no |
| Extracted mock exams (JSON, ~100–300 KB each) and raw Gemini answers | `private_data\exams\` | no |
| Past papers (PDF, MP3) | `exams\` (`JSH_EXAMS_DIR`), read in place — never copied | no |

## Layout

`templates/base.html`: a floating card on the left (level N5–N1, the current level's pages, practice, tools), a masthead
with quick menus, and the *Ask AI* chat button on every page (`static/js/assistant.js` → `ai:chat`).

## AI (ai app)

Three models, all configurable under *AI assistant*:

| Use | Default | Why |
|---|---|---|
| Chat, hints, explanations, typed conversation | `gemini-flash-lite-latest` | about 1 s per answer |
| Reading scanned papers, end-of-conversation review | `gemini-3.5-flash` | more careful, about 5–10 s |
| Live voice | `gemini-2.5-flash-native-audio-latest` | listens and speaks at the same time |

The first default (`gemini-flash-latest`) took 60–90 s per answer and is upgraded automatically.

- `ai/gemini.py`: standard-library HTTPS client — `generate`, `chat`, `upload_file` (File API, for PDFs), `list_models`.
  The key goes in the `x-goog-api-key` header, never in URLs or logs. Errors become `AIError` with a message safe to show.
- `ai/explain.py`: tutor prompt for "Ask AI why"; every answer is cached in `ai.Explanation` (same question → no new request).
- `JSH_AI_FAKE=1` (and all tests) answers with canned data; nothing reaches Google.

## Mock exams (mock app)

1. `mock/extract.py` finds each session folder (`2023.12`) under `EXAMS_DIR`, classifies the paper, MP3, answer key and
   listening script by file name, uploads the PDFs to Gemini (splitting files over 45 MB) and asks for four structured
   JSON parts: language knowledge, reading, listening (with transcripts), answer key. Each part is cached in
   `private_data\exams\_raw\<slug>\`, so an interrupted import resumes.
2. `extract.build()` merges the parts, joins the answer key on (booklet, 問題, number) and splits 問題 into the three
   sections by type. `mock/loader.check()` validates; the file is written to `private_data\exams\<LEVEL>\<slug>.json`.
3. `mock/loader.py` loads files into `MockExam → MockSection → MockMondai → MockQuestion`. Attempts store answers as
   `{"<問題>.<number>": choice}`, so reloading a corrected file keeps them.
4. The runner (`templates/mock/take.html`, `static/js/mock.js`) works offline: one question at a time, answer grid,
   countdown, autosave every 15 s plus localStorage. Audio streams from the original MP3 with HTTP Range support;
   picture choices open the original PDF page.

Commands: `manage.py import_exams [--level N2] [--only n2-2023-12] [--list]`, `manage.py load_mock_exams`.
The same import runs from *More → Import past papers* (background thread, live log).

## Speaking (talk app)

Live voice: Django's development server cannot hold WebSockets, so the browser talks to Gemini Live directly.
`talk:live` creates a single-use, 30-minute token (`ai.gemini.live_token`, the real key stays on the PC) and the partner
prompt; `static/js/talk.js` opens the WebSocket, streams the microphone as 16 kHz PCM (AudioWorklet, echo cancellation)
and plays the 24 kHz reply as it arrives. Both directions run at once, so the learner can interrupt. Gemini's own
transcription of both sides is shown live and saved turn by turn (`talk:record`); a dropped call reconnects with the
conversation so far. *Type instead* sends text into the same call, or uses `talk:say` (fast model) without a call.
*Hint* suggests three replies; *Readings & English* adds furigana and a translation to a line. Ending the conversation
asks the careful model for corrections, useful phrases, 1–5 scores and an estimated JLPT level.
Modes: AI leads, my topic, random topic, level check (adaptive placement interview).

## Listening: one clip per question (no audio files are cut)

The importer asks Gemini where each 〜番 starts in the MP3 (`mock/extract.py: add_timing`). To verify, it cuts a
6-second slice at each start straight from the MP3 bytes in memory and asks what is said; starts that don't begin with
「N番」 get a 60-second search window and are checked again. Times are saved as `audio_start`/`audio_end` on each
question. The player seeks inside the original file (HTTP Range), stops at the question's end and, with
Auto-continue on, moves to the next question. Papers imported earlier: `manage.py import_exams --timing`.
Free tier: about 20 requests/day on the careful model, then the app falls back to the next model (`SMART_CHAIN`).

# Phase 3d D1 — local-first corpus infrastructure

Base: feature/persona-engine commit 0e39d9b. D1 adds standalone files only;
the S3/I1/I2 runtime, chat database and worker are unchanged. No startup
task is registered. The backend scheduler issue is separate.

## 1. Install (Windows PowerShell, repository root)

    git apply --check "$HOME\Downloads\CyberMiyako-phase3d-D1-0e39d9b.patch"
    git apply "$HOME\Downloads\CyberMiyako-phase3d-D1-0e39d9b.patch"
    git diff --check
    python -m venv corpus\.venv
    $py = ".\corpus\.venv\Scripts\python.exe"
    & $py -m pip install -r corpus/requirements.txt
    & $py -X utf8 -m unittest corpus.test_d1 -v
    & $py -X utf8 -m corpus.cli init
    & $py -X utf8 -m corpus.cli status

All commands below are run from repository root. Existing virtual environment
and .env are not overwritten. data/corpus is ignored by Git. The new
database is data/corpus/corpus.sqlite, and the source registry is
data/corpus/sources.json (copied from the example only if missing).
Use --db and --sources BEFORE the subcommand to isolate experiments.
Commands are serialized by an OS file lock; other corpus commands may
return "Corpus is busy" while a worker is running. The lock is released
when a process exits. The chat server and Social Watch are not locked.

## 2. Sources, permissions and scope

The example has the already registered band-era X/YouTube/note accounts and
a separate historical website record (unverified author linkage, no target
attribution). 2023-01-01 is a conservative calendar discovery boundary,
NOT a verified band formation date; set an exact boundary when confirmed.
Set a source's rights_ref to a real permission/terms record authorizing the
intended collection, storage and analysis before ingestion. Leave blank if
not confirmed; do not enter a fictitious authorization. Merely viewing a
public post/video is not authorization to download or build a corpus.
Keep only permitted content. Do not collect nonpublic posts, bypass platform
restrictions, or use X content for foundation/frontier-model training or
fine-tuning. Export is purely local, not a license grant or a model upload.

Source ID, platform, handle, URL and subject cannot silently change after
registration. Add a new source ID instead. Removing a source from the
registry or clearing rights_ref disables export and further content
ingestion. To actually remove content, use purge-source (after clearing
rights_ref) or suppress by document ID. Existing export files, backups and
original media must be maintained/deleted separately as required. Review
platform changes/deletions regularly; automatic remote deletion polling
and policy enforcement are NOT implemented. If a post is deleted, private,
or no longer permitted, suppress it, also reconcile any original Social
Watch record and copies. To update edited text, remove the document and
re-import from a refreshed, permitted source (avoid stale original rows).
The remove command is for corrections; suppress prevents stale re-import.
The restore command clears suppression only when access and permission return.

## 3. Reuse Social Watch; then optional paid X backfill

Uses existing X_BEARER_TOKEN and YOUTUBE_API_KEY from environment or
backend/.env (or corpus/.env if separate). Never paste key values into chat.
No default paid X calls. Choose real rights_ref first.

    & $py -X utf8 -m corpus.cli social-import miyako_x
    & $py -X utf8 -m corpus.cli social-import miyako_youtube
    & $py -X utf8 -m corpus.cli status

Default social DB follows SOCIAL_DB_PATH in backend/.env, normally
data/social/social.sqlite. Use --social-db PATH if needed. Read-only
connection; only exact source handles; original X text and long note_tweet,
not expanded referenced text. Pure reposts excluded, replies/quote authors'
text retained. Existing X rows skipped rather than billed or overwritten.
YouTube rows are catalog metadata, not spoken transcript.

Optional full archive backfill, one page (up to 100 posts) per pilot:

    & $py -X utf8 -m corpus.cli x-backfill miyako_x --start 2023-01-01T00:00:00Z --end 2024-01-01T00:00:00Z --pages 1 --allow-paid

Use the SAME fixed start/end on subsequent calls to resume next_token.
Once complete, further calls return 0. Separate non-overlapping time ranges
can cover additional years/months. Use status coverage and actual billing
console to plan gaps. --pages bounds calls (1..10 per invocation), not a
guaranteed dollar cap: one account lookup plus up to 100 returned posts
per page; overlapping reads may cost money. API errors stop without automatic
retry; already committed pages are kept. Cursor expiration may require a new
date window; no attempt to bypass quotas. No full-archive entitlement assumed.
For ongoing updates rerun social-import after the existing worker polls.
This is a manual increment, not a newly scheduled task.

## 4. YouTube catalog

    & $py -X utf8 -m corpus.cli youtube-catalog miyako_youtube --pages 10
    & $py -X utf8 -m corpus.cli list --source miyako_youtube --limit 100

Uses public channel uploads playlist metadata via official endpoints; no
video download and no captions scraping. Repeat same command until complete.
Later use --refresh once to begin a new scan from the newest page, then
continue without --refresh if incomplete. The catalog covers available
public uploads, not deleted/private videos; refresh does not prove removal.
Playlist metadata is not duration or speech content. Respect API metadata
retention/refresh rules. No public viewer API for arbitrary caption download
is assumed. Obtain authorized SRT/VTT/TXT/MD or local media through permitted
means. No unofficial download automation is bundled.

## 5. Import existing text/subtitles

    & $py -X utf8 -m corpus.cli import-file miyako_youtube VIDEO_ID "D:\Corpus\sample.vtt" --url "https://www.youtube.com/watch?v=VIDEO_ID" --speaker unknown
    & $py -X utf8 -m corpus.cli import-file miyako_note article-001 "D:\Corpus\article.md" --url "https://note.com/..." --speaker subject

Replace placeholders with real source IDs, document IDs/URLs and paths.
Optional --published takes ISO-8601 with timezone (e.g. ...Z), --title sets
the title. For YouTube use actual video ID to attach to catalog entry.
For note/website use stable article ID, one per article. No crawler for
note or other websites, and no linking unverified identities. The file
must already be UTF-8. Basic SRT/VTT cue parser preserves timing/text;
rolling captions, overlapping speech and speaker labels still need review.
TXT/MD are split at paragraph boundaries. Imported raw strings are retained
and NFC-normalized separately. Imports do not become approved just because
they are imported. Unknown speaker is default; subject only when the source
author is confirmed. For multiple speakers, review individual segments.

## 6. Local GPU setup and benchmark

Install official compatible CUDA 12.x runtime libraries (Blackwell requires
12.8 or newer, ensure matching cuBLAS/cuDNN for installed CTranslate2);
nvidia-smi's CUDA version is not proof that CUDA runtime is installed.
See https://github.com/SYSTRAN/faster-whisper#requirements and NVIDIA docs.
Install trusted FFmpeg/ffprobe executables and make them available on PATH
(the D1 segmented implementation explicitly uses them). Restart shell if
PATH was changed. Do not alter backend dependencies.

    & $py -m pip install -r corpus/requirements-gpu.txt
    ffmpeg -version
    ffprobe -version
    & $py -X utf8 -m corpus.cli gpu-check

Test a short authorized Japanese audio (ideally 5–10 minutes). First run
downloads Whisper weights through faster-whisper; no paid transcription.
Do not send audio to any cloud service. Use actual video ID if known.

    & $py -X utf8 -m corpus.cli enqueue miyako_youtube VIDEO_ID "D:\Corpus\sample.wav" --url "https://www.youtube.com/watch?v=VIDEO_ID" --speaker unknown --model large-v3 --device cuda --compute int8_float16 --chunk-seconds 300
    & $py -X utf8 -m corpus.cli run 1 --max-chunks 1
    & $py -X utf8 -m corpus.cli status

Use actual returned job ID, not necessarily 1. elapsed_seconds includes
model load and possible first download, media_seconds_processed is new
processed duration. Benchmark steady-state on several chunks. If CUDA
loading fails, capture error locally and verify DLL and GPU support; use
--device cpu --compute int8 with a separate document/job for fallback.
Avoid silently falling back to CPU. Use large-v3-turbo or medium on a
separate test document for comparison (do not treat duplicates as more data).
Model/configuration selection is fixed per job. Local input file stays
outside the DB; SHA256 guards resume against changed files. Use an actual
local path, not a streaming URL. Keep file accessible until job completes.
Temporary PCM chunks are removed after execution, but OS crash may leave
temporary files. No GPU concurrency. One run processes at most max-chunks
(default 12; 5-minute chunks by default). Run again to resume. Ctrl+C
preserves committed chunks. A forced kill leaves PROCESSING but next run
resumes from next_ms. No automatic background scheduling. Segmentation
without overlap may clip a word across a chunk boundary; review when needed.
Selective segment correction can be performed by exporting/correcting a
local transcript and replacing the document; no automated partial
re-transcription, diarization or emotion classification in D1.

## 7. Manual quality review and export

    & $py -X utf8 -m corpus.cli list
    & $py -X utf8 -m corpus.cli show DOCUMENT_ID
    & $py -X utf8 -m corpus.cli review DOCUMENT_ID --speaker subject --ordinal 0 --confirm-reviewed
    & $py -X utf8 -m corpus.cli stats
    & $py -X utf8 -m corpus.cli export data/corpus/development.jsonl

Use actual numeric document ID and actual segment ordinal from show.
Without --ordinal review applies to ALL segments; only use this after
checking every segment and verifying a single speaker. Unknown is not a
negative example and is excluded from target alignment. ASR avg_logprob
is stored as a diagnostic, not calibrated confidence or emotion.
Reviewing checks attribution and content manually; to correct the text
prepare a corrected transcript and replace the document (remove --confirm,
then import); keep the provenance of corrected copies. X original text
is marked source_text (not independently reviewed), subject-attributed;
only documented authorized source content is eligible for export.
Use --partition holdout for a separate evaluation export. Assignment is
deterministic by platform/external ID, approximately 20% held out by
document, not stratified and not protection against near-duplicate data.
For D2 exclude repeated or overlapping material across partitions.
Exports never overwrite existing files; use new versioned filenames.
No export is automatically loaded into Persona Engine. No embeddings or
LLM annotation in D1; those are D2 work. Basic punctuation/symbol and
character counts are available; no morphological analysis in this patch.

## 8. Acceptance

1. Offline tests pass; init/status; original chat runtime remains unchanged.
2. Import an existing permitted X subset; repeat returns zero new X rows.
3. Optional 1 paid page of X archive; confirm checkpoint and actual quota.
4. Catalog one YouTube page; repeat/resume and verify stable IDs.
5. Import short subtitle and note text; inspect timestamps/author status.
6. GPU-check and short actual Japanese sample; stop/resume job and inspect
   transcript; manually compare with audio including names and filler words.
7. Review a few confirmed segments; export development and holdout separately;
   ensure unknown and unreviewed ASR are not exported.
8. Re-run representative S3 plain chat, real schedule and attachment checks
   manually; no new persona rating. Start D2 when pilot corpus is usable,
   not after all historical material has been processed.

Offline tests cover mock APIs, read-only social import, scope, permissions,
deduplication, subtitle parsing, checkpoint recovery, speaker exclusion,
suppression, and single-worker lock. Actual Windows lock/CUDA, online API
entitlements and audio model quality require user-side validation.

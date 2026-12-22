# Phase 3d — D1 extension and D2-X (offline aggregate pilot)

Apply after D1. Base runtime 0e39d9b + original D1 patch. Later local fixes
to ingest.py, store.py, rights_ref configuration, tests and scheduling are
not replaced. No migrations, new dependencies, paid requests, automatic
model training or media downloads are included.

## 1. Windows PowerShell

From the project root, use an explicit interpreter path instead of a
session variable that may be unset. Create the environment only if missing:

    if (-not (Test-Path .\corpus\.venv\Scripts\python.exe)) {
        python -m venv corpus\.venv
    }
    & ".\corpus\.venv\Scripts\python.exe" -m pip install -r corpus/requirements.txt
    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m unittest corpus.test_d1 corpus.test_d2x -v

Use the existing backend interpreter to run the backend tests from backend,
for example if the backend environment is Project/.venv:

    Push-Location backend
    & "..\.venv\Scripts\python.exe" -X utf8 -m unittest test_d2x_alignment test_persona_engine test_response_policy test_retrieval_s1 test_hybrid_retrieval test_knowledge_retrieval test_s3 -v
    Pop-Location

If the project uses another interpreter, substitute its actual executable.
No need to activate the corpus environment. Run corpus commands from root.
Do not alter existing rights_ref settings or their validation.

## 2. D1 extension

Use the existing YouTube catalog (official API; repeat until its checkpoint
is complete). Optional selected IDs text file: one exact video ID per line,
blank lines or # comments allowed. All selected IDs must already be listed
in the catalog. Put locally obtained, permitted media/subtitles in a single
directory using the actual YouTube video ID as the filename stem.

    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli youtube-catalog miyako_youtube --pages 10
    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli list --source miyako_youtube --limit 10000
    New-Item -ItemType Directory -Force data/corpus/raw/youtube
    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli youtube-batch miyako_youtube data/corpus/raw/youtube --limit 30

Dry-run is the default. No network download. Existing jobs, transcripts and
non-DISCOVERED entries are skipped; missing files do not count against limit.
Subtitles take priority (.vtt, .srt, .txt, .md); audio/media files supported
(.wav, .flac, .m4a, .mp3, .opus, .webm, .mp4). Matching is by exact stem and
lowercase extension, no nested directories or external symlinks.
If a bad subtitle is present, resolve the error first, or remove that local
file from the input directory to select the authorized audio instead.

    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli youtube-batch miyako_youtube data/corpus/raw/youtube --limit 30 --apply

Add --ids data/corpus/video_ids.txt for a selected list, or omit for all
catalog entries. Repeating apply skips existing jobs and imports. Check
failed/actions/missing/deferred in JSON; per-item failures are reported
without cancelling other items, so check failed even on CLI exit code zero.
No automated speaker attribution; all new segments are unknown/unreviewed.

GPU only for enqueued media. Install corpus/requirements-gpu.txt in the
existing compatible corpus environment, verify FFmpeg/ffprobe and gpu-check.
Existing CUDA/D1 setup applies. Default model large-v3-turbo; CPU requires
--device cpu --compute int8 at enqueue time.

    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli run-queue miyako_youtube --max-jobs 3 --max-chunks 12
    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli status

Single job at a time; each invocation selects up to three unfinished jobs,
up to twelve chunks each; repeat to continue. Failed jobs are excluded unless
--retry-failed (fix the underlying issue first). Queue stops on first error;
inspect its JSON and status. Existing jobs retain fixed model settings.
Review using D1 show/review with actual numeric document/segment IDs and
confirmed speaker attribution; do not treat unreviewed speech as eligible.

## 3. D2-X

    New-Item -ItemType Directory -Force data/corpus/exports
    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli stats --source miyako_x
    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli export data/corpus/exports/x_development_v1.jsonl --source miyako_x --partition development
    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli export data/corpus/exports/x_holdout_v1.jsonl --source miyako_x --partition holdout
    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli x-analyze miyako_x data/corpus/exports/x_report_v1.json

Analysis reads eligible X development rows directly, removes URL/mention
noise, removes exact/whitespace-normalized duplicates and excludes
development rows matching holdout hashes. Holdout text is not feature input.
Character bigrams are lexical proxies (not morphological words); regex topic
and surface markers are heuristic, not measured emotional states.
Reports contain locally retained lexical fragments; inspect locally only.
Runtime profile contains only bounded aggregate numbers and fixed labels.
No post excerpts, usernames, prompts or identity/private claims are sent to
the model from this profile. No fine-tuning, embedding or model weights.
Existing export semantics retained: no overwrite. Use distinct output names.

After inspecting report and confirming sample sufficiency (minimum 50 unique
development posts, preferably several hundred across times/topics):

    & ".\corpus\.venv\Scripts\python.exe" -X utf8 -m corpus.cli x-analyze miyako_x data/corpus/exports/x_report_v2.json --publish

This explicitly replaces data/corpus/alignment/x_profile.json atomically.
Publishing restricted to default DB and sources and miyako_x. No raw corpus
runtime access. Edit backend/.env to add D2X_ALIGNMENT_ENABLED=true (default
false); restart backend by usual method. Set false and restart to revert.
If the profile is absent/malformed/oversized/over budget, adapter returns the
original prompt. Only real model conversation-mode requests use it; Assistant
and mock modes remain unaffected. Do not treat public text statistics as
the real person's inner state. If the underlying corpus changes permissions
or is removed, disable and remove derived profile/reports/exports as needed;
rebuild from permitted input before re-enabling. Independent snapshots are
not automatically refreshed or revoked. No new rights_ref behavior.

## 4. Evaluation

Offline unit tests, then existing S3 smoke and schedule checks once. Compare
same model and settings, new conversation sessions, flag false vs true,
with a few novel prompts (casual reaction, reflective disagreement and
context transition in CN/EN/JP). Use existing seven metrics, plus note
repetitive phrasing or generalization failures; do not introduce new scores
unless useful. No factual hallucination, forced emoji, unwanted note,
or Assistant Mode leakage. Prefer improvement in Persona Specificity /
Emotional Dynamics with no material regression elsewhere. Profile activation
is a pilot, not proof of improvement. Actual GPU speed, Windows runtime,
online API and human persona fidelity need user-side validation.

# Infrastructure update I1 + I2 (after Phase 3c S3)

This single patch assumes the applied Phase 3c S3 patch and calendar test
fixes. The remote branch observed during preparation was 6003f7e (S2);
the patch is intentionally incremental to the user's local, tested S3
state. It neither reapplies S3 nor changes Social Watch configuration,
persona knowledge, response policy, or language settings.

## Before applying (Windows PowerShell, project root)

Stop the currently running frontend/backend cleanly. Save/commit any existing
source changes. Back up backend/chat.sqlite with the backend stopped (and,
if present, its WAL/SHM companions); subsequent attachment bytes are stored
under backend/data/uploads and must be backed up with that database.
Do not overwrite backend/.env or activate a different environment.

    git status
    $patch = "$HOME\Downloads\CyberMiyako-I1-I2-S3.patch"
    git apply --check $patch
    git apply $patch
    git diff --check

If check fails, stop and compare the local branch; do not force application.
Install new dependency in the same working environment, then build frontend:

    python -m pip install -r backend/requirements.txt
    Push-Location frontend
    npm ci
    npm run build
    node --test tests/chatLinks.test.mjs
    Pop-Location

Run backend tests from the existing virtual environment:

    Push-Location backend
    python -m unittest test_chat_attachments test_s3 test_hybrid_retrieval test_retrieval_s1 test_knowledge_retrieval test_persona_engine test_response_policy test_conversation_mode -v
    Pop-Location

Expected: 48 tests. No real API calls in these tests.

## I1: install and manage Windows scheduled startup

The two tasks use the current user, At log on (10/25 s delay), least
privilege, unlimited runtime, no battery-stop, three restart attempts
at one-minute intervals, and ignore duplicate instances. They run direct
Python/Node process entry points on 127.0.0.1 only (8000/5173). They do not
open a browser or change the existing Worker task. Actual Windows
registration, logon and console visibility require platform validation.
If group policy requires elevated rights, use an authorized administrator
session for the same intended user, not SYSTEM. Do not loosen system-wide
execution policy; the following command's policy applies only to that process.

Close old manual servers first. From project root, with the intended Python
environment activated:

    $python = (Get-Command python.exe).Source
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_startup_tasks.ps1 -PythonExe $python
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\manage_cybermiyako.ps1 -Action Start
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\manage_cybermiyako.ps1 -Action Status

Optional -NodeExe selects an absolute node.exe path. Tasks store absolute
paths and working directories; reinstall if the repo or .venv moves. A task
registration failure can leave one registered; rerun the installer after
resolving the failure and stopping existing I1 tasks. No existing unrelated
task is intentionally overwritten. Status prints task state and HTTP probes;
a running task is not itself a successful health check. Retry after a few
seconds if startup is still in progress. Logs: logs/backend.log,
logs/frontend.log (rotated). The local frontend is http://127.0.0.1:5173/.

Management Actions: Start, Stop, Restart, Status, Uninstall. Stop/Uninstall
affect only I1 tasks, not unknown port listeners or Worker. If a port remains
occupied, identify and stop your old manual server before starting.
To verify automatic startup, restart Windows and sign in. Wait 30–60 seconds,
check task states/logs/HTTP probes and open the frontend manually. Confirm
Worker remains configured exactly as before. No API chat is sent by startup.

## I2: attachments

Attach using +, drag/drop, or paste an image into the message box. Remove
draft files with ×. A text message is optional when attachments exist, but
CONVERSATION and EXIT must be sent without any attachments. Images display
in chat history and open at full size; documents are downloadable.

Supported: PNG/JPG/JPEG/WEBP still images, PDF, UTF-8 TXT/MD. Max four files,
8 MiB each, 12 MiB per message; TXT/MD max 256 KiB each. Images limited to
20 megapixels, validated using Pillow. PDF receives basic format checks
only (not a malware scan or page count check); invalid/encrypted/large or
complex PDFs may be rejected by the selected API model. No audio/video,
Office files, animated images, SVG, or executable files in this release.
Uploads use JSON base64 and a bounded request length; no new multipart
dependency. Files are stored locally by random ID, with session/message
metadata in SQLite. Old text messages continue to load. Deleting a
conversation cascades metadata and removes its associated files; if the
disk removal fails, a warning is logged (manual cleanup may be needed).
Restart after a crash may leave unreferenced files; do not delete files
manually while the backend is active. For backup/restore, preserve database
and upload directory together.

In real mode, images use Responses input_image, PDF input_file (inline
base64), and TXT/MD decoded text. Contents are sent to OpenAI for analysis
with store=False; this is not a guarantee of zero provider retention.
No Files API persistent upload objects are created. The model must
support the relevant input type. Up to 20 prior messages from the active
mode are retained as before, but attachment replay is capped at four
total files and 16 MiB including current files; older unavailable files
are explicitly omitted from the model context. Files remain visible
in history. Mode switching clears access to earlier mode context.
Uploads are not automatically added to persona knowledge/corpus or sent
to the live web-research router. The app is local and unauthenticated;
do not expose it or ports to the internet.

## Acceptance (short manual check, not a new Phase 3c scoring round)

1. I1 register and start, check both HTTP probes, restart and stop/start.
   Reboot/sign in and confirm both automatically start + worker unaffected.
2. In Assistant mode upload a PNG with a question; verify image content
   is understood in real mode and follow-up can refer to it.
3. Send a UTF-8 .md/.txt document and a small PDF; verify accurate analysis.
   Unsupported types and invalid images must be rejected.
4. In Conversation mode test attachment with selected language, then EXIT
   and ask unrelated question; previous persona files must not carry over.
5. Refresh page/reopen chat, view/download attachments. Delete a disposable
   chat and verify its attachment URLs are inaccessible. Check ordinary
   text chat, streaming, rename, existing history and Social Watch.
6. I1 and I2 can be accepted separately although delivered in one patch.
   If Windows startup or real-model vision fails, use logs/error response
   to isolate; mock mode confirms transport/history only, not vision.

All visible application text/log messages added here are English.

# SkyDive for Windows

A Windows-native computer-use desktop assistant inspired by OpenAI Skydive and informed by [opensky](https://github.com/saadkamal/opensky). It observes the desktop via DPI-aware capture and Windows UI Automation (UIA), grounds actions with Set-of-Marks (SoM) element IDs, and enforces human-in-the-loop safety, privacy, and verification controls.

## Features
- **Set-of-Marks (SoM) UIA Grounding:** Capped foreground UIA tree extraction (`max_nodes=120`, `max_depth=8`) with numbered bounding-box annotations and `IsPassword` redaction.
- **Deterministic Execution:** Prefers UIA `InvokePattern` / `ValuePattern`, falling back to `MOUSEEVENTF_VIRTUALDESK` `SendInput` and paced `KEYEVENTF_UNICODE` typing.
- **Guidance Mode:** Transparent, click-through `PySide6` overlay excluded from capture via `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`.
- **Safety & Guardrails:**
  - App allowlist (`notepad.exe`, `explorer.exe`, `systemsettings.exe`, `applicationframehost.exe`) and password-manager privacy exclusions.
  - Confirmation prompt for sensitive actions (`Save As`, `Delete`, `Alt+F4`, etc.) and prompt-injection defense (on-screen text is untrusted).
  - Global **`Ctrl+Alt+Shift+K`** kill switch + non-injected mouse override (`LLKHF_INJECTED` / `LLMHF_INJECTED` ignored).
- **Verification & Audit Trail:** Post-action UIA/pixel-diff verifier, repeat-action blocker, 15-step budget, and local `audit_logs/` JSONL + screenshot trail.

## Setup
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -e .[dev]
copy .env.example .env
# Edit .env and set GEMINI_API_KEY=...
```

## Usage
```powershell
# Action Mode: Notepad
.\.venv\Scripts\python.exe -m skydive.main --launch-notepad "Type 'Hello from SkyDive' into Notepad and save it"

# Action Mode: File Explorer
.\.venv\Scripts\python.exe -m skydive.main --launch-explorer "Create a new folder named SkyDiveDemo on Desktop"

# Guidance Mode: Windows Settings
.\.venv\Scripts\python.exe -m skydive.main --mode guidance --launch-settings "Show me where to toggle Dark mode"
```

## Running Unit Tests & Eval Checks
```powershell
# Unit & Windows smoke tests
.\.venv\Scripts\pytest.exe -v

# Scripted pass/fail checks
.\.venv\Scripts\python.exe tests\eval_tasks.py --notepad-file "$env:USERPROFILE\Desktop\hello.txt" --notepad-text "Hello from SkyDive"
.\.venv\Scripts\python.exe tests\eval_tasks.py --explorer-folder "$env:USERPROFILE\Desktop\SkyDiveDemo"
.\.venv\Scripts\python.exe tests\eval_tasks.py --check-dark-mode 0
```


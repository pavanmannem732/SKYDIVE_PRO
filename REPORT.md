# SkyDive for Windows — Project Report

## 1. Overview & Motivation
Modern desktop agents (such as OpenAI Skydive and Opensky) enable users to delegate multi-step GUI workflows using natural language. Building a reliable computer-use agent on **Windows** introduces distinct engineering challenges: mixed-DPI multi-monitor coordinates, self-capture feedback loops from visual overlays, false-triggering of kill switches by synthetic `SendInput` events, and untrusted on-screen text (prompt injection). **SkyDive for Windows** addresses these constraints in a lightweight, auditable Python architecture powered by Google Gemini.

## 2. System Architecture
The system follows a modular **Capture → Ground → Reason → Guard → Execute → Verify** loop:
- **Capture & Privacy (`capture.py`):** Uses Per-Monitor V2 DPI awareness (`DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2`) with `mss` virtual-desktop capture and automatic black-box redaction of UIA `IsPassword` controls.
- **Set-of-Marks Grounding (`uia_grounding.py`):** Extracts a depth- and node-capped UIA tree (`max_nodes=120`, `max_depth=8`) from the foreground window and renders numbered bounding boxes onto the screenshot, avoiding brittle raw-pixel prediction.
- **Execution (`executor.py`):** Prefers direct UIA `InvokePattern` and `ValuePattern`, falling back to `MOUSEEVENTF_VIRTUALDESK` `SendInput` (normalized to `0–65535`) and per-character paced `KEYEVENTF_UNICODE` typing (preventing Notepad burst-character drops/repeats).
- **Safety & Kill Switch (`guardrails.py`, `kill_switch.py`):** Enforces an app allowlist (`notepad.exe`, `explorer.exe`, `SystemSettings.exe`), blocks password managers, requires explicit user confirmation for sensitive actions (`Save As`, `Delete`, `Alt+F4`), treats on-screen text as untrusted, and runs a low-level `Ctrl+Alt+Shift+K` + mouse-override hook that filters out `LLKHF_INJECTED` / `LLMHF_INJECTED` events.
- **Guidance Overlay & Audit (`overlay.py`, `audit_log.py`, `verifier.py`):** Renders click-through `PySide6` highlights excluded from capture via `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`, verifies post-action UI state via UIA/pixel diff, blocks repeated unverified actions, and logs every step with screenshots.

## 3. Verification & Evaluation
- **Unit & Smoke Suite (`tests/test_day1.py`, `tests/test_day2_safety.py`):** 12 automated tests covering `IsPassword` redaction, virtual-desktop capture, UIA grounding, VirtualDesk coordinate normalization, allowlist/privacy policies, injected-flag filtering, step-cap/repeat-action blocking, Guidance Mode highlights, and audit logging (**12/12 passing**).
- **Programmatic Task Checks (`tests/eval_tasks.py`):** Scripted pass/fail verification for Notepad file creation/content, File Explorer folder creation, and Windows Settings dark-mode registry/state readback.

## 4. Future Work
- **Voice I/O:** Real-time Speech-to-Text (Whisper / Gemini Live) and Text-to-Speech feedback.
- **Browser Grounding:** Chrome DevTools Protocol (CDP) / Playwright integration for Microsoft Edge.
- **Capture & Packaging:** `Windows.Graphics.Capture` per-window capture, `dxcam` fallback, and MSIX/PyInstaller code signing.
- **Benchmarking:** Hyper-V VM snapshot-based evaluation on a Windows subset of OSWorld with full Vision-only vs. SoM vs. Verified-SoM ablations.


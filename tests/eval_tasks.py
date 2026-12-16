"""Scripted programmatic pass/fail evaluation checks for the 3 demo tasks."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Tuple


def check_notepad_save(file_path: Path, expected_substring: str) -> Tuple[bool, str]:
    """Verify Notepad saved the file with the expected text."""
    if not file_path.exists():
        return False, f"FAIL: {file_path} does not exist."
    content = file_path.read_text(encoding="utf-8", errors="replace")
    if expected_substring not in content:
        return False, f"FAIL: {expected_substring!r} not found in {file_path}."
    return True, f"PASS: {file_path} exists and contains {expected_substring!r}."


def check_explorer_folder(folder_path: Path) -> Tuple[bool, str]:
    """Verify File Explorer created/renamed the target folder on disk."""
    if folder_path.exists() and folder_path.is_dir():
        return True, f"PASS: Folder {folder_path} exists."
    return False, f"FAIL: Folder {folder_path} not found."


def check_windows_theme_dark_mode(expected_apps_light_theme: int = 0) -> Tuple[bool, str]:
    """Verify Windows Personalization AppsUseLightTheme value (0=Dark, 1=Light)."""
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            if int(val) == expected_apps_light_theme:
                return True, f"PASS: AppsUseLightTheme == {val}."
            return False, f"FAIL: AppsUseLightTheme == {val}, expected {expected_apps_light_theme}."
    except Exception as exc:
        return False, f"FAIL: Could not read registry key ({exc})."


def main() -> int:
    parser = argparse.ArgumentParser(description="Programmatic pass/fail checks for SkyDive demo tasks")
    parser.add_argument("--notepad-file", type=Path, help="Path to saved Notepad file")
    parser.add_argument("--notepad-text", default="Hello from SkyDive", help="Expected text in file")
    parser.add_argument("--explorer-folder", type=Path, help="Path to created/renamed folder")
    parser.add_argument("--check-dark-mode", type=int, choices=[0, 1], help="Expected AppsUseLightTheme (0=Dark, 1=Light)")
    args = parser.parse_args()

    results = []
    if args.notepad_file:
        results.append(check_notepad_save(args.notepad_file, args.notepad_text))
    if args.explorer_folder:
        results.append(check_explorer_folder(args.explorer_folder))
    if args.check_dark_mode is not None:
        results.append(check_windows_theme_dark_mode(args.check_dark_mode))

    if not results:
        print("No checks specified. Pass --notepad-file, --explorer-folder, or --check-dark-mode.")
        return 1

    all_ok = all(ok for ok, _ in results)
    for _, msg in results:
        print(msg)
    return 0 if all_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())


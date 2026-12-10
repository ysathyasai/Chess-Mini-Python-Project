# Terminal Chess | Windows launcher

This is the starting point for the separate GUI branch. The launcher currently runs the existing terminal game; a graphical board is not yet implemented.

## Quick start

Download the GUI branch ZIP, extract it, and double-click **Play Terminal Chess.cmd** in the windows folder. Internet is required for the initial setup. A healthy installation can run offline afterwards.

Requires an existing CPython 3.8+ with venv and ensurepip (3.12 recommended). No Git, administrator access, global pip installation, PATH changes, or engine is required. If Python is missing, install it from https://www.python.org/downloads/windows/.

| File | Purpose |
| --- | --- |
| Play Terminal Chess.cmd | Start a new game or drag an unfinished PGN onto it |
| Resume Terminal Chess.cmd | Select an unfinished PGN |
| Open Saved Games.cmd | Open the persistent save directory |
| Verify Terminal Chess.cmd | Run installed CLI smoke tests and pinned upstream tests |
| launcher-source.py | Readable Python payload embedded in each CMD |
| test_launcher.py | Launcher regression suite |

New PGNs are saved in %LOCALAPPDATA%\SathyaSai\TerminalChess\Chess_PGN. Original games elsewhere are never moved, deleted, or overwritten. Use save during play; quitting does not autosave. Resume supports unedited, unfinished snapshots created by Terminal Chess. Resuming and saving writes a new PGN.

An existing save directory may also be selected using --save-dir; the launcher accepts --resume, --no-clear, --verify and --open-saves. Quote paths containing spaces.

## Installation

The initial bootstrap is pinned to upstream main commit ba0fcfc62eee6cfc4e58c0982d340f1af01f8cd8 (package sathya-sai-terminal-chess 0.1.0, chess 1.11.2). It downloads the source ZIP and pinned PyPI source archive, validates six Git blob hashes and the dependency SHA-256, then installs in an isolated environment. pip may download build requirements. Healthy subsequent launches do not invoke pip or download files; repair may need internet. Cache and runtime are stored separately from saved games. Retain the base Python installation.

Do not delete the Chess_PGN directory when removing the runtime. Close games before deleting the runtime/cache folders. Back up PGNs separately.

## Verification

The pinned upstream [CI run](https://github.com/ysathyasai/Chess-Mini-Python-Project/actions/runs/48453403439) passed 40 chess tests on Windows Server 2022 / Python 3.12 and Ubuntu / Python 3.8.18. The original launcher package passed 14 local Linux tests; those include actual venv creation, mocked cache and retry, file integrity, locking and save preservation. The new suite also checks that the embedded payloads match their source. Run:

    python windows/test_launcher.py

On Windows, launch once online, quit, disconnect Wi-Fi, and launch again. Run Verify Terminal Chess.cmd offline to check real installed gameplay, checkmate, undo/redo, flip, snapshots, resume, draw agreement, rejected finished-PGN resume and preservation. The verifier uses a temporary save directory.

Neither Linux results nor Windows Server CI constitute physical Windows 11 verification. This launcher is an unsigned script, not an EXE. Do not bypass device security policies.

## Development

GUI changes are scoped to the GUI branch. Keep the terminal app working, use the shared chess rules and PGN format, and count iterations only when a tested, independently justified PR is merged into GUI. Do not merge GUI work into main.

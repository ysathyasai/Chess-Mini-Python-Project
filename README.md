# Terminal Chess

[![Made with Python](https://img.shields.io/badge/Made%20with-Python-1f425f.svg)](https://www.python.org/)
[![Apache License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

Play two-player chess on one keyboard, save a match midway, and resume it later. Play and saving work offline after installation. There is no engine opponent, online play, or chess clock.

## Quickstart

You need Git and Python 3.8 or newer.

```sh
git clone https://github.com/ysathyasai/Chess-Mini-Python-Project.git
cd Chess-Mini-Python-Project
python -m venv .venv
```

Activate the virtual environment with `source .venv/bin/activate` (Bash) or `.\.venv\Scripts\Activate.ps1` (PowerShell), then run:

```sh
python -m pip install .
terminal-chess
```

The command works from any directory while that environment is active. To run directly from the clone instead, install with `python -m pip install -r requirements.txt` and use `python chess_game.py` in place of `terminal-chess` in the examples.

## Try a save and resume

1. Start `terminal-chess --no-clear`. Press Enter at the welcome screen, then enter a name for White and Black.
2. At successive move prompts, enter `f3`, `e5`, and `g4`. Type `save` and copy the PGN path from the confirmation. Black is still to move. Type `q` to leave.
3. Start `terminal-chess --resume "YOUR_SNAPSHOT.pgn" --no-clear`, replacing `YOUR_SNAPSHOT.pgn` with the path you copied. Enter `Qh4#` to checkmate as Black. Answer `y` at the save prompt.

There are now two PGNs: the unchanged snapshot has three moves and result `*` (unfinished), and the finished game has four moves and result `0-1`. By default, saves go to `Chess_PGN/` relative to where you run the command. To choose an existing folder, pass `--save-dir "saved games"` when starting or resuming.

Resume accepts one unedited unfinished PGN saved by this app. It restores the players, date, moves and turn. Finished games and third-party PGNs are not supported for resume. Quitting or closing input does not save automatically. If a terminal cannot display a name, the preview may be skipped, but a successful save preserves it in UTF-8.

## Moves and commands

Enter a move in standard algebraic notation, such as `e4`, `Nf3`, `Nxf6`, `O-O`, or `e8=Q`. White moves first. Commands go at the same prompt but do not take a turn, except that undo and redo change the current position. Type `moves` for notation you can enter directly. For instance, `Ndf3` picks the knight on the d-file when two knights can reach f3.

| Command | Action |
| --- | --- |
| `h`, `help` | List commands |
| `i`, `ins`, `instructions` | Show notation examples |
| `moves` | List legal choices in algebraic notation |
| `pieces` | Read each side’s pieces and their squares as text |
| `history` | Read numbered moves already played |
| `flip` | Switch the view without changing square names |
| `c`, `clear` | Redraw, keeping scrollback if you started with `--no-clear` |
| `u`, `undo` | Take back the last move |
| `redo` | Restore an undone move; a new legal move clears the redo list |
| `save` | Write an unfinished PGN and keep playing |
| `offer draw` | Ask the other player at the same terminal to accept a draw |
| `claim` | Claim an eligible draw in the current position |
| `claim <move>` | Claim an eligible draw based on one intended move without playing it |
| `q`, `e`, `exit` | Quit without saving |

## How it works

- [`chess_game.py`](chess_game.py) handles the command line, board views, undo and redo, and reading and writing PGNs. [python-chess](https://python-chess.readthedocs.io/en/stable/) parses moves and evaluates automatic endings: checkmate, stalemate, insufficient material, fivefold repetition and the 75-move rule. The dependency is pinned once in [`requirements.txt`](requirements.txt) and used by the [local package](pyproject.toml).
- Threefold repetition and the 50-move rule need an explicit claim. When a player names a move, the app tests only that move on a copy of the board, including its move history. An agreed draw is separate and needs both players to have moved, then the other player’s explicit acceptance. This is local play: a rejected claim does not force the intended move or carry a clock penalty. See [FIDE’s draw rules](https://handbook.fide.com/chapter/e012023) for the tournament procedures.
- PGN snapshots contain the active move history, not the undone moves waiting to be redone. Resume checks the replay from the standard starting position and rejects histories that continue past an automatic game ending. Saving creates a separate file rather than overwriting any prior save.

## Verify

Run this from the clone after installation:

```sh
python -m unittest -v
```

The [GitHub Actions workflow](.github/workflows/python-tests.yml) tests installation, command availability and the full suite on Linux (Python 3.8) and Windows (Python 3.12). The [tests](test_chess_game.py) cover moves and game endings, the same save/resume sequence shown above, invalid snapshots, temporary file failures and legacy terminal encodings.

## Windows launcher (GUI branch)

See [Windows launcher setup and verification](windows/README.md). The initial launcher runs the terminal game; GUI development is separate from main.

# Chess | Mini Python-Project

[![Made with Python](https://img.shields.io/badge/Made%20with-Python-1f425f.svg)](https://www.python.org/)
[![Apache License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

Play local, two-player chess in one terminal. The app handles the prompts, board display, undo and saves; [python-chess](https://python-chess.readthedocs.io/en/stable/) checks moves and determines who won or why the game was drawn. No engine opponent or network connection is needed after installation.

## Run it

With Python 3.8 or newer:

```bash
git clone https://github.com/ysathyasai/Chess-Mini-Python-Project.git
cd Chess-Mini-Python-Project
python -m venv .venv
```

Activate the virtual environment with `source .venv/bin/activate` (Bash) or `.\.venv\Scripts\Activate.ps1` (PowerShell), then run:

```bash
python -m pip install -r requirements.txt
python chess_game.py
```

To install the `terminal-chess` command instead, run `python -m pip install .` from the clone in your active virtual environment. While that environment is active, `terminal-chess` works from any directory and accepts the same options as `python chess_game.py`. The default save folder is relative to where you run the command.

## Play

Run `python chess_game.py --no-clear` to keep previous boards and messages in your terminal scrollback, including when you use `clear` to redraw the board.

Enter moves in standard algebraic notation: `e4`, `Nf3`, `Nxf6`, `O-O` or `e8=Q`. White moves first. When a king is in check, the board prints its color and square in plain text; checkmate ends the match. If you are unsure how to write a move, type `moves` and copy its notation from the list. For example, `Ndf3` specifies the knight on the d-file when both knights could reach f3.

| Command | Action |
| --- | --- |
| `h`, `help` | List commands |
| `i`, `ins`, `instructions` | Show notation examples |
| `u`, `undo` | Undo one move and return the turn to that player |
| `redo` | Restore an undone move in the current session |
| `c`, `clear` | Redraw the board |
| `save` | Export the moves played so far and keep playing |
| `flip` | Rotate the displayed board without changing the turn or coordinates |
| `pieces` | List each side’s pieces and their squares without reading the grid |
| `history` | Show numbered moves played so far without saving or changing turns |
| `moves` | List legal moves in notation you can type back in |
| `offer draw` | Ask the other player to accept a draw |
| `claim` | Claim a draw based on the current position |
| `claim <move>` | Claim a draw based on a particular legal move without playing it |
| `q`, `e`, `exit` | Quit without writing another file |

After one or more undos, repeat `redo` to restore moves in their original order. Entering a new legal move clears the redo list; it is not stored in snapshots.

The game ends automatically on checkmate, stalemate, insufficient material, fivefold repetition, or 75 moves without a pawn move or capture. If the current position has already occurred three times, or both players have completed 50 moves since the last capture or pawn move, the player to move can type `claim` to end the game as a draw. If a specific legal move would meet either condition, name it after `claim` (for example, `claim Ng8`). The board and move list do not change. Unlike tournament procedure, this local game does not force the intended move or apply a clock penalty after a rejected claim ([FIDE Articles 9.2–9.5](https://handbook.fide.com/chapter/e012023)).

For local play, type `offer draw` after both players have moved. The other player answers at the same terminal. A yes ends the game as a draw; a decline leaves the offerer to move. This is separate from a rules-based claim and does not implement tournament offer procedures.

Type `save` at a move prompt to write a snapshot under `Chess_PGN/`. Its PGN result is `*` (unfinished), and the same player still moves next. After a finished game, enter `y` to save its final result. If the terminal cannot display a player name, the PGN preview may be skipped, but saving still preserves the name in UTF-8. Quitting or closing stdin does not save automatically.

To resume, pass the path to an unfinished snapshot you saved with `save`:

```bash
python chess_game.py --resume "Chess_PGN/chess_game_YYYYMMDD_HHMMSS_ffffff.pgn"
```

Use your actual filename. The game resumes with the same players, moves and turn. The original snapshot is not modified. Resume accepts one unedited, unfinished PGN from this app, not finished games, edited files or third-party imports.

Both kinds of saves go to `Chess_PGN/` by default. To use another existing folder, start with `python chess_game.py --save-dir "saved games"`. This also works with `--resume` and never modifies the snapshot you loaded.

## Verify

The [Python tests workflow](.github/workflows/python-tests.yml) runs the suite on Linux with Python 3.8 and on Windows with Python 3.12 for PRs into `main` and pushes to `main`. Run the same tests locally after installing the dependency:

```bash
python -m unittest -v
```

The tests cover automatic outcomes, draw claims, legal promotion, undo, and replay of both mid-game and finished PGNs saved by the terminal app.

"""Play local two-player chess using standard algebraic notation."""

import argparse
from datetime import date, datetime
import io
import os
from pathlib import Path
import sys
from textwrap import fill

import chess
import chess.pgn


MAX_SNAPSHOT_BYTES = 1024 * 1024


DRAW_MESSAGES = {
    chess.Termination.STALEMATE: "Stalemate! It's a draw.",
    chess.Termination.INSUFFICIENT_MATERIAL: "Draw due to insufficient material.",
    chess.Termination.SEVENTYFIVE_MOVES: "Draw by the 75-move rule.",
    chess.Termination.FIVEFOLD_REPETITION: "Draw by fivefold repetition.",
    chess.Termination.THREEFOLD_REPETITION: "Draw claimed by threefold repetition.",
    chess.Termination.FIFTY_MOVES: "Draw claimed under the 50-move rule.",
}


class AgreedDraw:
    """A draw accepted by both players, not determined by the board."""

    @staticmethod
    def result():
        return "1/2-1/2"


def clear_terminal():
    if sys.stdout.isatty() and (os.name == "nt" or os.environ.get("TERM", "dumb") != "dumb"):
        os.system("cls" if os.name == "nt" else "clear")


def main(resume=None, *, save_dir=None, clear_screen=True):
    if resume is not None:
        board, white_player, black_player, game_date = load_snapshot(resume)
    else:
        board = chess.Board()
        game_date = date.today().strftime("%Y.%m.%d")
    if clear_screen:
        clear_terminal()
    print("=" * 30)
    print("Namaste!!!".center(30))
    print("=" * 30)
    print("\nH - Help (Use H for help)\n")
    if resume is None:
        input("Press Enter to start the game...\n")
        white_player = input("Enter White's name: ").strip()
        black_player = input("Enter Black's name: ").strip()
    else:
        print("Resumed saved game.")
    display_instructions()

    def save_snapshot():
        report_pgn_save(generate_pgn(board, white_player, black_player, game_date=game_date), directory=save_dir)

    flipped = False

    def render_board(*, clear=True, flip=False, show_check=True):
        nonlocal flipped
        if flip:
            flipped = not flipped
        display_board(board, clear=clear and clear_screen, flipped=flipped, show_check=show_check)
        if flip:
            print(f"Board view: {'Black' if flipped else 'White'}.")

    redo_stack = []
    redraw = False
    while (outcome := board.outcome()) is None:
        render_board(clear=redraw)
        redraw = True
        print(f"\nCurrent turn: {'White' if board.turn else 'Black'}")
        move = get_move(
            board, on_save=save_snapshot, render_board=render_board, redo_stack=redo_stack
        )
        if isinstance(move, (chess.Outcome, AgreedDraw)):
            outcome = move
            break
        if move is not None:
            board.push(move)

    render_board(show_check=False)
    print(f"\n{describe_outcome(outcome)}\n")
    pgn = generate_pgn(board, white_player, black_player, outcome=outcome, game_date=game_date)
    print("\nPGN for the game:\n")
    try:
        print(pgn)
    except UnicodeEncodeError:
        print("PGN preview unavailable: this terminal cannot display all characters. You can still save the full game.")

    if input("\nWould you like to save this game? (y/n): ").strip().lower() == "y":
        report_pgn_save(pgn, directory=save_dir)
    print("\nGame Over. Thanks for playing!\n")


def describe_outcome(outcome):
    if isinstance(outcome, AgreedDraw):
        return "Draw by agreement."
    if outcome.termination == chess.Termination.CHECKMATE:
        winner = "White" if outcome.winner == chess.WHITE else "Black"
        return f"Checkmate! {winner} wins!"
    return DRAW_MESSAGES[outcome.termination]


def display_instructions():
    print("\n=== Chess notation ===")
    print("Pieces: K (king), Q (queen), R (rook), B (bishop), N (knight).")
    print("Pawns have no letter: e4. For a capture, use x: Nxf6 or exd5.")
    print("Castle with O-O or O-O-O. Promote on the move: e8=Q or e8=N.")
    print("Use + for check and # for checkmate. Type h for commands.\n")


def display_help_menu():
    print("\n=== Commands (case-insensitive) ===")
    print("h / help                  Show commands")
    print("i / ins / instructions    Show chess notation help")
    print("u / undo                  Undo the last move")
    print("redo                      Restore the last undone move")
    print("c / clear                 Redraw the board")
    print("save                      Save current moves as PGN and keep playing")
    print("flip                      Switch between White and Black board views")
    print("pieces                    List current pieces and their squares in plain text")
    print("history                   Show moves already played")
    print("moves                     List legal moves in algebraic notation")
    print("offer draw                Ask the other player to agree to a draw")
    print("claim                     Claim a draw in the current position")
    print("claim <move>              Claim a draw based on a specific intended move")
    print("q / e / exit              Quit without saving\n")


def display_board(board, *, clear=True, flipped=False, show_check=True):
    if clear:
        clear_terminal()
    labels = "h g f e d c b a" if flipped else "a b c d e f g h"
    rows = str(board).splitlines()
    ranks = range(8, 0, -1)
    if flipped:
        rows = [" ".join(reversed(row.split())) for row in reversed(rows)]
        ranks = range(1, 9)
    print(f"\n   {labels}")
    print("  +-----------------+")
    for rank, row in zip(ranks, rows):
        print(f"{rank} | {row} | {rank}")
    print("  +-----------------+")
    print(f"   {labels}")
    if show_check and board.is_check():
        color = "White" if board.turn else "Black"
        square = chess.square_name(board.king(board.turn))
        print(f"{color} king on {square} is in check.")


def display_pieces(board):
    print("\nPieces on the board:")
    for color in (chess.WHITE, chess.BLACK):
        side = "White" if color else "Black"
        for piece_type in reversed(chess.PIECE_TYPES):
            squares = sorted(chess.square_name(square) for square in board.pieces(piece_type, color))
            if squares:
                name = chess.piece_name(piece_type)
                if len(squares) > 1:
                    name += "s"
                print(f"{side} {name}: {', '.join(squares)}.")


def get_move(board, *, on_save=None, render_board=None, redo_stack=None):
    """Return a legal move, a draw outcome, or None after undo."""
    while True:
        move_input = input("\nEnter your move: ").strip()
        command = move_input.lower()
        words = move_input.split(maxsplit=1)
        if command in {"h", "help"}:
            display_help_menu()
        elif command in {"i", "ins", "instructions"}:
            display_instructions()
        elif command in {"undo", "u"}:
            if board.move_stack:
                undone = board.pop()
                if redo_stack is not None:
                    redo_stack.append(undone)
                print("\nLast move undone!\n")
                return None
            print("\nNo moves to undo!\n")
        elif command == "redo":
            if redo_stack:
                print("\nMove restored.\n")
                return redo_stack.pop()
            print("\nNo moves to redo.\n")
        elif command in {"exit", "q", "e"}:
            print("\nGame exited. Thanks for playing!\n")
            raise SystemExit(0)
        elif command == "pieces":
            display_pieces(board)
        elif command == "history":
            if board.move_stack:
                print("\nMove history:")
                print(fill(board.root().variation_san(board.move_stack), width=76))
            else:
                print("\nNo moves played yet.")
        elif command == "moves":
            moves = sorted(board.san(move) for move in list(board.legal_moves))
            print(f"\nLegal moves ({len(moves)}):")
            for start in range(0, len(moves), 10):
                print(" ".join(moves[start:start + 10]))
        elif command == "offer draw":
            if len(board.move_stack) < 2:
                print("\nBoth players must move before offering a draw.\n")
                continue
            offerer, opponent = ("White", "Black") if board.turn else ("Black", "White")
            answer = input(f"\n{opponent}, accept {offerer}'s draw offer? [y/N] ").strip().lower()
            if answer in {"y", "yes"}:
                return AgreedDraw()
            print("\nDraw offer declined.\n")
        elif words and words[0].lower() == "claim":
            position = board
            if len(words) == 2:
                try:
                    intended = board.parse_san(words[1])
                except ValueError:
                    intended = None
                if not intended:
                    print("\nName a legal move for the draw claim.\n")
                    continue
                position = board.copy()
                position.push(intended)
            if position.is_fifty_moves():
                return chess.Outcome(chess.Termination.FIFTY_MOVES, None)
            if position.is_repetition(3):
                return chess.Outcome(chess.Termination.THREEFOLD_REPETITION, None)
            if len(words) == 2:
                print("\nThat move would not allow a draw claim.\n")
            else:
                print("\nNo draw can be claimed in this position.\n")
        elif command == "save" and on_save is not None:
            on_save()
        elif command == "flip" and render_board is not None:
            render_board(flip=True)
        elif command in {"c", "clear"}:
            if render_board is None:
                display_board(board)
            else:
                render_board()
        else:
            try:
                move = board.parse_san(move_input)
            except chess.InvalidMoveError:
                print("\nInvalid move notation. Try e4, Nf3, or O-O.\n")
            except chess.IllegalMoveError:
                print("\nIllegal move in this position. Type moves to see your options.\n")
            except chess.AmbiguousMoveError:
                print("\nAmbiguous move. Add the starting file or rank, or type moves for exact notation.\n")
            else:
                # The SAN parser also accepts null moves; those are not legal chess.
                if move:
                    if redo_stack is not None:
                        redo_stack.clear()
                    return move
                print("\nPassing is not allowed. Type moves to see your options.\n")


def generate_pgn(board, white_player, black_player, *, outcome=None, game_date=None):
    """Export the recorded moves and the rules engine's result as standard PGN."""
    game = chess.pgn.Game.from_board(board)
    if outcome is not None:
        game.headers["Result"] = outcome.result()
    game.headers["Event"] = "Battle of Minds | Chess"
    game.headers["Date"] = game_date or date.today().strftime("%Y.%m.%d")
    # Keep names on one PGN tag line and avoid unescaped PGN delimiters.
    for color, name in (("White", white_player), ("Black", black_player)):
        game.headers[color] = " ".join(name.split()).replace('"', '”').replace("\\", "/") or "?"
    return str(game)


class SnapshotError(ValueError):
    """A saved game could not be read or resumed."""


class SnapshotGameBuilder(chess.pgn.GameBuilder):
    def handle_error(self, error):
        raise SnapshotError("The snapshot contains an invalid move or header.") from error


def load_snapshot(path):
    """Read one unedited, unfinished PGN created by this app."""
    try:
        if not path.is_file():
            raise SnapshotError("Choose an existing PGN file.")
        with path.open("rb") as source:
            raw = source.read(MAX_SNAPSHOT_BYTES + 1)
    except OSError as error:
        raise SnapshotError("Could not read the selected file.") from error
    if len(raw) > MAX_SNAPSHOT_BYTES:
        raise SnapshotError("The snapshot exceeds 1 MiB.")
    try:
        text = raw.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError as error:
        raise SnapshotError("The snapshot must be a UTF-8 PGN.") from error
    game = chess.pgn.read_game(io.StringIO(text), Visitor=SnapshotGameBuilder)
    if game is None or game.headers.get("Result") != "*":
        raise SnapshotError("Choose an unfinished PGN saved by this app.")
    board = chess.Board()
    for move in game.mainline_moves():
        if board.is_game_over():
            raise SnapshotError("The snapshot contains moves after the game had already ended.")
        if not move or not board.is_legal(move):
            raise SnapshotError("The snapshot must contain legal moves from the standard starting position.")
        board.push(move)
    if board.outcome() is not None:
        raise SnapshotError("The game in this file has already ended.")
    white, black, game_date = (game.headers[tag] for tag in ("White", "Black", "Date"))
    try:
        parsed_date = date.fromisoformat(game_date.replace(".", "-"))
    except ValueError as error:
        raise SnapshotError("The snapshot has an invalid game date.") from error
    if parsed_date.strftime("%Y.%m.%d") != game_date or text.rstrip("\n") != generate_pgn(
        board, white, black, game_date=game_date
    ):
        # The PGN parser can skip unknown tokens; never resume a silently truncated game.
        raise SnapshotError("Choose one unedited PGN snapshot saved by this app.")
    return board, white, black, game_date


def report_pgn_save(pgn, *, directory=None):
    try:
        path = save_pgn(pgn, directory=directory)
    except (OSError, UnicodeError) as error:
        print_save_status(f"Could not save the game: {error}", stream=sys.stderr)
    else:
        print_save_status(f"Game saved to '{path}'.", stream=sys.stdout)


def print_save_status(message, *, stream):
    try:
        print(f"\n{message}\n", file=stream)
    except UnicodeEncodeError:
        escaped = message.encode("ascii", "backslashreplace").decode("ascii")
        print(f"\n{escaped}\n", file=stream)


def save_pgn(pgn, *, directory=None):
    folder = Path("Chess_PGN") if directory is None else directory
    if directory is None:
        folder.mkdir(exist_ok=True)
    stem = f"chess_game_{datetime.now():%Y%m%d_%H%M%S_%f}"
    for index in range(1000):
        suffix = f"_{index:03d}" if index else ""
        path = folder / f"{stem}{suffix}.pgn"
        try:
            output = path.open("x", encoding="utf-8")
        except FileExistsError:
            # Two saves can happen in one clock tick, especially on Windows.
            continue
        try:
            with output:
                output.write(pgn + "\n")
        except (OSError, UnicodeError, KeyboardInterrupt):
            # Only remove the file this attempt created. Preserve the original error.
            try:
                path.unlink()
            except OSError:
                pass
            raise
        return path
    raise FileExistsError("Could not find an unused PGN filename for this timestamp.")


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume", type=Path, metavar="PGN", help="resume an unfinished PGN saved by this app")
    parser.add_argument("--save-dir", type=Path, metavar="DIRECTORY", help="save PGNs in an existing directory")
    parser.add_argument("--no-clear", action="store_true", help="keep all board redraws in terminal scrollback")
    arguments = parser.parse_args()
    if arguments.save_dir is not None:
        try:
            valid_save_dir = arguments.save_dir.is_dir()
        except OSError:
            valid_save_dir = False
        if not valid_save_dir:
            parser.error("--save-dir must point to an existing directory")
    try:
        main(arguments.resume, save_dir=arguments.save_dir, clear_screen=not arguments.no_clear)
    except SnapshotError as error:
        parser.exit(2, f"Could not resume: {error}\n")
    except (EOFError, KeyboardInterrupt):
        print("\nGame exited. Thanks for playing!\n")


if __name__ == "__main__":
    cli()

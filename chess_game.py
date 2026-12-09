"""Play local two-player chess using standard algebraic notation."""

from datetime import date, datetime
import os
from pathlib import Path
import sys

import chess
import chess.pgn


DRAW_MESSAGES = {
    chess.Termination.STALEMATE: "Stalemate! It's a draw.",
    chess.Termination.INSUFFICIENT_MATERIAL: "Draw due to insufficient material.",
    chess.Termination.SEVENTYFIVE_MOVES: "Draw by the 75-move rule.",
    chess.Termination.FIVEFOLD_REPETITION: "Draw by fivefold repetition.",
    chess.Termination.THREEFOLD_REPETITION: "Draw claimed by threefold repetition.",
    chess.Termination.FIFTY_MOVES: "Draw claimed under the 50-move rule.",
}


def clear_terminal():
    if sys.stdout.isatty() and (os.name == "nt" or os.environ.get("TERM", "dumb") != "dumb"):
        os.system("cls" if os.name == "nt" else "clear")


def main():
    clear_terminal()
    print("=" * 30)
    print("Namaste!!!".center(30))
    print("=" * 30)
    print("\nH - Help (Use H for help)\n")
    input("Press Enter to start the game...\n")

    white_player = input("Enter White's name: ").strip()
    black_player = input("Enter Black's name: ").strip()
    display_instructions()

    board = chess.Board()

    def save_snapshot():
        report_pgn_save(generate_pgn(board, white_player, black_player))

    redraw = False
    while (outcome := board.outcome()) is None:
        display_board(board, clear=redraw)
        redraw = True
        print(f"\nCurrent turn: {'White' if board.turn else 'Black'}")
        move = get_move(board, on_save=save_snapshot)
        if isinstance(move, chess.Outcome):
            outcome = move
            break
        if move is not None:
            board.push(move)

    display_board(board)
    print(f"\n{describe_outcome(outcome)}\n")
    pgn = generate_pgn(board, white_player, black_player, outcome=outcome)
    print("\nPGN for the game:\n")
    try:
        print(pgn)
    except UnicodeEncodeError:
        print("PGN preview unavailable: this terminal cannot display all characters. You can still save the full game.")

    if input("\nWould you like to save this game? (y/n): ").strip().lower() == "y":
        report_pgn_save(pgn)
    print("\nGame Over. Thanks for playing!\n")


def describe_outcome(outcome):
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
    print("c / clear                 Redraw the board")
    print("save                      Save current moves as PGN and keep playing")
    print("moves                     List legal moves in algebraic notation")
    print("claim                     Claim a draw in the current position")
    print("q / e / exit              Quit without saving\n")


def display_board(board, *, clear=True):
    if clear:
        clear_terminal()
    print("\n   a b c d e f g h")
    print("  +-----------------+")
    for rank, row in zip(range(8, 0, -1), str(board).splitlines()):
        print(f"{rank} | {row} | {rank}")
    print("  +-----------------+")
    print("   a b c d e f g h")


def get_move(board, *, on_save=None):
    """Return a legal move, a claimed draw outcome, or None after undo."""
    while True:
        move_input = input("\nEnter your move: ").strip()
        command = move_input.lower()
        if command in {"h", "help"}:
            display_help_menu()
        elif command in {"i", "ins", "instructions"}:
            display_instructions()
        elif command in {"undo", "u"}:
            if board.move_stack:
                board.pop()
                print("\nLast move undone!\n")
                return None
            print("\nNo moves to undo!\n")
        elif command in {"exit", "q", "e"}:
            print("\nGame exited. Thanks for playing!\n")
            raise SystemExit(0)
        elif command == "moves":
            moves = sorted(board.san(move) for move in list(board.legal_moves))
            print(f"\nLegal moves ({len(moves)}):")
            for start in range(0, len(moves), 10):
                print(" ".join(moves[start:start + 10]))
        elif command == "claim":
            if board.is_fifty_moves():
                return chess.Outcome(chess.Termination.FIFTY_MOVES, None)
            if board.is_repetition(3):
                return chess.Outcome(chess.Termination.THREEFOLD_REPETITION, None)
            print("\nNo draw can be claimed in this position.\n")
        elif command == "save" and on_save is not None:
            on_save()
        elif command in {"c", "clear"}:
            display_board(board)
        else:
            try:
                move = board.parse_san(move_input)
            except ValueError:
                pass
            else:
                # The SAN parser also accepts null moves; those are not legal chess.
                if move:
                    return move
            print("\nInvalid or illegal move. Try algebraic notation (e.g., e4, Nf3, O-O).\n")


def generate_pgn(board, white_player, black_player, *, outcome=None):
    """Export the recorded moves and the rules engine's result as standard PGN."""
    game = chess.pgn.Game.from_board(board)
    if outcome is not None:
        game.headers["Result"] = outcome.result()
    game.headers["Event"] = "Battle of Minds | Chess"
    game.headers["Date"] = date.today().strftime("%Y.%m.%d")
    # Keep names on one PGN tag line and avoid unescaped PGN delimiters.
    for color, name in (("White", white_player), ("Black", black_player)):
        game.headers[color] = " ".join(name.split()).replace('"', '”').replace("\\", "/") or "?"
    return str(game)


def report_pgn_save(pgn):
    try:
        path = save_pgn(pgn)
    except OSError as error:
        print(f"\nCould not save the game: {error}\n", file=sys.stderr)
    else:
        print(f"\nGame saved to '{path}'.\n")


def save_pgn(pgn):
    folder = Path("Chess_PGN")
    folder.mkdir(exist_ok=True)
    path = folder / f"chess_game_{datetime.now():%Y%m%d_%H%M%S_%f}.pgn"
    with path.open("x", encoding="utf-8") as output:
        output.write(pgn + "\n")
    return path


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nGame exited. Thanks for playing!\n")

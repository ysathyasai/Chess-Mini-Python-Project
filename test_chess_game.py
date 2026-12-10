from datetime import datetime
import io
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from contextlib import contextmanager
import unittest
from unittest.mock import patch

import chess
import chess.pgn

from chess_game import SnapshotError, describe_outcome, generate_pgn, get_move, load_snapshot, main, report_pgn_save, save_pgn


MOVE_ERROR_PATTERN = r"Invalid move notation|Illegal move in this position|Ambiguous move|Passing is not allowed"


def play(board, moves):
    for move in moves.split():
        board.push_san(move)
    return board


@contextmanager
def temporary_working_directory(folder):
    original = os.getcwd()
    os.chdir(folder)
    try:
        yield
    finally:
        os.chdir(original)


class TerminalChessTests(unittest.TestCase):
    def assert_pgn_roundtrip(self, pgn, board, result):
        headers, movetext = pgn.split("\n\n", 1)
        self.assertIn(f'[Result "{result}"]', headers)
        self.assertRegex(headers, r'\[Date "\d{4}\.\d{2}\.\d{2}"\]')
        self.assertEqual(movetext.split()[-1], result)
        game = chess.pgn.read_game(io.StringIO(pgn))
        self.assertEqual(game.errors, [])
        self.assertEqual(game.end().board().fen(), board.fen())
        self.assertEqual(list(game.mainline_moves()), board.move_stack)
        return game

    def test_checkmate_for_either_color(self):
        for moves, result, winner in (
            ("f3 e5 g4 Qh4#", "0-1", "Black"),
            ("e4 e5 Bc4 Nc6 Qh5 Nf6 Qxf7#", "1-0", "White"),
        ):
            with self.subTest(winner=winner):
                board = play(chess.Board(), moves)
                self.assertIn(f"{winner} wins!", describe_outcome(board.outcome()))
                self.assert_pgn_roundtrip(generate_pgn(board, "One", "Two"), board, result)

    def test_75_move_draw_while_black_is_to_move(self):
        board = play(chess.Board("7k/8/8/8/8/8/R7/K7 w - - 149 76"), "Ra3")
        self.assertEqual(board.outcome().termination, chess.Termination.SEVENTYFIVE_MOVES)
        self.assertIn("75-move", describe_outcome(board.outcome()))
        self.assert_pgn_roundtrip(generate_pgn(board, "One", "Two"), board, "1/2-1/2")

    def test_fivefold_but_not_threefold_is_automatic(self):
        board = chess.Board()
        cycle = "Nf3 Nf6 Ng1 Ng8"
        for _ in range(2):
            play(board, cycle)
        self.assertTrue(board.can_claim_threefold_repetition())
        self.assertIsNone(board.outcome())
        self.assert_pgn_roundtrip(generate_pgn(board, "", "Two"), board, "*")
        for _ in range(2):
            play(board, cycle)
        self.assertEqual(board.outcome().termination, chess.Termination.FIVEFOLD_REPETITION)
        self.assertIn("fivefold", describe_outcome(board.outcome()))
        self.assert_pgn_roundtrip(generate_pgn(board, "One", "Two"), board, "1/2-1/2")

    def test_stalemate_and_insufficient_material(self):
        for fen, reason in (
            ("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", chess.Termination.STALEMATE),
            ("7k/8/8/8/8/8/8/K7 w - - 0 1", chess.Termination.INSUFFICIENT_MATERIAL),
        ):
            with self.subTest(reason=reason):
                board = chess.Board(fen)
                self.assertEqual(board.outcome().termination, reason)
                self.assert_pgn_roundtrip(generate_pgn(board, "One", "Two"), board, "1/2-1/2")

    def test_promotion_uses_the_piece_specified_in_the_move(self):
        board = chess.Board("7k/P7/8/8/8/8/8/K7 w - - 0 1")
        with patch("builtins.input", return_value="a8=N") as read:
            board.push(get_move(board))
        read.assert_called_once()
        self.assertEqual(board.piece_at(chess.A8), chess.Piece(chess.KNIGHT, chess.WHITE))
        self.assert_pgn_roundtrip(generate_pgn(board, "One", "Two"), board, "1/2-1/2")

    def test_bad_and_null_moves_and_undo(self):
        board = chess.Board()
        with patch("builtins.input", side_effect=["undo", "--", "e5", "e4"]), patch("sys.stdout", new=io.StringIO()) as printed:
            board.push(get_move(board))
        self.assertIn("No moves to undo", printed.getvalue())
        self.assertIn("Passing is not allowed", printed.getvalue())
        self.assertIn("Illegal move in this position", printed.getvalue())
        with patch("builtins.input", return_value="U"), patch("sys.stdout", new=io.StringIO()):
            self.assertIsNone(get_move(board))
        self.assertEqual(board.fen(), chess.STARTING_FEN)

    def test_terminal_match_saves_real_pgn_with_unicode_name(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as folder:
            completed = subprocess.run(
                [sys.executable, str(script)],
                input="\nవైట్\nBlack\nf3\ne5\ng4\nQh4#\n Y \n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("Checkmate! Black wins!", completed.stdout)
            self.assertNotIn("is in check.", completed.stdout)
            self.assertIn('[White "వైట్"]', completed.stdout)
            self.assertNotIn("PGN preview unavailable", completed.stdout)
            self.assertEqual(completed.stderr, "")
            saved, = (Path(folder) / "Chess_PGN").glob("*.pgn")
            board = play(chess.Board(), "f3 e5 g4 Qh4#")
            game = self.assert_pgn_roundtrip(saved.read_text(encoding="utf-8"), board, "0-1")
            self.assertEqual(game.headers["White"], "వైట్")

    def test_quit_aliases_and_closed_input_exit_cleanly(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        for command in ("Q\n", "e\n", "exit\n", ""):
            with self.subTest(command=command), TemporaryDirectory() as folder:
                completed = subprocess.run(
                    [sys.executable, str(script)], input=f"\nOne\nTwo\n{command}",
                    text=True, capture_output=True, cwd=folder, timeout=10,
                )
                self.assertEqual(completed.returncode, 0)
                self.assertEqual(completed.stderr, "")
                self.assertIn("Game exited", completed.stdout)
                self.assertFalse((Path(folder) / "Chess_PGN").exists())

    def test_save_during_play_exports_snapshot_and_keeps_the_turn(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as folder:
            completed = subprocess.run(
                [sys.executable, str(script)],
                input="\nOne\nTwo\ne4\ne5\n SaVe \nNf3\nq\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stderr, "")
            self.assertNotRegex(completed.stdout, MOVE_ERROR_PATTERN)
            self.assertEqual(completed.stdout.count("Game saved to"), 1)
            self.assertTrue(completed.stdout.endswith("Game exited. Thanks for playing!\n\n"))
            self.assertIn("Current turn: Black", completed.stdout.split("Game saved to", 1)[1])
            saved, = (Path(folder) / "Chess_PGN").glob("*.pgn")
            board = play(chess.Board(), "e4 e5")
            game = self.assert_pgn_roundtrip(saved.read_text(encoding="utf-8"), board, "*")
            self.assertEqual(game.end().board().turn, chess.WHITE)
            self.assertEqual((game.headers["White"], game.headers["Black"]), ("One", "Two"))

    def test_mid_game_export_failure_keeps_play_available_and_file_intact(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as folder:
            obstacle = Path(folder) / "Chess_PGN"
            obstacle.write_text("synthetic existing file", encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(script)],
                input="\nOne\nTwo\ne4\nsave\ne5\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
            )
            self.assertEqual(completed.returncode, 0)
            self.assertIn("Could not save the game", completed.stderr)
            self.assertNotRegex(completed.stdout, MOVE_ERROR_PATTERN)
            self.assertEqual(completed.stdout.count("Current turn: White"), 2)
            self.assertIn("Game exited", completed.stdout)
            self.assertEqual(obstacle.read_text(encoding="utf-8"), "synthetic existing file")

    def test_terminal_claim_rejects_prospective_draw_then_saves_current_draw(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        moves = "Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1"
        with TemporaryDirectory() as folder:
            completed = subprocess.run(
                [sys.executable, str(script)],
                input="\nOne\nTwo\n" + "\n".join(moves.split()) + "\nclaim\nNg8\nSaVe\n ClAiM \ny\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stderr, "")
            self.assertEqual(completed.stdout.count("No draw can be claimed"), 1)
            self.assertNotRegex(completed.stdout, MOVE_ERROR_PATTERN)
            self.assertIn("Draw claimed by threefold repetition.", completed.stdout)
            self.assertIn("Would you like to save this game?", completed.stdout)
            snapshot, final = sorted((Path(folder) / "Chess_PGN").glob("*.pgn"))
            board = play(chess.Board(), moves + " Ng8")
            self.assert_pgn_roundtrip(snapshot.read_text(encoding="utf-8"), board, "*")
            self.assert_pgn_roundtrip(final.read_text(encoding="utf-8"), board, "1/2-1/2")

    def test_50_move_claim_requires_completed_moves_and_preserves_board(self):
        board = chess.Board("7k/8/8/8/8/8/R7/K7 w - - 99 76")
        with patch("builtins.input", side_effect=["claim", "Ra3"]), patch("sys.stdout", new=io.StringIO()) as printed:
            move = get_move(board)
        self.assertIsInstance(move, chess.Move)
        self.assertIn("No draw can be claimed", printed.getvalue())
        self.assertTrue(board.can_claim_fifty_moves())
        board.push(move)
        with patch("builtins.input", return_value="claim") as read:
            outcome = get_move(board)
        read.assert_called_once()
        self.assertEqual(outcome.termination, chess.Termination.FIFTY_MOVES)
        self.assertIn("50-move", describe_outcome(outcome))
        self.assertEqual(board.move_stack, [move])
        self.assertEqual(board.turn, chess.BLACK)
        self.assertIsNone(board.outcome())
        self.assert_pgn_roundtrip(generate_pgn(board, "One", "Two", outcome=outcome), board, "1/2-1/2")


    def test_legacy_stdout_keeps_save_prompt_and_preserves_unicode_in_pgn(self):
        board = play(chess.Board(), "f3 e5 g4 Qh4#")
        for answer in ("y", "n"):
            with self.subTest(answer=answer), TemporaryDirectory() as folder, temporary_working_directory(folder):
                choices = ["", "వైట్", "Black", "f3", "e5", "g4", "Qh4#", answer]
                with io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict", write_through=True) as stdout:
                    with patch("sys.stdout", stdout), patch("builtins.input", side_effect=choices) as read:
                        main()
                    output = stdout.buffer.getvalue().decode("cp1252")

                self.assertEqual(read.call_count, len(choices))
                self.assertIn("Would you like to save this game?", read.call_args.args[0])
                self.assertIn("Checkmate! Black wins!", output)
                self.assertIn("PGN preview unavailable", output)
                self.assertIn("Game Over.", output)
                saved = list(Path("Chess_PGN").glob("*.pgn"))
                if answer == "y":
                    self.assertEqual(len(saved), 1)
                    game = self.assert_pgn_roundtrip(saved[0].read_text(encoding="utf-8"), board, "0-1")
                    self.assertEqual(game.headers["White"], "వైట్")
                else:
                    self.assertFalse(saved)

    def test_moves_shows_sorted_copyable_san_without_changing_the_board(self):
        board = chess.Board("4k3/P7/8/8/8/8/3N3N/R3K2R w KQ - 0 1")
        before = board.fen()
        with patch("builtins.input", side_effect=[" MoVeS ", "Ndf3"]), patch("sys.stdout", new=io.StringIO()) as printed:
            move = get_move(board)
        output = printed.getvalue()
        self.assertNotRegex(output, MOVE_ERROR_PATTERN)
        choices = output.split("Legal moves (29):", 1)[1].split()
        self.assertEqual(choices, sorted(choices))
        self.assertEqual(len(set(choices)), 29)
        self.assertTrue({"Ndf3", "Nhf3", "O-O", "O-O-O", "a8=B", "a8=N", "a8=Q+", "a8=R+"} <= set(choices))
        self.assertNotIn("Nf3", choices)
        self.assertEqual({board.parse_san(san) for san in choices}, set(board.legal_moves))
        self.assertEqual(move, chess.Move.from_uci("d2f3"))
        self.assertEqual(board.fen(), before)
        self.assertEqual(board.move_stack, [])

    def test_moves_only_lists_legal_check_evasions(self):
        board = chess.Board("4k3/8/8/8/8/8/4r3/4K3 w - - 0 1")
        with patch("builtins.input", side_effect=["moves", "Kxe2"]), patch("sys.stdout", new=io.StringIO()) as printed:
            move = get_move(board)
        self.assertIn("Legal moves (3):\nKd1 Kf1 Kxe2", printed.getvalue())
        self.assertEqual(move, chess.Move.from_uci("e1e2"))

    def test_resume_saved_snapshot_finishes_the_same_game(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as folder:
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            first = subprocess.run(
                [sys.executable, str(script)], input="\nవైట్\nBlack\nf3\ne5\ng4\nsave\nq\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10, env=env,
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            snapshot, = (Path(folder) / "Chess_PGN").glob("*.pgn")
            original = snapshot.read_bytes()
            second = subprocess.run(
                [sys.executable, str(script), "--resume", str(snapshot)], input="Qh4#\ny\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10, env=env,
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(second.stderr, "")
            self.assertNotIn("Enter White's name", second.stdout)
            self.assertIn("Current turn: Black", second.stdout)
            self.assertIn("Checkmate! Black wins!", second.stdout)
            self.assertEqual(snapshot.read_bytes(), original)
            final, = set(snapshot.parent.glob("*.pgn")) - {snapshot}
            game = self.assert_pgn_roundtrip(final.read_text(encoding="utf-8"), play(chess.Board(), "f3 e5 g4 Qh4#"), "0-1")
            self.assertEqual((game.headers["White"], game.headers["Black"]), ("వైట్", "Black"))
            self.assertEqual(game.headers["Date"], chess.pgn.read_game(io.StringIO(original.decode("utf-8"))).headers["Date"])

    def test_resume_refuses_non_snapshots_without_creating_a_game(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        snapshot = generate_pgn(play(chess.Board(), "e4"), "One", "Two")
        finished = generate_pgn(play(chess.Board(), "f3 e5 g4 Qh4#"), "One", "Two")
        for fixture in (None, b"", b"\xff", finished.encode(), (snapshot + "\n\n" + snapshot).encode(),
                        snapshot.replace("e4 *", "e4 garbage *").encode(),
                        snapshot.replace("e4 *", "-- *").encode(), b"x" * (1024 * 1024 + 1)):
            with self.subTest(size=None if fixture is None else len(fixture)), TemporaryDirectory() as folder:
                path = Path(folder) / "input.pgn"
                if fixture is not None:
                    path.write_bytes(fixture)
                completed = subprocess.run(
                    [sys.executable, str(script), "--resume", str(path)], input="",
                    text=True, capture_output=True, cwd=folder, timeout=10,
                )
                self.assertEqual(completed.returncode, 2, completed.stderr)
                self.assertIn("Could not resume:", completed.stderr)
                self.assertNotIn("Traceback", completed.stderr)
                self.assertNotIn("Current turn:", completed.stdout)
                self.assertFalse((Path(folder) / "Chess_PGN").exists())
                if fixture is not None:
                    self.assertEqual(path.read_bytes(), fixture)


    def test_resume_snapshot_keeps_original_date_and_accepts_crlf(self):
        board = play(chess.Board(), "e4 e5 Nf3")
        pgn = generate_pgn(board, "One", "Two", game_date="2025.01.02")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "old game.pgn"
            path.write_bytes((pgn + "\n").replace("\n", "\r\n").encode("utf-8"))
            restored, white, black, game_date = load_snapshot(path)
        self.assertEqual(restored.fen(), board.fen())
        self.assertEqual(restored.move_stack, board.move_stack)
        self.assertEqual((white, black, game_date), ("One", "Two", "2025.01.02"))


    def test_pgn_saves_at_the_same_clock_tick_do_not_collide(self):
        instant = datetime(2026, 6, 1, 12, 15, 0, 42)
        with TemporaryDirectory() as folder, temporary_working_directory(folder):
            with patch("chess_game.datetime") as clock:
                clock.now.return_value = instant
                first = save_pgn("unfinished")
                second = save_pgn("finished")
            self.assertNotEqual(first, second)
            self.assertEqual(first.read_text(encoding="utf-8"), "unfinished\n")
            self.assertEqual(second.read_text(encoding="utf-8"), "finished\n")

    def test_history_before_the_first_move_does_not_consume_turn(self):
        board = chess.Board()
        with patch("builtins.input", side_effect=[" HiStOrY ", "e4"]), patch("sys.stdout", new=io.StringIO()) as printed:
            move = get_move(board)
        self.assertIn("No moves played yet.", printed.getvalue())
        self.assertNotRegex(printed.getvalue(), MOVE_ERROR_PATTERN)
        self.assertEqual(move, chess.Move.from_uci("e2e4"))
        self.assertEqual(board.fen(), chess.STARTING_FEN)
        self.assertEqual(board.move_stack, [])

    def test_history_shows_resumed_moves_and_excludes_an_undone_move(self):
        original = play(chess.Board(), "e4 e5 Nf3 Nc6 Bb5")
        with TemporaryDirectory() as folder:
            snapshot = Path(folder) / "snapshot.pgn"
            snapshot.write_text(generate_pgn(original, "One", "Two"), encoding="utf-8")
            restored, _, _, _ = load_snapshot(snapshot)
        before = restored.fen()
        with patch("builtins.input", side_effect=["history", "undo"]), patch("sys.stdout", new=io.StringIO()) as printed:
            self.assertIsNone(get_move(restored))
        self.assertIn("1. e4 e5 2. Nf3 Nc6 3. Bb5", printed.getvalue())
        self.assertNotRegex(printed.getvalue(), MOVE_ERROR_PATTERN)
        self.assertNotEqual(restored.fen(), before)
        after = restored.fen()
        with patch("builtins.input", side_effect=["history", "Bc4"]), patch("sys.stdout", new=io.StringIO()) as printed:
            move = get_move(restored)
        self.assertIn("1. e4 e5 2. Nf3 Nc6", printed.getvalue())
        self.assertNotIn("Bb5", printed.getvalue())
        self.assertEqual(move, chess.Move.from_uci("f1c4"))
        self.assertEqual(restored.fen(), after)
        self.assertEqual(restored.move_stack, original.move_stack[:-1])

    def test_flip_preserves_coordinates_turn_and_orientation_across_redraws(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as folder:
            completed = subprocess.run(
                [sys.executable, str(script)],
                input="\nOne\nTwo\ne4\n FLIP \nclear\ne5\nhistory\nflip\nNf3\nq\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stderr, "")
            self.assertNotRegex(completed.stdout, MOVE_ERROR_PATTERN)
            original, _, remaining = completed.stdout.partition("Board view: Black.")
            flipped, _, restored = remaining.partition("Board view: White.")
            self.assertIn("a b c d e f g h", original)
            self.assertIn("8 | r n b q k b n r | 8", original)
            self.assertIn("Current turn: Black", original)
            self.assertEqual(flipped.count("h g f e d c b a"), 4)
            self.assertEqual(flipped.count("1 | R N B K Q B N R | 1"), 2)
            self.assertIn("4 | . . . P . . . . | 4", flipped)
            self.assertIn("5 | . . . p . . . . | 5", flipped)
            self.assertEqual(flipped.count("Current turn:"), 1)
            self.assertIn("Current turn: White", flipped)
            self.assertIn("1. e4 e5", flipped)
            self.assertIn("a b c d e f g h", restored)
            self.assertIn("3 | . . . . . N . . | 3", restored)
            self.assertIn("Current turn: Black", restored)
            self.assertFalse((Path(folder) / "Chess_PGN").exists())

    def test_check_warning_follows_board_redraws_and_clears_after_escape(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as folder:
            completed = subprocess.run(
                [sys.executable, str(script)],
                input="\nOne\nTwo\ne4\nd5\nBb5+\nflip\nclear\nc6\nhistory\nclear\nq\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
            )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stderr, "")
        self.assertNotRegex(completed.stdout, MOVE_ERROR_PATTERN)
        notice = "Black king on e8 is in check."
        self.assertEqual(completed.stdout.count(notice), 3)
        # Use move history to locate the post-escape text without a timing assumption.
        before, marker, after = completed.stdout.partition("1. e4 d5 2. Bb5+ c6")
        self.assertTrue(marker)
        self.assertEqual(before.count(notice), 3)
        self.assertNotIn("is in check.", after)
        self.assertIn("h g f e d c b a", after)
        self.assertTrue(after.endswith("Game exited. Thanks for playing!\n\n"))

    def test_redo_restores_moves_in_order_and_new_move_clears_undone_line(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as folder:
            completed = subprocess.run(
                [sys.executable, str(script)],
                input="\nOne\nTwo\nredo\ne4\ne5\nNf3\nundo\nundo\n ReDo \nredo\nhistory\nundo\nBc4\nredo\nhistory\nsave\nq\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stderr, "")
            self.assertNotRegex(completed.stdout, MOVE_ERROR_PATTERN)
            self.assertEqual(completed.stdout.count("No moves to redo."), 2)
            self.assertEqual(completed.stdout.count("Move restored."), 2)
            self.assertIn("1. e4 e5 2. Nf3", completed.stdout)
            self.assertIn("1. e4 e5 2. Bc4", completed.stdout)
            snapshot, = (Path(folder) / "Chess_PGN").glob("*.pgn")
            self.assert_pgn_roundtrip(snapshot.read_text(encoding="utf-8"), play(chess.Board(), "e4 e5 Bc4"), "*")
            resumed = subprocess.run(
                [sys.executable, str(script), "--resume", str(snapshot)], input="redo\nq\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
            )
            self.assertEqual(resumed.returncode, 0, resumed.stderr)
            self.assertIn("No moves to redo.", resumed.stdout)
            self.assertIn("Current turn: Black", resumed.stdout)
            self.assertEqual(list(snapshot.parent.glob("*.pgn")), [snapshot])

    def test_failed_save_cleans_only_its_partial_file_and_keeps_the_turn(self):
        board = play(chess.Board(), "e4")
        before = board.fen()
        with TemporaryDirectory() as folder, temporary_working_directory(folder):
            previous = save_pgn("previous snapshot")
            real_open = Path.open

            def fail_on_write(path, mode, **kwargs):
                output = real_open(path, mode, **kwargs)
                real_write = output.write

                def write_partial(text):
                    real_write(text[:4])
                    raise OSError("synthetic write failure after partial write")

                output.write = write_partial
                return output

            with patch.object(Path, "open", fail_on_write), patch("sys.stderr", new=io.StringIO()) as errors:
                with patch("builtins.input", side_effect=["save", "e5"]):
                    move = get_move(board, on_save=lambda: report_pgn_save("new snapshot"))

            self.assertIn("synthetic write failure", errors.getvalue())
            self.assertEqual(board.fen(), before)
            self.assertEqual(move, chess.Move.from_uci("e7e5"))
            self.assertEqual(list(previous.parent.glob("*.pgn")), [previous])
            self.assertEqual(previous.read_text(encoding="utf-8"), "previous snapshot\n")

    def test_interrupted_save_propagates_interrupt_without_leaving_empty_pgn(self):
        real_open = Path.open

        def interrupted(path, mode, **kwargs):
            output = real_open(path, mode, **kwargs)

            def interrupt(_):
                raise KeyboardInterrupt

            output.write = interrupt
            return output

        with TemporaryDirectory() as folder, temporary_working_directory(folder):
            with patch.object(Path, "open", interrupted), self.assertRaises(KeyboardInterrupt):
                save_pgn("unfinished")
            self.assertFalse(list(Path("Chess_PGN").glob("*.pgn")))

    def test_move_errors_explain_what_to_fix_without_changing_turn(self):
        board = chess.Board("4k3/P7/8/8/8/8/3N3N/R3K2R w KQ - 0 1")
        before = board.fen()
        with patch("builtins.input", side_effect=["not-a-move\x01", "e4", "Nf3", "--", "Ndf3"]), patch(
            "sys.stdout", new=io.StringIO()
        ) as printed:
            move = get_move(board)

        lines = [line for line in printed.getvalue().splitlines() if line]
        self.assertEqual(len(lines), 4)
        self.assertIn("Invalid move notation", lines[0])
        self.assertIn("e4", lines[0])
        self.assertIn("Illegal move in this position", lines[1])
        self.assertIn("moves", lines[1])
        self.assertIn("Ambiguous move", lines[2])
        self.assertIn("starting file or rank", lines[2])
        self.assertIn("Passing is not allowed", lines[3])
        self.assertNotIn("\x01", printed.getvalue())
        self.assertEqual(move, chess.Move.from_uci("d2f3"))
        self.assertEqual(board.fen(), before)
        self.assertEqual(board.move_stack, [])

    def test_draw_offer_requires_a_move_from_both_and_explicit_acceptance(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as folder:
            completed = subprocess.run(
                [sys.executable, str(script)],
                input="\nOne\nTwo\noffer draw\ne4\noffer draw\ne5\n OfFeR DrAw \n\nNf3\noffer draw\nYes\ny\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stderr, "")
            self.assertNotRegex(completed.stdout, MOVE_ERROR_PATTERN)
            self.assertEqual(completed.stdout.count("Both players must move before offering a draw."), 2)
            self.assertIn("Black, accept White's draw offer? [y/N]", completed.stdout)
            self.assertIn("Draw offer declined.", completed.stdout)
            self.assertIn("White, accept Black's draw offer? [y/N]", completed.stdout)
            self.assertIn("Draw by agreement.", completed.stdout)
            board = play(chess.Board(), "e4 e5 Nf3")
            self.assertIsNone(board.outcome())
            saved, = (Path(folder) / "Chess_PGN").glob("*.pgn")
            self.assert_pgn_roundtrip(saved.read_text(encoding="utf-8"), board, "1/2-1/2")

    def test_intended_repetition_claim_checks_only_the_named_move_and_keeps_pgn_unchanged(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        moves = "Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1"
        with TemporaryDirectory() as folder:
            completed = subprocess.run(
                [sys.executable, str(script)],
                input="\nOne\nTwo\n" + "\n".join(moves.split()) + "\nclaim a6\nclaim --\nclaim Qh4\n ClAiM\tNg8 \ny\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stderr, "")
            self.assertEqual(completed.stdout.count("That move would not allow a draw claim."), 1)
            self.assertEqual(completed.stdout.count("Name a legal move for the draw claim."), 2)
            self.assertIn("Draw claimed by threefold repetition.", completed.stdout)
            saved, = (Path(folder) / "Chess_PGN").glob("*.pgn")
            board = play(chess.Board(), moves)
            self.assertTrue(board.can_claim_threefold_repetition())
            self.assertFalse(board.is_repetition(3))
            self.assert_pgn_roundtrip(saved.read_text(encoding="utf-8"), board, "1/2-1/2")

    def test_intended_50_move_claim_rejects_pawn_move_and_does_not_push_named_move(self):
        board = chess.Board("7k/8/8/8/8/8/PR6/K7 w - - 99 76")
        before = board.fen()
        with patch("builtins.input", side_effect=["claim a3", "claim Rb3"]), patch("sys.stdout", new=io.StringIO()) as printed:
            outcome = get_move(board)
        self.assertIn("That move would not allow a draw claim.", printed.getvalue())
        self.assertEqual(outcome.termination, chess.Termination.FIFTY_MOVES)
        self.assertEqual(board.fen(), before)
        self.assertEqual(board.move_stack, [])
        self.assert_pgn_roundtrip(generate_pgn(board, "One", "Two", outcome=outcome), board, "1/2-1/2")

    def test_mating_intended_move_is_not_a_50_move_draw(self):
        board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 99 76")
        with patch("builtins.input", side_effect=["claim Qg7#", "Qg7#"]), patch("sys.stdout", new=io.StringIO()) as printed:
            move = get_move(board)
        self.assertIn("That move would not allow a draw claim.", printed.getvalue())
        self.assertEqual(board.halfmove_clock, 99)
        board.push(move)
        self.assertEqual(board.outcome().termination, chess.Termination.CHECKMATE)

    def test_output_directory_applies_to_snapshots_and_resumed_final_saves(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as base:
            base = Path(base)
            cwd = base / "launch folder"
            output = base / "saved games"
            cwd.mkdir()
            output.mkdir()
            default_obstacle = cwd / "Chess_PGN"
            default_obstacle.write_text("keep me", encoding="utf-8")
            initial = subprocess.run(
                [sys.executable, str(script), "--save-dir", str(output)],
                input="\nOne\nTwo\nf3\ne5\ng4\nsave\nq\n",
                encoding="utf-8", capture_output=True, cwd=cwd, timeout=10,
            )
            self.assertEqual(initial.returncode, 0, initial.stderr)
            self.assertEqual(initial.stderr, "")
            snapshot, = output.glob("*.pgn")
            original = snapshot.read_bytes()
            finished = subprocess.run(
                [sys.executable, str(script), "--resume", str(snapshot), "--save-dir", str(output)],
                input="Qh4#\ny\n", encoding="utf-8", capture_output=True, cwd=cwd, timeout=10,
            )
            self.assertEqual(finished.returncode, 0, finished.stderr)
            self.assertIn("Checkmate! Black wins!", finished.stdout)
            self.assertEqual(snapshot.read_bytes(), original)
            final, = set(output.glob("*.pgn")) - {snapshot}
            self.assert_pgn_roundtrip(
                final.read_text(encoding="utf-8"), play(chess.Board(), "f3 e5 g4 Qh4#"), "0-1"
            )
            self.assertEqual(default_obstacle.read_text(encoding="utf-8"), "keep me")

    def test_bad_output_directory_is_reported_without_creating_a_new_game(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as base:
            base = Path(base)
            regular_file = base / "keep me.txt"
            regular_file.write_text("keep me", encoding="utf-8")
            for invalid in (regular_file, base / "missing folder"):
                with self.subTest(path=invalid):
                    result = subprocess.run(
                        [sys.executable, str(script), "--save-dir", str(invalid)],
                        input="", encoding="utf-8", capture_output=True, cwd=base, timeout=10,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("--save-dir must point to an existing directory", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(result.stdout, "")
            self.assertEqual(list(base.iterdir()), [regular_file])
            self.assertEqual(regular_file.read_text(encoding="utf-8"), "keep me")

    def test_output_directory_with_unicode_keeps_legacy_save_status_readable(self):
        with TemporaryDirectory() as base:
            destination = Path(base) / "వైట్"
            destination.mkdir()
            with io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict", write_through=True) as stream:
                with patch("sys.stdout", stream):
                    report_pgn_save("saved PGN", directory=destination)
                self.assertIn(b"Game saved to", stream.buffer.getvalue())
                self.assertIn(b"\\u0c35", stream.buffer.getvalue())
            saved, = destination.glob("*.pgn")
            self.assertEqual(saved.read_text(encoding="utf-8"), "saved PGN\n")

    def test_resume_rejects_moves_after_earlier_automatic_draw(self):
        board = play(chess.Board(), ("Nf3 Nf6 Ng1 Ng8 " * 4).strip())
        self.assertEqual(board.outcome().termination, chess.Termination.FIVEFOLD_REPETITION)
        board.push_san("e4")
        self.assertIsNone(board.outcome())
        synthetic = generate_pgn(board, "One", "Two")
        self.assertIn('[Result "*"]', synthetic)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "timeline.pgn"
            path.write_text(synthetic, encoding="utf-8")
            original = path.read_bytes()
            with self.assertRaisesRegex(SnapshotError, "moves after the game had already ended"):
                load_snapshot(path)
            self.assertEqual(path.read_bytes(), original)

    def test_resume_allows_unclaimed_threefold_positions_to_continue(self):
        board = play(chess.Board(), ("Nf3 Nf6 Ng1 Ng8 " * 2).strip())
        self.assertTrue(board.is_repetition(3))
        self.assertIsNone(board.outcome())
        with TemporaryDirectory() as folder:
            path = Path(folder) / "unclaimed.pgn"
            path.write_text(generate_pgn(board, "One", "Two"), encoding="utf-8")
            restored, _, _, _ = load_snapshot(path)
        self.assertEqual(restored.move_stack, board.move_stack)
        self.assertTrue(restored.is_repetition(3))
        self.assertIsNone(restored.outcome())

    def test_no_clear_keeps_all_redraws_without_invoking_terminal_clear(self):
        choices = ["", "One", "Two", "flip", "clear", "f3", "e5", "g4", "Qh4#", "n"]
        outputs = []
        for clear_screen, expected_calls in ((True, 7), (False, 0)):
            with self.subTest(clear_screen=clear_screen):
                with patch("chess_game.clear_terminal") as clear, patch("builtins.input", side_effect=choices), patch(
                    "sys.stdout", new=io.StringIO()
                ) as printed:
                    main(clear_screen=clear_screen)
                self.assertEqual(clear.call_count, expected_calls)
                outputs.append(printed.getvalue())
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[1].count("+-----------------+"), 14)
        self.assertIn("Board view: Black.", outputs[1])
        self.assertIn("Checkmate! Black wins!", outputs[1])

    def test_no_clear_flag_is_available_from_the_command_line(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as folder:
            completed = subprocess.run(
                [sys.executable, str(script), "--no-clear"],
                input="\nOne\nTwo\ne4\nq\n",
                text=True, capture_output=True, cwd=folder, timeout=10,
            )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("Current turn: Black", completed.stdout)
        self.assertIn("Game exited", completed.stdout)

    def test_pieces_lists_current_occupied_squares_after_capture_and_flip(self):
        script = Path(__file__).with_name("chess_game.py").resolve()
        with TemporaryDirectory() as folder:
            completed = subprocess.run(
                [sys.executable, str(script)],
                input="\nOne\nTwo\ne4\nd5\nexd5\n PiEcEs \nflip\npieces\ne6\nq\n",
                encoding="utf-8", capture_output=True, cwd=folder, timeout=10,
            )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stderr, "")
        self.assertNotRegex(completed.stdout, MOVE_ERROR_PATTERN)
        first, marker, second = completed.stdout.partition("Board view: Black.")
        self.assertTrue(marker)
        inventory = ("White king: e1.", "White pawns: a2, b2, c2, d2, d5, f2, g2, h2.",
                     "Black king: e8.", "Black pawns: a7, b7, c7, e7, f7, g7, h7.")
        for expected in inventory:
            self.assertEqual(first.count(expected), 1)
            self.assertEqual(second.count(expected), 1)
        self.assertIn("Current turn: White", second)
        self.assertIn("Game exited.", second)

    def test_pieces_lists_promoted_type_and_does_not_play_a_move(self):
        board = play(chess.Board("7k/P7/8/8/8/8/R7/K7 w - - 0 1"), "a8=N")
        before = board.fen()
        with patch("builtins.input", side_effect=["pieces", "Kh7"]), patch("sys.stdout", new=io.StringIO()) as printed:
            move = get_move(board)
        self.assertIn("White knight: a8.", printed.getvalue())
        self.assertIn("White rook: a2.", printed.getvalue())
        self.assertIn("Black king: h8.", printed.getvalue())
        self.assertNotIn("White pawn", printed.getvalue())
        self.assertEqual(move, chess.Move.from_uci("h8h7"))
        self.assertEqual(board.fen(), before)
        self.assertEqual(len(board.move_stack), 1)

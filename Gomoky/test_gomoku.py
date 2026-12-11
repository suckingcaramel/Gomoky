import io
import json
import re
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import gomoku
from gomoku import Desk, Move, win_start


HAS_COMPUTER_PLAYER = Path(gomoku.__file__).with_name("computer_player.py").is_file()
if HAS_COMPUTER_PLAYER:
    import computer_player


TRIPLES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7),
           (2, 5, 8), (0, 4, 8), (2, 4, 6))


def small_positions():
    for outside_center in product(range(3), repeat=8):
        yield outside_center[:4] + (1,) + outside_center[4:]


@unittest.skipUnless(HAS_COMPUTER_PLAYER, "Модуль компьютера исключён")
class ComputerPlayerTests(unittest.TestCase):
    def test_tactical_choice_on_every_small_position(self):
        for cells in small_positions():
            field = [list(cells[i:i + 3]) for i in (0, 3, 6)]
            empty = {i for i, cell in enumerate(cells) if cell == 0}
            winning_cells = {1: set(), 2: set()}
            for triple in TRIPLES:
                values = [cells[i] for i in triple]
                for stone in (1, 2):
                    if values.count(stone) == 2 and 0 in values:
                        winning_cells[stone].add(triple[values.index(0)])
            for stone in (1, 2):
                move = computer_player.get_best_move(field, 3, stone)
                allowed = winning_cells[stone] or winning_cells[3 - stone] or empty
                self.assertIn(move, {divmod(i, 3) for i in allowed} if allowed else {None},
                              (cells, stone))
            self.assertEqual(tuple(cell for row in field for cell in row), cells)

    def test_win_before_block_for_each_color_and_width(self):
        for width in (3, 4, 5):
            for stone in (1, 2):
                field = [[0] * 7 for _ in range(7)]
                for i in range(width - 1):
                    field[i][6 - i] = stone
                    field[6][i] = 3 - stone
                with patch.object(computer_player, "DEFENSE_FACTOR", 1.0):
                    self.assertEqual(computer_player.get_best_move(field, width, stone), (width - 1, 7 - width))
                field[0][6] = 0
                with patch.object(computer_player, "DEFENSE_FACTOR", 0.0):
                    self.assertEqual(computer_player.get_best_move(field, width, stone), (6, width - 1))

    def test_defense_factor_and_unmodified_position(self):
        field = [[0] * 9 for _ in range(9)]
        field[2][1:3] = [1, 1]
        field[6][4:7] = [2, 2, 2]
        before = [row.copy() for row in field]
        for weight, row in ((0.0, 2), (1.0, 6)):
            with patch.object(computer_player, "DEFENSE_FACTOR", weight):
                r, c = computer_player.get_best_move(field, 5, 1)
                self.assertEqual(r, row)
                self.assertEqual(field[r][c], 0)
        self.assertEqual(field, before)

    def test_line_scores_and_single_gap(self):
        for cells, col, expected in [
            ("0000000", 3, 1), ("1000000", 1, 3), ("0010000", 3, 10),
            ("1100000", 2, 20), ("0110000", 3, 100),
            ("1110000", 3, 500), ("0111000", 4, 10000),
            ("1111000", 4, 1000000), ("2101200", 2, 0),
        ]:
            field = [[int(c) for c in cells]] + [[0] * 7 for _ in range(6)]
            self.assertEqual(computer_player.evaluate_line(field, 5, 0, col, 0, 1, 1)[1], expected)
        field[0] = [0, 1, 0, 0, 1, 1, 0]
        self.assertGreater(computer_player.evaluate_line(field, 5, 0, 2, 0, 1, 1)[1], 10)

    def test_full_and_empty(self):
        self.assertIsNone(computer_player.get_best_move([[1] * 5 for _ in range(5)], 5, 2))
        self.assertEqual(computer_player.get_best_move([[0] * 5 for _ in range(5)], 5, 1), (2, 2))

    def test_stronger_block_of_two_immediate_threats(self):
        field = [[0] * 9 for _ in range(9)]
        field[4][2:6] = [2] * 4
        field[2][6] = field[3][6] = 1
        self.assertEqual(computer_player.get_best_move(field, 5, 1), (4, 6))

    def test_benchmark_measures_real_search(self):
        real_search = computer_player.get_best_move
        elapsed = 0.0
        counts = []

        def timed_search(field, width, stone):
            nonlocal elapsed
            counts.append(sum(row.count(0) for row in field))
            elapsed += len(counts) / 1000
            return real_search(field, width, stone)

        for budget, expected_calls in [(1.0, 6), (0.002, 2)]:
            elapsed = 0.0
            counts.clear()
            with patch.object(computer_player, "get_best_move", side_effect=timed_search), \
                 patch.object(computer_player, "perf_counter", side_effect=lambda: elapsed), \
                 patch.object(computer_player, "BENCHMARK_BUDGET", budget):
                average, maximum = computer_player.benchmark(5, 4)
            self.assertEqual(len(counts), expected_calls)
            self.assertAlmostEqual(maximum, expected_calls)
            self.assertAlmostEqual(average, (expected_calls + 1) / 2)
            if expected_calls == 6:
                self.assertEqual(len(set(counts)), 3)

    def test_slow_benchmark_can_return_or_continue(self):
        for choices, expected in ((["2", "2", "1"], None), (["2", "1", "1"], "X")):
            output = io.StringIO()
            with patch.object(computer_player, "benchmark", return_value=(999, 1100)), redirect_stdout(output):
                with patch("builtins.input", side_effect=choices):
                    self.assertEqual(computer_player.choose_mode(5, 4), expected)
            self.assertIn("низкая", output.getvalue())

    def test_performance_categories_use_maximum(self):
        examples = [(50, "отличная"), (51, "хорошая"), (200, "хорошая"),
                    (201, "допустимая"), (1000, "допустимая")]
        for maximum, expected in examples:
            with self.subTest(maximum=maximum), redirect_stdout(io.StringIO()) as output:
                with patch.object(computer_player, "benchmark", return_value=(10, maximum)):
                    with patch("builtins.input", side_effect=["2", "2"]):
                        self.assertEqual(computer_player.choose_mode(5, 4), "O")
                self.assertIn(f"Оценка: {expected}.", output.getvalue())


class WinTests(unittest.TestCase):
    def test_full_and_last_move_search_on_every_small_position(self):
        desk = Desk(3, 3)
        for cells in small_positions():
            desk.field = [list(cells[i:i + 3]) for i in (0, 3, 6)]
            wins = {tuple(Move(*divmod(i, 3), " XO"[cells[i]]) for i in triple)
                    for triple in TRIPLES if cells[triple[0]] and len({cells[i] for i in triple}) == 1}
            self.assertIn(tuple(desk.find_win_line()), wins or {()}, cells)
            for i, cell in enumerate(cells):
                if cell:
                    last = Move(*divmod(i, 3), " XO"[cell])
                    self.assertIn(tuple(desk.find_win_line(last)),
                                  {line for line in wins if last in line} or {()}, (cells, last))

    def test_one_dimensional_lines(self):
        examples = (
            (4, " X·XXXX·X", 3), (5, " X·XXXX·X", None),
            (5, "·XOOOOOX·", 2), (5, "····OOOOXXXXX", 8),
            (3, "······", None), (3, "XXOOXX", None),
            (4, "XX·XX", None), (3, "OOO·X", 0),
            (3, "X·XXX", 2), (4, "XXXXX", 0),
            (3, "", None), (5, "XXXX", None),
            (4, "X·XXXX·X", 2), (5, "X·XXXX·X", None),
        )
        for width, cells, expected in examples:
            with self.subTest(width=width, cells=cells):
                self.assertEqual(win_start(cells, width), expected)

    def test_one_move_on_loaded_positions(self):
        examples = (
            ("A1 B1 D1", "C1", "o", "A1 B1 C1 D1"),
            ("E2 E3 E4", "E5", "x", "E2 E3 E4 E5"),
            ("B2 D4", "E5", "x", "B2 C3 D4 E5"),
            ("D2 B4", "A5", "x", "D2 C3 B4 A5"),
            ("D2 D3 E3", "E4", "o", ""),
            ("A1 B1 D1 E1", "C1", "x", "A1 B1 C1 D1"),
            ("A1 B1 E1", "E2", "o", ""),
            ("A1 B1 D1", "C1", "x", "A1 B1 C1 D1"),
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "position.json"
            for placed, coord, stone, expected in examples:
                with self.subTest(placed=placed, coord=coord, stone=stone):
                    board = Desk(5, 4)
                    for cell in placed.split():
                        board.move(cell, stone)
                    board.save(path)
                    loaded = Desk.load(path)
                    self.assertFalse(loaded.win_line)
                    loaded.move(coord, stone)
                    line = [Move(*loaded.indices(cell), stone.upper()) for cell in expected.split()]
                    self.assertEqual(loaded.win_line, line)
                    self.assertEqual(bool(loaded.find_win_line()), bool(line))


class DeskTests(unittest.TestCase):
    def test_default_board_and_history(self):
        desk = Desk()
        self.assertEqual((desk.S, desk.W), (15, 5))
        self.assertEqual([len(row) for row in desk.field], [15] * 15)
        self.assertEqual(sum(map(sum, desk.field)), 1)
        self.assertEqual(desk.field[7][7], 1)
        self.assertEqual(desk.memory, [Move(7, 7, "X")])

    def test_turn_including_forced_moves(self):
        desk = Desk()
        for coord, stone in [("a1", None), ("A2", None), ("a3", "x"), ("a4", None)]:
            desk.move(coord, stone)
        self.assertEqual([m.stone for m in desk.memory], list("XOXXX"))
        self.assertEqual([desk.field[r][0] for r in range(4)], [2, 1, 1, 1])
        self.assertEqual(desk.next_stone, "O")

    def test_invalid_moves_are_atomic(self):
        desk = Desk(5, 4)
        for coord, stone in [("C3", None), ("f1", "X"), ("a6", "O"), ("A0", None),
                             ("AA2", None), ("B2", "XX"), ("A1", ""), ("2B", None)]:
            with self.subTest(coord=coord, stone=stone), self.assertRaises(ValueError):
                desk.move(coord, stone)
            self.assertEqual(desk.memory, [Move(2, 2, "X")])
            self.assertEqual(sum(map(sum, desk.field)), 1)
            self.assertEqual(desk.next_stone, "O")

    def test_undo_one_and_many(self):
        desk = Desk(3, 3)
        for coord in ("a1", "a2", "a3"):
            desk.move(coord)
        desk.undo()
        self.assertEqual(desk.memory[-1], Move(1, 0, "X"))
        self.assertEqual(desk.next_stone, "O")
        desk.undo(2)
        self.assertEqual(desk.memory, [Move(1, 1, "X")])
        self.assertEqual(desk.field, [[0, 0, 0], [0, 1, 0], [0, 0, 0]])
        self.assertEqual(desk.next_stone, "O")

    def test_undo_limits(self):
        desk = Desk(3, 3)
        with self.assertRaises(ValueError):
            desk.undo()
        desk.move("A1")
        for count in (0, -1, 2, 100):
            with self.subTest(count=count), self.assertRaises(ValueError):
                desk.undo(count)
            self.assertEqual(desk.memory, [Move(1, 1, "X"), Move(0, 0, "O")])
            self.assertEqual(desk.field, [[2, 0, 0], [0, 1, 0], [0, 0, 0]])
            self.assertEqual(desk.next_stone, "X")

    def test_existing_wins_after_move_and_undo(self):
        desk = Desk(5, 3)
        for coord in ("a1", "a2", "a3"):
            desk.move(coord, "x")
        first = list(desk.win_line)
        self.assertEqual(first, [Move(r, 0, "X") for r in range(3)])
        for coord in ("b5", "c5", "d5"):
            desk.move(coord, "o")
        second = [Move(4, c, "O") for c in (1, 2, 3)]
        self.assertIn(desk.win_line, (first, second))
        desk.undo()
        self.assertEqual(desk.win_line, first)
        desk.move("E5")
        self.assertEqual(desk.win_line, first)
        desk.undo(4)
        self.assertEqual(desk.win_line, [])

    def test_reset_and_display(self):
        desk = Desk(3, 3)
        desk.move("C3")
        desk.start()
        desk.move("A1")
        output = io.StringIO()
        with redirect_stdout(output):
            desk.show()
        self.assertEqual(output.getvalue().splitlines(), [
            "  A B C", "3 · · · 3", "2 · X · 2", "1 O · · 1", "  A B C",
        ])

    def test_largest_board_coordinates(self):
        desk = Desk(25, 5)
        for coord in ("a1", "y25", "a25", "y1", "m13"):
            self.assertEqual(desk.coordinate(*desk.indices(coord)), coord.upper())

    @unittest.skipUnless(Path(gomoku.__file__).with_name("colors.py").is_file(), "Цветной модуль исключён")
    def test_color_only_changes_cell_display(self):
        from colors import cell_formatter, format_cell

        desk = Desk(3, 3)
        desk.move("A1")
        plain, colored = io.StringIO(), io.StringIO()
        with redirect_stdout(plain):
            self.assertIs(cell_formatter(), str)
            desk.show()
        with redirect_stdout(colored):
            desk.show(format_cell)
        pattern = r"\x1b\[(90|31|37)m([·XO])\x1b\[0m"
        codes = re.findall(pattern, colored.getvalue())
        self.assertEqual(sorted(codes), sorted([("90", "·")] * 7 + [("31", "X"), ("37", "O")]))
        self.assertEqual(re.sub(pattern, r"\2", colored.getvalue()), plain.getvalue())


class FileTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.path = self.folder / "Партия.json"
        self.desk = Desk(5, 3)
        for coord in ("a1", "a2", "a3", "e5"):
            self.desk.move(coord, "o")
        self.desk.save(self.path)

    def test_round_trip_with_earlier_win(self):
        loaded = Desk.load(self.path)
        self.assertEqual(vars(loaded), vars(self.desk))
        self.assertTrue(all(isinstance(m, Move) for m in loaded.memory))
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(raw, {"S": 5, "W": 3, "next_stone": "O", "field": self.desk.field,
                               "memory": [list(move) for move in self.desk.memory]})
        loaded.undo(2)
        self.assertFalse(loaded.win_line)

    def test_corrupt_saves_leave_position_intact(self):
        original = self.path.read_text(encoding="utf-8")
        expected = deepcopy(vars(self.desk))
        invalid_field = deepcopy(self.desk.field)
        invalid_field[2][2] = True
        for key, value in [("field", []), ("field", invalid_field), ("memory", []),
                           ("memory", [[0, 0, "X"]]), ("memory", [[2, 2, "X"], [2, 2, "O"]]),
                           ("memory", [[2, 2, "X"], [-1, 3, "X"]]),
                           ("memory", [[2, 2, "X"], [False, 1, "O"]]),
                           ("W", 6), ("next_stone", "X")]:
            with self.subTest(key=key, value=value):
                data = json.loads(original)
                data[key] = value
                self.path.write_text(json.dumps(data), encoding="utf-8")
                with patch.object(gomoku, "SAVE_DIR", self.folder), self.assertRaises(ValueError):
                    gomoku.execute(self.desk, "l Партия")
                self.assertEqual(vars(self.desk), expected)

    def test_failed_write_preserves_previous_save(self):
        with patch.object(gomoku.json, "dump", side_effect=OSError("ошибка записи")):
            with self.assertRaises(OSError):
                self.desk.save(self.path)
        self.assertEqual(list(self.folder.iterdir()), [self.path])
        self.assertEqual(Desk.load(self.path).memory, self.desk.memory)

    def test_save_names(self):
        for name in ("../ход", "a/b", "a\\b", "C:игра", "CON", "*.json", ".json"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                gomoku.save_path(name)


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.autosave = self.folder / "autosave.json"
        patched = patch.multiple(gomoku, SAVE_DIR=self.folder / "saves", AUTOSAVE=self.autosave)
        patched.start()
        self.addCleanup(patched.stop)

    def play(self, args, commands, mode=("1",)):
        if Path(gomoku.__file__).with_name("computer_player.py").is_file():
            commands = [*mode, *commands]
        commands = iter(commands)
        output = io.StringIO()

        def answer(prompt):
            print(prompt)
            return next(commands)

        with redirect_stdout(output), patch("builtins.input", side_effect=answer):
            gomoku.main(args)
        return output.getvalue()

    def test_command_session(self):
        text = self.play(["-s", "3", "-w", "3"], [
            "l", "?", "a1 x", "C3 X", "s Моя игра", "l", "=", "l Моя игра", "-", "q",
        ])
        self.assertEqual(text.count(gomoku.HELP), 3)
        self.assertIn("Победа A1 B2 C3", text)
        self.assertIn("Моя игра.json", text)
        self.assertTrue(text.endswith("Последний ход A1 X. Ход X > \n"
                                      "  A B C\n3 · · · 3\n2 · X · 2\n1 X · · 1\n  A B C\n"))
        self.assertEqual(text.count("  A B C\n"), 22)

    def test_unavailable_stdin_ends_dialog(self):
        for error in (OSError("ввод недоступен"), ValueError("поток закрыт")):
            for before_error in ([[], ["1"], ["1", "m"]] if HAS_COMPUTER_PLAYER else [[]]):
                with self.subTest(error=error, before=before_error), redirect_stdout(io.StringIO()):
                    answers = [*before_error, error]
                    with patch("builtins.input", side_effect=answers) as read:
                        gomoku.main([])
                    self.assertEqual(read.call_count, len(answers))

    @unittest.skipUnless(HAS_COMPUTER_PLAYER, "Модуль компьютера исключён")
    def test_computer_on_full_loaded_board_allows_commands(self):
        desk = Desk(3, 3)
        for coord in ("a1", "b1", "c1", "a2", "c2", "a3", "b3", "c3"):
            desk.move(coord)
        desk.save(self.autosave)
        text = self.play([], ["-2", "sq"], mode=("2", "2"))
        self.assertIn("Поле заполнено", text)
        loaded = Desk.load(self.autosave)
        self.assertEqual(loaded.memory[:-1], desk.memory[:-2])
        self.assertIn(loaded.memory[-1], [Move(2, 1, "O"), Move(2, 2, "O")])
        self.assertEqual(loaded.next_stone, "X")

    @unittest.skipUnless(HAS_COMPUTER_PLAYER, "Модуль компьютера исключён")
    def test_computer_sessions(self):
        for color, stone, commands in [
            ("1", "X", ["a1", "=", "a1", "?", "m", "1", "q"]),
            ("2", "O", ["=", "?", "m", "1", "q"]),
        ]:
            text = self.play(["-s", "3", "-w", "3"], commands, mode=("2", color))
            self.assertEqual(len(re.findall(rf"Компьютер: [A-C][1-3] {stone}", text)), 2)
            self.assertIn("Время хода: среднее", text)
            self.assertIn(computer_player.HELP, text)

    @unittest.skipUnless(HAS_COMPUTER_PLAYER and Path(gomoku.__file__).with_name("colors.py").is_file(),
                         "Факультативные модули исключены")
    def test_color_in_computer_mode(self):
        import colors

        with patch.object(colors, "cell_formatter", return_value=colors.format_cell):
            text = self.play(["-s", "3", "-w", "3", "--color"], ["q"], mode=("2", "2"))
        self.assertIn("\033[37mO\033[0m", text)

    @unittest.skipUnless(Path(gomoku.__file__).with_name("colors.py").is_file(), "Цветной модуль исключён")
    def test_palette_and_toggle_are_independent(self):
        import colors

        with patch.dict("os.environ", {"COLORTERM": "truecolor"}), patch.object(
            colors, "cell_formatter", side_effect=lambda palette: lambda cell: colors.format_cell(cell, palette)
        ):
            text = self.play(["-s", "3", "-w", "3"], [
                "p", "p x #FF8800", "p O синий", "p . зелёный", "p x #bad", "c", "a1", "c", "q",
            ])
        before, enabled = text.split("Цвет включён.")
        active, after = enabled.split("Цвет выключен.")
        self.assertIn(colors.PALETTE_HELP, before)
        self.assertIn("Ошибка:", before)
        self.assertNotIn("\033", before + after)
        for cell in ("\033[38;2;255;136;0mX", "\033[34mO", "\033[32m·"):
            self.assertIn(cell, active)
        self.assertIn("Последний ход A1 O", after)

    def test_recoverable_command_errors(self):
        text = self.play([], ["", "что", "a0", "a1 z", "h8", "-0", "-2", "l пропуск", "q"])
        self.assertEqual(text.count("Ошибка:"), 8)
        self.assertEqual(text.count("Последний ход H8 X. Ход O >"), 9)

    def test_multi_undo_and_final_autosave_display(self):
        text = self.play(["-s", "3", "-w", "3"], ["a1", "c3", "-2", "sq"])
        final_board = "  A B C\n3 · · · 3\n2 · X · 2\n1 · · · 1\n  A B C\n"
        self.assertTrue(text.endswith("Последний ход B2 X. Ход O > \n" + final_board))
        self.assertEqual(Desk.load(self.autosave).memory, [Move(1, 1, "X")])

    def test_autosave_consumed_once(self):
        self.play(["-s", "3", "-w", "3"], ["a1", "s обычная", "sq"])
        for args in ([], ["--color"]):
            with self.subTest(args=args):
                self.assertTrue(self.autosave.is_file())
                text = self.play(args, ["q"])
                self.assertIn("Последний ход A1 O. Ход X", text)
                self.assertFalse(self.autosave.exists())
                self.play(["-s", "3", "-w", "3"], ["l обычная", "sq"])

    def test_explicit_options_discard_autosave(self):
        for args in (["-s", "15"], ["-w", "5"]):
            self.play(["-s", "3", "-w", "3"], ["sq"])
            self.assertIn("Последний ход H8 X", self.play(args, ["q"]))
            self.assertFalse(self.autosave.exists())

    def test_broken_json(self):
        self.autosave.write_text("{", encoding="utf-8")
        text = self.play([], ["q"])
        self.assertIn("Повреждённое сохранение", text)
        self.assertIn("Последний ход H8 X", text)
        self.assertFalse(self.autosave.exists())

    def test_failed_sq_allows_further_commands(self):
        with patch.object(Desk, "save", side_effect=OSError("нет места")):
            text = self.play([], ["sq", "a1", "q"])
        self.assertIn("нет места", text)
        self.assertIn("Последний ход A1 O", text)

    def test_invalid_arguments(self):
        for args in (["-s", "3"], ["-s", "4"], ["-s", "0"], ["-s", "27"],
                     ["-w", "0"], ["-w", "6"], ["-w", "три"]):
            with self.subTest(args=args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                gomoku.main(args)
            self.assertEqual(error.exception.code, 2)

    def test_standalone_without_colors_module(self):
        script = self.folder / "gomoku.py"
        shutil.copyfile(gomoku.__file__, script)
        session = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", str(script), "--color", "-s", "3", "-w", "3"],
            cwd=self.folder, input="a1 x\nc3 x\nq\n", capture_output=True,
            encoding="utf-8", timeout=10,
        )
        self.assertEqual(session.returncode, 0, session.stderr)
        self.assertIn("Победа A1 B2 C3", session.stdout)
        self.assertNotIn("настройки палитры", session.stdout)
        self.assertNotIn("\033", session.stdout)


if __name__ == "__main__":
    unittest.main()

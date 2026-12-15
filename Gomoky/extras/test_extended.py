import io
import json
import re
import shutil
import subprocess
import sys
import unittest
from base64 import b32encode
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import gomoku
from gomoku import O, X, E, NEXT_STONE, Desk, Move
from extras import colors, computer_player, extended_game


WINNING_TRIPLES_3X3 = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7),
           (2, 5, 8), (0, 4, 8), (2, 4, 6))


def positions_with_center_cross():
    """Все поля 3×3 с обязательным центральным крестиком в порядке строк."""
    for outside_center in product((E, X, O), repeat=8):
        yield outside_center[:4] + (X,) + outside_center[4:]


class ComputerPlayerTests(unittest.TestCase):
    def test_tactical_choice_on_every_small_position(self):
        for cells in positions_with_center_cross():
            field = [list(cells[i:i + 3]) for i in (0, 3, 6)]
            empty = {i for i, cell in enumerate(cells) if cell == E}
            winning_cells = {X: set(), O: set()}
            for triple in WINNING_TRIPLES_3X3:
                values = [cells[i] for i in triple]
                for stone in NEXT_STONE:
                    if values.count(stone) == 2 and E in values:
                        winning_cells[stone].add(triple[values.index(E)])
            for stone in NEXT_STONE:
                move = computer_player.get_best_move(field, 3, stone)
                allowed = winning_cells[stone] or winning_cells[NEXT_STONE[stone]] or empty
                self.assertIn(move, {divmod(i, 3) for i in allowed} if allowed else {None},
                              (cells, stone))
            self.assertEqual(tuple(cell for row in field for cell in row), cells)

    def test_win_before_block_for_each_color_and_width(self):
        for width in (3, 4, 5):
            for stone in NEXT_STONE:
                field = [[E] * 7 for _ in range(7)]
                for i in range(width - 1):
                    field[i][6 - i] = stone
                    field[6][i] = NEXT_STONE[stone]
                with patch.object(computer_player, "DEFENSE_FACTOR", 1.0):
                    self.assertEqual(computer_player.get_best_move(field, width, stone), (width - 1, 7 - width))
                field[0][6] = E
                with patch.object(computer_player, "DEFENSE_FACTOR", 0.0):
                    self.assertEqual(computer_player.get_best_move(field, width, stone), (6, width - 1))

    def test_defense_factor_and_unmodified_position(self):
        field = [[E] * 9 for _ in range(9)]
        field[2][1:3] = [X] * 2
        field[6][4:7] = [O] * 3
        before = [row.copy() for row in field]
        for weight, row in ((0.0, 2), (1.0, 6)):
            with patch.object(computer_player, "DEFENSE_FACTOR", weight):
                r, c = computer_player.get_best_move(field, 5, X)
                self.assertEqual(r, row)
                self.assertEqual(field[r][c], E)
        self.assertEqual(field, before)

    def test_line_scores_and_single_gap(self):
        for cells, col, expected in [
            ("·······", 3, 1), ("X······", 1, 3), ("··X····", 3, 10),
            ("XX·····", 2, 20), ("·XX····", 3, 100),
            ("XXX····", 3, 500), ("·XXX···", 4, 10000),
            ("XXXX···", 4, 1000000), ("OX·XO··", 2, 0),
        ]:
            field = [list(cells)] + [[E] * 7 for _ in range(6)]
            self.assertEqual(computer_player.evaluate_line(field, 5, 0, col, 0, 1, X)[1], expected)
        field[0] = list("·X··XX·")
        self.assertGreater(computer_player.evaluate_line(field, 5, 0, 2, 0, 1, X)[1], 10)

    def test_full_and_empty(self):
        self.assertIsNone(computer_player.get_best_move([[X] * 5 for _ in range(5)], 5, O))
        self.assertEqual(computer_player.get_best_move([[E] * 5 for _ in range(5)], 5, X), (2, 2))

    def test_stronger_block_of_two_immediate_threats(self):
        field = [[E] * 9 for _ in range(9)]
        field[4][2:6] = [O] * 4
        field[2][6] = field[3][6] = X
        self.assertEqual(computer_player.get_best_move(field, 5, X), (4, 6))

    def test_benchmark_measures_real_search(self):
        real_search = computer_player.get_best_move
        elapsed = 0.0
        counts = []

        def timed_search(field, width, stone):
            nonlocal elapsed
            counts.append(sum(row.count(E) for row in field))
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
        for choices, expected in ((["2", "2", "1"], None), (["2", "1", "1"], X)):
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
                        self.assertEqual(computer_player.choose_mode(5, 4), O)
                self.assertIn(f"Оценка: {expected}.", output.getvalue())


class WinTests(unittest.TestCase):
    def test_last_move_search_on_every_small_position(self):
        desk = Desk(3, 3)
        for cells in positions_with_center_cross():
            desk.field = [list(cells[i:i + 3]) for i in (0, 3, 6)]
            wins = {tuple(Move(*divmod(i, 3), cells[i]) for i in triple)
                    for triple in WINNING_TRIPLES_3X3 if cells[triple[0]] != E and len({cells[i] for i in triple}) == 1}
            found = set()
            for i, cell in enumerate(cells):
                if cell != E:
                    last = Move(*divmod(i, 3), cell)
                    line = tuple(desk.find_win_line(last))
                    self.assertIn(line, {win for win in wins if last in win} or {()}, (cells, last))
                    if line:
                        found.add(line)
            self.assertEqual(bool(found), bool(wins))


class DeskTests(unittest.TestCase):
    def test_occupied_cell_precedes_stone_validation(self):
        with self.assertRaisesRegex(ValueError, "занята"):
            gomoku.execute(Desk(3, 3), "b2 z")

    def test_cached_search_at_board_edge(self):
        desk = Desk(5, 5)
        for col in "ABCDE":
            desk.move(f"{col}1", O)
        before = gomoku.winning_run_start.cache_info().hits
        line = desk.find_win_line(desk.memory[-1])
        self.assertEqual(line, [Move(0, i, O) for i in range(5)])
        self.assertGreater(gomoku.winning_run_start.cache_info().hits, before)

    def test_default_board_and_history(self):
        desk = Desk()
        self.assertEqual((desk.S, desk.W), (15, 5))
        self.assertEqual([len(row) for row in desk.field], [15] * 15)
        self.assertEqual(sum(row.count(X) for row in desk.field), 1)
        self.assertEqual(desk.field[7][7], X)
        self.assertEqual(desk.memory, [Move(7, 7, X)])

    def test_turn_including_forced_moves(self):
        desk = Desk()
        for coord, stone in [("a1", None), ("A2", None), ("a3", "x"), ("a4", None)]:
            desk.move(coord, stone)
        self.assertEqual([m.stone for m in desk.memory], list("XOXXO"))
        self.assertEqual([desk.field[r][0] for r in range(4)], list("OXXO"))
        self.assertEqual(NEXT_STONE[desk.memory[-1].stone], X)

    def test_invalid_moves_are_atomic(self):
        desk = Desk(5, 4)
        for coord, stone in [("C3", None), ("f1", X), ("a6", O), ("A0", None),
                             ("AA2", None), ("B2", "XX"), ("A1", ""), ("2B", None)]:
            with self.subTest(coord=coord, stone=stone), self.assertRaises(ValueError):
                desk.move(coord, stone)
            self.assertEqual(desk.memory, [Move(2, 2, X)])
            self.assertEqual(sum(row.count(X) for row in desk.field), 1)
            self.assertEqual(NEXT_STONE[desk.memory[-1].stone], O)

    def test_undo_one_and_many(self):
        desk = Desk(3, 3)
        for coord in ("a1", "a2", "a3"):
            desk.move(coord)
        desk.undo()
        self.assertEqual(desk.memory[-1], Move(1, 0, X))
        self.assertEqual(NEXT_STONE[desk.memory[-1].stone], O)
        desk.undo(2)
        self.assertEqual(desk.memory, [Move(1, 1, X)])
        self.assertEqual(desk.field, [list("···"), list("·X·"), list("···")])
        self.assertEqual(NEXT_STONE[desk.memory[-1].stone], O)

    def test_undo_limits(self):
        desk = Desk(3, 3)
        desk.undo()
        desk.move("A1")
        for count in (0, -1):
            with self.subTest(count=count), self.assertRaises(ValueError):
                desk.undo(count)
        desk.undo(1000)
        self.assertEqual(desk.memory, [Move(1, 1, X)])
        self.assertEqual(desk.field, [list("···"), list("·X·"), list("···")])

    def test_win_reported_once_and_undo_does_not_search(self):
        desk = Desk(5, 3)
        for coord in ("a1", "a2", "a3"):
            desk.move(coord, X)
        self.assertEqual(desk.messages, ["Победа A1 A2 A3"])
        desk.messages.clear()
        desk.move("e5", O)
        self.assertEqual(desk.messages, [])
        with patch.object(desk, "find_win_line", side_effect=AssertionError):
            desk.undo(2)
        self.assertFalse(desk.find_win_line(desk.memory[-1]))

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
            self.assertEqual(desk.to_player_coordinates(*desk.to_internal_coordinates(coord)), coord.upper())

    def test_move_commands_check_the_whole_coordinate_and_stone(self):
        desk = Desk(5, 4)
        self.assertEqual(desk.to_internal_coordinates("Z26"), (25, 25))
        for command in ("x099", "b2abc", "Z1", "A6", "B2 X O", "B2 E"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                gomoku.execute(desk, command)
            self.assertEqual(desk.memory, [Move(2, 2, X)])
        gomoku.execute(desk, "b2 o")
        gomoku.execute(desk, "- ١")
        self.assertEqual(desk.memory, [Move(2, 2, X)])

    def test_full_board_message_is_queued_only_on_the_last_move(self):
        desk = Desk(3, 3)
        for coord in ("a1", "b1", "c1", "a2", "c2", "a3", "b3"):
            desk.move(coord)
            self.assertNotIn(gomoku.FULL_BOARD, desk.messages)
        desk.move("c3")
        self.assertEqual(desk.messages.count(gomoku.FULL_BOARD), 1)

    def test_color_only_changes_cell_display(self):
        desk = Desk(3, 3)
        desk.move("A1")
        plain, colored = io.StringIO(), io.StringIO()
        with redirect_stdout(plain):
            self.assertIs(colors.cell_formatter(), str)
            desk.show()
        with redirect_stdout(colored):
            extended_game.show_board(desk, colors.format_cell)
        pattern = r"\x1b\[(90|31|37)m([·XO])\x1b\[0m"
        codes = re.findall(pattern, colored.getvalue())
        self.assertEqual(sorted(codes), sorted([("90", E)] * 7 + [("31", X), ("37", O)]))
        self.assertEqual(re.sub(pattern, r"\2", colored.getvalue()), plain.getvalue())


class FileTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.path = self.folder / f"{b32encode('Партия'.encode()).decode()}.json"
        self.desk = Desk(5, 3)
        for coord in ("a1", "a2", "a3", "e5"):
            self.desk.move(coord, "o")
        self.desk.save(self.path)

    def test_round_trip_with_earlier_win(self):
        loaded = Desk.load(self.path)
        self.assertEqual(loaded.field, self.desk.field)
        self.assertEqual(loaded.memory, self.desk.memory)
        self.assertEqual(loaded.messages, ["Победа A1 A2 A3"])
        self.assertTrue(all(isinstance(m, Move) for m in loaded.memory))
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(raw, {"version": gomoku.SAVE_VERSION, "S": 5, "W": 3,
                               "memory": [list(move) for move in self.desk.memory]})
        loaded.undo(2)
        self.assertFalse(loaded.find_win_line(loaded.memory[-1]))

    def test_unversioned_and_incompatible_saves_leave_position_intact(self):
        original = json.loads(self.path.read_text(encoding="utf-8"))
        expected = deepcopy(vars(self.desk))
        for version in (None, True, gomoku.SAVE_VERSION + 1):
            with self.subTest(version=version):
                data = {**original, "version": version}
                if version is None:
                    del data["version"]
                self.path.write_text(json.dumps(data), encoding="utf-8")
                with patch.object(gomoku, "SAVE_DIR", self.folder), \
                     self.assertRaisesRegex(ValueError, "Несовместимая версия"):
                    gomoku.execute(self.desk, "l Партия")
                self.assertEqual(vars(self.desk), expected)

    def test_write_error_reaches_caller(self):
        with patch.object(Path, "write_text", side_effect=OSError("ошибка записи")):
            with self.assertRaises(OSError):
                self.desk.save(self.path)
        self.assertEqual(Desk.load(self.path).memory, self.desk.memory)

    def test_previous_save_format(self):
        old = self.folder / "Старая игра.json"
        old.write_text(json.dumps(dict(version=1, S=5, W=3, field=self.desk.field,
                                       memory=self.desk.memory)), encoding="utf-8")
        with patch.object(gomoku, "SAVE_DIR", self.folder):
            self.assertIn("Старая игра", gomoku.available_saves())
            loaded = gomoku.execute(self.desk, "l Старая игра")
            self.assertEqual(loaded.field, self.desk.field)
            loaded.undo()
            gomoku.execute(loaded, "s Старая игра")
            self.assertEqual(gomoku.execute(self.desk, "l Старая игра").memory, loaded.memory)
            gomoku.execute(loaded, "l")
            self.assertEqual(loaded.messages[-1].count("Старая игра"), 1)

    def test_save_names_are_listed_verbatim(self):
        with patch.object(gomoku, "SAVE_DIR", self.folder):
            (self.folder / "Старый.json").write_text("{}", encoding="utf-8")
            (self.folder / "Повреждённый.json").write_text("{", encoding="utf-8")
            (self.folder / "Папка.json").mkdir()
            names = ("Игра на двоих", "вариант.json", "ход.2", "/:\\?", "../путь", "CON")
            for name in names:
                gomoku.execute(self.desk, "s " + name)
                self.assertTrue((self.folder / f"{b32encode(name.encode()).decode()}.json").is_file())
                self.assertEqual(gomoku.execute(self.desk, "l " + name).memory, self.desk.memory)
            gomoku.execute(self.desk, "l")
            self.assertEqual(set(self.desk.messages[-1].splitlines()),
                             {"Партия", *names})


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
        commands = iter([*mode, *commands])
        output = io.StringIO()

        def answer(prompt):
            print(prompt)
            return next(commands)

        with redirect_stdout(output), patch("builtins.input", side_effect=answer):
            extended_game.main(args)
        return output.getvalue()

    def test_command_session(self):
        text = self.play(["-s", "3", "-w", "3"], [
            "l", "?", "a1 x", "C3 X", "s Моя игра", "l", "=", "l Моя игра", "-", "q",
        ])
        self.assertEqual(text.count(gomoku.HELP), 3)
        self.assertIn("Победа A1 B2 C3", text)
        self.assertIn("\nМоя игра\n", text)
        self.assertTrue(text.endswith("Последний ход A1 X. Ход O > \n"
                                      "  A B C\n3 · · · 3\n2 · X · 2\n1 X · · 1\n  A B C\n"))
        self.assertEqual(text.count("  A B C\n"), 22)

    def test_input_interrupt_propagates(self):
        with redirect_stdout(io.StringIO()), patch("builtins.input", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                gomoku.main()

    def test_basic_cli_autosave_and_explicit_defaults(self):
        script = self.folder / "gomoku.py"
        shutil.copyfile(gomoku.__file__, script)

        def run(commands, *args):
            return subprocess.run(
                [sys.executable, "-I", "-X", "utf8", str(script), *args],
                cwd=self.folder, input=commands, capture_output=True, encoding="utf-8", timeout=10,
            )

        for args in ([], ["-s", "15"], ["-w", "5"]):
            with self.subTest(args=args):
                saved = run("a1 x\ns a.json\nsq\n", "-s", "3", "-w", "3")
                self.assertEqual(saved.returncode, 0, saved.stderr)
                self.assertTrue(self.autosave.exists())
                resumed = run("l\nl a.json\n- 1000\nq\n", *args)
                self.assertEqual(resumed.returncode, 0, resumed.stderr)
                first_prompt = "H8 X" if args else "A1 X"
                self.assertIn(f"Последний ход {first_prompt}. Ход O", resumed.stdout.split(">")[0])
                self.assertIn("Последний ход B2 X. Ход O", resumed.stdout)
                self.assertNotIn("Ошибка:", resumed.stdout)
                self.assertFalse(self.autosave.exists())
                filename = b32encode(b"a.json").decode() + ".json"
                self.assertTrue((self.folder / "saves" / filename).is_file())
        for args in (["--color"], ["-s", "4"], ["-s", "3"], ["-w", "4", "-s", "3"]):
            with self.subTest(args=args):
                invalid = run("", *args)
                self.assertEqual(invalid.returncode, 2)
                self.assertEqual(invalid.stdout, "")

    def test_computer_on_full_loaded_board_allows_commands(self):
        desk = Desk(3, 3)
        for coord in ("a1", "b1", "c1", "a2", "c2", "a3", "b3", "c3"):
            desk.move(coord)
        desk.save(self.autosave)
        text = self.play([], ["-2", "sq"], mode=("2", "2"))
        self.assertIn("Поле заполнено", text)
        loaded = Desk.load(self.autosave)
        self.assertEqual(loaded.memory[:-1], desk.memory[:-2])
        self.assertIn(loaded.memory[-1], [Move(2, 1, O), Move(2, 2, O)])
        self.assertEqual(NEXT_STONE[loaded.memory[-1].stone], X)

    def test_computer_sessions(self):
        for color, stone, commands in [
            ("1", X, ["a1", "=", "a1", "?", "m", "1", "q"]),
            ("2", O, ["=", "?", "m", "1", "q"]),
        ]:
            text = self.play(["-s", "3", "-w", "3"], commands, mode=("2", color))
            self.assertEqual(len(re.findall(rf"Компьютер: [A-C][1-3] {stone}", text)), 2)
            self.assertIn("Время хода: среднее", text)
            self.assertIn(computer_player.HELP, text)

    def test_color_in_computer_mode(self):
        with patch.object(colors, "cell_formatter", return_value=colors.format_cell):
            text = self.play(["-s", "3", "-w", "3", "--color"], ["q"], mode=("2", "2"))
        self.assertIn("\033[37mO\033[0m", text)

    def test_palette_and_toggle_are_independent(self):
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
        self.assertEqual(text.count("Ошибка:"), 7)
        self.assertEqual(text.count("Последний ход H8 X. Ход O >"), 9)

    def test_multi_undo_and_final_autosave_display(self):
        text = self.play(["-s", "3", "-w", "3"], ["a1", "c3", "-2", "sq"])
        final_board = "  A B C\n3 · · · 3\n2 · X · 2\n1 · · · 1\n  A B C\n"
        self.assertTrue(text.endswith("Последний ход B2 X. Ход O > \n" + final_board))
        self.assertEqual(Desk.load(self.autosave).memory, [Move(1, 1, X)])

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
        self.assertIn("Ошибка автосохранения", text)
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
                extended_game.main(args)
            self.assertEqual(error.exception.code, 2)

    def test_standalone_without_colors_module(self):
        script = self.folder / "gomoku.py"
        shutil.copyfile(gomoku.__file__, script)
        session = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", str(script), "-s", "3", "-w", "3"],
            cwd=self.folder, input="a1 x\nc3 x\nq\n", capture_output=True,
            encoding="utf-8", timeout=10,
        )
        self.assertEqual(session.returncode, 0, session.stderr)
        self.assertIn("Победа A1 B2 C3", session.stdout)
        self.assertNotIn("настройки палитры", session.stdout)
        self.assertNotIn("\033", session.stdout)


if __name__ == "__main__":
    unittest.main()

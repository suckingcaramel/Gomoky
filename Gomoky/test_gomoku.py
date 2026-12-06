import unittest

from gomoku import CIRCLE, CROSS, Desk, winning_run_start


class GomokuTests(unittest.TestCase):
    def test_one_dimensional_lines(self):
        for width, cells, start in (
            (4, " X·XXXX·X", 3), (5, " X·XXXX·X", None),
            (5, "·XOOOOOX·", 2), (5, "····OOOOXXXXX", 8),
            (3, "······", None), (3, "XXOOXX", None), (4, "XX·XX", None),
            (3, "OOO·X", 0), (3, "X·XXX", 2), (4, "XXXXX", 0),
            (3, "", None), (5, "XXXX", None), (4, "X·XXXX·X", 2), (5, "X·XXXX·X", None),
        ):
            with self.subTest(width=width, cells=cells):
                self.assertEqual(winning_run_start(cells, width), start)

    def test_one_move(self):
        # Исходные ходы и проверяемый ход во всех примерах сделаны указанным камнем.
        for size, width, opening, coord, stone, expected in (
            (5, 4, "A1;B1;D1", "C1", CIRCLE, "Победа A1 B1 C1 D1"),
            (5, 4, "E2;E3;E4", "E5", CROSS, "Победа E2 E3 E4 E5"),
            (5, 4, "B2;D4", "E5", CROSS, "Победа B2 C3 D4 E5"),
            (5, 4, "D2;B4", "A5", CROSS, "Победа D2 C3 B4 A5"),
            (5, 4, "D2;D3;E3", "E4", CIRCLE, None),
            (5, 4, "A1;B1;D1;E1", "C1", CROSS, "Победа A1 B1 C1 D1"),
            (3, 3, "A1", "C3", CROSS, "Победа A1 B2 C3"),
            (7, 5, "A1;B1;C1;E1", "D1", CIRCLE, "Победа A1 B1 C1 D1 E1"),
        ):
            with self.subTest(size=size, width=width, opening=opening, coord=coord, stone=stone):
                desk = Desk(size, width)
                for cell in opening.split(";"):
                    desk.move(cell, stone)
                self.assertEqual(desk.messages, [])
                desk.move(coord, stone)
                self.assertEqual(desk.messages, [expected] if expected else [])


if __name__ == "__main__":
    unittest.main()

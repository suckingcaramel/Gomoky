import json
import re
from pathlib import Path
from string import ascii_uppercase
from typing import NamedTuple


EMPTY = "·"
CROSS = "X"
CIRCLE = "O"
NEXT_STONE = {CROSS: CIRCLE, CIRCLE: CROSS}
MIN_SIZE, DEFAULT_SIZE, MAX_SIZE = 3, 15, 25
MIN_WIDTH, DEFAULT_WIDTH, MAX_WIDTH = 3, 5, 5
SIZES = range(MIN_SIZE, MAX_SIZE + 1, 2)
WIDTHS = range(MIN_WIDTH, MAX_WIDTH + 1)
COLUMNS = ascii_uppercase[:MAX_SIZE]
DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))
SAVE_DIR = Path(__file__).resolve().parent / "saves"
AUTOSAVE = SAVE_DIR.parent / "autosave.json"
SIZE_HELP = f"нечётный размер поля от {MIN_SIZE} до {MAX_SIZE} (по умолчанию {DEFAULT_SIZE})"
WIDTH_HELP = f"длина цепочки от {MIN_WIDTH} до {MAX_WIDTH} (по умолчанию {DEFAULT_WIDTH})"
HELP = f"""Гомоку. Соберите нужное число одинаковых камней в одну прямую.
b2       поставить очередной камень
b2 x     поставить указанный камень ({CROSS} или {CIRCLE})
- / -N   отменить один или N ходов. Центральный {CROSS} остаётся на поле
=        начать новую игру
s имя    сохранить игру
l имя    загрузить игру
l        показать имена сохранений
?        показать справку
q / sq   выйти / сохранить для следующего запуска и выйти"""
FULL_BOARD = "Поле заполнено. Введите - для отмены или = для новой игры."
SAVE_ERRORS = (ValueError, KeyError, TypeError, RecursionError, OSError)


class Move(NamedTuple):
    row: int
    col: int
    stone: str

    @staticmethod
    def from_json(record):
        row, col, stone = record
        if type(row) is not int or type(col) is not int or stone not in NEXT_STONE:
            raise ValueError("Неверные координаты или камень в истории.")
        return Move(row, col, stone)


def winning_run_start(cells, width):
    """Индекс начала первой непрерывной серии из width камней одного цвета."""
    previous, length = EMPTY, 0
    for index, cell in enumerate(cells):
        length = length + 1 if cell == previous else 1
        if cell in NEXT_STONE and length == width:
            return index - width + 1
        previous = cell
    return None


def validate_rules(size, width):
    if type(size) is not int or size not in SIZES:
        raise ValueError(f"Требуется {SIZE_HELP}.")
    if type(width) is not int or width not in WIDTHS:
        raise ValueError(f"Требуется {WIDTH_HELP}.")
    if width > size:
        raise ValueError("Длина цепочки не может превышать размер поля.")


class Desk:
    def __init__(self, size=DEFAULT_SIZE, width=DEFAULT_WIDTH):
        validate_rules(size, width)
        self.S, self.W = size, width
        self.margin = len(str(size))
        self.header = " " * (self.margin + 1) + " ".join(COLUMNS[:size])
        self.start()

    def start(self):
        self.field = [[EMPTY] * self.S for _ in range(self.S)]
        center = self.S // 2
        self.field[center][center] = CROSS
        self.memory = [Move(center, center, CROSS)]
        self.messages = []

    def to_internal_coordinates(self, coord):
        if not re.fullmatch(r"[a-zA-Z][1-9][0-9]*", coord):
            raise ValueError("Введите координаты в формате B2.")
        col = COLUMNS.find(coord[0].upper())
        row = int(coord[1:]) - 1
        if not self.inside(row, col):
            raise ValueError("Клетка за пределами поля.")
        return row, col

    @staticmethod
    def to_player_coordinates(row, col):
        return f"{COLUMNS[col]}{row + 1}"

    def inside(self, row, col):
        return 0 <= row < self.S and 0 <= col < self.S

    def show(self):
        print(self.header)
        print(*(f"{n:>{self.margin}} {' '.join(self.field[n - 1])} {n}"
                for n in range(self.S, 0, -1)), sep="\n")
        print(self.header)

    def move(self, coord, stone=None):
        row, col = self.to_internal_coordinates(coord)
        stone = NEXT_STONE[self.memory[-1].stone] if stone is None else stone.upper()
        if stone not in NEXT_STONE:
            raise ValueError(f"Камень должен быть {CROSS} или {CIRCLE}.")
        if self.field[row][col] != EMPTY:
            raise ValueError("Клетка уже занята.")
        self.field[row][col] = stone
        self.memory.append(Move(row, col, stone))
        self.report_win(self.find_win_line(self.memory[-1]))

    def undo(self, count=1):
        if count < 1:
            raise ValueError("Укажите положительное число ходов.")
        for _ in range(min(count, len(self.memory) - 1)):
            row, col, _ = self.memory.pop()
            self.field[row][col] = EMPTY

    def find_win_line(self, last=None):
        """С последним ходом проверяем только четыре прямые через него, иначе — от краёв поля."""
        for dr, dc in DIRECTIONS:
            if last is None:
                starts = ((r, c) for r in range(self.S) for c in range(self.S)
                          if not self.inside(r - dr, c - dc))
            else:
                r, c, stone = last
                # Ищем начало отрезка длины W, который может включать новый камень.
                for _ in range(self.W - 1):
                    if not self.inside(r - dr, c - dc) or self.field[r - dr][c - dc] != stone:
                        break
                    r, c = r - dr, c - dc
                starts = [(r, c)]
            for row, col in starts:
                length = self.S if last is None else self.W
                cells = (self.field[row + i * dr][col + i * dc] for i in range(length)
                         if self.inside(row + i * dr, col + i * dc))
                start = winning_run_start(cells, self.W)
                if start is not None:
                    stone = self.field[row + start * dr][col + start * dc]
                    return [Move(row + i * dr, col + i * dc, stone)
                            for i in range(start, start + self.W)]
        return []

    def report_win(self, line):
        if line:
            coords = " ".join(self.to_player_coordinates(m.row, m.col) for m in line)
            self.messages.append(f"Победа {coords}")

    def save(self, path):
        path.write_text(json.dumps(dict(S=self.S, W=self.W, field=self.field, memory=self.memory,
                                        next_stone=NEXT_STONE[self.memory[-1].stone]),
                                   ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def load(path=None, *, size=DEFAULT_SIZE, width=DEFAULT_WIDTH, restore=True):
        if path is None:
            try:
                if restore and AUTOSAVE.is_file():
                    return Desk.load(AUTOSAVE)
            except SAVE_ERRORS as error:
                print(f"Ошибка автосохранения: {error}")
            finally:
                AUTOSAVE.unlink(missing_ok=True)
            return Desk(size, width)

        data = json.loads(path.read_text(encoding="utf-8"))
        desk = Desk(data["S"], data["W"])
        field = data["field"]
        history = [Move.from_json(record) for record in data["memory"]]
        if len(field) != desk.S or any(not isinstance(row, list) or len(row) != desk.S for row in field):
            raise ValueError("Неверный размер сохранённого поля.")
        occupied = {Move(r, c, cell) for r, row in enumerate(field)
                    for c, cell in enumerate(row) if cell != EMPTY}
        if (history[:1] != desk.memory or len(history) != len(occupied) or set(history) != occupied
                or data["next_stone"] != NEXT_STONE[history[-1].stone]):
            raise ValueError("Поле, история и очередь в сохранении не согласованы.")
        desk.field, desk.memory = field, history
        desk.report_win(desk.find_win_line())
        return desk


def execute(desk, command):
    match command.split(maxsplit=1):
        case ["?"]:
            desk.messages.append(HELP)
        case ["="]:
            desk.start()
            desk.messages.append(HELP)
        case ["s" | "l" as action, name]:
            if Path(name).name != name:
                raise ValueError("Введите имя сохранения внутри папки saves.")
            path = SAVE_DIR / (name + ".json")
            if action == "l":
                return Desk.load(path)
            desk.save(path)
        case ["l"]:
            names = sorted(p.stem for p in SAVE_DIR.glob("*.json") if p.is_file())
            desk.messages.append("\n".join(names) or "Сохранений пока нет.")
        case [undo] if re.fullmatch(r"-[0-9]*", undo):
            desk.undo(int(undo[1:] or "1"))
        case ["-", count] if re.fullmatch(r"[0-9]+", count):
            desk.undo(int(count))
        case ["q" | "sq"]:
            if command == "sq":
                desk.save(AUTOSAVE)
            return None
        case [coord, *stone] if re.match(r"[a-zA-Z][0-9]", coord):
            desk.move(coord, *stone)
        case _:
            raise ValueError("Неизвестная команда. Введите ? для справки.")
    return desk


def main(size=DEFAULT_SIZE, width=DEFAULT_WIDTH, restore=True):
    SAVE_DIR.mkdir(exist_ok=True)
    desk = Desk.load(size=size, width=width, restore=restore)
    print(HELP)
    while desk:
        desk.show()
        for message in desk.messages:
            print(message)
        desk.messages.clear()
        if len(desk.memory) == desk.S ** 2:
            print(FULL_BOARD)
        row, col, stone = desk.memory[-1]
        try:
            command = input(f"Последний ход {desk.to_player_coordinates(row, col)} {stone}. "
                            f"Ход {NEXT_STONE[stone]} > ").strip()
        except EOFError:
            break
        try:
            updated = execute(desk, command)
            if updated is None:
                desk.show()
            desk = updated
        except SAVE_ERRORS as error:
            desk.messages.append(f"Ошибка: {error}")


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Консольная игра «Гомоку»")
    parser.add_argument("-s", type=int, default=DEFAULT_SIZE, help=SIZE_HELP)
    parser.add_argument("-w", type=int, default=DEFAULT_WIDTH, help=WIDTH_HELP)
    args = parser.parse_args()
    try:
        validate_rules(args.s, args.w)
    except ValueError as error:
        parser.error(str(error))
    main(args.s, args.w, restore=len(sys.argv) == 1)

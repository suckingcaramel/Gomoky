from random import Random
from time import perf_counter

from gomoku import DIRECTIONS, read_input


DEFENSE_FACTOR = 0.5
WIN_SCORE = 1_000_000
SCORES = {1: (1, 1), 2: (3, 10), 3: (20, 100), 4: (500, 10_000)}
GAP_FACTOR = 0.5
BENCHMARK_DENSITIES = (0.1, 0.4, 0.75)
BENCHMARK_REPEATS = 2
BENCHMARK_BUDGET = 1.0
TIME_LIMITS_MS = (50, 200, 1000)
HELP = """m        выбрать режим: 1 — вдвоём, 2 — против компьютера
         режим 2: среднее и максимальное время хода, затем цвет (1 — X, 2 — O)
         при медленном ходе: 1 — продолжить, 2 — вернуться к выбору
         расчёт на 1 ход: сначала победа, затем блок, затем оценка атаки и защиты
         компьютер ходит сам. -2 отменяет пару ходов, = сохраняет режим
         защита: DEFENSE_FACTOR в computer_player.py, от 0 до 1 (по умолчанию 0.5)"""


def get_possible_moves(field):
    return [(r, c) for r, row in enumerate(field) for c, cell in enumerate(row) if cell == 0]


def _side(field, width, row, col, dr, dc, stone):
    capacity = run = after_gap = 0
    size = len(field)
    for step in range(1, width):
        r, c = row + step * dr, col + step * dc
        if not (0 <= r < size and 0 <= c < size):
            break
        cell = field[r][c]
        if cell and cell != stone:
            break
        capacity += 1
        if cell == stone:
            if step == run + 1:
                run += 1
            elif step == run + after_gap + 2:
                after_gap += 1
    return capacity, run, after_gap


def evaluate_line(field, width, row, col, dr, dc, stone):
    left, before, left_gap = _side(field, width, row, col, -dr, -dc, stone)
    right, after, right_gap = _side(field, width, row, col, dr, dc, stone)
    length = before + 1 + after
    if length >= width:
        return True, WIN_SCORE
    if left + 1 + right < width:
        return False, 0
    both_open = left > before and right > after
    score = SCORES[length][both_open]
    extension = max(left_gap, right_gap)
    if extension:
        broken_length = min(width - 1, length + extension)
        score = max(score, GAP_FACTOR * SCORES[broken_length][1])
    return False, score


def evaluate_move(field, width, row, col, stone):
    won, total = False, 0
    for dr, dc in DIRECTIONS:
        win, score = evaluate_line(field, width, row, col, dr, dc, stone)
        won |= win
        total += score
    return won, total


def get_best_move(field, width, stone):
    if not 0 <= DEFENSE_FACTOR <= 1:
        raise ValueError("DEFENSE_FACTOR должен быть от 0 до 1.")
    moves = get_possible_moves(field)
    center = len(field) // 2

    def priority(move):
        row, col = move
        wins, attack = evaluate_move(field, width, row, col, stone)
        blocks, defense = evaluate_move(field, width, row, col, 3 - stone)
        score = attack * (1 - DEFENSE_FACTOR) + defense * DEFENSE_FACTOR
        distance = abs(row - center) + abs(col - center)
        return wins, blocks, score, -distance

    return max(moves, key=priority, default=None)


def benchmark(size, width):
    rng = Random(0)
    times = []
    started = perf_counter()
    for density in BENCHMARK_DENSITIES:
        field = [[0] * size for _ in range(size)]
        for i, index in enumerate(rng.sample(range(size * size), int(size * size * density))):
            field[index // size][index % size] = 1 + i % 2
        for _ in range(BENCHMARK_REPEATS):
            start = perf_counter()
            get_best_move(field, width, 1)
            times.append((perf_counter() - start) * 1000)
            if perf_counter() - started >= BENCHMARK_BUDGET:
                return sum(times) / len(times), max(times)
    return sum(times) / len(times), max(times)


def _choice(prompt):
    while True:
        answer = read_input(prompt)
        if answer in ("1", "2"):
            return answer
        print("Введите 1 или 2.")


def choose_mode(size, width):
    while _choice("Режим: 1 — вдвоём, 2 — против компьютера > ") == "2":
        if not 0 <= DEFENSE_FACTOR <= 1:
            print("Для игры с компьютером задайте DEFENSE_FACTOR от 0 до 1 в computer_player.py.")
            continue
        print(f"Проверка производительности: поле {size} × {size}, клеток {size * size}.")
        print("Глубина: 1 ход. Время: O(N), память: O(K). N — все клетки, K — свободные.")
        average, maximum = benchmark(size, width)
        fast, good, acceptable = TIME_LIMITS_MS
        level = ("отличная" if maximum <= fast else "хорошая" if maximum <= good else
                 "допустимая" if maximum <= acceptable else "низкая")
        print(f"Время хода: среднее {average:.2f} мс, максимум {maximum:.2f} мс. Оценка: {level}.")
        if maximum > acceptable:
            if _choice("Ход может занять больше секунды. 1 — продолжить, 2 — назад > ") == "2":
                continue
        return "X" if _choice("Компьютер: 1 — красные (X), 2 — белые (O) > ") == "1" else "O"
    return None

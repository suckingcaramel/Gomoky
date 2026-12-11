import os
import re
import sys


COLORS = {"·": 90, "X": 31, "O": 37}
HELP = """c        включить или выключить цвет (латинская c, затем Enter)
p        показать настройки палитры. Пример: p X #FF8800 или p . серый
         для цветного старта: python gomoku.py --color"""
STANDARD = {
    "чёрный": (30, (0, 0, 0)), "красный": (31, (205, 0, 0)),
    "зелёный": (32, (0, 205, 0)), "жёлтый": (33, (205, 205, 0)),
    "синий": (34, (0, 0, 238)), "фиолетовый": (35, (205, 0, 205)),
    "голубой": (36, (0, 205, 205)), "белый": (37, (229, 229, 229)),
    "серый": (90, (127, 127, 127)),
}
PALETTE_HELP = ("Введите p X #FF8800, p O синий или p . серый. Точка означает пустую клетку.\n"
                "Доступные цвета: " + ", ".join(STANDARD) + ".")


def set_color(palette, target, value):
    target = "·" if target == "." else target.upper()
    if target not in COLORS:
        raise ValueError("Выберите X, O или точку для пустой клетки.")
    if value.lower() in STANDARD:
        code = STANDARD[value.lower()][0]
    elif re.fullmatch(r"#[a-fA-F0-9]{6}", value):
        rgb = tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
        if os.name == "nt" or os.getenv("COLORTERM", "").lower() in ("truecolor", "24bit"):
            code = "38;2;" + ";".join(map(str, rgb))
        else:
            code, _ = min(STANDARD.values(), key=lambda item: sum(
                (a - b) ** 2 for a, b in zip(rgb, item[1])))
    else:
        raise ValueError(PALETTE_HELP)
    palette[target] = code


def format_cell(symbol, palette=COLORS):
    return f"\033[{palette[symbol]}m{symbol}\033[0m"


def color_command(words, palette, formatter):
    if words[0].lower() == "p":
        if len(words) == 1:
            print(PALETTE_HELP)
        elif len(words) == 3:
            set_color(palette, *words[1:])
            print("Цвет выбран. Команда c переключает цветной режим.")
        else:
            raise ValueError(PALETTE_HELP)
        return formatter
    if len(words) != 1:
        raise ValueError("Для переключения цвета введите c.")
    if formatter is not str:
        print("Цвет выключен.")
        return str
    formatter = cell_formatter(palette)
    print("Цвет включён." if formatter is not str else "Цветной вывод недоступен в этом терминале.")
    return formatter


def cell_formatter(palette=COLORS):
    if not sys.stdout.isatty() or os.environ.get("TERM") == "dumb" or "NO_COLOR" in os.environ:
        return str
    if os.name == "nt":
        from ctypes import byref, c_ulong, windll
        from ctypes.wintypes import HANDLE
        from msvcrt import get_osfhandle

        try:
            handle = HANDLE(get_osfhandle(sys.stdout.fileno()))
        except (OSError, ValueError):
            return str
        mode = c_ulong()
        kernel = windll.kernel32
        if not kernel.GetConsoleMode(handle, byref(mode)):
            return str
        if not kernel.SetConsoleMode(handle, mode.value | 4):
            return str
    else:
        try:
            import curses
        except ImportError:
            return str
        try:
            curses.setupterm(fd=sys.stdout.fileno())
            if curses.tigetnum("colors") < 8:
                return str
        except (curses.error, OSError, ValueError):
            return str
    return lambda symbol: format_cell(symbol, palette)

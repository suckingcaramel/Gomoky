import argparse
import sys

import gomoku
from extras import colors, computer_player


HELP = "\n".join((gomoku.HELP, colors.HELP, computer_player.HELP))


def show_board(desk, formatter):
    if formatter is str:
        desk.show()
        return
    print(desk.HEADER)
    for n in range(desk.S, 0, -1):
        line = " ".join(formatter(cell) for cell in desk.field[n - 1])
        print(f"{n:>{desk.MARGIN}} {line} {n}")
    print(desk.HEADER)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description="Гомоку с компьютерным соперником")
    parser.add_argument("-s", type=gomoku.parse_size, default=gomoku.DEFAULT_SIZE, help=gomoku.SIZE_HELP)
    parser.add_argument("-w", default=gomoku.DEFAULT_WIDTH, help=gomoku.WIDTH_HELP)
    parser.add_argument("--color", action="store_true", help="включить цвет камней")
    args = parser.parse_args(argv)
    try:
        width = gomoku.parse_width(args.w, args.s)
    except ValueError as error:
        parser.error(str(error))
    gomoku.SAVE_DIR.mkdir(exist_ok=True)
    desk = gomoku.Desk.load(size=args.s, width=width, restore=all(arg == "--color" for arg in argv))
    palette = colors.COLORS.copy()
    formatter = colors.cell_formatter(palette) if args.color else str
    print(HELP)
    try:
        computer = computer_player.choose_mode(desk.S, desk.W)
        while desk:
            show_board(desk, formatter)
            for message in desk.messages:
                print(message)
            desk.messages.clear()
            row, col, stone = desk.memory[-1]
            next_stone = gomoku.NEXT_STONE[stone]
            if computer == next_stone and len(desk.memory) < desk.S ** 2:
                position = computer_player.get_best_move(desk.field, desk.W, computer)
                coord = desk.to_player_coordinates(*position)
                desk.move(coord)
                print(f"Компьютер: {coord} {computer}")
                continue
            command = input(f"Последний ход {desk.to_player_coordinates(row, col)} {stone}. "
                            f"Ход {next_stone} > ").strip()
            words = command.split()
            try:
                if command.lower() == "m":
                    computer = computer_player.choose_mode(desk.S, desk.W)
                elif words and words[0].lower() in ("c", "p"):
                    formatter = colors.color_command(words, palette, formatter)
                else:
                    updated = gomoku.execute(desk, command)
                    if updated is None:
                        show_board(desk, formatter)
                    elif command in ("?", "="):
                        updated.messages[-1] = HELP
                    desk = updated
            except Exception as error:
                desk.messages.append(f"Ошибка: {error}")
    except EOFError:
        return


if __name__ == "__main__":
    main()

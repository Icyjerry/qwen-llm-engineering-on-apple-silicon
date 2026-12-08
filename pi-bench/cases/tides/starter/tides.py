"""Board and rendering for the Tide Cartographer puzzle."""


def start_position(rows):
    for y, row in enumerate(rows):
        if "S" in row:
            return (row.index("S"), y)
    raise ValueError("missing start")


def render(rows, position):
    view = [list(row) for row in rows]
    x, y = position
    view[y][x] = "@"
    return "\n".join("".join(row) for row in view)

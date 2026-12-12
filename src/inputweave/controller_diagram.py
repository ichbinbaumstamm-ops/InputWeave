"""Scalable controller schematics with stable input IDs as canvas tags."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from tkinter import Canvas

WIDTH, HEIGHT = 620, 220
BODY = (
    167,
    47,
    219,
    44,
    401,
    44,
    453,
    47,
    484,
    67,
    521,
    144,
    522,
    168,
    511,
    183,
    488,
    186,
    466,
    173,
    425,
    148,
    195,
    148,
    154,
    173,
    132,
    186,
    109,
    183,
    98,
    168,
    99,
    144,
    136,
    67,
)


@dataclass(frozen=True)
class Control:
    x: int
    y: int
    label: str
    shape: str = "button"


def diagram_controls(
    family: str, steam_model: str | None, raw: bool, sources: Iterable[str]
) -> dict[str, Control]:
    """Place diagram controls. All inputs also remain available in the table."""
    ps = family == "PlayStation" and not raw
    steam = family == "Steam Controller" and not raw
    steam_2015 = steam and steam_model == "2015"
    steam_2026 = steam and steam_model == "2026"
    offset_sticks = family in ("Xbox", "Nintendo") and not raw
    dpad_x, dpad_y = (241, 115) if offset_sticks else (184, 99)
    if steam_2015:
        dpad_y = 87
    elif steam_2026:
        dpad_y = 84
    face_x, face_y = (378, 117) if steam_2015 else (436, 94)
    a, b, x, y = (
        ("✕", "○", "□", "△")
        if ps
        else ("B", "A", "Y", "X")
        if family == "Nintendo" and not raw
        else ("A", "B", "X", "Y")
    )
    positions = {
        "left_trigger": Control(184, 17, "L2" if ps else "LT", "bar"),
        "right_trigger": Control(436, 17, "R2" if ps else "RT", "bar"),
        "left_shoulder": Control(184, 39, "L1" if ps else "LB", "bar"),
        "right_shoulder": Control(436, 39, "R1" if ps else "RB", "bar"),
        "left_stick": Control(
            184 if offset_sticks else 241, 90 if offset_sticks else 119, "L3", "stick"
        ),
        "right_stick": Control(379, 96 if steam_2026 else 119, "R3", "stick"),
        "back": Control(227 if ps else 263, 65, "SHARE" if ps else "◀", "pill"),
        "start": Control(393 if ps else 357, 65, "OPTIONS" if ps else "▶", "pill"),
        "guide": Control(310, 120 if ps else 65, "PS" if ps else "●", "pill"),
        "dpad_up": Control(dpad_x, dpad_y - 19, "↑", "direction"),
        "dpad_down": Control(dpad_x, dpad_y + 19, "↓", "direction"),
        "dpad_left": Control(dpad_x - 19, dpad_y, "←", "direction"),
        "dpad_right": Control(dpad_x + 19, dpad_y, "→", "direction"),
        "south": Control(face_x, face_y + 23, a),
        "east": Control(face_x + 23, face_y, b),
        "west": Control(face_x - 23, face_y, x),
        "north": Control(face_x, face_y - 23, y),
    }
    if ps:
        positions["touchpad"] = Control(310, 83, "TOUCH", "pad")
    elif steam_2015:
        # SDL2 maps right-pad motion onto right-stick axes, with no click.
        positions.pop("right_stick")
        positions["paddle_1"] = Control(473, 153, "R GRIP", "pill")
        positions["paddle_2"] = Control(147, 153, "L GRIP", "pill")
    elif steam_2026:
        positions["left_stick"] = Control(241, 96, "L3", "stick")
        positions.update(
            {
                "touchpad": Control(241, 135, "L PAD", "pad"),
                "button_16": Control(379, 135, "R PAD", "pad"),
                "back": Control(259, 65, "VIEW", "pill"),
                "start": Control(361, 65, "MENU", "pill"),
                "guide": Control(310, 65, "STEAM", "pill"),
                "misc_1": Control(310, 97, "…", "pill"),
                "paddle_1": Control(481, 139, "R4", "pill"),
                "paddle_2": Control(139, 139, "L4", "pill"),
                "paddle_3": Control(481, 162, "R5", "pill"),
                "paddle_4": Control(139, 162, "L5", "pill"),
            }
        )

    raw_ids = (
        "south",
        "east",
        "west",
        "north",
        "left_shoulder",
        "right_shoulder",
        "back",
        "start",
        "left_stick",
        "right_stick",
        "guide",
    )
    extra_labels = {
        "touchpad": "TOUCH",
        "misc_1": "＋",
        "button_18": "R3 T",
        "button_19": "L3 T",
        "button_20": "RG T",
        "button_21": "LG T",
        **{f"paddle_{number}": f"P{number}" for number in range(1, 5)},
    }
    controls = {}
    extra = 0
    for source in sources:
        if steam_2015 and source in ("touchpad", "misc_1", "paddle_3", "paddle_4"):
            continue
        control = positions.get(source)
        if control is None and source.startswith("button_"):
            index = int(source.removeprefix("button_"))
            if raw and index < len(raw_ids):
                button = positions[raw_ids[index]]
                control = Control(button.x, button.y, f"B{index}", button.shape)
            else:
                if not steam_2026 or source not in extra_labels:
                    extra_labels[source] = f"B{index}"
        if raw and source.startswith("hat_0_"):
            control = positions.get("dpad_" + source.removeprefix("hat_0_"))
        if control is None and source in extra_labels and extra < 10:
            control = Control(94 + extra * 48, 204, extra_labels[source], "pill")
            extra += 1
        if control is not None:
            controls[source] = control
    return controls


def draw_diagram(
    canvas: Canvas,
    controls: Mapping[str, Control],
    pressed: Mapping[str, bool],
    selected: str | None,
    macros: set[str],
    steam_model: str | None,
) -> None:
    width, height = canvas.winfo_width(), canvas.winfo_height()
    if width <= 1 or height <= 1:
        return
    canvas.delete("all")
    scale = min(width / WIDTH, height / HEIGHT)
    offset_x = (width - WIDTH * scale) / 2
    offset_y = (height - HEIGHT * scale) / 2

    def point(x, y):
        return offset_x + x * scale, offset_y + y * scale

    canvas.create_polygon(
        [point(x, y) for x, y in zip(BODY[::2], BODY[1::2], strict=True)],
        smooth=True,
        fill="#1e2c42",
        outline="#516680",
        width=2,
    )
    if steam_model == "2015":
        canvas.create_oval(
            *point(152, 55), *point(216, 119), fill="#1a2435", outline="#516680"
        )
        canvas.create_oval(
            *point(406, 51), *point(470, 115), fill="#1a2435", outline="#516680"
        )
    sizes = {
        "button": (11, 11),
        "direction": (8, 8),
        "stick": (18, 18),
        "bar": (32, 9),
        "pill": (21, 9),
        "pad": (34, 15),
    }
    for source, control in controls.items():
        x, y = control.x, control.y
        rx, ry = sizes[control.shape]
        active = pressed.get(source, False)
        chosen = source == selected
        tag = f"control:{source}"
        create = (
            canvas.create_oval
            if control.shape in ("button", "stick")
            else canvas.create_rectangle
        )
        create(
            *point(x - rx, y - ry),
            *point(x + rx, y + ry),
            fill="#36dbab" if active else "#15576c" if chosen else "#2b3d58",
            outline="#67f3d9" if active or chosen else "#607892",
            width=2 if chosen else 1,
            tags=(tag,),
        )
        canvas.create_text(
            *point(x, y),
            text=control.label,
            fill="#071d20" if active else "#f1f5f9",
            font=("Segoe UI", -max(8, round(12 * scale)), "bold"),
            tags=(tag,),
        )
        if source in macros:
            canvas.create_oval(
                *point(x + rx - 5, y - ry),
                *point(x + rx, y - ry + 5),
                fill="#ffc863",
                outline="",
                tags=(tag,),
            )

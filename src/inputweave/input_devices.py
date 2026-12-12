"""SDL gamepad discovery and generic joystick input access."""

from __future__ import annotations

import logging
import statistics
import time
from dataclasses import asdict, dataclass

from .controls import (
    STANDARD_BUTTONS,
    clamp_signed_unit,
    clamp_unit,
    default_raw_mapping,
)
from .localization import control_label, target_label, translate

LOGGER = logging.getLogger("InputWeave")


@dataclass(frozen=True)
class InputDevice:
    index: int
    name: str
    family: str
    kind: str
    guid: str
    axes: int
    buttons: int
    hats: int

    @property
    def has_steam_2026_layout(self) -> bool:
        # A Steam Input proxy can share the physical device name or VID/PID.
        return (
            self.kind == "standard"
            and self.buttons >= 22
            and steam_controller_model(self.name, self.guid) == "2026"
        )

    @property
    def mapping_key(self) -> str:
        model = steam_controller_model(self.name, self.guid)
        if self.kind == "standard" and model:
            return f"Steam Controller {model}:standard"
        return (
            self.guid if self.kind == "raw" and self.guid else f"{self.family}:standard"
        )

    @property
    def display_name(self) -> str:
        support = "SDL standard" if self.kind == "standard" else "generisch · Rohdaten"
        return f"{self.family} · {self.name} · {support}"

    def to_payload(self) -> dict[str, object]:
        return asdict(self) | {
            "mapping_key": self.mapping_key,
            "display_name": self.display_name,
        }


def steam_controller_model(name: str, guid: str) -> str | None:
    """Identify physical Valve controller generations from SDL's VID/PID."""
    if guid[8:12].casefold() == "de28":
        product = guid[16:20].casefold()
        if product in ("0111", "0211", "0511", "0611", "4211"):
            return "2015"
        if product in ("0213", "0313", "0413", "0513"):
            return "2026"
        # A Steam Virtual Gamepad or Steam Deck has a different layout.
        return None
    normalized_name = name.casefold()
    if "steam controller" in normalized_name and "2026" in normalized_name:
        return "2026"
    return None


def _controller_family(name: str, is_standard: bool, guid: str = "") -> str:
    normalized = name.casefold()
    if any(
        term in normalized
        for term in (
            "playstation",
            "dualshock",
            "dualsense",
            "sony",
            "ps4",
            "ps5",
        )
    ):
        return "PlayStation"
    if "nintendo" in normalized or "switch" in normalized or "joy-con" in normalized:
        return "Nintendo"
    if steam_controller_model(name, guid) is not None or (
        "steam controller" in normalized and "xbox" not in normalized
    ):
        return "Steam Controller"
    if "xbox" in normalized or "xinput" in normalized:
        return "Xbox"
    # Bluetooth DualShock devices commonly report only "Wireless Controller".
    # SDL's GUID contains the USB vendor ID in bytes 4..5 on Windows; using it
    # keeps USB and Bluetooth Sony/Microsoft/Nintendo devices in the same family.
    try:
        vendor_id = int.from_bytes(bytes.fromhex(guid[8:12]), "little")
    except (ValueError, TypeError):
        vendor_id = None
    if vendor_id == 0x054C:
        return "PlayStation"
    if vendor_id == 0x045E:
        return "Xbox"
    if vendor_id == 0x057E:
        return "Nintendo"
    return "Standard-Gamepad" if is_standard else "Generischer Controller"


def discover_devices(pygame, controller_api) -> list[InputDevice]:
    """Enumerate every SDL controller and joystick, not just named DS4 devices."""
    devices: list[InputDevice] = []
    for index in range(pygame.joystick.get_count()):
        joystick = None
        try:
            is_standard = bool(controller_api.is_controller(index))
            joystick = pygame.joystick.Joystick(index)
            name = joystick.get_name() or f"Controller {index + 1}"
            guid = joystick.get_guid() or ""
            device = InputDevice(
                index=index,
                name=name,
                family=_controller_family(name, is_standard, guid),
                kind="standard" if is_standard else "raw",
                guid=guid,
                axes=joystick.get_numaxes(),
                buttons=joystick.get_numbuttons(),
                hats=joystick.get_numhats(),
            )
            devices.append(device)
        except Exception:
            # A device can disappear while SDL is enumerating it.
            LOGGER.debug(
                "Controller disappeared while SDL was enumerating it", exc_info=True
            )
            continue
        finally:
            if joystick is not None:
                try:
                    joystick.quit()
                except Exception:
                    LOGGER.debug(
                        "Could not close an SDL joystick during discovery",
                        exc_info=True,
                    )
    return devices


def button_controls(
    device: InputDevice, language: str = "de"
) -> list[tuple[str, str, int | None]]:
    """Return stable control IDs, readable labels, and SDL button IDs if mapped."""
    if device.kind == "standard":
        controls = [
            (
                source_id,
                control_label(source_id, language, device.family),
                pygame_button,
            )
            for source_id, _label, pygame_button in STANDARD_BUTTONS
        ]
        if not device.has_steam_2026_layout:
            return controls
        return [
            (source, STEAM_2026_BUTTON_LABELS.get(source, label), button)
            for source, label, button in controls
        ] + [(source, label, None) for source, label in STEAM_EXTRA_BUTTONS.items()]
    suggested_mapping = default_raw_mapping(device.buttons, device.hats)
    output_mode = "virtual_ds4" if device.family == "PlayStation" else "xbox"
    controls = []
    for index in range(device.buttons):
        source_id = f"button_{index}"
        label = control_label(source_id, language)
        suggested_target = suggested_mapping.get(source_id)
        if suggested_target is not None:
            label = (
                f"{label} · {translate('Vorgeschlagene Belegung', language)}: "
                f"{target_label(suggested_target, output_mode, language)}"
            )
        controls.append((source_id, label, index))
    for hat_index in range(device.hats):
        controls.extend(
            (
                (
                    f"hat_{hat_index}_up",
                    control_label(f"hat_{hat_index}_up", language),
                    None,
                ),
                (
                    f"hat_{hat_index}_down",
                    control_label(f"hat_{hat_index}_down", language),
                    None,
                ),
                (
                    f"hat_{hat_index}_left",
                    control_label(f"hat_{hat_index}_left", language),
                    None,
                ),
                (
                    f"hat_{hat_index}_right",
                    control_label(f"hat_{hat_index}_right", language),
                    None,
                ),
            )
        )
    return controls


def inferred_button_mapping(device: InputDevice) -> dict[str, str]:
    """Return the conventional face/shoulder order for an unmapped raw device."""
    return default_raw_mapping(device.buttons, device.hats)


RAW_AXIS_CONTROLS = (
    ("left_x", "Linker Stick · X", 0),
    ("left_y", "Linker Stick · Y", 1),
    ("right_x", "Rechter Stick · X", 2),
    ("right_y", "Rechter Stick · Y", 3),
    ("left_trigger", "Linker Trigger", 4),
    ("right_trigger", "Rechter Trigger", 5),
)
STANDARD_AXIS_CONSTANTS = (
    "CONTROLLER_AXIS_LEFTX",
    "CONTROLLER_AXIS_LEFTY",
    "CONTROLLER_AXIS_RIGHTX",
    "CONTROLLER_AXIS_RIGHTY",
    "CONTROLLER_AXIS_TRIGGERLEFT",
    "CONTROLLER_AXIS_TRIGGERRIGHT",
)
STICK_AXIS_CONTROLS = RAW_AXIS_CONTROLS[:4]

# SDL3 3.4.22 Triton raw button indices. Left pad click is already exposed
# as SDL's standard touchpad button, so only add the right pad and touch sensors.
STEAM_EXTRA_BUTTONS = {
    "button_16": "R Pad · Click",
    "button_18": "R3 · Touch",
    "button_19": "L3 · Touch",
    "button_20": "R Grip · Touch",
    "button_21": "L Grip · Touch",
}
STEAM_2026_BUTTON_LABELS = {
    "misc_1": "Quick Access · …",
    "paddle_1": "R4",
    "paddle_2": "L4",
    "paddle_3": "R5",
    "paddle_4": "L5",
    "touchpad": "L Pad · Click",
    "guide": "Steam",
    "back": "View",
    "start": "Menu",
}


def inferred_axis_mapping(device: InputDevice) -> dict[str, int | None]:
    # Standard SDL slots are semantic, even if raw HID axes are sparse or
    # follow a different ordering. Trigger normalization stays in SDL.
    axis_count = (
        len(STANDARD_AXIS_CONSTANTS) if device.kind == "standard" else device.axes
    )
    return {
        control_id: default_index if default_index < axis_count else None
        for control_id, _label, default_index in RAW_AXIS_CONTROLS
    }


def normalized_axis_mapping(value, device: InputDevice) -> dict[str, int | None]:
    mapping = inferred_axis_mapping(device)
    if not isinstance(value, dict):
        return mapping
    standard = device.kind == "standard"
    controls = STICK_AXIS_CONTROLS if standard else RAW_AXIS_CONTROLS
    for control_id, _label, _default_index in controls:
        if control_id not in value:
            continue
        candidate = value.get(control_id)
        if candidate is None:
            mapping[control_id] = None
        elif (
            isinstance(candidate, int)
            and not isinstance(candidate, bool)
            and 0 <= candidate < (len(STICK_AXIS_CONTROLS) if standard else device.axes)
        ):
            mapping[control_id] = candidate
    return mapping


def normalized_axis_inversions(value) -> dict[str, bool]:
    return {
        f"{source}_inverted": isinstance(value, dict)
        and value.get(f"{source}_inverted") is True
        for source, _label, _index in STICK_AXIS_CONTROLS
    }


def axis_configuration(value, device: InputDevice) -> dict[str, int | bool | None]:
    return normalized_axis_mapping(value, device) | normalized_axis_inversions(value)


class ControllerReader:
    """Reads a standardized SDL gamepad or a generic SDL joystick."""

    def __init__(self, pygame, controller_api, device: InputDevice, axis_mapping=None):
        self.pygame = pygame
        self.device = device
        self.controller = None
        self.raw_joystick = None
        if device.kind == "standard":
            self.controller = controller_api.Controller(device.index)
            self.joystick = None
            # SDL's standardized gamepad API omits vendor-specific controls on
            # some mappings (notably the DualShock touchpad click). Keep a
            # joystick handle alongside it so callers can inspect raw buttons.
            self.raw_joystick = pygame.joystick.Joystick(device.index)
        else:
            self.joystick = pygame.joystick.Joystick(device.index)
            self.controller = None
        if self.controller is not None and device.family == "PlayStation":
            get_mapping = getattr(self.controller, "get_mapping", None)
            semantic_buttons = get_mapping() if get_mapping else {}
        else:
            semantic_buttons = {}
        self.ps_share_fallback = "back" not in semantic_buttons
        self.ps_touchpad_fallback = "touchpad" not in semantic_buttons
        self.trigger_rest: list[float | None] = [None, None]
        self.trigger_samples: list[list[float]] = [[], []]
        self.axis_mapping = axis_configuration(axis_mapping, device)
        self.has_steam_2026_layout = device.has_steam_2026_layout
        self._last_attachment_check = 0.0
        self._is_attached = True
        raw_source = self.joystick if self.joystick is not None else self.raw_joystick
        self._instance_id = (
            raw_source.get_instance_id() if raw_source is not None else None
        )

    def set_axis_mapping(self, value) -> bool:
        updated = axis_configuration(value, self.device)
        if updated == self.axis_mapping:
            return False
        self.axis_mapping = updated
        self.trigger_rest = [None, None]
        self.trigger_samples = [[], []]
        return True

    def attached(self) -> bool:
        if self.controller is not None:
            return bool(self.controller.attached())
        if self.joystick is None:
            return False
        now = time.monotonic()
        if now - self._last_attachment_check >= 0.5:
            self._last_attachment_check = now
            try:
                self._is_attached = any(
                    self._probe_instance_id(index) == self._instance_id
                    for index in range(self.pygame.joystick.get_count())
                )
            except Exception:
                LOGGER.debug(
                    "Could not check whether the raw SDL joystick is still attached",
                    exc_info=True,
                )
                self._is_attached = False
        return self._is_attached

    def _probe_instance_id(self, index: int) -> int | None:
        probe = self.pygame.joystick.Joystick(index)
        try:
            return probe.get_instance_id()
        finally:
            probe.quit()

    def close(self) -> None:
        for source in (self.controller, self.joystick, self.raw_joystick):
            if source is not None:
                source.quit()
        self.controller = None
        self.joystick = None
        self.raw_joystick = None

    def _raw_trigger(self, trigger_index: int) -> float:
        if self.joystick is None:
            return 0.0
        mapped_axis = self.axis_mapping.get(
            "left_trigger" if trigger_index == 0 else "right_trigger"
        )
        if mapped_axis is None or mapped_axis >= self.device.axes:
            return 0.0
        value = clamp_signed_unit(self.joystick.get_axis(mapped_axis))
        samples = self.trigger_samples[trigger_index]
        if self.trigger_rest[trigger_index] is None:
            if len(samples) < 30:
                samples.append(value)
            if len(samples) >= 30:
                self.trigger_rest[trigger_index] = statistics.median(samples)
        rest = self.trigger_rest[trigger_index]
        if rest is None:
            rest = value
        if rest < -0.55:
            return clamp_unit((value + 1.0) / 2.0)
        if rest > 0.55:
            return clamp_unit((rest - value) / 2.0)
        return clamp_unit(value)

    def read_analog(self) -> dict[str, float]:
        def stick(control_id: str, positive_up: bool = False) -> float:
            index = self.axis_mapping[control_id]
            if index is None:
                return 0.0
            if self.controller is not None:
                constant = getattr(self.pygame, STANDARD_AXIS_CONSTANTS[index])
                value = self.controller.get_axis(constant) / 32768.0
            else:
                value = self.joystick.get_axis(index)
            flip = positive_up != self.axis_mapping[f"{control_id}_inverted"]
            return clamp_signed_unit(-value if flip else value)

        if self.controller is None and self.joystick is None:
            return dict.fromkeys(("lx", "ly", "rx", "ry", "lt", "rt"), 0.0)
        sticks = {
            "lx": stick("left_x"),
            "ly": stick("left_y", positive_up=True),
            "rx": stick("right_x"),
            "ry": stick("right_y", positive_up=True),
        }
        if self.controller is not None:
            c = self.pygame
            axis = self.controller.get_axis
            return sticks | {
                "lt": clamp_unit(axis(c.CONTROLLER_AXIS_TRIGGERLEFT) / 32768.0),
                "rt": clamp_unit(axis(c.CONTROLLER_AXIS_TRIGGERRIGHT) / 32768.0),
            }

        return sticks | {
            "lt": self._raw_trigger(0),
            "rt": self._raw_trigger(1),
        }

    def read_buttons(self) -> dict[str, bool]:
        if self.controller is not None:
            c = self.pygame
            pressed = {
                source_id: bool(
                    self.controller.get_button(
                        getattr(c, pygame_button)
                        if isinstance(pygame_button, str)
                        else pygame_button
                    )
                )
                for source_id, _label, pygame_button in STANDARD_BUTTONS
            }
            if self.raw_joystick is not None:
                raw_pressed = {
                    f"button_{index}": bool(self.raw_joystick.get_button(index))
                    for index in range(self.device.buttons)
                }
                if self.has_steam_2026_layout:
                    # Preserve SDL's semantic controls and expose only raw
                    # inputs SDL2's game-controller API cannot represent.
                    # The pinned driver's BACK event is Menu and START is View.
                    pressed["back"], pressed["start"] = (
                        pressed["start"],
                        pressed["back"],
                    )
                    return pressed | {
                        source: raw_pressed[source] for source in STEAM_EXTRA_BUTTONS
                    }
                if self.device.family == "PlayStation":
                    # The standardized Share and Touchpad controls already
                    # consume these raw HID bits below. Do not also expose the
                    # same physical presses as button_4/button_15; doing so
                    # lets a single click emit the same virtual button twice.
                    share_pressed = (
                        raw_pressed.pop("button_4", False) and self.ps_share_fallback
                    )
                    touchpad_pressed = (
                        raw_pressed.pop("button_15", False)
                        and self.ps_touchpad_fallback
                    )
                else:
                    share_pressed = False
                    touchpad_pressed = False
                pressed.update(raw_pressed)
                if self.device.family == "PlayStation":
                    # SDL's Windows DualShock mapping may omit these logical
                    # controls, so merge the raw HID bits into each one.
                    pressed["back"] = pressed.get("back", False) or share_pressed
                    pressed["touchpad"] = (
                        pressed.get("touchpad", False) or touchpad_pressed
                    )
            return pressed

        joystick = self.joystick
        if joystick is None:
            return {}
        pressed = {
            f"button_{index}": bool(joystick.get_button(index))
            for index in range(self.device.buttons)
        }
        for hat_index in range(self.device.hats):
            hat_x, hat_y = joystick.get_hat(hat_index)
            pressed.update(
                {
                    f"hat_{hat_index}_up": hat_y > 0,
                    f"hat_{hat_index}_down": hat_y < 0,
                    f"hat_{hat_index}_left": hat_x < 0,
                    f"hat_{hat_index}_right": hat_x > 0,
                }
            )
        return pressed

import unittest

from inputweave.input_devices import (
    ControllerReader,
    InputDevice,
    button_controls,
    discover_devices,
    steam_controller_model,
)


class FakeJoystick:
    def __init__(
        self,
        name,
        guid,
        axes=6,
        buttons=14,
        hats=1,
        pressed_buttons=(),
        axis_values=None,
    ):
        self.name = name
        self.guid = guid
        self.axes = axes
        self.buttons = buttons
        self.hats = hats
        self.pressed_buttons = set(pressed_buttons)
        self.axis_values = axis_values or {}
        self.instance_id = 100
        self.closed = False

    def get_name(self):
        return self.name

    def get_guid(self):
        return self.guid

    def get_numaxes(self):
        return self.axes

    def get_numbuttons(self):
        return self.buttons

    def get_numhats(self):
        return self.hats

    def get_instance_id(self):
        return self.instance_id

    def get_button(self, index):
        return index in self.pressed_buttons

    def get_hat(self, _index):
        return (0, 0)

    def get_axis(self, index):
        return self.axis_values.get(index, 0.0)

    def quit(self):
        self.closed = True


class FakeJoystickApi:
    def __init__(self, devices):
        self.devices = devices

    def get_count(self):
        return len(self.devices)

    def Joystick(self, index):
        return self.devices[index]


class FakeControllerApi:
    def __init__(self, standardized_indices, controller=None):
        self.standardized_indices = set(standardized_indices)
        self.controller = controller or FakeController()

    def is_controller(self, index):
        return index in self.standardized_indices

    def Controller(self, _index):
        return self.controller


class FakeController:
    def __init__(self, axis_values=None, pressed_buttons=()):
        self.axis_values = axis_values or {}
        self.pressed_buttons = set(pressed_buttons)

    def get_button(self, index):
        return index in self.pressed_buttons

    def get_axis(self, index):
        return self.axis_values.get(index, 0)

    def attached(self):
        return True

    def quit(self):
        pass


class FakePygame:
    def __init__(self, devices):
        self.joystick = FakeJoystickApi(devices)

    def __getattr__(self, name):
        if name.startswith(("CONTROLLER_BUTTON_", "CONTROLLER_AXIS_")):
            return name
        raise AttributeError(name)


class InputDiscoveryTests(unittest.TestCase):
    def test_sdl_touchpad_mapping_takes_priority_over_unrelated_raw_buttons(self):
        stick = FakeJoystick("PS4 Controller", "", buttons=21, pressed_buttons={4, 15})
        pygame = FakePygame([stick])
        controller = FakeController(pressed_buttons={"CONTROLLER_BUTTON_A"})
        controller.get_mapping = lambda: {"back": "b6", "touchpad": "b11"}
        controller_api = FakeControllerApi([0], controller)
        device = discover_devices(pygame, controller_api)[0]
        pressed = ControllerReader(pygame, controller_api, device).read_buttons()
        self.assertTrue(pressed["south"])
        self.assertFalse(pressed["touchpad"])
        self.assertFalse(pressed["back"])

    def test_native_steam_controller_exposes_each_extra_button_once(self):
        stick = FakeJoystick(
            "Steam Controller",
            "05000000de2800000313000000010000",
            buttons=22,
            pressed_buttons={16, 17, 18, 19, 20, 21},
        )
        pygame = FakePygame([stick])
        controller_api = FakeControllerApi(
            [0],
            FakeController(
                pressed_buttons={20, 16, 17, 18, 19, "CONTROLLER_BUTTON_START"},
            ),
        )
        device = discover_devices(pygame, controller_api)[0]
        reader = ControllerReader(pygame, controller_api, device)
        labels = {source: label for source, label, _ in button_controls(device)}
        pressed = {source for source, state in reader.read_buttons().items() if state}

        self.assertEqual(labels["touchpad"], "L Pad · Click")
        self.assertEqual(labels["button_16"], "R Pad · Click")
        self.assertEqual(
            [labels[f"paddle_{n}"] for n in range(1, 5)], ["R4", "L4", "R5", "L5"]
        )
        self.assertEqual(
            pressed,
            {
                "back",
                "touchpad",
                "paddle_1",
                "paddle_2",
                "paddle_3",
                "paddle_4",
                "button_16",
                "button_18",
                "button_19",
                "button_20",
                "button_21",
            },
        )
        self.assertTrue(pressed <= labels.keys())

    def test_standard_axis_mapping_can_swap_invert_and_disable_axes(self):
        stick = FakeJoystick("Xbox Controller", "")
        pygame = FakePygame([stick])
        controller_api = FakeControllerApi(
            [0],
            FakeController(
                {
                    "CONTROLLER_AXIS_LEFTX": 16384,
                    "CONTROLLER_AXIS_LEFTY": 8192,
                    "CONTROLLER_AXIS_RIGHTX": -16384,
                    "CONTROLLER_AXIS_RIGHTY": 32767,
                    "CONTROLLER_AXIS_TRIGGERLEFT": 16384,
                }
            ),
        )
        device = discover_devices(pygame, controller_api)[0]
        mapping = {
            "left_x": 2,
            "left_x_inverted": True,
            "left_y": None,
            "right_x": 1,
            "right_y": 0,
            "right_y_inverted": True,
        }
        reader = ControllerReader(pygame, controller_api, device)

        self.assertTrue(reader.set_axis_mapping(mapping))
        self.assertFalse(reader.set_axis_mapping(mapping))
        self.assertEqual(
            reader.read_analog(),
            {
                "lx": 0.5,
                "ly": 0.0,
                "rx": 0.25,
                "ry": 0.5,
                "lt": 0.5,
                "rt": 0.0,
            },
        )
        self.assertTrue(reader.set_axis_mapping(None))
        self.assertEqual(reader.read_analog()["ly"], -0.25)

    def test_steam_controller_bluetooth_guid_distinguishes_hardware_and_virtual_pad(
        self,
    ):
        legacy = FakeJoystick("Wireless Controller", "05000000de2800000611000000010000")
        modern = FakeJoystick("Steam Controller", "05000000de2800000313000000010000")
        virtual = FakeJoystick(
            "Steam Virtual Gamepad", "03000000de280000ff11000000010000"
        )
        devices = discover_devices(
            FakePygame([legacy, modern, virtual]), FakeControllerApi([0, 1, 2])
        )

        self.assertEqual(
            [device.family for device in devices],
            ["Steam Controller", "Steam Controller", "Standard-Gamepad"],
        )
        self.assertEqual(steam_controller_model(legacy.name, legacy.guid), "2015")
        self.assertEqual(steam_controller_model(modern.name, modern.guid), "2026")
        self.assertIsNone(steam_controller_model(virtual.name, virtual.guid))

    def test_discovers_standard_wireless_and_generic_joysticks(self):
        # A DualShock 4 over Bluetooth often reports this generic Windows name.
        wireless_ps4 = FakeJoystick(
            "Wireless Controller", "030000004c050000c405000000010000"
        )
        generic = FakeJoystick(
            "USB HID Gamepad", "03000000000000000000000000000000", axes=4
        )
        devices = discover_devices(
            FakePygame([wireless_ps4, generic]), FakeControllerApi([0])
        )

        self.assertEqual(len(devices), 2)
        self.assertEqual(devices[0].family, "PlayStation")
        self.assertEqual(devices[0].kind, "standard")
        self.assertEqual(devices[0].mapping_key, "PlayStation:standard")
        self.assertEqual(devices[1].kind, "raw")
        self.assertEqual(devices[1].family, "Generischer Controller")
        self.assertTrue(wireless_ps4.closed)
        self.assertTrue(generic.closed)

    def test_standard_playstation_controls_label_touchpad_and_xbox_equivalents(self):
        device = InputDevice(
            index=0,
            name="Wireless Controller",
            family="PlayStation",
            kind="standard",
            guid="",
            axes=6,
            buttons=21,
            hats=0,
        )
        controls = {
            source_id: (label, button)
            for source_id, label, button in button_controls(device)
        }

        self.assertEqual(controls["touchpad"][1], 20)
        self.assertIn("Touchpad", controls["touchpad"][0])
        self.assertNotIn("button_4", controls)
        self.assertNotIn("button_15", controls)
        self.assertIn("✕", controls["south"][0])
        self.assertIn("Xbox A", controls["south"][0])

    def test_raw_playstation_buttons_show_symbolic_suggested_mapping(self):
        device = InputDevice(
            index=0,
            name="Wireless Controller",
            family="PlayStation",
            kind="raw",
            guid="",
            axes=6,
            buttons=14,
            hats=1,
        )
        controls = {
            source_id: label for source_id, label, _button in button_controls(device)
        }

        self.assertIn("raw 0", controls["button_0"])
        self.assertIn("PS Kreuz", controls["button_0"])
        self.assertIn("✕", controls["button_0"])

    def test_standard_playstation_reader_uses_raw_touchpad_button_fallback(self):
        joystick = FakeJoystick(
            "Wireless Controller",
            "030000004c050000c405000000010000",
            buttons=21,
            hats=0,
            pressed_buttons={15},
        )
        device = InputDevice(
            index=0,
            name="Wireless Controller",
            family="PlayStation",
            kind="standard",
            guid=joystick.guid,
            axes=6,
            buttons=21,
            hats=0,
        )
        reader = ControllerReader(
            FakePygame([joystick]), FakeControllerApi([0]), device
        )

        buttons = reader.read_buttons()

        self.assertTrue(buttons["touchpad"])
        self.assertNotIn("button_15", buttons)
        self.assertNotIn("button_4", buttons)

    def test_reader_clamps_invalid_axis_data_before_virtual_output(self):
        joystick = FakeJoystick(
            "Wireless Controller",
            "030000004c050000c405000000010000",
            axis_values={0: 2.0, 1: float("inf"), 2: float("nan"), 3: -2.0},
        )
        controller = FakeController(
            {
                "CONTROLLER_AXIS_LEFTX": 40000,
                "CONTROLLER_AXIS_LEFTY": float("inf"),
                "CONTROLLER_AXIS_RIGHTX": float("nan"),
                "CONTROLLER_AXIS_RIGHTY": -40000,
                "CONTROLLER_AXIS_TRIGGERLEFT": 50000,
                "CONTROLLER_AXIS_TRIGGERRIGHT": -1,
            }
        )
        device = InputDevice(
            index=0,
            name="Wireless Controller",
            family="PlayStation",
            kind="standard",
            guid=joystick.guid,
            axes=6,
            buttons=21,
            hats=0,
        )
        reader = ControllerReader(
            FakePygame([joystick]), FakeControllerApi([0], controller), device
        )

        self.assertEqual(
            reader.read_analog(),
            {"lx": 1.0, "ly": 0.0, "rx": 0.0, "ry": 1.0, "lt": 1.0, "rt": 0.0},
        )


if __name__ == "__main__":
    unittest.main()

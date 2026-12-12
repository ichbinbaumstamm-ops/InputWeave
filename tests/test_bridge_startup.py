import os
import queue
import sys
import threading
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from inputweave.bridge import BridgeWorker


class BridgeStartupTests(unittest.TestCase):
    def test_discovers_inputs_without_a_vigem_connection(self):
        events = queue.Queue()
        shutdown = threading.Event()
        commands = queue.Queue()
        worker = BridgeWorker(events, commands, shutdown)
        pygame = ModuleType("pygame")
        pygame.init = pygame.quit = lambda: None
        pygame.version = SimpleNamespace(ver="test")
        pygame.get_sdl_version = lambda: (2, 32, 72)
        pygame.joystick = SimpleNamespace(init=lambda: None)
        pygame.event = SimpleNamespace(pump=lambda: None)
        pygame._sdl2 = ModuleType("pygame._sdl2")
        controller = ModuleType("pygame._sdl2.controller")
        controller.init = controller.quit = lambda: None
        controller.get_count = lambda: 0
        pygame._sdl2.controller = controller
        modules = {
            "pygame": pygame,
            "pygame._sdl2": pygame._sdl2,
            "pygame._sdl2.controller": controller,
            "vgamepad": None,
        }

        def finish_scan(*_):
            shutdown.set()
            commands.put(("refresh", None))
            return []

        with (
            patch.dict(sys.modules, modules),
            patch.dict(os.environ, clear=False),
            patch("inputweave.bridge.discover_devices", side_effect=finish_scan),
        ):
            os.environ.pop("SDL_JOYSTICK_HIDAPI_STEAM", None)
            worker.run()
            self.assertEqual(os.environ["SDL_JOYSTICK_HIDAPI_STEAM"], "1")

        self.assertIn(("devices", []), list(events.queue))
        self.assertFalse(any(kind == "error" for kind, _ in events.queue))

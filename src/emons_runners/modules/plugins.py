"""Hook/plugin registry for extensibility."""

from __future__ import annotations

import importlib.util
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from emons_runners.core.log import log_debug, log_warn
from emons_runners.core.types import HookPoint


class PluginManager:
    """Load plugins and execute hooks."""

    def __init__(self, plugins_dir: Path) -> None:
        self.plugins_dir = plugins_dir
        self._hooks: dict[HookPoint, list[Callable[..., Any]]] = defaultdict(list)

    def register_hook(self, point: HookPoint, callback: Callable[..., Any]) -> None:
        """Register a callback for a hook point."""
        self._hooks[point].append(callback)
        log_debug(f"Registered hook: {callback.__name__} -> {point.value}")

    def load(self) -> int:
        """Load all .py plugin files from the plugins directory.

        Each plugin must define a ``register(plugin_manager)`` function.
        Returns the number of plugins loaded.
        """
        if not self.plugins_dir.is_dir():
            log_debug(f"No plugins directory found at {self.plugins_dir}")
            return 0

        count = 0
        for plugin_file in sorted(self.plugins_dir.glob("*.py")):
            try:
                spec = importlib.util.spec_from_file_location(
                    f"emons_runners_plugin_{plugin_file.stem}",
                    plugin_file,
                )
                if spec is None or spec.loader is None:
                    continue
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)  # type: ignore[union-attr]

                if hasattr(mod, "register"):
                    mod.register(self)
                    count += 1
                    log_debug(f"Loaded plugin: {plugin_file.name}")
                else:
                    log_warn(f"Plugin missing register() function: {plugin_file.name}")
            except Exception as exc:
                log_warn(f"Plugin error ({plugin_file.name}): {exc}")

        if count > 0:
            log_debug(f"Loaded {count} plugin(s)")
        return count

    def run_hooks(self, point: HookPoint, *args: Any, **kwargs: Any) -> None:
        """Execute all callbacks for a hook point."""
        for callback in self._hooks.get(point, []):
            try:
                log_debug(f"Executing hook: {callback.__name__}")
                callback(*args, **kwargs)
            except Exception as exc:
                log_warn(f"Hook {callback.__name__} failed: {exc} (continuing)")

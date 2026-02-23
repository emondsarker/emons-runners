"""Animated crab renderer — port of crab-tracker.py into Textual."""

from __future__ import annotations

import random

from textual.widgets import Static

from emons_runners.core.types import (
    CRAB_WIDTH,
    COLOR_NAMES,
    CPU_THRESHOLD,
    HEADER_LINES,
    SLEEP_FRAMES,
    WAITING_CRAB,
    CrabEntity,
    ProcessInfo,
    ProcessScanner,
)


class CrabCanvas(Static):
    """Animated canvas showing Claude instances as crabs.

    Call ``tick()`` from a ``set_interval`` timer (~10 FPS) and
    ``sync()`` from a slower timer (~3s) to refresh process list.
    """

    def __init__(self, **kwargs) -> None:
        super().__init__("", **kwargs)
        self.scanner = ProcessScanner()
        self.crabs: dict[int, CrabEntity] = {}
        self._next_color = 0
        self._active = 0
        self._idle = 0

    def _alloc_color(self) -> str:
        c = COLOR_NAMES[self._next_color % len(COLOR_NAMES)]
        self._next_color += 1
        return c

    def sync(self) -> None:
        """Refresh process list and update crabs."""
        results = self.scanner.scan()
        current: set[int] = set()

        for info in results:
            current.add(info.pid)
            is_active = info.cpu_pct > CPU_THRESHOLD

            if info.pid in self.crabs:
                self.crabs[info.pid].set_active(is_active, info.cpu_pct, info.cwd, info.branch)
            else:
                w = self.size.width or 80
                h = self.size.height or 24
                crab = CrabEntity(
                    pid=info.pid,
                    proc_type=info.type,
                    color=self._alloc_color(),
                    scr_w=w,
                    scr_h=h,
                )
                crab.set_active(is_active, info.cpu_pct, info.cwd, info.branch)
                self.crabs[info.pid] = crab

        # Remove dead crabs
        for pid in list(self.crabs):
            if pid not in current:
                del self.crabs[pid]

    def tick(self) -> None:
        """Advance animation one frame and re-render."""
        self._active = 0
        self._idle = 0

        for crab in self.crabs.values():
            crab.update()
            if crab.active:
                self._active += 1
            else:
                self._idle += 1

        # Update bounds
        w = self.size.width or 80
        h = self.size.height or 24
        for crab in self.crabs.values():
            crab.update_bounds(w, h)

        self._draw_frame()

    @property
    def stats(self) -> tuple[int, int, int]:
        """Return (total, active, idle) counts."""
        return len(self.crabs), self._active, self._idle

    def _draw_frame(self) -> None:
        """Render all crabs to a text buffer and update the widget."""
        w = self.size.width or 80
        h = self.size.height or 24

        # Build a character grid
        grid = [[" "] * w for _ in range(h)]

        if not self.crabs:
            # Waiting message with a static crab
            cy = max(0, h // 2 - 3)
            cx = max(0, (w - CRAB_WIDTH) // 2)
            for i, line in enumerate(WAITING_CRAB):
                row = cy + i
                if 0 <= row < h:
                    for j, ch in enumerate(line):
                        col = cx + j
                        if 0 <= col < w:
                            grid[row][col] = ch

            msg = "No Claude instances detected... waiting"
            msg_x = max(0, (w - len(msg)) // 2)
            msg_y = cy + len(WAITING_CRAB) + 1
            if 0 <= msg_y < h:
                for j, ch in enumerate(msg):
                    col = msg_x + j
                    if 0 <= col < w:
                        grid[msg_y][col] = ch
        else:
            for crab in self.crabs.values():
                lines = crab.get_lines()
                ix = int(round(crab.x))
                iy = int(round(crab.y))

                # Branch label above crab
                if crab.branch:
                    ball = f"( {crab.branch} )"
                    bx = ix + CRAB_WIDTH
                    by = iy
                    if 0 <= by < h:
                        for j, ch in enumerate(ball):
                            col = bx + j
                            if 0 <= col < w:
                                grid[by][col] = ch

                # Crab body
                for offset, line in enumerate(lines):
                    row = iy + offset
                    if 0 <= row < h:
                        for j, ch in enumerate(line):
                            col = ix + j
                            if 0 <= col < w:
                                grid[row][col] = ch

                # Labels below crab
                lbl = crab.label()
                lbl_y = iy + len(lines)
                if 0 <= lbl_y < h:
                    for j, ch in enumerate(lbl):
                        col = ix + j
                        if 0 <= col < w:
                            grid[lbl_y][col] = ch

                dir_lbl = crab.dir_label()
                dir_y = lbl_y + 1
                if 0 <= dir_y < h:
                    for j, ch in enumerate(dir_lbl):
                        col = ix + j
                        if 0 <= col < w:
                            grid[dir_y][col] = ch

        text = "\n".join("".join(row) for row in grid)
        self.update(text)

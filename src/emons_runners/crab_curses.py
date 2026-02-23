"""Standalone curses-based crab tracker — no Textual dependency."""

from __future__ import annotations

import curses
import time

from emons_runners.core.types import (
    CRAB_WIDTH,
    COLOR_NAMES,
    CPU_THRESHOLD,
    WAITING_CRAB,
    CrabEntity,
    ProcessScanner,
)

SCAN_INTERVAL = 3.0
FRAME_INTERVAL = 0.1

# Map color names to curses color pairs
_COLOR_MAP = {
    "red": 1,
    "green": 2,
    "yellow": 3,
    "blue": 4,
    "magenta": 5,
    "cyan": 6,
    "white": 7,
}


def _init_colors() -> None:
    """Initialize curses color pairs."""
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_RED, -1)
    curses.init_pair(2, curses.COLOR_GREEN, -1)
    curses.init_pair(3, curses.COLOR_YELLOW, -1)
    curses.init_pair(4, curses.COLOR_BLUE, -1)
    curses.init_pair(5, curses.COLOR_MAGENTA, -1)
    curses.init_pair(6, curses.COLOR_CYAN, -1)
    curses.init_pair(7, curses.COLOR_WHITE, -1)


def _safe_addstr(stdscr, y: int, x: int, text: str, attr: int = 0) -> None:
    """Write string to screen, silently ignoring out-of-bounds."""
    h, w = stdscr.getmaxyx()
    if y < 0 or y >= h or x >= w:
        return
    # Truncate if needed
    max_len = w - x
    if max_len <= 0:
        return
    try:
        stdscr.addstr(y, x, text[:max_len], attr)
    except curses.error:
        pass


def _draw_header(stdscr, total: int, active: int, idle: int) -> None:
    """Draw the header bar."""
    h, w = stdscr.getmaxyx()
    header = " EMON'S CRAB TRACKER "
    header_line = header.center(w)
    _safe_addstr(stdscr, 0, 0, header_line, curses.A_BOLD | curses.A_REVERSE)

    stats = f" Instances: {total}  |  Active: {active}  |  Idle: {idle}  |  'q' quit "
    _safe_addstr(stdscr, 1, 0, stats.ljust(w), curses.color_pair(4))


def _draw_waiting(stdscr) -> None:
    """Draw the waiting crab when no instances detected."""
    h, w = stdscr.getmaxyx()
    cy = max(3, h // 2 - 3)
    cx = max(0, (w - CRAB_WIDTH) // 2)

    for i, line in enumerate(WAITING_CRAB):
        _safe_addstr(stdscr, cy + i, cx, line)

    msg = "No Claude instances detected... waiting"
    msg_x = max(0, (w - len(msg)) // 2)
    _safe_addstr(stdscr, cy + len(WAITING_CRAB) + 1, msg_x, msg, curses.A_DIM)


def _draw_crab(stdscr, crab: CrabEntity) -> None:
    """Draw a single crab on the screen."""
    h, w = stdscr.getmaxyx()
    pair = _COLOR_MAP.get(crab.color, 7)
    attr = curses.color_pair(pair)

    ix = int(round(crab.x))
    iy = int(round(crab.y))

    lines = crab.get_lines()

    # Branch label
    if crab.branch:
        ball = f"( {crab.branch} )"
        bx = ix + CRAB_WIDTH
        _safe_addstr(stdscr, iy, bx, ball, curses.A_DIM)

    # Body
    for offset, line in enumerate(lines):
        _safe_addstr(stdscr, iy + offset, ix, line, attr | curses.A_BOLD)

    # Labels below
    lbl = crab.label()
    lbl_y = iy + len(lines)
    _safe_addstr(stdscr, lbl_y, ix, lbl, attr)

    dir_lbl = crab.dir_label()
    _safe_addstr(stdscr, lbl_y + 1, ix, dir_lbl, curses.A_DIM)


def _main(stdscr) -> None:
    """Main curses loop."""
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.timeout(int(FRAME_INTERVAL * 1000))
    _init_colors()

    scanner = ProcessScanner()
    crabs: dict[int, CrabEntity] = {}
    next_color = 0
    last_scan = 0.0

    while True:
        # Handle input
        try:
            ch = stdscr.getch()
        except curses.error:
            ch = -1

        if ch in (ord("q"), ord("Q"), 27):  # q, Q, Esc
            break

        now = time.monotonic()
        h, w = stdscr.getmaxyx()

        # Periodic scan
        if now - last_scan >= SCAN_INTERVAL:
            last_scan = now
            results = scanner.scan()
            current: set[int] = set()

            for info in results:
                current.add(info.pid)
                is_active = info.cpu_pct > CPU_THRESHOLD

                if info.pid in crabs:
                    crabs[info.pid].set_active(is_active, info.cpu_pct, info.cwd, info.branch)
                else:
                    color = COLOR_NAMES[next_color % len(COLOR_NAMES)]
                    next_color += 1
                    crab = CrabEntity(
                        pid=info.pid,
                        proc_type=info.type,
                        color=color,
                        scr_w=w,
                        scr_h=h,
                    )
                    crab.set_active(is_active, info.cpu_pct, info.cwd, info.branch)
                    crabs[info.pid] = crab

            # Remove dead
            for pid in list(crabs):
                if pid not in current:
                    del crabs[pid]

        # Update animation
        active_count = 0
        idle_count = 0
        for crab in crabs.values():
            crab.update()
            crab.update_bounds(w, h)
            if crab.active:
                active_count += 1
            else:
                idle_count += 1

        # Draw
        stdscr.erase()
        _draw_header(stdscr, len(crabs), active_count, idle_count)

        if not crabs:
            _draw_waiting(stdscr)
        else:
            for crab in crabs.values():
                _draw_crab(stdscr, crab)

        stdscr.refresh()


def run_crab_tracker() -> None:
    """Entry point — wraps curses."""
    curses.wrapper(_main)

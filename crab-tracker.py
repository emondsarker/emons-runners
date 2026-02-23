#!/usr/bin/env python3
"""Emon's Crab Tracker — watch your Claude Code instances scuttle around the terminal."""

import curses
import math
import os
import random
import re
import time

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SCAN_INTERVAL = 3.0       # seconds between process list refreshes
FRAME_INTERVAL = 0.1      # 100ms per frame  ≈ 10 FPS
CPU_THRESHOLD = 1.0        # % CPU above which a crab is "active"

CRAB_WIDTH = 10            # max character width of a crab frame
HEADER_LINES = 3           # rows reserved at the top

COLOR_POOL = [
    curses.COLOR_RED,
    curses.COLOR_GREEN,
    curses.COLOR_YELLOW,
    curses.COLOR_BLUE,
    curses.COLOR_MAGENTA,
    curses.COLOR_CYAN,
    curses.COLOR_WHITE,
]

# ---------------------------------------------------------------------------
# ASCII art — the real Claude crab
# ---------------------------------------------------------------------------

WALK_FRAMES = [
    [   # frame 0 — legs normal
        "    |     ",
        "   ▟█▙    ",
        " ▐▛███▜▌  ",
        "▝▜█████▛▘ ",
        "  ▘▘ ▝▝   ",
    ],
    [   # frame 1 — legs spread out
        "    |     ",
        "   ▟█▙    ",
        " ▐▛███▜▌  ",
        "▝▜█████▛▘ ",
        " ▘▘   ▝▝  ",
    ],
    [   # frame 2 — legs swapped
        "    |     ",
        "   ▟█▙    ",
        " ▐▛███▜▌  ",
        "▝▜█████▛▘ ",
        "  ▝▝ ▘▘   ",
    ],
    [   # frame 3 — legs spread again
        "    |     ",
        "   ▟█▙    ",
        " ▐▛███▜▌  ",
        "▝▜█████▛▘ ",
        " ▘▘   ▝▝  ",
    ],
]

SLEEP_FRAMES = [
    [   # sleep 0 — small z
        "          ",
        "   z      ",
        "    |     ",
        "   ▟█▙    ",
        " ▐▛███▜▌  ",
        "▝▜█████▛▘ ",
        "  ▘▘ ▝▝   ",
    ],
    [   # sleep 1 — z + Z
        "      z   ",
        "     Z    ",
        "    |     ",
        "   ▟█▙    ",
        " ▐▛███▜▌  ",
        "▝▜█████▛▘ ",
        "  ▘▘ ▝▝   ",
    ],
]

WAITING_CRAB = [
    "    |     ",
    "   ▟█▙    ",
    " ▐▛███▜▌  ",
    "▝▜█████▛▘ ",
    "  ▘▘ ▝▝   ",
]


# ---------------------------------------------------------------------------
# ProcessScanner — detect Claude instances via /proc
# ---------------------------------------------------------------------------

class ProcessScanner:
    def __init__(self):
        self.own_pid = os.getpid()
        self._prev_samples: dict[int, tuple[int, float]] = {}
        self._clk_tck = os.sysconf("SC_CLK_TCK")

    def scan(self) -> list[dict]:
        results = []
        seen_pids: set[int] = set()

        try:
            entries = os.listdir("/proc")
        except OSError:
            return results

        for entry in entries:
            if not entry.isdigit():
                continue
            pid = int(entry)
            if pid == self.own_pid:
                continue

            try:
                cmdline = self._read_cmdline(pid)
            except (FileNotFoundError, PermissionError, ProcessLookupError, OSError):
                continue

            proc_type = self._classify(cmdline, pid)
            if proc_type is None:
                continue

            cpu_pct = self._measure_cpu(pid)
            cwd = self._read_cwd(pid)
            branch = self._read_branch(cwd)
            results.append({"pid": pid, "type": proc_type, "cpu_pct": cpu_pct,
                            "cwd": cwd, "branch": branch})
            seen_pids.add(pid)

        # purge stale samples
        for pid in list(self._prev_samples):
            if pid not in seen_pids:
                del self._prev_samples[pid]

        return results

    # -- private helpers ---------------------------------------------------

    def _read_cmdline(self, pid: int) -> str:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            raw = f.read()
        return raw.replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()

    def _classify(self, cmdline: str, pid: int = 0) -> str | None:
        if not cmdline:
            return None
        if ".vscode-server/extensions/anthropic.claude-code" in cmdline:
            return "vs"
        if re.search(r"(^|/)claude(\s|$)", cmdline):
            if any(skip in cmdline for skip in ("pgrep", "grep", "crab_tracker", "crab-tracker")):
                return None
            # Check if this Claude was spawned by a runner process
            if pid and self._is_runner_parent(pid):
                return "runner"
            return "cli"
        return None

    def _read_ppid(self, pid: int) -> int:
        """Read parent PID from /proc/[pid]/status."""
        try:
            with open(f"/proc/{pid}/status") as f:
                for line in f:
                    if line.startswith("PPid:"):
                        return int(line.split()[1])
        except (FileNotFoundError, PermissionError, ProcessLookupError,
                IndexError, ValueError, OSError):
            pass
        return 0

    def _is_runner_parent(self, pid: int) -> bool:
        """Walk up the process tree (max 5 levels) to see if any ancestor is 'runner'."""
        current = pid
        for _ in range(5):
            ppid = self._read_ppid(current)
            if ppid <= 1:
                break
            try:
                parent_cmd = self._read_cmdline(ppid)
                if "runner" in parent_cmd and "work" in parent_cmd:
                    return True
                # Also check for tmux sessions named runner-*
                if "tmux" in parent_cmd:
                    return True
            except (FileNotFoundError, PermissionError, ProcessLookupError, OSError):
                break
            current = ppid
        # Fallback: check if cwd contains .runner-marker file
        try:
            cwd = self._read_cwd(pid)
            if cwd != "?" and os.path.exists(os.path.join(cwd, ".runner-marker")):
                return True
        except (OSError,):
            pass
        return False

    def _read_cwd(self, pid: int) -> str:
        try:
            return os.readlink(f"/proc/{pid}/cwd")
        except (FileNotFoundError, PermissionError, ProcessLookupError, OSError):
            return "?"

    def _read_branch(self, cwd: str) -> str:
        """Walk up from cwd to find .git/HEAD and parse the branch name."""
        if cwd == "?":
            return ""
        path = cwd
        for _ in range(20):  # limit depth
            head = os.path.join(path, ".git", "HEAD")
            try:
                with open(head) as f:
                    content = f.read().strip()
                if content.startswith("ref: refs/heads/"):
                    return content[16:]  # strip prefix
                return content[:12]  # detached HEAD — short hash
            except (FileNotFoundError, PermissionError, OSError):
                parent = os.path.dirname(path)
                if parent == path:
                    break
                path = parent
        return ""

    def _measure_cpu(self, pid: int) -> float:
        try:
            with open(f"/proc/{pid}/stat") as f:
                stat_raw = f.read()
            close_paren = stat_raw.rfind(")")
            remainder = stat_raw[close_paren + 2:].split()
            utime = int(remainder[11])
            stime = int(remainder[12])
        except (FileNotFoundError, PermissionError, ProcessLookupError,
                IndexError, ValueError, OSError):
            return 0.0

        total_ticks = utime + stime
        now = time.monotonic()
        prev = self._prev_samples.get(pid)
        self._prev_samples[pid] = (total_ticks, now)

        if prev is None:
            return 0.0

        prev_ticks, prev_time = prev
        dt = now - prev_time
        if dt <= 0:
            return 0.0

        return (total_ticks - prev_ticks) / self._clk_tck / dt * 100.0


# ---------------------------------------------------------------------------
# CrabEntity — one crab per Claude instance
# ---------------------------------------------------------------------------

class CrabEntity:
    def __init__(self, pid: int, proc_type: str, color_pair: int,
                 scr_w: int, scr_h: int, cwd: str = "?", branch: str = ""):
        self.pid = pid
        self.proc_type = proc_type
        self.color_pair = color_pair
        self.active = False
        self.cpu_pct = 0.0
        self.cwd = cwd
        self.branch = branch

        self.walk_frame = 0
        self.sleep_frame = 0
        self.tick = 0
        self.just_slept = False

        play_w = max(1, scr_w - CRAB_WIDTH)
        play_h = max(1, scr_h - HEADER_LINES - 8)
        self.x = random.uniform(1, play_w)
        self.y = random.uniform(HEADER_LINES + 1, HEADER_LINES + 1 + play_h)

        angle = random.uniform(0, 2 * math.pi)
        speed = random.uniform(0.3, 0.7)
        self.dx = math.cos(angle) * speed
        self.dy = math.sin(angle) * speed

        self.scr_w = scr_w
        self.scr_h = scr_h

    def set_active(self, active: bool, cpu_pct: float,
                   cwd: str | None = None, branch: str | None = None):
        was = self.active
        self.active = active
        self.cpu_pct = cpu_pct
        if cwd is not None:
            self.cwd = cwd
        if branch is not None:
            self.branch = branch
        if active and not was:
            # woke up — start moving
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(0.3, 0.7)
            self.dx = math.cos(angle) * speed
            self.dy = math.sin(angle) * speed
            self.just_slept = False
        if not active and was:
            # just went to sleep — flag for bell
            self.just_slept = True
        elif not (not active and was):
            self.just_slept = False

    def update(self):
        self.tick += 1
        if self.active:
            self._walk()
        else:
            self._sleep()

    def _walk(self):
        if self.tick % 3 == 0:
            self.walk_frame = (self.walk_frame + 1) % len(WALK_FRAMES)

        self.x += self.dx
        self.y += self.dy

        crab_h = len(WALK_FRAMES[0]) + 2  # +2 for label + dir
        min_y = HEADER_LINES
        max_y = self.scr_h - crab_h - 1
        max_x = self.scr_w - CRAB_WIDTH

        if self.x < 0:
            self.x = 0; self.dx = abs(self.dx); self._jitter()
        elif self.x > max_x:
            self.x = max_x; self.dx = -abs(self.dx); self._jitter()

        if self.y < min_y:
            self.y = min_y; self.dy = abs(self.dy); self._jitter()
        elif self.y > max_y:
            self.y = float(max(min_y, max_y)); self.dy = -abs(self.dy); self._jitter()

        if random.random() < 0.02:
            self._jitter()

    def _sleep(self):
        if self.tick % 5 == 0:
            self.sleep_frame = (self.sleep_frame + 1) % len(SLEEP_FRAMES)

    def _jitter(self):
        speed = max(0.3, min(0.7, math.hypot(self.dx, self.dy)))
        angle = math.atan2(self.dy, self.dx) + random.uniform(-0.4, 0.4)
        self.dx = math.cos(angle) * speed
        self.dy = math.sin(angle) * speed

    def update_bounds(self, scr_w: int, scr_h: int):
        self.scr_w = scr_w
        self.scr_h = scr_h
        max_x = scr_w - CRAB_WIDTH
        max_y = scr_h - len(SLEEP_FRAMES[1]) - 2
        self.x = max(0, min(self.x, max_x))
        self.y = max(HEADER_LINES, min(self.y, max_y))

    def get_lines(self) -> list[str]:
        if self.active:
            return WALK_FRAMES[self.walk_frame]
        return SLEEP_FRAMES[self.sleep_frame]

    def label(self) -> str:
        tag = self.proc_type.upper()
        return f"[{tag}:{self.pid}] {self.cpu_pct:4.1f}%"

    def dir_label(self) -> str:
        # shorten home dir with ~
        home = os.path.expanduser("~")
        cwd = self.cwd
        if cwd.startswith(home):
            cwd = "~" + cwd[len(home):]
        return cwd


# ---------------------------------------------------------------------------
# Renderer — curses drawing
# ---------------------------------------------------------------------------

class Renderer:
    def __init__(self, stdscr):
        self.stdscr = stdscr
        self.height, self.width = stdscr.getmaxyx()
        self._next_color = 0
        self._pairs: dict[int, int] = {}
        self._setup_colors()

    def _setup_colors(self):
        curses.start_color()
        curses.use_default_colors()
        for i, c in enumerate(COLOR_POOL):
            curses.init_pair(i + 1, c, -1)
            self._pairs[c] = i + 1
        # header pair
        self._hdr_pair = len(COLOR_POOL) + 1
        curses.init_pair(self._hdr_pair, curses.COLOR_WHITE, curses.COLOR_BLUE)
        # dim pair for waiting message
        self._dim_pair = len(COLOR_POOL) + 2
        curses.init_pair(self._dim_pair, curses.COLOR_WHITE, -1)

    def alloc_color(self) -> int:
        c = COLOR_POOL[self._next_color % len(COLOR_POOL)]
        self._next_color += 1
        return self._pairs[c]

    def resize(self):
        self.height, self.width = self.stdscr.getmaxyx()

    def render(self, crabs: dict, active: int, idle: int):
        self.stdscr.erase()
        self._header(len(crabs), active, idle)

        if not crabs:
            self._waiting_message()

        for crab in crabs.values():
            self._draw_crab(crab)

        try:
            self.stdscr.move(self.height - 1, self.width - 2)
        except curses.error:
            pass
        self.stdscr.refresh()

    # -- private -----------------------------------------------------------

    def _header(self, total: int, active: int, idle: int):
        hdr = curses.color_pair(self._hdr_pair) | curses.A_BOLD
        hdr_norm = curses.color_pair(self._hdr_pair)

        # fill two header lines
        blank = " " * (self.width - 1)
        self._put(0, 0, blank, hdr_norm)
        self._put(1, 0, blank, hdr_norm)

        title = " EMON'S CRAB TRACKER "
        self._put(0, max(0, (self.width - len(title)) // 2), title, hdr)

        stats = f" Instances: {total}  |  Active: {active}  |  Idle: {idle}  |  'q' quit "
        self._put(1, max(0, (self.width - len(stats)) // 2), stats, hdr_norm)

        sep = "─" * (self.width - 1)
        self._put(2, 0, sep, curses.A_DIM)

    def _waiting_message(self):
        cy = self.height // 2 - 3
        cx = max(0, (self.width - CRAB_WIDTH) // 2)
        attr = curses.color_pair(self._dim_pair) | curses.A_DIM
        for i, line in enumerate(WAITING_CRAB):
            self._put(cy + i, cx, line, attr)
        msg = "No Claude instances detected... waiting"
        self._put(cy + len(WAITING_CRAB) + 1,
                  max(0, (self.width - len(msg)) // 2), msg, attr)

    def _draw_crab(self, crab: CrabEntity):
        lines = crab.get_lines()
        ix = int(round(crab.x))
        iy = int(round(crab.y))
        attr = curses.color_pair(crab.color_pair) | curses.A_BOLD
        dim = curses.color_pair(crab.color_pair) | curses.A_DIM

        # branch ball — speech-bubble style, floats above-right of the crab
        if crab.branch:
            ball = f"( {crab.branch} )"
            ball_x = ix + CRAB_WIDTH
            ball_y = iy
            # connector line from ball down to crab
            self._put(ball_y, ball_x, ball, attr)
            self._put(ball_y + 1, ball_x, "/", dim)

        for offset, line in enumerate(lines):
            self._put(iy + offset, ix, line, attr)

        # line 1: [TYPE:PID] CPU%
        lbl = crab.label()
        lbl_y = iy + len(lines)
        self._put(lbl_y, ix, lbl, dim)

        # line 2: working directory
        dir_lbl = crab.dir_label()
        self._put(lbl_y + 1, ix, dir_lbl, dim)

    def _put(self, y: int, x: int, text: str, attr: int = 0):
        try:
            maxlen = self.width - x
            if maxlen <= 0 or y < 0 or y >= self.height:
                return
            self.stdscr.addnstr(y, x, text, maxlen, attr)
        except curses.error:
            pass


# ---------------------------------------------------------------------------
# Application — main loop
# ---------------------------------------------------------------------------

class Application:
    def __init__(self, stdscr):
        self.stdscr = stdscr
        self.scanner = ProcessScanner()
        self.renderer = Renderer(stdscr)
        self.crabs: dict[int, CrabEntity] = {}

        curses.curs_set(0)
        stdscr.nodelay(True)
        stdscr.timeout(100)

    def run(self):
        last_scan = 0.0

        while True:
            t0 = time.monotonic()

            key = self.stdscr.getch()
            if key in (ord("q"), ord("Q"), 27):
                break
            if key == curses.KEY_RESIZE:
                self.renderer.resize()
                for c in self.crabs.values():
                    c.update_bounds(self.renderer.width, self.renderer.height)

            if t0 - last_scan >= SCAN_INTERVAL:
                self._sync()
                last_scan = t0
                # bell if any crab just fell asleep
                for c in self.crabs.values():
                    if c.just_slept:
                        curses.beep()
                        c.just_slept = False
                        break  # one beep per scan is enough

            active = 0
            idle = 0
            for c in self.crabs.values():
                c.update()
                if c.active:
                    active += 1
                else:
                    idle += 1

            self.renderer.render(self.crabs, active, idle)

            elapsed = time.monotonic() - t0
            remain = FRAME_INTERVAL - elapsed
            if remain > 0:
                time.sleep(remain)

    def _sync(self):
        results = self.scanner.scan()
        current = set()

        for info in results:
            pid = info["pid"]
            current.add(pid)
            is_active = info["cpu_pct"] > CPU_THRESHOLD

            if pid in self.crabs:
                self.crabs[pid].set_active(is_active, info["cpu_pct"],
                                           info["cwd"], info["branch"])
            else:
                crab = CrabEntity(
                    pid, info["type"],
                    self.renderer.alloc_color(),
                    self.renderer.width, self.renderer.height,
                    cwd=info["cwd"], branch=info["branch"],
                )
                crab.set_active(is_active, info["cpu_pct"])
                self.crabs[pid] = crab

        for pid in list(self.crabs):
            if pid not in current:
                del self.crabs[pid]


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(stdscr):
    Application(stdscr).run()


if __name__ == "__main__":
    curses.wrapper(main)

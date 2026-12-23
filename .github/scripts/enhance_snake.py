"""Turn the plain snake SVG made by Platane/snk into a livelier snake game.

Usage: python enhance_snake.py FILE.svg [FILE.svg ...]   (files are edited in place)

Adds a smooth snake that grows as it eats, a head that turns, a running score,
"+points" pop-ups and a frame. Files with "dark" in the name get the dark theme.

If snk ever changes its output format, the file is left exactly as snk made it
and a warning is printed, so the profile always has a working snake.
"""

import re
import sys
from pathlib import Path

CELL = 16          # grid pitch used by snk, in px
STEP_MS = 100      # time snk takes to move one cell
START_CELLS = 3    # snake length at the start of a round
MAX_CELLS = 12     # snake length once everything is eaten
POINTS = 10        # a square is worth POINTS x its contribution level (1-4)
ROW = 20           # line height of the rolling score

THEMES = {
    "dark": dict(panel="#0D1117", border="#30363D", text="#E6EDF3", muted="#8B949E", shine="#FFB3B3"),
    "light": dict(panel="#FFFFFF", border="#D0D7DE", text="#1F2328", muted="#59636E", shine="#FF9EA1"),
}


class FormatError(Exception):
    """The SVG does not look like the snk output this script understands."""


def require(condition, message):
    if not condition:
        raise FormatError(message)


def parse_keyframes(svg):
    """Return {animation name: [(percent, declarations), ...]}."""
    found = {}
    for name, body in re.findall(r"@keyframes (\w+)\{((?:[^{}]+\{[^{}]*\})*)\}", svg):
        found[name] = [
            (float(stop.strip().rstrip("%")), declarations)
            for stops, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", body)
            for stop in stops.split(",")
        ]
    return found


def read_food(svg, keyframes, steps):
    """Return the eaten squares as [(step, x, y, level), ...] in eating order."""
    levels = dict(re.findall(r"\.c\.(c\w+)\{fill:var\(--c(\d)\)", svg))
    food = []
    for name, x, y in re.findall(r'<rect class="c (c\w+)" x="(\d+)" y="(\d+)"', svg):
        require(name in levels and name in keyframes, f"no animation for square {name}")
        eaten = min(percent for percent, _ in keyframes[name])
        food.append((round((eaten + 0.01) / 100 * steps), int(x) - 2, int(y) - 2, int(levels[name])))
    return sorted(food)


def read_path(keyframes, food, steps):
    """Return the head position at every step.

    snk drops keyframes it considers redundant, which can cut corners. The other
    body segments follow the head one step behind each other, so their keyframes
    (and the eaten squares) recover the corners the head's own keyframes miss.
    """
    known = {step: (x, y) for step, x, y, _ in food}
    for segment in range(4):
        require(f"s{segment}" in keyframes, "snake segments not found")
        for percent, declarations in keyframes[f"s{segment}"]:
            step = round(percent / 100 * steps) - segment
            move = re.search(r"translate\((-?\d+)px,(-?\d+)px\)", declarations)
            require(move, "unexpected snake transform")
            if step >= 0:
                point = (int(move[1]), int(move[2]))
                require(known.setdefault(step, point) == point, "snake path is inconsistent")

    last = steps - 1  # snk holds the final frame for one step
    require(0 in known and last in known, "snake path is incomplete")
    path = [known[0]]
    for step in range(1, last + 1):
        x, y = path[-1]
        target_step = min(s for s in known if s >= step)
        tx, ty = known[target_step]
        require(abs(tx - x) + abs(ty - y) == (target_step - step + 1) * CELL, "snake path has a gap")
        if tx != x:
            path.append((x + (CELL if tx > x else -CELL), y))
        else:
            path.append((x, y + (CELL if ty > y else -CELL)))
    require(path[0] == path[-1], "snake path is not a loop")
    return path


def corners(points):
    """Drop the points in the middle of straight runs."""
    kept = [points[0]]
    for before, here, after in zip(points, points[1:], points[2:]):
        if (here[0] - before[0], here[1] - before[1]) != (after[0] - here[0], after[1] - here[1]):
            kept.append(here)
    return kept + [points[-1]]


def rule(name, frames, steps):
    """Build a @keyframes rule from {step: declarations}."""
    body = "".join(f"{step / steps * 100:.3f}%{{{css}}}" for step, css in sorted(frames.items()))
    return f"@keyframes {name}{{{body}}}"


def head_rules(path, steps):
    """Keyframes that move the head and turn it to face the way it is going."""
    move, turn = {}, {}
    angle = None
    for step, (x, y) in enumerate(path):
        nx, ny = path[step + 1] if step + 1 < len(path) else path[1]
        heading = {(1, 0): 0, (0, 1): 90, (-1, 0): 180, (0, -1): 270}[
            ((nx > x) - (nx < x), (ny > y) - (ny < y))
        ]
        if angle is None:
            angle = heading
        elif (heading - angle) % 360:
            turn[step - 0.3] = f"transform:rotate({angle}deg)"
            angle += (heading - angle + 180) % 360 - 180  # take the short way round
            turn[step + 0.3] = f"transform:rotate({angle}deg)"
        else:
            if step not in (0, len(path) - 1):
                continue
        move[step] = f"transform:translate({x + CELL // 2}px,{y + CELL // 2}px)"
        turn.setdefault(0, f"transform:rotate({angle}deg)")
    move[steps] = move[len(path) - 1]
    # The turn at the very end of the round may overlap the loop point; clip it there.
    turn = {step: css for step, css in turn.items() if step < steps}
    turn[steps] = f"transform:rotate({angle}deg)"
    return rule("head-move", move, steps) + rule("head-turn", turn, steps)


def enhance(svg, theme):
    duration = re.search(r"\.c\{[^}]*animation:none (\d+)ms", svg)
    view = re.search(r'<svg viewBox="-16 -32 (\d+) 192" width="\d+" height="192"', svg)
    require(duration and view, "unexpected SVG header")
    total_ms = int(duration[1])
    steps = total_ms // STEP_MS

    keyframes = parse_keyframes(svg)
    food = read_food(svg, keyframes, steps)
    path = read_path(keyframes, food, steps)
    last = len(path) - 1
    for step, x, y, _ in food:
        require(path[step] == (x, y), "snake misses a square")

    # Body: one line along the whole route, of which only a dash behind the head
    # is visible. It is drawn backwards so the dash can grow at the tail end. The
    # end of the loop is repeated in front so the tail is there from the start.
    lead = min(MAX_CELLS, last)
    route = path[last - lead:last] + path
    line = "M" + "L".join(f"{x + CELL // 2} {y + CELL // 2}" for x, y in corners(route[::-1]))

    grow = {0: START_CELLS * CELL}
    score_frames, scores = {0: 0}, [0]
    for count, (step, _, _, level) in enumerate(food, 1):
        grow.setdefault(step, grow[max(grow)])
        grow[step + 1] = (START_CELLS + (MAX_CELLS - START_CELLS) * count / len(food)) * CELL
        score_frames.setdefault(step, count - 1)
        score_frames[step + 1] = count
        scores.append(scores[-1] + level * POINTS)
    longest = grow[max(grow)]
    grow.setdefault(max(max(grow), steps - 15), longest)
    grow = {step: length for step, length in grow.items() if step < steps}
    grow[steps] = START_CELLS * CELL
    score_frames = {step: row for step, row in score_frames.items() if step < steps}
    score_frames[steps] = len(food)

    cleared = food[-1][0] + 1 if food else steps
    cleared_frames = {0: "opacity:0", cleared: "opacity:0", cleared + 4: "opacity:1", steps: "opacity:1"}
    cleared_frames = {step: css for step, css in cleared_frames.items() if step <= steps}

    pop = 900 / total_ms * 100
    loop = f"{total_ms}ms linear infinite"
    css = "".join([
        f":root{{--panel:{theme['panel']};--border:{theme['border']};--text:{theme['text']};"
        f"--muted:{theme['muted']};--shine:{theme['shine']}}}",
        "text{font:700 13px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;fill:var(--text)}",
        ".muted{fill:var(--muted)}.end{text-anchor:end}.mid{text-anchor:middle}",
        ".body{fill:none;stroke:var(--cs);stroke-width:12px;stroke-linecap:round;stroke-linejoin:round;"
        f"stroke-dasharray:{START_CELLS * CELL}px 99999px;stroke-dashoffset:{-last * CELL}px;"
        f"animation:crawl {loop},grow {loop}}}",
        ".shine{stroke:var(--shine);stroke-width:3px;opacity:.55}",
        rule("crawl", {0: f"stroke-dashoffset:{-last * CELL}px", last: "stroke-dashoffset:0px",
                       steps: "stroke-dashoffset:0px"}, steps),
        rule("grow", {s: f"stroke-dasharray:{length:.1f}px 99999px" for s, length in grow.items()}, steps),
        head_rules(path, steps),
        f".head{{transform:translate({path[0][0] + CELL // 2}px,{path[0][1] + CELL // 2}px);animation:head-move {loop}}}",
        f".face{{animation:head-turn {loop}}}",
        "@keyframes flick{0%,70%,100%{transform:scaleX(0)}78%,84%,92%{transform:scaleX(1)}88%{transform:scaleX(.5)}}",
        ".tongue{transform:scaleX(0);animation:flick 2.4s ease-in-out infinite}",
        f"@keyframes pop{{0%{{opacity:1;transform:translateY(0)}}{pop:.3f}%{{opacity:0;transform:translateY(-16px)}}"
        "100%{opacity:0;transform:translateY(-16px)}}",
        f".pop{{font-size:11px;opacity:0;stroke:var(--panel);stroke-width:3px;paint-order:stroke;animation:pop {loop}}}",
        rule("score", {s: f"transform:translateY({-row * ROW}px)" for s, row in score_frames.items()}, steps),
        f".score{{animation:score {loop}}}",
        rule("cleared", cleared_frames, steps),
        f".cleared{{fill:var(--cs);opacity:0;animation:cleared {loop}}}",
    ])

    width = int(view[1])
    right = width - 32  # right-hand edge of the contribution grid
    before = "".join([
        f'<rect x="-23.5" y="-71.5" width="{width + 15}" height="243" rx="12" fill="var(--panel)" stroke="var(--border)"/>',
        '<text x="0" y="-46">CONTRIBUTION SNAKE</text>',
        f'<text class="cleared mid" x="{right / 2}" y="-46">BOARD CLEARED!</text>',
        f'<text class="muted end" x="{right - 48}" y="-46">SCORE</text>',
        f'<clipPath id="score"><rect x="{right - 46}" y="-60" width="50" height="{ROW}"/></clipPath>',
        '<g clip-path="url(#score)"><g class="score">',
        "".join(f'<text class="end" x="{right}" y="{-46 + row * ROW}">{value}</text>' for row, value in enumerate(scores)),
        "</g></g>",
    ])
    after = "".join([
        f'<path class="body" d="{line}"/><path class="body shine" d="{line}"/>',
        '<g class="head"><g class="face">',
        '<path class="tongue" d="M8 0H13M13 0L16 -2M13 0L16 2" fill="none" stroke="var(--text)" stroke-width="1.5"/>',
        '<rect x="-8" y="-7.5" width="17" height="15" rx="7" fill="var(--cs)"/>',
        '<circle cx="3" cy="-4" r="2.8" fill="#fff"/><circle cx="3" cy="4" r="2.8" fill="#fff"/>',
        '<circle cx="4" cy="-4" r="1.4" fill="#0D1117"/><circle cx="4" cy="4" r="1.4" fill="#0D1117"/>',
        "</g></g>",
        "".join(
            f'<text class="pop mid" x="{x + CELL // 2}" y="{y - 2}" '
            f'style="animation-delay:{step * STEP_MS - total_ms}ms">+{level * POINTS}</text>'
            for step, x, y, level in food
        ),
    ])

    # Swap snk's block snake for the new one and wrap everything in the frame.
    svg, removed = re.subn(r'<rect class="s s\d"[^>]*/>', "", svg)
    require(removed == 4, "snake segments not found")
    svg = re.sub(r"@keyframes s\d\{(?:[^{}]+\{[^{}]*\})*\}\.s\.s\d\{[^}]*\}", "", svg)
    svg = svg.replace(view[0], f'<svg viewBox="-24 -72 {width + 16} 244" width="{width + 16}" height="244"', 1)
    svg = svg.replace("</style>", css + "</style>" + before, 1)
    return svg.replace("</svg>", after + "</svg>")


def main(files):
    for file in map(Path, files):
        theme = THEMES["dark" if "dark" in file.stem else "light"]
        try:
            result = enhance(file.read_text(encoding="utf-8"), theme)
        except FormatError as error:
            print(f"::warning::{file.name}: kept the original snake ({error})")
            continue
        file.write_text(result, encoding="utf-8")
        print(f"{file.name}: enhanced")


if __name__ == "__main__":
    main(sys.argv[1:])

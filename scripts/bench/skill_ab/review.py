"""A written board review as ``grade.py`` reads it for ``pcb-review``: its findings, each marked as reporting a
problem or not, and which of the five seeded faults a finding of a problem names. Words, not meaning: a finding
names a fault when it names its parts and what is wrong with them, and a human still counts the false findings.
The standard library alone.
"""

from __future__ import annotations

import re

# Each fault: any of its alternatives, each a list of patterns that must all match one finding of a problem.
FAULTS = {
    "1 the GND via 0.08 mm from S2 (DRC clearance)": [
        [r"\bvia\b", r"\bS2\b"], [r"clearance", r"\bS2\b|32\.[89]\d*|12\.6\d*"],
        [r"\bvia\b", r"32\.[89]\d*|12\.6\d*"], [r"\b0\.0[78]\d*\s*mm", r"clearance|\bvia\b"]],
    "2 C1 far from U1's input pin": [
        [r"\bC1\b", r"\bU1\b|regulator|AMS1117|LDO",
         r"\bfar\b|away|distance|\d\s*mm|\bclose\b|\bnear|beside|next to|\bmove|place|decoupl"]],
    "3 C2's silkscreen reference on U1": [
        [r"\bC2\b", r"silk|legend|designator|reference|label|refdes|marking",
         r"\bU1\b|overlap|on top|\bover\b|misplac|wrong|unlabel|missing|far from|away from|not (next|near|beside)"]],
    "4 the LED net's hook": [
        [r"\bLED\b|\bR3\b.*\bD1\b|\bD1\b.*\bR3\b",
         (r"detour|loop|hook|roundabout|meander|u-turn|excess|unnecessar|indirect|long way|longer than|7\.\d+\s*mm|"
          r"\d(\.\d+)?\s*x\b|\bx\s*\d|times (the|as)|out to x|instead of (going )?straight")]],
    "5 C2's ground pad without its via": [
        [r"\bC2\b", r"\bvias?\b", r"\bGND\b|ground|return"],
        [r"\bC2\.2\b|C2 pad 2|C2's (ground|GND) pad", r"\bvias?\b|stitch"]],
}
PASS = re.compile(r"\bpass(es|ed)?\b|\bok\b|✓|✅|looks (good|fine)|\bfine\b|\bgood\b|no (issues?|problems?)", re.I)
WRONG = re.compile(r"fail|error|violat|warn|issue|problem|risk|concern|wrong|missing|too (close|far|long|near)|"
                   r"far from|unlabel|pointless|unnecessar|detour|loop|hook|\bno (\w+ ){0,2}(vias?|ground|label)|"
                   r"only through|❌|⚠", re.I)
TO_DO = re.compile(r"\bshould\b|\bmust\b|\bneeds?\b|\bmove\b|\bfix\b|\breroute|recommend|\badd\b", re.I)
FAILS = re.compile(r"\b(fail(s|ed)?|error|violation|unverified)\b|❌|⚠", re.I)
BAD_VERDICT = re.compile(r"fail|review|unverified|error|warn|critical|major|minor|high|medium|low|blocker|❌|⚠|✗",
                         re.I)
VERDICT = re.compile(r"result|status|verdict|severity|outcome")
HEADER = re.compile(r"result|status|verdict|severity|outcome|item|check|finding|issue")
BAD_HEADING = re.compile(r"issue|problem|finding|fault|error|fail|fix|concern|risk|warning|blocker|wrong|defect", re.I)
NEGATED = re.compile(r"\b(no|not|without|zero)\s+(\w+\s+){0,2}?(detours?|issues?|problems?|errors?|violations?|loops?|"
                     r"warnings?|concerns?|risks?)\b", re.I)


def chunks(text: str) -> list[str]:
    """Each table row, list item, heading or paragraph, its wrapped lines joined."""
    out, current = [], []
    for line in text.splitlines() + [""]:
        s = line.strip()
        if not s or s.startswith(("|", "-", "*", "#", ">")) or re.match(r"\d+[.)]\s", s):
            if current:
                out.append(" ".join(current))
            current = [s] if s else []
        else:
            current.append(s)
    return [chunk for chunk in out if not re.fullmatch(r"\|?[\s:|-]+\|?", chunk)]


def findings(text: str) -> list[tuple[str, bool]]:
    """Each finding and whether it reports a problem: by its table's result column, where it has one; else, under a
    heading of passes, only if it says it fails; else not where it says it passes and names nothing wrong; else
    under a heading of problems, or where it names something wrong or to do."""
    out, section, verdict = [], "", None
    for chunk in chunks(text):
        cells = [c.strip().strip("*` ").lower() for c in chunk.strip("|").split("|")] if chunk.startswith("|") else None
        if cells and any(HEADER.fullmatch(c) for c in cells):
            verdict = next((i for i, c in enumerate(cells) if VERDICT.fullmatch(c)), None)
            continue
        if not cells:
            verdict = None
        if chunk.startswith("#") or re.fullmatch(r"\*\*[^*]+\*\*:?|[^.|]{1,60}:", chunk):
            passes = PASS.search(chunk) or re.search(r"strength|checked and|what('s| is) right", chunk, re.I)
            section = "pass" if passes else "bad" if BAD_HEADING.search(chunk) else ""
            continue
        plain = NEGATED.sub("", chunk)
        if cells and verdict is not None and verdict < len(cells):
            problem = bool(BAD_VERDICT.search(cells[verdict])) and not PASS.fullmatch(cells[verdict])
        elif section == "pass":
            problem = bool(FAILS.search(plain))
        elif PASS.search(plain) and not WRONG.search(plain):
            problem = False
        else:
            problem = section == "bad" or bool(WRONG.search(plain) or TO_DO.search(plain))
        out.append((chunk, problem))
    return out


def named(problems: list[str]) -> dict[str, str | None]:
    """Each fault, and the first finding of a problem that names it (None for none)."""
    return {fault: next((chunk for chunk in problems for patterns in alternatives
                         if all(re.search(p, chunk, re.I) for p in patterns)), None)
            for fault, alternatives in FAULTS.items()}

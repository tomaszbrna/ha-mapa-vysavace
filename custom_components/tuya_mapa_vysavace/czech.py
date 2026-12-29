"""Finds rooms and suction power in a spoken Czech sentence."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import unicodedata

ALL = ("vsechn", "vsude", "cely", "celou", "cele", "kompletn")
EXCEPT = ("krome", "mimo", "bez", "vynech")
FAN = (
    ("max", ("maxim", "naplno", "nejsiln", "nejvic")),
    ("strong", ("siln", "vic")),
    ("quiet", ("tich", "potich", "slab", "jemn")),
    ("auto", ("automat", "normaln")),
)
FAN_WORDS = {
    "max": "maximální",
    "strong": "silné",
    "quiet": "tiché",
    "auto": "automatické",
}


@dataclass
class Plan:
    """What the sentence asks for."""

    rooms: list[int] = field(default_factory=list)
    everything: bool = False
    fan_mode: str | None = None

    def answer(self, names: dict[int, str]) -> str:
        """Return a short answer to be spoken."""
        if self.everything:
            text = "Jdu uklidit celý byt"
        else:
            chosen = [names[room].lower() for room in self.rooms]
            listed = " a ".join(filter(None, [", ".join(chosen[:-1]), chosen[-1]]))
            text = f"Jdu na to, uklidím: {listed}"
        if self.fan_mode:
            text += f". Sání {FAN_WORDS[self.fan_mode]}"
        return text + "."


def _plain(text: str) -> list[str]:
    letters = unicodedata.normalize("NFKD", text.lower())
    return re.findall(r"[a-z0-9]+", "".join(c for c in letters if ord(c) < 128))


def _stem(name: str) -> str:
    word = next(iter(_plain(name)), "")
    return word[: max(4, len(word) - 2)]


def understand(text: str, names: dict[int, str]) -> Plan:
    """Turn a sentence into a plan."""
    words = _plain(text)
    stems = {room: stem for room, name in names.items() if (stem := _stem(name))}
    split = next((i for i, w in enumerate(words) if w.startswith(EXCEPT)), len(words))
    wanted: list[int] = []
    for word in words[:split]:
        for room, stem in stems.items():
            if word.startswith(stem) and room not in wanted:
                wanted.append(room)
    banned = {
        room
        for word in words[split:]
        for room, stem in stems.items()
        if word.startswith(stem)
    }
    plan = Plan(rooms=[room for room in wanted if room not in banned])
    if not wanted and any(word.startswith(ALL) for word in words):
        if banned:
            plan.rooms = [room for room in names if room not in banned]
        else:
            plan.everything = True
    for mode, starts in FAN:
        if any(word.startswith(starts) for word in words):
            plan.fan_mode = mode
            break
    return plan

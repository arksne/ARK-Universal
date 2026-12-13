"""Read-only scope for an independent audit, never a synthetic cropped take.

Profile validation runs on the original input first. The query changes the
interval being proven, not the identity of a plant or any scalar key.
"""
from dataclasses import dataclass, replace

if __package__:
    from .run_surface import require
else:
    from run_surface import require


@dataclass(frozen=True)
class Window:
    source: tuple
    bounds: tuple
    starts: tuple
    anchors: tuple = ()

    def bind(self, rows):
        """Attach exactly one corroborated native pose per earlier plant date."""
        require(type(rows) is list and len(rows) == len(self.starts)
                and all(type(row) is dict and type(row.get("frame")) is int and row["frame"] == t
                        for t, row in zip(self.starts, rows)), "wrong original plant dates")
        return replace(self, anchors=tuple(rows))

    def seed(self, profile):
        """Use the same raw-pose validation as normal rows, but do not judge these dates."""
        first, last = self.bounds
        require(all(c["end"] >= first and c["start"] <= last for c in profile.plants.values())
                and self.starts == tuple(sorted({t for _, t in profile.plants if t < first}))
                and len(self.starts) == len(self.anchors), "missing pre-window plant evidence")
        for t, row in zip(self.starts, self.anchors):
            active = profile.active(t)
            _, markers, _ = profile.read(row, t, active)
            profile.anchors.update((key, markers[key]) for key in active if key[1] == t)


def select(motion, bounds, *, independent_keys):
    """Return a view of an already validated profile; never rewrite a contact."""
    if bounds is None:
        return motion, None
    source = motion["first"], motion["last"]
    require(independent_keys is True and type(bounds) in (tuple, list) and len(bounds) == 2
            and all(type(t) is int for t in bounds) and source[0] <= bounds[0] < bounds[1] <= source[1],
            "--window needs --independent-keys and two increasing integers inside the profile")
    first, last = bounds
    contacts = [c for c in motion["contacts"] if c["start"] <= last and c["end"] >= first]
    starts = tuple(sorted({c["start"] for c in contacts if c["start"] < first}))
    require(len(starts) <= 128, "too many earlier plants")
    return (dict(motion, first=first, last=last, contacts=contacts),
            Window(source, (first, last), starts))

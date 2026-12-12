"""Pure signed-permutation root motion shared by native workers and offline replay."""
from dataclasses import dataclass
from fractions import Fraction


def _transform(rows, vector):
    return tuple(sum(x*y for x, y in zip(row, vector)) for row in rows)


def _rotation(a, b, u):
    # Exact dyadic phase. Evaluate both Taylor polynomials through degree
    # 40 (sine has zero coefficient there), without a platform libm accuracy
    # assumption. |phase| < 6.3: each remainder <= 6.3**41 / 41! < 2e-17.
    phase = Fraction(a) + Fraction(u) * (Fraction(b) - Fraction(a))
    if not phase:
        return 1., 0.
    c, s = Fraction(1), phase
    cosine, sine = c, s
    square = -phase * phase
    for n in range(2, 41, 2):
        c *= square / (n * (n-1))
        cosine += c
        if n < 40:
            s *= square / (n * (n+1))
            sine += s
    return float(cosine), float(sine)


@dataclass
class _Root:
    basis: tuple
    centres: list
    axis: int
    angles: list
    length: float

    def pose(self, progress):
        i = min(int(progress), len(self.angles) - 2)
        u = progress - i
        head = [(1-u)*a + u*b for a, b in zip(self.centres[i], self.centres[i+1])]
        c, s = _rotation(self.angles[i], self.angles[i+1], u)
        j, k = (self.axis + 1) % 3, (self.axis + 2) % 3

        def world(point):
            rotated = list(point)
            rotated[j], rotated[k] = c*point[j] - s*point[k], s*point[j] + c*point[k]
            return [a + b for a, b in zip(head, _transform(self.basis, rotated))]

        return world


def predict(roots, names, contacts, frame, progress):
    """Pose profiled segments and active markers without using a native pose.

    Head and tail lie on local +Y. Do not round ideal marker offsets through
    mathutils.Vector or use the sampled pose as the interpolant.
    """
    world = {name: root.pose(progress) for name, root in roots.items()}
    bones = {name: {"head": world[name]((0, 0, 0)), "tail": world[name]((0, roots[name].length, 0))}
             for name in names}
    active = {c["id"]: [world[c["bone"]](p) for p in c["markers_local_m"]]
              for c in contacts if c["start"] <= frame <= c["end"]}
    return dict(frame=frame, bones=bones, contacts=active)

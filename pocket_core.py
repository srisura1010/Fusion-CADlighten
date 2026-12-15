"""
CADlighten geometry core (pure Python, no Fusion imports).

Coordinates are 2D sketch-space tuples (x, y) in centimetres (Fusion internal units).

How pocketing works:
  1. The face is described as loops of elements (Line, Arc, Circle) with material on the left.
  2. We emit "draw primitives" (lines, 3-point arcs, circles) for every boundary of the
     pocket region: inward offsets of the face loops plus the edges of every rib.
  3. Fusion turns those overlapping curves into sketch profiles (the arrangement).
  4. Each profile is classified with exact distance tests (is_pocket_point) and its
     boundary is double-checked (boundary_ok), so a pocket can never break a margin.
"""

import math

EPS = 1e-9
JOIN_TOL = 1e-6          # cm, endpoints closer than this are treated as the same point
SMALL_TURN = math.radians(2.0)


# ---------------------------------------------------------------- vector helpers

def add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def mul(a, s):
    return (a[0] * s, a[1] * s)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def length(a):
    return math.hypot(a[0], a[1])


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def norm(a):
    l = length(a)
    if l < EPS:
        return (0.0, 0.0)
    return (a[0] / l, a[1] / l)


def left_normal(t):
    return (-t[1], t[0])


def rotate(v, ang):
    c, s = math.cos(ang), math.sin(ang)
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c)


def polar(c, r, ang):
    return (c[0] + r * math.cos(ang), c[1] + r * math.sin(ang))


# ---------------------------------------------------------------- elements

class Line(object):
    kind = 'line'

    def __init__(self, p0, p1):
        self.p0 = p0
        self.p1 = p1

    def reversed(self):
        return Line(self.p1, self.p0)

    def start(self):
        return self.p0

    def end(self):
        return self.p1

    def start_tangent(self):
        return norm(sub(self.p1, self.p0))

    def end_tangent(self):
        return norm(sub(self.p1, self.p0))

    def length(self):
        return dist(self.p0, self.p1)

    def points(self, max_seg=None):
        return [self.p0, self.p1]

    def distance(self, p):
        return seg_dist(p, self.p0, self.p1)


class Arc(object):
    """Circular arc: centre c, radius r, start angle a0, signed sweep (CCW positive)."""
    kind = 'arc'

    def __init__(self, c, r, a0, sweep):
        self.c = c
        self.r = r
        self.a0 = a0
        self.sweep = sweep

    def reversed(self):
        return Arc(self.c, self.r, self.a0 + self.sweep, -self.sweep)

    def start(self):
        return polar(self.c, self.r, self.a0)

    def end(self):
        return polar(self.c, self.r, self.a0 + self.sweep)

    def mid(self):
        return polar(self.c, self.r, self.a0 + self.sweep / 2.0)

    def _tangent(self, ang):
        t = (-math.sin(ang), math.cos(ang))
        return t if self.sweep > 0 else mul(t, -1.0)

    def start_tangent(self):
        return self._tangent(self.a0)

    def end_tangent(self):
        return self._tangent(self.a0 + self.sweep)

    def length(self):
        return abs(self.sweep) * self.r

    def points(self, max_seg=0.05):
        n = max(2, int(math.ceil(abs(self.sweep) * self.r / max_seg)) + 1)
        n = min(n, 720)
        return [polar(self.c, self.r, self.a0 + self.sweep * i / (n - 1)) for i in range(n)]

    def contains_angle(self, ang):
        lo = min(self.a0, self.a0 + self.sweep)
        span = abs(self.sweep)
        d = (ang - lo) % (2 * math.pi)
        return d <= span + 1e-12

    def distance(self, p):
        v = sub(p, self.c)
        if length(v) > EPS and self.contains_angle(math.atan2(v[1], v[0])):
            return abs(length(v) - self.r)
        return min(dist(p, self.start()), dist(p, self.end()))


class Circle(object):
    kind = 'circle'

    def __init__(self, c, r):
        self.c = c
        self.r = r

    def reversed(self):
        return self

    def points(self, max_seg=0.05):
        n = max(24, min(720, int(math.ceil(2 * math.pi * self.r / max_seg))))
        return [polar(self.c, self.r, 2 * math.pi * i / n) for i in range(n)]

    def distance(self, p):
        return abs(dist(p, self.c) - self.r)


def seg_dist(p, a, b):
    ab = sub(b, a)
    l2 = dot(ab, ab)
    if l2 < EPS * EPS:
        return dist(p, a)
    t = max(0.0, min(1.0, dot(sub(p, a), ab) / l2))
    return dist(p, add(a, mul(ab, t)))


def arc_from_3pts(p0, pm, p1):
    """Arc through start, middle and end points. Returns Line if (nearly) collinear."""
    ax, ay = p0
    bx, by = pm
    cx, cy = p1
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return Line(p0, p1)
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    c = (ux, uy)
    r = dist(c, p0)
    a0 = math.atan2(ay - uy, ax - ux)
    am = math.atan2(by - uy, bx - ux)
    a1 = math.atan2(cy - uy, cx - ux)
    ccw = cross(sub(pm, p0), sub(p1, pm)) > 0
    if ccw:
        sm = (am - a0) % (2 * math.pi)
        sweep = (a1 - a0) % (2 * math.pi)
        if sweep < sm:
            sweep += 2 * math.pi
    else:
        sm = (a0 - am) % (2 * math.pi)
        sweep = (a0 - a1) % (2 * math.pi)
        if sweep < sm:
            sweep += 2 * math.pi
        sweep = -sweep
    return Arc(c, r, a0, sweep)


def order_elements(els, tol=1e-4):
    """Chain Line/Arc elements end-to-start, flipping any that run backwards."""
    els = list(els)
    if len(els) < 2:
        return els
    out = [els.pop(0)]
    while els:
        end = out[-1].end()
        best_i, best_rev, best_d = 0, False, float('inf')
        for i, e in enumerate(els):
            d0, d1 = dist(end, e.start()), dist(end, e.end())
            if d0 < best_d:
                best_i, best_rev, best_d = i, False, d0
            if d1 < best_d:
                best_i, best_rev, best_d = i, True, d1
        e = els.pop(best_i)
        out.append(e.reversed() if best_rev else e)
    return out


# ---------------------------------------------------------------- loops

class Loop(object):
    """Closed boundary. elements: list of Line/Arc in order, or a single Circle."""

    def __init__(self, elements, is_outer):
        self.elements = list(elements)
        self.is_outer = is_outer
        self._poly = None

    def is_circle(self):
        return len(self.elements) == 1 and self.elements[0].kind == 'circle'

    def polygon(self, max_seg=0.05):
        if self._poly is None:
            if self.is_circle():
                self._poly = self.elements[0].points(max_seg)
            else:
                pts = []
                for el in self.elements:
                    ep = el.points(max_seg)
                    if pts and dist(pts[-1], ep[0]) < JOIN_TOL * 10:
                        ep = ep[1:]
                    pts.extend(ep)
                if len(pts) > 1 and dist(pts[0], pts[-1]) < JOIN_TOL * 10:
                    pts.pop()
                self._poly = pts
        return self._poly

    def distance(self, p):
        return min(el.distance(p) for el in self.elements)

    def oriented(self):
        """Return a copy ordered so material is on the left (outer CCW, holes CW)."""
        if self.is_circle():
            return self
        area = signed_area(self.polygon())
        want_ccw = self.is_outer
        if (area > 0) == want_ccw:
            return self
        els = [e.reversed() for e in reversed(self.elements)]
        return Loop(els, self.is_outer)

    def bbox(self):
        pts = self.polygon()
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))


def signed_area(poly):
    a = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a / 2.0


def poly_perimeter(poly):
    n = len(poly)
    return sum(dist(poly[i], poly[(i + 1) % n]) for i in range(n))


def poly_centroid(poly):
    a = signed_area(poly)
    if abs(a) < EPS:
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        return (sum(xs) / len(xs), sum(ys) / len(ys))
    cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        f = x0 * y1 - x1 * y0
        cx += (x0 + x1) * f
        cy += (y0 + y1) * f
    return (cx / (6 * a), cy / (6 * a))


def point_in_poly(p, poly):
    x, y = p
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            xc = xi + (y - yi) * (xj - xi) / (yj - yi)
            if xc > x:
                inside = not inside
        j = i
    return inside


def point_in_region(p, outer, holes):
    if not point_in_poly(p, outer):
        return False
    for h in holes:
        if point_in_poly(p, h):
            return False
    return True


def interior_point(outer, holes=()):
    """A point safely inside the polygon-with-holes (even-odd). None if degenerate."""
    c = poly_centroid(outer)
    loops = [outer] + list(holes)
    if point_in_region(c, outer, holes) and _clearance(c, loops) > 1e-5:
        return c
    ys = [p[1] for p in outer]
    y0, y1 = min(ys), max(ys)
    best = None
    best_w = 0.0
    for k in range(1, 16):
        # sample scan lines spread out from the middle
        frac = 0.5 + ((-1) ** k) * (k // 2) / 16.0
        y = y0 + (y1 - y0) * frac + 1.234e-7
        xs = []
        for poly in loops:
            n = len(poly)
            for i in range(n):
                xa, ya = poly[i]
                xb, yb = poly[(i + 1) % n]
                if (ya > y) != (yb > y):
                    xs.append(xa + (y - ya) * (xb - xa) / (yb - ya))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            w = xs[i + 1] - xs[i]
            if w > best_w:
                best_w = w
                best = ((xs[i] + xs[i + 1]) / 2.0, y)
    return best


def _clearance(p, loops):
    m = float('inf')
    for poly in loops:
        n = len(poly)
        for i in range(n):
            m = min(m, seg_dist(p, poly[i], poly[(i + 1) % n]))
    return m


def chain_polylines(parts, tol=1e-4):
    """Join stroke polylines (in any order/direction) into one closed polygon."""
    parts = [list(p) for p in parts if len(p) >= 2]
    if not parts:
        return []
    poly = parts.pop(0)
    while parts:
        end = poly[-1]
        best_i, best_rev, best_d = None, False, float('inf')
        for i, p in enumerate(parts):
            d0 = dist(end, p[0])
            d1 = dist(end, p[-1])
            if d0 < best_d:
                best_i, best_rev, best_d = i, False, d0
            if d1 < best_d:
                best_i, best_rev, best_d = i, True, d1
        p = parts.pop(best_i)
        if best_rev:
            p.reverse()
        poly.extend(p[1:] if best_d < tol else p)
    if len(poly) > 2 and dist(poly[0], poly[-1]) < tol:
        poly.pop()
    return poly


# ---------------------------------------------------------------- offsets

def left_offset(el, d):
    """Offset an element towards its left side by d. None if it collapses."""
    if el.kind == 'line':
        n = mul(left_normal(norm(sub(el.p1, el.p0))), d)
        return Line(add(el.p0, n), add(el.p1, n))
    if el.kind == 'arc':
        r = el.r - d if el.sweep > 0 else el.r + d
        if r <= 1e-5:
            return None
        return Arc(el.c, r, el.a0, el.sweep)
    raise ValueError(el.kind)


def offset_primitives(loop, d):
    """Draw primitives for the material-side offset of an oriented loop.

    Offsets are left untrimmed at convex corners (they cross each other) and joined with
    an arc at concave corners. Extra crossings only create small regions inside the
    margin band, which the classifier throws away.
    """
    prims = []
    if d <= 1e-6:
        # zero margin: the boundary itself
        for el in loop.elements:
            prims.append(to_prim(el))
        return prims
    if loop.is_circle():
        c = loop.elements[0]
        r = c.r - d if loop.is_outer else c.r + d
        if r > 1e-5:
            prims.append(('circle', c.c, r))
        return prims
    els = [e for e in loop.elements if e.length() > 1e-6]
    n = len(els)
    offs = [left_offset(e, d) for e in els]
    for o in offs:
        if o is not None:
            prims.append(to_prim(o))
    for i in range(n):
        e1, e2 = els[i], els[(i + 1) % n]
        v = e1.end()
        t1, t2 = e1.end_tangent(), e2.start_tangent()
        phi = math.atan2(cross(t1, t2), dot(t1, t2))   # signed turn angle
        n1, n2 = left_normal(t1), left_normal(t2)
        q1, q2 = add(v, mul(n1, d)), add(v, mul(n2, d))
        if abs(phi) < SMALL_TURN:
            if dist(q1, q2) > JOIN_TOL:
                prims.append(('line', q1, q2))
        elif phi < 0:
            # right turn = concave material corner: round join
            qm = add(v, mul(rotate(n1, phi / 2.0), d))
            prims.append(('arc3', q1, qm, q2))
        else:
            # convex corner: offsets cross. If a neighbour collapsed, close with a chord.
            if offs[i] is None or offs[(i + 1) % n] is None:
                if dist(q1, q2) > JOIN_TOL:
                    prims.append(('line', q1, q2))
    return prims


def to_prim(el):
    if el.kind == 'line':
        return ('line', el.p0, el.p1)
    if el.kind == 'arc':
        return ('arc3', el.start(), el.mid(), el.end())
    return ('circle', el.c, el.r)


# ---------------------------------------------------------------- rib patterns

class LineFamilies(object):
    """Infinite rib centrelines: families of parallel lines (triangle / square grids)."""

    def __init__(self, origin, angles, spacing):
        self.origin = origin
        self.normals = [(math.cos(a), math.sin(a)) for a in angles]
        self.spacing = spacing

    def rib_distance(self, p):
        best = float('inf')
        h = self.spacing
        for n in self.normals:
            t = dot(sub(p, self.origin), n)
            best = min(best, abs(t - h * round(t / h)))
        return best

    def primitives(self, bbox, half_w, clip_poly=None):
        x0, y0, x1, y1 = bbox
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        prims = []
        h = self.spacing
        for n in self.normals:
            dvec = (-n[1], n[0])
            ts = [dot(sub(c, self.origin), n) for c in corners]
            ss = [dot(sub(c, self.origin), dvec) for c in corners]
            smin, smax = min(ss) - 1.0, max(ss) + 1.0
            j0 = int(math.floor(min(ts) / h)) - 1
            j1 = int(math.ceil(max(ts) / h)) + 1
            for j in range(j0, j1 + 1):
                for off in (half_w, -half_w):
                    t = j * h + off
                    base = add(self.origin, mul(n, t))
                    a, b = add(base, mul(dvec, smin)), add(base, mul(dvec, smax))
                    for s0, s1 in clip_segment(a, b, clip_poly):
                        prims.append(('line', s0, s1))
        return prims


class HexGrid(object):
    """Honeycomb ribs. pitch = centre-to-centre distance of cells."""

    def __init__(self, origin, angle, pitch):
        self.origin = origin
        self.angle = angle
        self.a = pitch / 2.0                       # apothem of the full cell
        self.b1 = polar((0, 0), pitch, angle)
        self.b2 = polar((0, 0), pitch, angle + math.pi / 3)
        self.normals = [polar((0, 0), 1.0, angle + k * math.pi / 3) for k in range(6)]

    def _uv(self, p):
        v = sub(p, self.origin)
        det = cross(self.b1, self.b2)
        u = cross(v, self.b2) / det
        w = cross(self.b1, v) / det
        return u, w

    def center(self, i, j):
        return add(self.origin, add(mul(self.b1, i), mul(self.b2, j)))

    def nearest_center(self, p):
        u, w = self._uv(p)
        bi, bj = int(math.floor(u)), int(math.floor(w))
        best, bc = float('inf'), None
        for i in range(bi - 1, bi + 3):
            for j in range(bj - 1, bj + 3):
                c = self.center(i, j)
                dd = dist(c, p)
                if dd < best:
                    best, bc = dd, c
        return bc

    def rib_distance(self, p):
        c = self.nearest_center(p)
        v = sub(p, c)
        return abs(self.a - max(dot(v, n) for n in self.normals))

    def primitives(self, bbox, half_w, clip_poly=None):
        x0, y0, x1, y1 = bbox
        ap = self.a - half_w
        if ap <= 1e-5:
            return []
        rc = ap / math.cos(math.pi / 6)
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        uvs = [self._uv(c) for c in corners]
        i0 = int(math.floor(min(u for u, _ in uvs))) - 2
        i1 = int(math.ceil(max(u for u, _ in uvs))) + 2
        j0 = int(math.floor(min(w for _, w in uvs))) - 2
        j1 = int(math.ceil(max(w for _, w in uvs))) + 2
        prims = []
        pad = 2 * self.a
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                c = self.center(i, j)
                if c[0] < x0 - pad or c[0] > x1 + pad or c[1] < y0 - pad or c[1] > y1 + pad:
                    continue
                if clip_poly is not None and not point_in_region(c, clip_poly[0], clip_poly[1:]) \
                        and _clearance(c, clip_poly) > rc + 1e-3:
                    continue    # cell lies completely outside the plate or inside a cut-out
                vs = [polar(c, rc, self.angle + math.pi / 6 + k * math.pi / 3) for k in range(6)]
                for k in range(6):
                    prims.append(('line', vs[k], vs[(k + 1) % 6]))
        return prims


class SegmentRibs(object):
    """Custom ribs from sketch line segments (rib centrelines)."""

    def __init__(self, segments):
        self.segments = [(a, b) for a, b in segments if dist(a, b) > 1e-6]

    def rib_distance(self, p):
        if not self.segments:
            return float('inf')
        return min(seg_dist(p, a, b) for a, b in self.segments)

    def primitives(self, bbox, half_w, clip_poly=None):
        prims = []
        for a, b in self.segments:
            t = norm(sub(b, a))
            n = mul(left_normal(t), half_w)
            a1, b1 = add(a, n), add(b, n)
            a2, b2 = sub(a, n), sub(b, n)
            prims.append(('line', a1, b1))
            prims.append(('line', a2, b2))
            prims.append(('arc3', b1, add(b, mul(t, half_w)), b2))
            prims.append(('arc3', a2, sub(a, mul(t, half_w)), a1))
        return prims


class LatticeCells(LineFamilies):
    """Triangle / square grid drawn as separate closed cells instead of long rib lines.

    Long lines cross each other at every junction, and each little rib segment between
    junctions becomes its own sketch profile. Separate cells never cross, so Fusion has far
    fewer intersections and profiles to work through. Rib distance is unchanged.
    """

    def __init__(self, origin, angles, spacing, a1, a2, templates):
        LineFamilies.__init__(self, origin, angles, spacing)
        self.a1, self.a2 = a1, a2
        self.templates = templates

    def _pt(self, i, j):
        return add(self.origin, add(mul(self.a1, i), mul(self.a2, j)))

    def _uv(self, p):
        v = sub(p, self.origin)
        det = cross(self.a1, self.a2)
        return cross(v, self.a2) / det, cross(self.a1, v) / det

    def primitives(self, bbox, half_w, clip_poly=None):
        x0, y0, x1, y1 = bbox
        uvs = [self._uv(c) for c in [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]
        i0 = int(math.floor(min(u for u, _ in uvs))) - 1
        i1 = int(math.ceil(max(u for u, _ in uvs))) + 1
        j0 = int(math.floor(min(v for _, v in uvs))) - 1
        j1 = int(math.ceil(max(v for _, v in uvs))) + 1
        prims = []
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                for tpl in self.templates:
                    cell = [self._pt(i + di, j + dj) for di, dj in tpl]
                    c = poly_centroid(cell)
                    reach = max(dist(c, q) for q in cell)
                    if clip_poly is not None and not point_in_region(c, clip_poly[0], clip_poly[1:]) \
                            and _clearance(c, clip_poly) > reach:
                        continue    # cell completely outside the plate or inside a cut-out
                    inner = inset_convex(cell, half_w)
                    if inner is None:
                        continue
                    for k in range(len(inner)):
                        prims.append(('line', inner[k], inner[(k + 1) % len(inner)]))
        return prims


def inset_convex(poly, d):
    """Move every edge of a convex CCW polygon inwards by d. None if it vanishes."""
    if signed_area(poly) < 0:
        poly = poly[::-1]
    n = len(poly)
    lines = []
    for k in range(n):
        p, q = poly[k], poly[(k + 1) % n]
        t = norm(sub(q, p))
        nrm = left_normal(t)
        lines.append((add(p, mul(nrm, d)), t))
    out = []
    for k in range(n):
        (p1, t1), (p2, t2) = lines[k - 1], lines[k]
        den = cross(t1, t2)
        if abs(den) < EPS:
            return None
        s = cross(sub(p2, p1), t2) / den
        out.append(add(p1, mul(t1, s)))
    if signed_area(out) <= 1e-9:
        return None
    return out


def make_pattern(kind, origin, angle, pitch):
    """kind: 'triangle', 'hex', 'square' or 'none'."""
    if kind == 'triangle':
        h = pitch * math.sqrt(3) / 2.0
        angs = [angle + math.radians(a) for a in (30, 90, 150)]
        a1 = polar((0, 0), pitch, angle)
        a2 = polar((0, 0), pitch, angle + math.pi / 3)
        tris = [[(0, 0), (1, 0), (0, 1)], [(1, 0), (1, 1), (0, 1)]]
        return LatticeCells(origin, angs, h, a1, a2, tris)
    if kind == 'square':
        a1 = polar((0, 0), pitch, angle)
        a2 = polar((0, 0), pitch, angle + math.pi / 2)
        return LatticeCells(origin, [angle, angle + math.pi / 2], pitch, a1, a2,
                            [[(0, 0), (1, 0), (1, 1), (0, 1)]])
    if kind == 'hex':
        return HexGrid(origin, angle, pitch)
    return None


# ---------------------------------------------------------------- the pocket spec

class PocketSpec(object):
    """Everything needed to decide whether a point belongs to a pocket."""

    def __init__(self, outer, holes, edge_margin, hole_margin, rib_width, patterns):
        self.outer = outer.oriented()
        self.holes = [h.oriented() for h in holes]
        self.edge_margin = edge_margin
        self.hole_margin = hole_margin
        self.half_w = rib_width / 2.0
        self.patterns = [p for p in patterns if p is not None]
        self.outer_poly = self.outer.polygon()
        self.hole_polys = [h.polygon() for h in self.holes]
        self.hole_margins = [self.margin_for_hole(h) for h in self.holes]

    def margin_for_hole(self, h):
        # round holes (bolts, bearings) get the hole margin, other cut-outs the edge margin
        return self.hole_margin if h.is_circle() else self.edge_margin

    def bbox(self):
        return self.outer.bbox()

    def rib_distance(self, p):
        if not self.patterns:
            return float('inf')
        return min(pt.rib_distance(p) for pt in self.patterns)

    def clearances(self, p):
        """(edge clearance, hole clearance slack, rib slack); all must be >= 0."""
        e = self.outer.distance(p) - self.edge_margin
        hs = float('inf')
        for h, m in zip(self.holes, self.hole_margins):
            hs = min(hs, h.distance(p) - m)
        r = self.rib_distance(p) - self.half_w
        return e, hs, r

    def is_pocket_point(self, p):
        if not point_in_region(p, self.outer_poly, self.hole_polys):
            return False
        e, hs, r = self.clearances(p)
        return e > 0 and hs > 0 and r > 0

    def boundary_ok(self, poly, tol=1e-3):
        for p in poly:
            e, hs, r = self.clearances(p)
            if e < -tol or hs < -tol or r < -tol:
                return False
        return True

    def primitives(self):
        prims = []
        prims.extend(offset_primitives(self.outer, self.edge_margin))
        for h, m in zip(self.holes, self.hole_margins):
            prims.extend(offset_primitives(h, m))
        x0, y0, x1, y1 = self.bbox()
        pad = max(self.edge_margin, 0.1)
        bb = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        for pt in self.patterns:
            prims.extend(pt.primitives(bb, self.half_w, [self.outer_poly] + self.hole_polys))
        return clean_primitives(prims)


def clip_segment(a, b, polys, ext=0.05):
    """Parts of segment a-b inside the plate (outer loop minus holes), extended by ext.

    Rib lines only need to cross the margin offsets, which lie inside the plate, so any
    part outside the plate or inside a hole/cut-out just creates useless sketch profiles.
    polys: [outer polygon, hole polygon, ...] (even-odd).
    """
    if polys is None:
        return [(a, b)]
    ab = sub(b, a)
    L = length(ab)
    if L < EPS:
        return []
    lx0, lx1 = min(a[0], b[0]), max(a[0], b[0])
    ly0, ly1 = min(a[1], b[1]), max(a[1], b[1])
    ts = []
    for poly in polys:
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        if max(xs) < lx0 or min(xs) > lx1 or max(ys) < ly0 or min(ys) > ly1:
            continue
        n = len(poly)
        for i in range(n):
            p, q = poly[i], poly[(i + 1) % n]
            pq = sub(q, p)
            den = cross(ab, pq)
            if abs(den) < 1e-15:
                continue
            ap = sub(p, a)
            t = cross(ap, pq) / den
            u = cross(ap, ab) / den
            if 0.0 <= u < 1.0 and 0.0 <= t <= 1.0:
                ts.append(t)
    ts.sort()
    out = []
    e = ext / L
    for i in range(0, len(ts) - 1, 2):
        t0, t1 = max(0.0, ts[i] - e), min(1.0, ts[i + 1] + e)
        if out and t0 <= out[-1][1]:
            out[-1] = (out[-1][0], t1)       # merge overlapping intervals
        else:
            out.append((t0, t1))
    return [(add(a, mul(ab, t0)), add(a, mul(ab, t1))) for t0, t1 in out]


def clean_primitives(prims):
    out = []
    for p in prims:
        if p[0] == 'line' and dist(p[1], p[2]) < JOIN_TOL * 5:
            continue
        if p[0] == 'arc3' and (dist(p[1], p[3]) < JOIN_TOL * 5 or dist(p[1], p[2]) < JOIN_TOL * 5):
            continue
        out.append(p)
    return out


def evaluate_region(spec, outer_poly, hole_polys, min_size, fillet_r):
    """Classify one arrangement region. Returns (status, area).

    status: 'pocket', 'island' (pocket that would leave a floating boss),
            'small', 'rib' (not part of the pocket set) or 'bad' (margin check failed).
    """
    area = abs(signed_area(outer_poly)) - sum(abs(signed_area(h)) for h in hole_polys)
    per = poly_perimeter(outer_poly) + sum(poly_perimeter(h) for h in hole_polys)
    if area <= 0 or per <= 0:
        return 'rib', 0.0
    ip = interior_point(outer_poly, hole_polys)
    if ip is None or not spec.is_pocket_point(ip):
        return 'rib', area
    if hole_polys:
        return 'island', area
    # 4A/P is the inscribed-circle diameter for many convex shapes: a cheap size measure
    size = 4.0 * area / per
    if size < max(min_size, 2.4 * fillet_r):
        return 'small', area
    if not spec.boundary_ok(outer_poly):
        return 'bad', area
    return 'pocket', area


def quick_reject(area, perimeter, min_size, fillet_r):
    """Cheap pre-filter using only area and perimeter (no geometry access)."""
    if perimeter <= 0:
        return True
    return 4.0 * area / perimeter < max(min_size, 2.4 * fillet_r) * 0.98

"""
Culvert hydraulics by FHWA HDS-5: inlet control, outlet control and outlet velocity.

Everything here is in US customary units (ft, ft³/s), because the HDS-5 constants
and the Miscellaneous.md §4.5 equations are. Callers convert for display.
"""

from dataclasses import dataclass
from math import acos, pi, sin, sqrt


GRAVITY = 32.2
MANNING_US = 1.486
FRICTION_US = 29.0
UNSUBMERGED_LIMIT = 3.5
SUBMERGED_LIMIT = 4.0
# A circular pipe carries its greatest open-channel flow at this relative depth.
CIRCULAR_MAX_FLOW_DEPTH = 0.938
# HDS-5: the (dc + D) / 2 approximation is reliable while HW is at least 0.75 D.
OUTLET_APPROXIMATION_LIMIT = 0.75


def solve_increasing(function, low, high):
    """
    Bisection root of a function that rises from negative to positive.
    """

    for _ in range(80):

        middle = (low + high) / 2

        if function(middle) < 0:

            low = middle

        else:

            high = middle

    return (low + high) / 2


@dataclass(frozen=True)
class Barrel:
    """
    One circular (span = rise) or box barrel with its roughness, in feet.
    """

    shape: str
    span: float
    rise: float
    n: float

    @property
    def area(self):

        return pi * self.rise ** 2 / 4 if self.shape == "circular" else self.span * self.rise

    @property
    def full_radius(self):

        return self.rise / 4 if self.shape == "circular" else self.area / (2 * (self.span + self.rise))

    def section(self, depth):
        """
        Flow area, wetted perimeter and top width of a partly full barrel.
        """

        if self.shape == "box": return self.span * depth, self.span + 2 * depth, self.span

        angle = 2 * acos(max(-1.0, min(1.0, 1 - 2 * depth / self.rise)))
        area = self.rise ** 2 / 8 * (angle - sin(angle))

        return area, self.rise * angle / 2, self.rise * sin(angle / 2)

    def critical_depth(self, Q):

        def excess(depth):

            area, _, top = self.section(depth)

            return Q * Q * top - GRAVITY * area ** 3

        if excess(self.rise * (1 - 1e-9)) > 0: return self.rise

        return solve_increasing(lambda depth: -excess(depth), self.rise * 1e-6, self.rise * (1 - 1e-9))

    def manning_flow(self, depth, slope):

        area, perimeter, _ = self.section(depth)

        return MANNING_US / self.n * area * (area / perimeter) ** (2 / 3) * sqrt(slope)

    def normal_depth(self, Q, slope):
        """
        Uniform-flow depth, or None when the barrel cannot carry Q with a free surface.
        """

        deepest = self.rise * (CIRCULAR_MAX_FLOW_DEPTH if self.shape == "circular" else 1.0)

        if self.manning_flow(deepest, slope) < Q: return None

        return solve_increasing(lambda depth: self.manning_flow(depth, slope) - Q, self.rise * 1e-6, deepest)


@dataclass(frozen=True)
class Inlet:
    """
    One HDS-5 Table A.1 row (form 1) with its entrance loss coefficient.
    """

    K: float
    M: float
    c: float
    Y: float
    slope_correction: float
    ke: float


def inlet_headwater(barrel, inlet, Q, slope):
    """
    Headwater depth above the inlet invert for inlet control (HDS-5 Appendix A).
    """

    intensity = Q / (barrel.area * sqrt(barrel.rise))
    correction = inlet.slope_correction * slope

    def unsubmerged(value):

        flow = value * barrel.area * sqrt(barrel.rise)
        depth = barrel.critical_depth(flow)
        velocity = flow / barrel.section(depth)[0]
        critical_head = depth + velocity ** 2 / (2 * GRAVITY)

        return critical_head / barrel.rise + inlet.K * value ** inlet.M + correction

    def submerged(value):

        return inlet.c * value ** 2 + inlet.Y + correction

    if intensity <= UNSUBMERGED_LIMIT:

        ratio = unsubmerged(intensity)

    elif intensity >= SUBMERGED_LIMIT:

        ratio = submerged(intensity)

    else:

        lower = unsubmerged(UNSUBMERGED_LIMIT)
        upper = submerged(SUBMERGED_LIMIT)
        ratio = lower + (intensity - UNSUBMERGED_LIMIT) / (SUBMERGED_LIMIT - UNSUBMERGED_LIMIT) * (upper - lower)

    return max(ratio, 0.0) * barrel.rise


def outlet_headwater(barrel, inlet, Q, length, slope, tailwater):
    """
    Headwater depth for outlet control: HW = h0 + H − L S.
    """

    velocity = Q / barrel.area
    friction = FRICTION_US * barrel.n ** 2 * length / barrel.full_radius ** (4 / 3)
    losses = (1 + inlet.ke + friction) * velocity ** 2 / (2 * GRAVITY)
    critical = barrel.critical_depth(Q)
    h0 = max(tailwater, (critical + barrel.rise) / 2)

    return {"hw": max(h0 + losses - length * slope, 0.0), "H": losses, "h0": h0, "criticalDepth": critical}


def analyze_culvert(barrel, inlet, total_flow, barrels, length, slope, tailwater):
    """
    Controlling headwater and outlet velocity for identical barrels sharing the flow.
    """

    Q = total_flow / barrels
    inlet_hw = inlet_headwater(barrel, inlet, Q, slope)
    outlet = outlet_headwater(barrel, inlet, Q, length, slope, tailwater)
    outlet_controls = outlet["hw"] > inlet_hw
    headwater = max(outlet["hw"], inlet_hw)
    normal = barrel.normal_depth(Q, slope)

    if outlet_controls:

        depth = min(max(outlet["criticalDepth"], tailwater), barrel.rise)

    else:

        depth = normal if normal is not None else barrel.rise

    flow_area = barrel.area if depth >= barrel.rise else barrel.section(depth)[0]

    return {
        "flowPerBarrel": Q,
        "inletHw": inlet_hw,
        "outletHw": outlet["hw"],
        "hw": headwater,
        "hwOverD": headwater / barrel.rise,
        "control": "Outlet" if outlet_controls else "Inlet",
        "H": outlet["H"],
        "h0": outlet["h0"],
        "criticalDepth": outlet["criticalDepth"],
        "normalDepth": normal,
        "outletDepth": depth,
        "velocity": Q / flow_area,
        "approximate": outlet_controls and headwater < OUTLET_APPROXIMATION_LIMIT * barrel.rise,
    }


def channel_normal_depth(Q, bottom_width, side_slope, slope, n):
    """
    Normal depth in a trapezoidal downstream channel (Manning), used as tailwater.
    """

    def flow(depth):

        area = (bottom_width + side_slope * depth) * depth
        perimeter = bottom_width + 2 * depth * sqrt(1 + side_slope ** 2)

        return MANNING_US / n * area * (area / perimeter) ** (2 / 3) * sqrt(slope)

    high = 1.0

    while flow(high) < Q:

        high *= 2

    return solve_increasing(lambda depth: flow(depth) - Q, 1e-9, high)

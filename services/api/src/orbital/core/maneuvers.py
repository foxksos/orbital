"""Impulsive transfers between circular Earth orbits.

Geometry convention (docs/SCIENCE.md §2): both circular orbits share the line
of nodes (same RAAN Ω). The spacecraft departs at the ascending node
(argument of latitude u = 0) at t = 0. Every burn happens at a node (u = 0 or
u = π), so a plane change rotates the orbit about the line of nodes.

Each function returns a :class:`TransferPlan`: the burns, the coast arcs
between them and the orbits before and after every burn. Δv magnitudes come
from closed forms (Hohmann: from aerospace-mcp, so the UI and the assistant's
MCP tool agree). The tests check every magnitude against the vector
difference of the velocities before and after the burn.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from aerospace_mcp.integrations import orbits as _aerospace_orbits

from orbital.core.constants import SAME_INCLINATION_TOLERANCE_DEG, SAME_RADIUS_TOLERANCE_M
from orbital.core.kepler import Conic, Vec3, circular_speed, vis_viva_speed

BurnRole = Literal["departure", "intermediate", "arrival", "plane_change"]
PlaneChangeStrategy = Literal["separate", "combined_at_apoapsis"]
StrategyKind = Literal["hohmann", "bi_elliptic", "plane_change", "pure_plane_change"]


@dataclass(frozen=True, slots=True)
class Burn:
    role: BurnRole
    time_s: float
    latitude_arg_rad: float
    radius_m: float
    delta_v_ms: float
    plane_change_rad: float
    before: Conic
    after: Conic

    def position_m(self) -> Vec3:
        return self.before.state_at_latitude_arg(self.latitude_arg_rad)[0]

    def delta_v_vector_ms(self) -> Vec3:
        """Velocity after minus velocity before, in ECI."""
        _, v0 = self.before.state_at_latitude_arg(self.latitude_arg_rad)
        _, v1 = self.after.state_at_latitude_arg(self.latitude_arg_rad)
        return (v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2])


@dataclass(frozen=True, slots=True)
class Coast:
    conic: Conic
    start_time_s: float
    start_latitude_arg_rad: float
    end_latitude_arg_rad: float

    @property
    def duration_s(self) -> float:
        """Coast arcs here always span half an orbit (apsis to apsis)."""
        return (
            self.conic.period_s
            * (self.end_latitude_arg_rad - self.start_latitude_arg_rad)
            / (2.0 * math.pi)
        )


@dataclass(frozen=True, slots=True)
class TransferPlan:
    strategy: StrategyKind
    plane_change_strategy: PlaneChangeStrategy | None
    initial: Conic
    target: Conic
    burns: tuple[Burn, ...]
    coasts: tuple[Coast, ...]

    @property
    def delta_v_total_ms(self) -> float:
        return math.fsum(b.delta_v_ms for b in self.burns)

    @property
    def time_of_flight_s(self) -> float:
        """From the first burn to the last."""
        return self.burns[-1].time_s - self.burns[0].time_s


def same_radius(r1_m: float, r2_m: float) -> bool:
    return abs(r1_m - r2_m) < SAME_RADIUS_TOLERANCE_M


def same_inclination(i1_rad: float, i2_rad: float) -> bool:
    return abs(i1_rad - i2_rad) < math.radians(SAME_INCLINATION_TOLERANCE_DEG)


def _combined_burn(speed_a: float, speed_b: float, angle_rad: float) -> float:
    """|Δv| between two velocities of given speeds separated by an angle (law of cosines)."""
    return math.sqrt(
        max(0.0, speed_a**2 + speed_b**2 - 2.0 * speed_a * speed_b * math.cos(angle_rad))
    )


def _half_orbit_time(semi_major_axis_m: float) -> float:
    return Conic(semi_major_axis_m, 0.0, 0.0, 0.0, 0.0).period_s / 2.0


def hohmann(r1_m: float, r2_m: float, inclination_rad: float, raan_rad: float) -> TransferPlan:
    """Coplanar two-impulse transfer along a half-ellipse tangent to both circles.

    Δv and time of flight come from aerospace-mcp (it reports signed Δv for a
    descending transfer; burns here carry magnitudes).
    """
    reference = _aerospace_orbits.hohmann_transfer(r1_m, r2_m)
    tof = float(reference["transfer_time_s"])
    initial = Conic.circular(r1_m, inclination_rad, raan_rad)
    target = Conic.circular(r2_m, inclination_rad, raan_rad)
    transfer = Conic.transfer(r1_m, r2_m, 0.0, inclination_rad, raan_rad)
    burns = (
        Burn(
            "departure",
            0.0,
            0.0,
            r1_m,
            abs(float(reference["delta_v1_ms"])),
            0.0,
            initial,
            transfer,
        ),
        Burn(
            "arrival",
            tof,
            math.pi,
            r2_m,
            abs(float(reference["delta_v2_ms"])),
            0.0,
            transfer,
            target,
        ),
    )
    return TransferPlan(
        "hohmann", None, initial, target, burns, (Coast(transfer, 0.0, 0.0, math.pi),)
    )


def pure_plane_change(
    radius_m: float, i1_rad: float, i2_rad: float, raan_rad: float
) -> TransferPlan:
    """Rotate a circular orbit's plane at a node: Δv = 2 v sin(Δi / 2)."""
    di = abs(i2_rad - i1_rad)
    initial = Conic.circular(radius_m, i1_rad, raan_rad)
    target = Conic.circular(radius_m, i2_rad, raan_rad)
    dv = 2.0 * circular_speed(radius_m) * math.sin(di / 2.0)
    burn = Burn("plane_change", 0.0, 0.0, radius_m, dv, di, initial, target)
    return TransferPlan("pure_plane_change", None, initial, target, (burn,), ())


def hohmann_with_plane_change(
    r1_m: float,
    r2_m: float,
    i1_rad: float,
    i2_rad: float,
    raan_rad: float,
    strategy: PlaneChangeStrategy,
) -> TransferPlan:
    """Hohmann transfer plus an inclination change, done where it is cheapest.

    ``combined_at_apoapsis``: the plane change merges with the burn at the
    transfer's apoapsis (arrival when climbing, departure when descending).
    ``separate``: the plane change is its own burn on the larger circular orbit.
    """
    if same_radius(r1_m, r2_m):
        raise ValueError("equal radii: use pure_plane_change")
    di = abs(i2_rad - i1_rad)
    climbing = r2_m > r1_m
    v1, v2 = circular_speed(r1_m), circular_speed(r2_m)
    a_t = (r1_m + r2_m) / 2.0
    vt1, vt2 = vis_viva_speed(r1_m, a_t), vis_viva_speed(r2_m, a_t)
    tof = _half_orbit_time(a_t)
    initial = Conic.circular(r1_m, i1_rad, raan_rad)
    target = Conic.circular(r2_m, i2_rad, raan_rad)

    # The transfer ellipse lies in the plane in force while coasting.
    transfer_inclination = i1_rad if climbing else i2_rad
    transfer = Conic.transfer(r1_m, r2_m, 0.0, transfer_inclination, raan_rad)
    coasts = (Coast(transfer, 0.0, 0.0, math.pi),)

    burns: tuple[Burn, ...]
    if strategy == "combined_at_apoapsis":
        if climbing:
            burns = (
                Burn("departure", 0.0, 0.0, r1_m, abs(vt1 - v1), 0.0, initial, transfer),
                Burn(
                    "arrival", tof, math.pi, r2_m, _combined_burn(vt2, v2, di), di, transfer, target
                ),
            )
        else:
            burns = (
                Burn(
                    "departure", 0.0, 0.0, r1_m, _combined_burn(v1, vt1, di), di, initial, transfer
                ),
                Burn("arrival", tof, math.pi, r2_m, abs(v2 - vt2), 0.0, transfer, target),
            )
    elif climbing:
        parked = Conic.circular(r2_m, i1_rad, raan_rad)
        burns = (
            Burn("departure", 0.0, 0.0, r1_m, abs(vt1 - v1), 0.0, initial, transfer),
            Burn("arrival", tof, math.pi, r2_m, abs(v2 - vt2), 0.0, transfer, parked),
            Burn(
                "plane_change",
                tof,
                math.pi,
                r2_m,
                2.0 * v2 * math.sin(di / 2.0),
                di,
                parked,
                target,
            ),
        )
    else:
        rotated = Conic.circular(r1_m, i2_rad, raan_rad)
        burns = (
            Burn(
                "plane_change", 0.0, 0.0, r1_m, 2.0 * v1 * math.sin(di / 2.0), di, initial, rotated
            ),
            Burn("departure", 0.0, 0.0, r1_m, abs(v1 - vt1), 0.0, rotated, transfer),
            Burn("arrival", tof, math.pi, r2_m, abs(vt2 - v2), 0.0, transfer, target),
        )
    return TransferPlan("plane_change", strategy, initial, target, burns, coasts)


def bi_elliptic(
    r1_m: float,
    r2_m: float,
    rb_m: float,
    i1_rad: float,
    i2_rad: float,
    raan_rad: float,
) -> TransferPlan:
    """Three-impulse transfer through an intermediate apoapsis r_b ≥ max(r₁, r₂).

    Any plane change is combined with the middle burn at r_b, where the
    spacecraft is slowest.
    """
    if rb_m < max(r1_m, r2_m):
        raise ValueError("r_b must be at least the larger of the two radii")
    di = abs(i2_rad - i1_rad)
    a1, a2 = (r1_m + rb_m) / 2.0, (r2_m + rb_m) / 2.0
    initial = Conic.circular(r1_m, i1_rad, raan_rad)
    target = Conic.circular(r2_m, i2_rad, raan_rad)
    outbound = Conic.transfer(r1_m, rb_m, 0.0, i1_rad, raan_rad)
    inbound = Conic.transfer(rb_m, r2_m, math.pi, i2_rad, raan_rad)
    t1, t2 = _half_orbit_time(a1), _half_orbit_time(a2)
    burns = (
        Burn(
            "departure",
            0.0,
            0.0,
            r1_m,
            abs(vis_viva_speed(r1_m, a1) - circular_speed(r1_m)),
            0.0,
            initial,
            outbound,
        ),
        Burn(
            "intermediate",
            t1,
            math.pi,
            rb_m,
            _combined_burn(vis_viva_speed(rb_m, a1), vis_viva_speed(rb_m, a2), di),
            di,
            outbound,
            inbound,
        ),
        Burn(
            "arrival",
            t1 + t2,
            2.0 * math.pi,
            r2_m,
            abs(vis_viva_speed(r2_m, a2) - circular_speed(r2_m)),
            0.0,
            inbound,
            target,
        ),
    )
    coasts = (Coast(outbound, 0.0, 0.0, math.pi), Coast(inbound, t1, math.pi, 2.0 * math.pi))
    return TransferPlan("bi_elliptic", None, initial, target, burns, coasts)


def best_two_impulse(
    r1_m: float, r2_m: float, i1_rad: float, i2_rad: float, raan_rad: float
) -> TransferPlan:
    """The cheapest Hohmann-family plan for these orbits.

    Hohmann when coplanar, a pure plane change when the radii are equal, and
    otherwise the Hohmann transfer with the plane change combined at apoapsis
    (never more expensive than the separate burn, by the triangle inequality).
    """
    if same_radius(r1_m, r2_m):
        return pure_plane_change(r1_m, i1_rad, i2_rad, raan_rad)
    if same_inclination(i1_rad, i2_rad):
        return hohmann(r1_m, r2_m, i1_rad, raan_rad)
    return hohmann_with_plane_change(r1_m, r2_m, i1_rad, i2_rad, raan_rad, "combined_at_apoapsis")

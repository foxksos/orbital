"""Two-body conic geometry: states, anomalies, flight times and drawing samples.

All angles are radians and all lengths meters. Orbits are closed
(0 <= e < 1) and Earth-centered; positions and velocities are in ECI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from orbital.core.constants import MU_EARTH_M3S2, TWO_PI

Vec3 = tuple[float, float, float]

#: Upper bound on samples for one arc, whatever the eccentricity.
MAX_SAMPLES_PER_ARC = 4000


def wrap_two_pi(angle: float) -> float:
    """``angle`` in [0, 2π)."""
    wrapped = math.fmod(angle, TWO_PI)
    return wrapped + TWO_PI if wrapped < 0 else wrapped


def circular_speed(radius_m: float) -> float:
    return math.sqrt(MU_EARTH_M3S2 / radius_m)


def vis_viva_speed(radius_m: float, semi_major_axis_m: float) -> float:
    """Speed at ``radius_m`` on a conic of semi-major axis ``a``: v² = μ (2/r − 1/a)."""
    return math.sqrt(MU_EARTH_M3S2 * (2.0 / radius_m - 1.0 / semi_major_axis_m))


def eccentric_from_true(true_anomaly: float, eccentricity: float) -> float:
    """Eccentric anomaly E for true anomaly ν, on the same revolution as ν."""
    e = eccentricity
    anomaly = 2.0 * math.atan2(
        math.sqrt(1.0 - e) * math.sin(true_anomaly / 2.0),
        math.sqrt(1.0 + e) * math.cos(true_anomaly / 2.0),
    )
    # atan2 lands in (-π, π]; E and ν always lie within π of each other.
    return anomaly + TWO_PI * round((true_anomaly - anomaly) / TWO_PI)


def true_from_eccentric(eccentric_anomaly: float, eccentricity: float) -> float:
    """True anomaly ν for eccentric anomaly E, on the same revolution as E."""
    e = eccentricity
    anomaly = 2.0 * math.atan2(
        math.sqrt(1.0 + e) * math.sin(eccentric_anomaly / 2.0),
        math.sqrt(1.0 - e) * math.cos(eccentric_anomaly / 2.0),
    )
    return anomaly + TWO_PI * round((eccentric_anomaly - anomaly) / TWO_PI)


def mean_from_eccentric(eccentric_anomaly: float, eccentricity: float) -> float:
    """Kepler's equation: M = E − e sin E."""
    return eccentric_anomaly - eccentricity * math.sin(eccentric_anomaly)


def eccentric_from_mean(mean_anomaly: float, eccentricity: float) -> float:
    """Solve Kepler's equation for E on the same revolution as M (Newton's method).

    The starting value M + 0.85 e sign(sin M) (Danby) converges in a few steps
    for every closed orbit, including e close to 1.
    """
    e = eccentricity
    m = math.remainder(mean_anomaly, TWO_PI)
    eccentric = m + 0.85 * e * math.copysign(1.0, math.sin(m)) if e > 0 else m
    for _ in range(50):
        step = (eccentric - e * math.sin(eccentric) - m) / (1.0 - e * math.cos(eccentric))
        eccentric -= step
        if abs(step) < 1e-15:
            break
    return eccentric + (mean_anomaly - m)


@dataclass(frozen=True, slots=True)
class Conic:
    """A closed Earth-centered orbit, oriented in ECI by (i, Ω, ω)."""

    semi_major_axis_m: float
    eccentricity: float
    inclination_rad: float
    raan_rad: float
    arg_periapsis_rad: float

    def __post_init__(self) -> None:
        if not self.semi_major_axis_m > 0:
            raise ValueError("semi-major axis must be positive")
        if not 0.0 <= self.eccentricity < 1.0:
            raise ValueError("eccentricity must be in [0, 1)")

    @classmethod
    def circular(cls, radius_m: float, inclination_rad: float, raan_rad: float) -> Conic:
        """A circular orbit; its argument of latitude counts from the ascending node."""
        return cls(radius_m, 0.0, inclination_rad, raan_rad, 0.0)

    @classmethod
    def transfer(
        cls,
        from_radius_m: float,
        to_radius_m: float,
        from_latitude_arg_rad: float,
        inclination_rad: float,
        raan_rad: float,
    ) -> Conic:
        """Half-ellipse tangent to circles at both ends.

        It leaves ``from_radius_m`` at argument of latitude u and arrives at
        ``to_radius_m`` at u + π. The periapsis is at the smaller radius.
        """
        a = (from_radius_m + to_radius_m) / 2.0
        e = abs(to_radius_m - from_radius_m) / (from_radius_m + to_radius_m)
        periapsis_at = (
            from_latitude_arg_rad
            if from_radius_m <= to_radius_m
            else from_latitude_arg_rad + math.pi
        )
        return cls(a, e, inclination_rad, raan_rad, wrap_two_pi(periapsis_at))

    @property
    def semi_latus_rectum_m(self) -> float:
        return self.semi_major_axis_m * (1.0 - self.eccentricity**2)

    @property
    def periapsis_radius_m(self) -> float:
        return self.semi_major_axis_m * (1.0 - self.eccentricity)

    @property
    def apoapsis_radius_m(self) -> float:
        return self.semi_major_axis_m * (1.0 + self.eccentricity)

    @property
    def mean_motion_rad_s(self) -> float:
        return math.sqrt(MU_EARTH_M3S2 / self.semi_major_axis_m**3)

    @property
    def period_s(self) -> float:
        return TWO_PI / self.mean_motion_rad_s

    @property
    def specific_energy_j_kg(self) -> float:
        return -MU_EARTH_M3S2 / (2.0 * self.semi_major_axis_m)

    @property
    def specific_angular_momentum_m2_s(self) -> float:
        return math.sqrt(MU_EARTH_M3S2 * self.semi_latus_rectum_m)

    def radius_at(self, true_anomaly: float) -> float:
        return self.semi_latus_rectum_m / (1.0 + self.eccentricity * math.cos(true_anomaly))

    def true_anomaly_at(self, latitude_arg: float) -> float:
        """True anomaly ν at argument of latitude u (u = ω + ν), in [0, 2π)."""
        return wrap_two_pi(latitude_arg - self.arg_periapsis_rad)

    def _plane_axes(self) -> tuple[Vec3, Vec3]:
        """ECI unit vectors toward periapsis (P) and 90° ahead of it in the plane (Q)."""
        co, so = math.cos(self.raan_rad), math.sin(self.raan_rad)
        cw, sw = math.cos(self.arg_periapsis_rad), math.sin(self.arg_periapsis_rad)
        ci, si = math.cos(self.inclination_rad), math.sin(self.inclination_rad)
        p = (co * cw - so * sw * ci, so * cw + co * sw * ci, sw * si)
        q = (-co * sw - so * cw * ci, -so * sw + co * cw * ci, cw * si)
        return p, q

    def state_at(self, true_anomaly: float) -> tuple[Vec3, Vec3]:
        """ECI position (m) and velocity (m/s) at true anomaly ν."""
        p_axis, q_axis = self._plane_axes()
        r = self.radius_at(true_anomaly)
        cos_nu, sin_nu = math.cos(true_anomaly), math.sin(true_anomaly)
        scale = math.sqrt(MU_EARTH_M3S2 / self.semi_latus_rectum_m)
        x_pf, y_pf = r * cos_nu, r * sin_nu
        vx_pf, vy_pf = -scale * sin_nu, scale * (self.eccentricity + cos_nu)
        position = (
            x_pf * p_axis[0] + y_pf * q_axis[0],
            x_pf * p_axis[1] + y_pf * q_axis[1],
            x_pf * p_axis[2] + y_pf * q_axis[2],
        )
        velocity = (
            vx_pf * p_axis[0] + vy_pf * q_axis[0],
            vx_pf * p_axis[1] + vy_pf * q_axis[1],
            vx_pf * p_axis[2] + vy_pf * q_axis[2],
        )
        return position, velocity

    def state_at_latitude_arg(self, latitude_arg: float) -> tuple[Vec3, Vec3]:
        return self.state_at(self.true_anomaly_at(latitude_arg))

    def state_at_time(self, mean_anomaly_at_epoch: float, t_s: float) -> tuple[Vec3, Vec3]:
        """ECI position and velocity ``t_s`` after an epoch with mean anomaly M₀."""
        mean = mean_anomaly_at_epoch + self.mean_motion_rad_s * t_s
        eccentric = eccentric_from_mean(mean, self.eccentricity)
        return self.state_at(true_from_eccentric(eccentric, self.eccentricity))

    def time_since_periapsis_s(self, true_anomaly: float) -> float:
        """Time from periapsis to ν, in [0, period)."""
        eccentric = eccentric_from_true(wrap_two_pi(true_anomaly), self.eccentricity)
        return mean_from_eccentric(eccentric, self.eccentricity) / self.mean_motion_rad_s

    def flight_path_angle_rad(self, true_anomaly: float) -> float:
        """Angle between velocity and the local horizontal (positive while climbing)."""
        e = self.eccentricity
        return math.atan2(e * math.sin(true_anomaly), 1.0 + e * math.cos(true_anomaly))


@dataclass(frozen=True, slots=True)
class Polyline:
    """Sampled ECI positions with the time of each sample since the first."""

    t_s: tuple[float, ...]
    positions_m: tuple[Vec3, ...]


def sample_arc(
    conic: Conic, start_latitude_arg: float, end_latitude_arg: float, max_turn_rad: float
) -> Polyline:
    """Sample the coast from argument of latitude u₀ to u₁ (u₁ ≥ u₀) for drawing.

    Samples are uniform in eccentric anomaly E. Along an ellipse the direction of
    travel turns by dθ/dE = ab / (a² sin²E + b² cos²E) ≤ 1/√(1 − e²), the bound
    reached at both apsides, so a step of ``max_turn_rad · √(1 − e²)`` in E keeps
    every turn between samples within ``max_turn_rad`` and keeps the polyline
    smooth at periapsis and apoapsis alike.
    """
    if end_latitude_arg < start_latitude_arg:
        raise ValueError("an arc runs forward: end must not precede start")
    if not max_turn_rad > 0:
        raise ValueError("max_turn_rad must be positive")
    e = conic.eccentricity
    nu_start = conic.true_anomaly_at(start_latitude_arg)
    nu_end = nu_start + (end_latitude_arg - start_latitude_arg)
    e_start = eccentric_from_true(nu_start, e)
    e_span = eccentric_from_true(nu_end, e) - e_start
    steps = math.ceil(e_span / (max_turn_rad * math.sqrt(1.0 - e * e)) - 1e-9)
    steps = min(max(steps, 1), MAX_SAMPLES_PER_ARC - 1)
    m_start = mean_from_eccentric(e_start, e)
    times: list[float] = []
    positions: list[Vec3] = []
    for k in range(steps + 1):
        eccentric = e_start + e_span * k / steps
        times.append((mean_from_eccentric(eccentric, e) - m_start) / conic.mean_motion_rad_s)
        positions.append(conic.state_at(true_from_eccentric(eccentric, e))[0])
    return Polyline(tuple(times), tuple(positions))

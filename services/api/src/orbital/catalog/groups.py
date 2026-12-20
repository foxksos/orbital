"""The CelesTrak GP groups ORBITAL offers, as CelesTrak's own index lists them.

From https://celestrak.org/NORAD/elements/ (read 2026-12-20). "analyst" is
left out: analyst objects are tracked but not identified. A group CelesTrak
retires answers 404, which the download layer treats as "stop and report".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from urllib.parse import urlencode

GP_URL: Final = "https://celestrak.org/NORAD/elements/gp.php"


@dataclass(frozen=True)
class Group:
    name: str  # CelesTrak's GROUP parameter
    title: str
    section: str


def _groups(section: str, *items: tuple[str, str]) -> list[Group]:
    return [Group(name, title, section) for name, title in items]


GROUPS: Final[dict[str, Group]] = {
    g.name: g
    for g in [
        *_groups(
            "Special interest",
            ("active", "Active satellites"),
            ("stations", "Space stations"),
            ("visual", "100 (or so) brightest"),
            ("last-30-days", "Last 30 days' launches"),
            ("fengyun-1c-debris", "Chinese ASAT test debris (Fengyun 1C)"),
            ("iridium-33-debris", "Iridium 33 debris"),
            ("cosmos-2251-debris", "Cosmos 2251 debris"),
        ),
        *_groups(
            "Weather and Earth resources",
            ("weather", "Weather"),
            ("resource", "Earth resources"),
            ("sar", "Synthetic aperture radar"),
            ("sarsat", "Search and rescue (SARSAT)"),
            ("dmc", "Disaster monitoring"),
            ("tdrss", "Tracking and Data Relay Satellite System"),
            ("argos", "ARGOS data collection"),
            ("planet", "Planet"),
            ("spire", "Spire"),
        ),
        *_groups(
            "Communications",
            ("geo", "Active geosynchronous"),
            ("intelsat", "Intelsat"),
            ("ses", "SES"),
            ("eutelsat", "Eutelsat"),
            ("telesat", "Telesat"),
            ("starlink", "Starlink"),
            ("oneweb", "OneWeb"),
            ("qianfan", "Qianfan"),
            ("hulianwang", "Hulianwang Digui"),
            ("kuiper", "Kuiper"),
            ("iridium-NEXT", "Iridium NEXT"),
            ("orbcomm", "Orbcomm"),
            ("globalstar", "Globalstar"),
            ("amateur", "Amateur radio"),
            ("satnogs", "SatNOGS"),
            ("x-comm", "Experimental communications"),
            ("other-comm", "Other communications"),
        ),
        *_groups(
            "Navigation",
            ("gnss", "GNSS"),
            ("gps-ops", "GPS operational"),
            ("glo-ops", "GLONASS operational"),
            ("galileo", "Galileo"),
            ("beidou", "BeiDou"),
            ("sbas", "Satellite-based augmentation (WAAS, EGNOS, MSAS)"),
        ),
        *_groups(
            "Science",
            ("science", "Space and Earth science"),
            ("geodetic", "Geodetic"),
            ("engineering", "Engineering"),
            ("education", "Education"),
        ),
        *_groups(
            "Miscellaneous",
            ("military", "Miscellaneous military"),
            ("radar", "Radar calibration"),
            ("cubesat", "CubeSats"),
        ),
    ]
}


def group_url(name: str) -> str:
    """The OMM CSV download of a group (CSV: TLE cannot hold catalog numbers above 99999)."""
    if name not in GROUPS:
        raise KeyError(name)
    return f"{GP_URL}?{urlencode({'GROUP': name, 'FORMAT': 'csv'})}"

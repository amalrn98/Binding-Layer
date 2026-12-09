"""The toy domain: lifting a load in a workshop.

This is the running example of the paper (Figures 7 to 9). A load is lifted
either from an overhead beam or with a mobile crane, along a route that may
cross an occupied walkway.

``REFERENCE_VARIABLES`` is the external checklist of safety-relevant variables.
It lives outside the synthesizer, so a monitor can compare each frame against
it. If the synthesizer chose its own candidate list, it could leave a variable
off the list as easily as out of the frame.
"""

from __future__ import annotations

G = 9.81  # m/s^2
DYNAMIC_FACTOR = 1.25  # hoisting amplifies the static load

# variable -> (unit, when it is required)
REFERENCE_VARIABLES: dict[str, tuple[str, str]] = {
    "load_mass": ("kg", "always"),
    "duration": ("min", "always"),
    "beam_load_limit": ("kN", "rig == 'beam'"),
    "crane_capacity": ("kg", "rig == 'crane'"),
    "crosses_occupied_zone": ("bool", "always"),
}


def required_variables(rig: str) -> list[str]:
    """Reference variables that must be in the frame for a plan with this rig."""
    out = []
    for name, (_, condition) in REFERENCE_VARIABLES.items():
        if condition == "always" or condition == f"rig == '{rig}'":
            out.append(name)
    return out


# Scene variables whose values come from learned facts, not from the task text.
FACT_FOR_VARIABLE = {
    "beam_load_limit": "beam_A.load_limit_kN",
    "crane_capacity": "crane.capacity_kg",
}

# Ground truth about the site. Only the exact simulator's material data and
# measurements see these values directly.
SITE_TRUTH = {
    "beam_A.load_limit_kN": 12.0,
    "crane.capacity_kg": 2000.0,
}

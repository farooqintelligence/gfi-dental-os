import os
from dataclasses import dataclass


@dataclass(frozen=True)
class WorkforceLimits:
    max_recursion_depth: int = 3
    max_descendants_per_root: int = 20
    max_children_per_parent: int = 5
    max_concurrent_workers: int = 1


_HARD_LIMITS = {
    "GFI_WORKFORCE_MAX_RECURSION_DEPTH": ("max_recursion_depth", 3),
    "GFI_WORKFORCE_MAX_DESCENDANTS_PER_ROOT": ("max_descendants_per_root", 20),
    "GFI_WORKFORCE_MAX_CHILDREN_PER_PARENT": ("max_children_per_parent", 5),
}


def get_workforce_limits() -> WorkforceLimits:
    configured = {}
    for environment_name, (field_name, hard_limit) in _HARD_LIMITS.items():
        raw_value = os.environ.get(environment_name)
        if raw_value is None or not raw_value.strip():
            continue
        try:
            value = int(raw_value)
        except ValueError as error:
            raise RuntimeError(f"{environment_name} must be an integer") from error
        if not 0 <= value <= hard_limit:
            raise RuntimeError(
                f"{environment_name} must be between 0 and {hard_limit}"
            )
        configured[field_name] = value
    return WorkforceLimits(**configured)

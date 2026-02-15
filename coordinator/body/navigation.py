"""
Navigator - handles travel between named locations.

Resolves location names to coordinates from config, computes movement
commands, and tracks whether the agent has arrived.
"""

import math
from typing import Dict, Any, Optional, Tuple


class Navigator:
    """
    Handles navigation between named locations.

    Uses the locations dict from config.yaml to resolve names to coordinates.
    """

    # How close (in tiles) to consider "arrived"
    ARRIVAL_THRESHOLD = 5

    def __init__(self, locations: Dict[str, Dict[str, Any]]):
        self.locations = locations

        # Build name -> coords lookup (case-insensitive)
        self._lookup: Dict[str, Dict[str, int]] = {}
        for key, data in locations.items():
            coords = {"x": data["x"], "y": data["y"], "z": data.get("z", 0)}
            self._lookup[key.lower()] = coords
            if "name" in data:
                self._lookup[data["name"].lower()] = coords

    def resolve_location(self, name: str) -> Optional[Dict[str, int]]:
        """Resolve a location name to coordinates."""
        key = name.lower().strip()

        # Direct match
        if key in self._lookup:
            return self._lookup[key]

        # Fuzzy substring match
        for loc_name, coords in self._lookup.items():
            if key in loc_name or loc_name in key:
                return coords

        return None

    def move_toward(self, destination: str, current_pos: Dict[str, int]) -> Optional[Dict[str, Any]]:
        """
        Generate a move command toward a named destination.

        Returns a command dict or None if the destination is unknown.
        """
        coords = self.resolve_location(destination)
        if not coords:
            return None

        return {
            "type": "move",
            "x": coords["x"],
            "y": coords["y"],
            "z": coords["z"],
        }

    def is_at(self, location: str, current_pos: Dict[str, int],
              threshold: int = None) -> bool:
        """Check if current position is at (or near) a named location."""
        if threshold is None:
            threshold = self.ARRIVAL_THRESHOLD

        coords = self.resolve_location(location)
        if not coords:
            return False

        return self._distance(current_pos, coords) <= threshold

    def distance_to(self, location: str, current_pos: Dict[str, int]) -> Optional[float]:
        """Get distance from current position to a named location."""
        coords = self.resolve_location(location)
        if not coords:
            return None
        return self._distance(current_pos, coords)

    def nearest_location(self, current_pos: Dict[str, int],
                         exclude: set = None) -> Optional[Tuple[str, float]]:
        """Find the nearest named location. Returns (name, distance) or None."""
        exclude = exclude or set()
        best_name = None
        best_dist = float("inf")

        seen_coords = set()
        for name, coords in self._lookup.items():
            coord_key = (coords["x"], coords["y"])
            if coord_key in seen_coords or name in exclude:
                continue
            seen_coords.add(coord_key)

            dist = self._distance(current_pos, coords)
            if dist < best_dist:
                best_dist = dist
                best_name = name

        if best_name:
            return (best_name, best_dist)
        return None

    @staticmethod
    def _distance(a: Dict[str, int], b: Dict[str, int]) -> float:
        """Chebyshev distance (UO standard)."""
        return max(abs(a.get("x", 0) - b.get("x", 0)),
                   abs(a.get("y", 0) - b.get("y", 0)))

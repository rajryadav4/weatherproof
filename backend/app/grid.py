"""The city grid: about 220 m x 225 m blocks over Seattle. Hazard exposure, terrain and the simulator share it."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .geo import Pt


@dataclass(frozen=True)
class Grid:
    lat0: float = 47.48
    lng0: float = -122.46
    dlat: float = 0.002
    dlng: float = 0.003
    rows: int = 135
    cols: int = 80

    def cell(self, lat: float, lng: float) -> int:
        row = math.floor((lat - self.lat0) / self.dlat)
        col = math.floor((lng - self.lng0) / self.dlng)
        if not (0 <= row < self.rows and 0 <= col < self.cols):
            return -1
        return row * 100 + col

    def center(self, cell: int) -> Pt:
        row, col = divmod(cell, 100)
        return self.lat0 + (row + 0.5) * self.dlat, self.lng0 + (col + 0.5) * self.dlng

    def ring(self, cell: int) -> list[list[float]]:
        """Closed [lng, lat] ring of the cell, for GeoJSON."""
        row, col = divmod(cell, 100)
        s, w = self.lat0 + row * self.dlat, self.lng0 + col * self.dlng
        n, e = s + self.dlat, w + self.dlng
        return [[round(w, 6), round(s, 6)], [round(e, 6), round(s, 6)], [round(e, 6), round(n, 6)],
                [round(w, 6), round(n, 6)], [round(w, 6), round(s, 6)]]


GRID = Grid()

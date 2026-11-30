# A01739410 – Franco De Escondrillas
# A01739769 – Enrique Jiménez
# 2026-11-30

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING
import unicodedata
import bisect
import math

if TYPE_CHECKING:
    from agents.car_agent import CarAgent

# Geometría medida de assets/arc_de_triomphe/road_graph.json, en m sobre (x, z)
ETOILE_CENTER = (-2.403, 0.983)
ETOILE_RADII = (73.886, 71.182, 68.478, 65.774, 63.069)   # carril 0 (fuera) a 4 (dentro)
ETOILE_LANES = len(ETOILE_RADII)
RING_CENTER = (-3.25, 1.6)
RING_RADIUS = 166.9
RING_TURN_RADIUS = 8.0      # m, vuelta a la izquierda
ETOILE_TURN_RADIUS = 6.0    # m, vuelta a la derecha

# Calles 1 a 12 en sentido antihorario
AVENUES = (
    ("Avenue de Friedland",          (154.8, -25.3, 76.9, -12.0),   (76.6, -0.5, 155.1, -14.0)),
    ("Avenue Hoche",                 (130.8, -87.0, 63.7, -44.1),   (66.2, -38.6, 133.1, -81.3)),
    ("Avenue de Wagram",             (60.6, -145.6, 26.6, -73.6),   (36.4, -68.1, 70.3, -139.9)),
    ("Avenue Mac-Mahon",             (-23.6, -157.6, -16.4, -78.4), None),   # solo entra
    ("Avenue Carnot",                (-86.9, -135.2, -48.3, -65.0), (-45.5, -66.0, -83.7, -135.6)),
    ("Avenue de la Grande Armée",    (-150.1, -62.9, -77.4, -28.1), (-71.1, -38.4, -143.9, -73.2)),
    ("Avenue Foch",                  (-162.0, 25.7, -81.6, 11.4),   (-81.6, 4.0, -161.7, 18.3)),
    ("Avenue Victor Hugo",           (-135.7, 91.7, -68.3, 47.0),   (-71.2, 40.2, -139.0, 85.1)),
    ("Avenue Kléber",                (-68.7, 147.8, -33.7, 75.2),   (-39.9, 71.2, -74.9, 143.7)),
    ("Avenue d'Iéna",                (19.5, 160.8, 12.2, 80.1),     (0.9, 80.2, 8.2, 160.5)),
    ("Avenue Marceau",               None,                          (37.6, 69.3, 76.5, 139.9)),   # solo sale
    ("Avenue des Champs-Élysées",    (143.7, 65.5, 71.7, 31.0),     (66.0, 41.6, 138.0, 76.1)),
)
N_STREETS = len(AVENUES)


def wrap_angle(a: float) -> float:
    '''(Float) Lleva un ángulo a (−π, π].'''
    return math.atan2(math.sin(a), math.cos(a))


def avenue_key(avenue: str) -> str:
    '''(Str) Retorna el id corto de la avenida: "Avenue des Champs-Élysées" -> "champs_elysees".'''
    word = avenue.split()[-1].split("'")[-1]
    return unicodedata.normalize("NFKD", word).encode("ascii", "ignore").decode().lower().replace("-", "_")


@dataclass(frozen=True)
class Piece:
    '''Tramo de curvatura constante κ: recta (κ = 0) o arco, desde (x, z) con rumbo ψ.'''

    x: float
    z: float
    psi: float                          # ψ = atan2(−dz, dx)
    kappa: float                        # > 0 gira a la izquierda
    length: float

    def pose(self, t: float) -> tuple[float, float, float, float]:
        '''(Tuple) Retorna (x, z, ψ, κ) a t m del inicio.'''
        k, psi = self.kappa, self.psi + self.kappa * t
        if k == 0.0:
            return self.x + t * math.cos(psi), self.z - t * math.sin(psi), psi, 0.0
        return (self.x + (math.sin(psi) - math.sin(self.psi)) / k,
                self.z + (math.cos(psi) - math.cos(self.psi)) / k, psi, k)


@dataclass
class Lane:
    '''Carril: cadena de tramos más su topología.'''

    id: str
    pieces: list[Piece]
    loop: bool                          # glorietas: s da la vuelta
    street: int | None = None           # radios: calle 1..12
    exits: dict[int, tuple[float, str]] = field(default_factory=dict)  # calle -> (s de separación, radio)
    end_lane: str | None = None         # radios: anillo destino
    end_s: float = 0.0                  # radios: s en ese anillo
    start_lane: str | None = None       # radios: anillo origen
    start_s: float = 0.0
    stop_s: float = 0.0                 # radios: línea de ceda/alto, inicio de la vuelta final
    avenue: str = ""

    def __post_init__(self) -> None:
        self.starts = [0.0]
        for piece in self.pieces:
            self.starts.append(self.starts[-1] + piece.length)
        self.length = self.starts.pop()

    @property
    def tail_len(self) -> float:
        '''(Float) Retorna el largo de la vuelta final del radio.'''
        return self.length - self.stop_s

    def pose(self, s: float) -> tuple[float, float, float, float]:
        '''(Tuple) Retorna (x, z, ψ, κ) en s.'''
        s = s % self.length if self.loop else min(max(s, 0.0), self.length)
        i = bisect.bisect_right(self.starts, s) - 1
        return self.pieces[i].pose(s - self.starts[i])


def circle_lane(lane_id: str, center: tuple[float, float], radius: float) -> Lane:
    '''(Object) Retorna un anillo antihorario que empieza en su punto más al este.'''
    start = Piece(center[0] + radius, center[1], math.pi / 2, 1 / radius, 2 * math.pi * radius)
    return Lane(lane_id, [start], loop=True)


class RoadNetwork:
    '''Red vial: anillos concéntricos unidos por radios rectos con vueltas circulares.'''

    def __init__(self) -> None:
        self.lanes: dict[str, Lane] = {f"etoile_{k}": circle_lane(f"etoile_{k}", ETOILE_CENTER, r)
                                       for k, r in enumerate(ETOILE_RADII)}
        self.lanes["ring"] = circle_lane("ring", RING_CENTER, RING_RADIUS)
        for street, (avenue, line_in, line_out) in enumerate(AVENUES, start=1):
            for line, inbound in ((line_in, True), (line_out, False)):
                if line is not None:
                    self._add_spoke(street, avenue, line, inbound)

    def _add_spoke(self, street: int, avenue: str, line: tuple[float, ...], inbound: bool) -> None:
        '''(Void) Une los dos anillos con vuelta, recta y vuelta.'''
        src, dst = ("ring", "etoile_0") if inbound else ("etoile_0", "ring")
        x0, z0, x1, z1 = line
        n = math.hypot(x1 - x0, z1 - z0)
        d = ((x1 - x0) / n, (z1 - z0) / n)
        psi = math.atan2(-d[1], d[0])
        t0, s0, head = self._turn(src, (x0, z0), d, psi, inbound, leaving=True)
        t1, s1, tail = self._turn(dst, (x0, z0), d, psi, inbound, leaving=False)
        body = Piece(x0 + t0 * d[0], z0 + t0 * d[1], psi, 0.0, t1 - t0)
        lane_id = f"{avenue_key(avenue)}_{'in' if inbound else 'out'}"
        self.lanes[lane_id] = Lane(lane_id, [head, body, tail], loop=False, street=street, end_lane=dst,
                                   end_s=s1, start_lane=src, start_s=s0, stop_s=head.length + body.length,
                                   avenue=avenue)
        self.lanes[src].exits[street] = (s0, lane_id)

    def _turn(self, ring_id: str, p: tuple[float, float], d: tuple[float, float], psi_line: float,
              inbound: bool, leaving: bool) -> tuple[float, float, Piece]:
        '''(Tuple) Retorna (t en la recta p + t·d, s en el anillo, arco) de la vuelta tangente a ambos.'''
        ring = ring_id == "ring"
        (cx, cz), radius = (RING_CENTER, RING_RADIUS) if ring else (ETOILE_CENTER, ETOILE_RADII[0])
        turn_r = RING_TURN_RADIUS if ring else ETOILE_TURN_RADIUS
        side = 1 if ring else -1            # el anillo exterior se toca por dentro y la Étoile por fuera
        qx, qz = p[0] + side * turn_r * d[1] - cx, p[1] - side * turn_r * d[0] - cz
        b = qx * d[0] + qz * d[1]
        root = math.sqrt(b * b - (qx * qx + qz * qz - (radius - side * turn_r) ** 2))
        t = -b - root if inbound else -b + root          # el cruce del lado de la entrada
        phi = math.atan2(-(qz + t * d[1]), qx + t * d[0]) % (2 * math.pi)
        psi_ring = phi + math.pi / 2
        if leaving:
            x, z, psi, sweep = cx + radius * math.cos(phi), cz - radius * math.sin(phi), psi_ring, psi_line - psi_ring
        else:
            x, z, psi, sweep = p[0] + t * d[0], p[1] + t * d[1], psi_line, psi_ring - psi_line
        return t, radius * phi, Piece(x, z, psi, side / turn_r, turn_r * abs(wrap_angle(sweep)))

    # Consultas
    def has_exit(self, lane_id: str, street: int) -> bool:
        '''(Bool) Indica si la calle sale de esta glorieta ("etoile_0" o "ring").'''
        return street in self.lanes[lane_id].exits

    def spokes(self, kind: str) -> list[str]:
        '''(List) Retorna los ids de los radios "in" (a la Étoile) u "out" (al anillo).'''
        return sorted(k for k in self.lanes if k.endswith(f"_{kind}"))

    def plot(self, ax=None):
        '''(Object) Dibuja la vista superior para depurar, norte (−Z) arriba.'''
        import matplotlib.pyplot as plt
        import numpy as np

        ax = ax or plt.subplots(figsize=(7, 7))[1]
        for lane in self.lanes.values():
            pts = np.array([lane.pose(s)[:2] for s in np.linspace(0.0, lane.length, int(lane.length) + 2)])
            ax.plot(pts[:, 0], -pts[:, 1], color="0.75", lw=1.0, zorder=0)
        ax.set_aspect("equal")
        ax.set_xlabel("x (m, este)")
        ax.set_ylabel("−z (m, norte)")
        return ax


class LaneIndex:
    '''Coches de un carril ordenados por s.'''

    def __init__(self, lane: Lane) -> None:
        self.lane = lane
        self.s: list[float] = []
        self.cars: list[CarAgent] = []

    def add(self, s: float, car: CarAgent) -> None:
        i = bisect.bisect_left(self.s, s)
        self.s.insert(i, s)
        self.cars.insert(i, car)

    def remove(self, car: CarAgent) -> None:
        for i, c in enumerate(self.cars):
            if c is car:
                del self.s[i], self.cars[i]
                return

    def ahead(self, s: float, exclude: CarAgent | None, max_dist: float) -> tuple[float, CarAgent | None]:
        '''(Tuple) Retorna (distancia, coche) del siguiente adelante, o (inf, None).'''
        n = len(self.s)
        i = bisect.bisect_right(self.s, s)
        for k in range(n):
            j = i + k
            if j >= n:
                if not self.lane.loop:
                    break
                j -= n
            car = self.cars[j]
            if car is exclude:
                continue
            d = self.s[j] - s
            if self.lane.loop:
                d %= self.lane.length
            if d > max_dist:
                break
            return d, car
        return math.inf, None

    def window(self, s0: float, s1: float, exclude: CarAgent | None = None) -> bool:
        '''(Bool) Indica si algún coche (salvo `exclude`) está entre s0 y s1.'''
        for s, car in zip(self.s, self.cars):
            if car is exclude:
                continue
            if self.lane.loop:
                if (s - s0) % self.lane.length <= (s1 - s0) % self.lane.length:
                    return True
            elif s0 <= s <= s1:
                return True
        return False


def check_network(net: RoadNetwork) -> None:
    '''(Void) Comprueba la topología y que cada radio sea continuo en posición y rumbo.'''
    assert len(net.spokes("in")) == 11 and len(net.spokes("out")) == 11, (net.spokes("in"), net.spokes("out"))
    every = set(range(1, N_STREETS + 1))
    assert set(net.lanes["etoile_0"].exits) == every - {4}, "Mac-Mahon no sale de la Étoile"
    assert set(net.lanes["ring"].exits) == every - {11}, "Marceau no entra a la Étoile"
    for sid in net.spokes("in") + net.spokes("out"):
        lane = net.lanes[sid]
        joints = [(net.lanes[lane.start_lane].pose(lane.start_s), lane.pose(0.0))]
        joints += [(lane.pose(s - 1e-9), lane.pose(s)) for s in lane.starts[1:]]
        joints += [(lane.pose(lane.length), net.lanes[lane.end_lane].pose(lane.end_s))]
        for (xa, za, pa, _), (xb, zb, pb, _) in joints:
            assert math.hypot(xb - xa, zb - za) < 1e-3 and abs(wrap_angle(pb - pa)) < 1e-3, sid
        assert all(p.length > 0 for p in lane.pieces), sid
    print("OK")
    for k in [f"etoile_{k}" for k in range(ETOILE_LANES)] + ["ring"]:
        lane = net.lanes[k]
        print(f"  {k:9s} L = {lane.length:6.1f} m  salidas = {len(lane.exits):2d}")


if __name__ == "__main__":
    import matplotlib.pyplot as plt

    network = RoadNetwork()
    check_network(network)
    ax = network.plot()
    for sid in network.spokes("in") + network.spokes("out"):
        x, z, _, _ = network.lanes[sid].pose(network.lanes[sid].stop_s)
        ax.plot(x, -z, "o", ms=3, color="tab:red" if sid.endswith("_in") else "tab:blue")
    ax.set_title("Red vial: radios entrantes (rojo) y salientes (azul), en su línea de ceda/alto")
    plt.show()

# A01739410 – Franco De Escondrillas
# A01739769 – Enrique Jiménez
# 2026-11-30

from __future__ import annotations

from config import CYCLE_TIME, MIN_GREEN, SIM_DT
from agents.game_theory import Inform, green_split
from agents.car_agent import IDM_B
from dataclasses import dataclass
from math import pi, radians
import agentpy as ap

MAX_EXTENSION = 10.0     # s
BLINK_TIME = 2.8         # s
YELLOW_TIME = 2.0        # s

TRAFFIC_LIGHTS = (
    # avenida                     aproximación      x (m)    z (m)  rumbo de quien lo ve (º)
    ("Avenue de Friedland",       "ring",       167.0,   -11.5,    96.6),
    ("Avenue de Friedland",       "merge",      157.0,   -11.0,     9.7),
    ("Avenue de Friedland",       "outside",    165.0,   -31.0,  -170.3),
    ("Avenue Hoche",              "ring",       146.0,   -85.0,   120.0),
    ("Avenue Hoche",              "merge",      137.0,   -80.0,    32.6),
    ("Avenue Hoche",              "outside",    138.0,   -95.0,  -147.5),
    ("Avenue de Wagram",          "ring",        79.0,  -149.0,   153.6),
    ("Avenue de Wagram",          "merge",       74.0,  -141.0,    64.7),
    ("Avenue de Wagram",          "outside",     62.0,  -157.0,  -115.3),
    ("Avenue Mac-Mahon",          "ring",       -15.0,  -169.0,  -174.5),
    ("Avenue Mac-Mahon",          "outside",    -28.0,  -168.0,   -83.3),
    ("Avenue Carnot",             "ring",       -86.0,  -149.0,  -148.5),
    ("Avenue Carnot",             "merge",      -84.0,  -141.0,   118.8),
    ("Avenue Carnot",             "outside",    -95.0,  -144.0,   -61.2),
    ("Avenue de la Grande Armée", "ring",      -155.0,   -82.0,  -118.1),
    ("Avenue de la Grande Armée", "merge",     -146.0,   -77.0,   154.6),
    ("Avenue de la Grande Armée", "outside",   -162.0,   -65.0,   -25.8),
    ("Avenue Foch",               "ring",      -174.0,    16.0,   -83.1),
    ("Avenue Foch",               "merge",     -164.0,    15.0,  -170.4),
    ("Avenue Foch",               "outside",   -172.0,    31.0,     9.6),
    ("Avenue Victor Hugo",        "ring",      -150.0,    88.0,   -55.2),
    ("Avenue Victor Hugo",        "merge",     -142.0,    83.0,  -147.2),
    ("Avenue Victor Hugo",        "outside",   -143.0,   100.0,    32.8),
    ("Avenue Kléber",             "ring",       -84.0,   156.0,   -22.8),
    ("Avenue Kléber",             "merge",      -79.0,   145.0,  -116.0),
    ("Avenue Kléber",             "outside",    -72.0,   162.0,    63.8),
    ("Avenue d'Iéna",             "ring",         1.0,   172.0,   -10.0),
    ("Avenue d'Iéna",             "merge",        5.0,   164.0,   -83.7),
    ("Avenue d'Iéna",             "outside",     23.0,   171.0,    97.3),
    ("Avenue Marceau",            "ring",        80.0,   153.0,    29.3),
    ("Avenue Marceau",            "merge",       75.0,   144.0,   -61.1),
    ("Avenue des Champs-Élysées", "ring",       147.0,    84.5,    62.3),
    ("Avenue des Champs-Élysées", "merge",      138.0,    79.0,   -25.6),
    ("Avenue des Champs-Élysées", "outside",    154.0,    67.0,   154.4),
)

RING, MERGE = "RING", "MERGE"
PHASES = (RING, MERGE)
GREEN_STATES = ("green", "blinking_green")


@dataclass
class TrafficLight:
    '''Cabeza de un semáforo en una aproximación al anillo exterior.'''

    avenue: str
    approach: str               # "ring", "merge" u "outside"
    x: float
    z: float
    yaw: float                  # rad, alrededor de Y; los focos miran al tráfico
    state: str = "red"
    state_time: float = 0.0     # s

    def set_state(self, state: str) -> None:
        '''(Void) Cambia el estado y reinicia su tiempo.'''
        if state != self.state:
            self.state = state
            self.state_time = 0.0


def intersection_heads() -> dict[str, dict[str, TrafficLight]]:
    '''(Dict) Retorna las cabezas de TRAFFIC_LIGHTS por avenida y aproximación.'''
    heads: dict[str, dict[str, TrafficLight]] = {}
    for avenue, approach, x, z, heading in TRAFFIC_LIGHTS:
        heads.setdefault(avenue, {})[approach] = TrafficLight(avenue, approach, x, z, radians(heading) - pi / 2)
    return heads


class TrafficLightAgent(ap.Agent):
    '''Semáforo BDI de un cruce: fase RING (pasa el anillo) y MERGE (se incorpora el radio).'''

    def setup(self) -> None:
        '''(Void) Inicializa el estado del semáforo.'''
        self.avenue = ""
        self.ring_stop_s = 0.0
        self.heads: dict[str, TrafficLight] = {}
        self.phase = RING
        self.sub = "green"                  # green, blinking_green o yellow
        self.timer = 0.0
        self.inbox: list[Inform] = []
        self.queues = {RING: 0, MERGE: 0}
        self.budget = {RING: CYCLE_TIME, MERGE: MIN_GREEN}

    def receive(self, msg: Inform) -> None:
        '''(Void) Guarda un INFORM en la bandeja.'''
        self.inbox.append(msg)

    def head(self, phase: str) -> str:
        '''(Str) Retorna el estado de la luz que ve la fase.'''
        return self.sub if phase == self.phase else "red"

    def allows(self, phase: str, dist_stop: float, v: float) -> bool:
        '''(Bool) Retorna si un coche a dist_stop de la línea puede seguir.'''
        state = self.head(phase)
        if state in GREEN_STATES:
            return True
        if state == "yellow":                   # sigue solo si ya no alcanza a frenar
            return dist_stop < v * v / (2 * IDM_B)
        return False

    # BDI
    def perceive(self) -> None:
        '''(Void) Cuenta las colas por fase con los INFORM recibidos.'''
        self.queues = {RING: 0, MERGE: 0}
        for msg in self.inbox:
            self.queues[msg.content["phase"]] += 1
        self.inbox = []

    def deliberate(self) -> None:
        '''(Void) Reparte el verde entre fases con Shapley.'''
        share = green_split(self.queues, default=RING)
        for p in PHASES:
            self.budget[p] = max(MIN_GREEN, CYCLE_TIME * share[p])

    def wants_switch(self) -> bool:
        '''(Bool) Retorna si conviene cambiar de fase.'''
        other = MERGE if self.phase == RING else RING
        if self.timer < MIN_GREEN:
            return False
        if self.queues[MERGE] == 0:
            return self.phase == MERGE          # RING por default
        extension = MAX_EXTENSION if self.queues[self.phase] > 0 else 0.0
        if self.timer >= self.budget[self.phase] + extension:
            return True
        return self.timer >= self.budget[self.phase] and self.queues[self.phase] == 0 and self.queues[other] > 0

    def act(self) -> None:
        '''(Void) Avanza el plan verde → parpadeante → amarillo → otra fase.'''
        self.timer += SIM_DT
        if self.sub == "green" and self.wants_switch():
            self.sub, self.timer = "blinking_green", 0.0
        elif self.sub == "blinking_green" and self.timer >= BLINK_TIME:
            self.sub, self.timer = "yellow", 0.0
        elif self.sub == "yellow" and self.timer >= YELLOW_TIME:
            self.phase = MERGE if self.phase == RING else RING
            self.sub, self.timer = "green", 0.0
        self.sync_heads()

    def step(self) -> None:
        '''(Void) Un paso: percibe, delibera y actúa.'''
        self.perceive()
        self.deliberate()
        self.act()

    def sync_heads(self) -> None:
        '''(Void) Actualiza las cabezas dibujadas con el estado de cada fase.'''
        states = {"ring": self.head(RING), "merge": self.head(MERGE), "outside": self.head(MERGE)}
        for approach, head in self.heads.items():
            head.set_state(states[approach])

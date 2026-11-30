# A01739410 – Franco De Escondrillas
# A01739769 – Enrique Jiménez
# 2026-11-30

from __future__ import annotations

from config import CAR_LENGTH, ETOILE_DETOUR, MAX_SPEED, SIM_DT
from environment.road_network import N_STREETS, Lane, RoadNetwork
from agents.game_theory import ROLE_A, ROLE_B, Inform
import agentpy as ap
import numpy as np
import random
import math

# IDM
APPROACH_DIST = 60.0     # m antes del alto en que manda INFORM al semáforo
LOOKAHEAD = 120.0        # m
STOP_EPS = 0.5           # m/s, por debajo se considera detenido
MIN_GAP = 0.5            # m, por debajo frena de golpe
IDM_DELTA = 4
IDM_S0 = 2.0             # m
IDM_A = 1.5              # m/s², aceleración
IDM_B = 2.0              # m/s², frenado
IDM_T = 1.2              # s
WHEELBASE = (3.35 + 2.5) * (CAR_LENGTH / 9.85)   # m, del modelo 3D de visual/renderer.py

# Étoile: carriles
LANE_CHANGE_ARC = 2 * math.pi / 12  # rad reservados por carril para volver al 0
LANE_BY_STREETS = (2, 5, 8, 10)     # calles a avanzar para usar el carril 1, 2, 3 y 4
LANE_CHANGE_TIME = 2.0   # s
LANE_CHANGE_MIN_V = 5.0  # m/s, solo para dibujar: acota el ángulo del cambio de carril
MAX_STEER = math.radians(35.0)
GAP_FRONT = 8.0          # m
GAP_BACK = 10.0          # m

# Étoile: juego de dos roles
MIN_RIVAL_DIST = 10.0    # m, más cerca ya no se juega: se espera
DECISION_DIST = 30.0     # m antes de la línea de ceda
YIELD_TIMEOUT = 6.0      # s, evita esperas eternas
EXIT_SPACE = 15.0        # m libres en el radio de salida para entrar
T_CONFLICT = 4.0         # s, un coche de la glorieta que llega antes es rival

DRIVING, YIELDING, STOPPED, CHANGING_LANE = "DRIVING", "YIELDING", "STOPPED", "CHANGING_LANE"
STATES = (DRIVING, YIELDING, STOPPED, CHANGING_LANE)


def idm_acceleration(v: float, gap: float, v_lead: float) -> float:
    '''(Float) Retorna la aceleración IDM según la distancia y velocidad del líder.'''
    free = 1.0 - (v / MAX_SPEED) ** IDM_DELTA
    if math.isinf(gap):
        return IDM_A * free
    s_star = IDM_S0 + max(0.0, v * IDM_T + v * (v - v_lead) / (2 * math.sqrt(IDM_A * IDM_B)))
    return IDM_A * (free - (s_star / max(gap, 0.01)) ** 2)


class CarAgent(ap.Agent):
    '''Coche reactivo persistente: va de calle en calle y aprende de sus encuentros.'''

    def setup(self) -> None:
        '''(Void) Inicializa el estado del coche.'''
        self.lane_id = ""
        self.s = 0.0
        self.v = 0.0
        self.state = DRIVING
        self.street = 0                      # calle actual (la última, si va por glorieta)
        self.dest = 0                        # calle de este tramo
        self.goal = 0                        # difiere de dest si se desvía por la Étoile
        self.target_lane = 0
        self.crossed = False                 # ya cruzó la línea de ceda/alto
        self.may_cross = True
        self.encounter: dict | None = None   # juego en curso como B
        self.yield_line: tuple[float, CarAgent, float] | None = None  # como A: (s, B, desde)
        self.change_timer = 0.0
        self.prev_lane: str | None = None    # para mezclar la pose al cambiar de carril
        self.laps = 0
        self.counts = np.ones((2, 2))        # counts[rol][acción vista del rival]
        self.odometer = 0.0                  # m
        self.trip_start = 0.0
        self.trip_wait = 0.0
        self._gap = math.inf
        self.hue = random.random()           # `random` y no model.random: no altera la simulación

    # Utilidades
    @property
    def net(self) -> RoadNetwork:
        '''(Object) Retorna la red vial del modelo.'''
        return self.model.network

    @property
    def lane(self) -> Lane:
        '''(Object) Retorna el carril actual.'''
        return self.net.lanes[self.lane_id]

    @property
    def etoile_k(self) -> int | None:
        '''(None|Int) Retorna el índice del carril de la Étoile, o None si no va en ella.'''
        return int(self.lane_id[-1]) if self.lane_id.startswith("etoile_") else None

    def projected_s(self) -> float:
        '''(Float) Retorna la s proyectada en el anillo al que se incorpora (solo radios).'''
        return self.lane.end_s - (self.lane.length - self.s)

    def exit_from(self, ring: str) -> str:
        '''(Str) Retorna el radio que lleva a la calle destino desde la glorieta ring.'''
        return self.net.lanes[ring].exits[self.dest][1]

    @property
    def exit_id(self) -> str | None:
        '''(None|Str) Retorna el radio por el que saldrá de la glorieta, None si va por un radio.'''
        if not self.lane.loop:
            return None
        return self.exit_from("ring" if self.lane_id == "ring" else "etoile_0")

    def exit_s(self) -> float | None:
        '''(None|Float) Retorna la s de su salida en la glorieta.'''
        exit_id = self.exit_id
        return None if exit_id is None else self.net.lanes[exit_id].start_s

    def remaining_angle(self) -> float:
        '''(Float) Retorna el ángulo que falta hasta su salida en la Étoile (0..2π).'''
        # Los carriles de la Étoile son concéntricos y empiezan en el mismo ángulo
        exit_turn = self.exit_s() / self.net.lanes["etoile_0"].length
        return float((exit_turn - self.s / self.lane.length) % 1.0 * 2 * np.pi)

    def roll_street(self, ring: str) -> int:
        '''(Int) Retorna la siguiente calle destino, distinta de la actual y con salida desde ring.'''
        while True:
            street = self.model.random.randint(1, N_STREETS)
            if street != self.street and self.net.has_exit(ring, street):
                return street

    def plan_detour(self) -> None:
        '''(Void) Si el destino queda lejos por el anillo, desvía por la Étoile.'''
        if (ETOILE_DETOUR is None or (self.goal - self.street) % N_STREETS <= ETOILE_DETOUR
                or not self.net.has_exit("etoile_0", self.goal)):
            return
        self.dest = next(st for k in (1, 2)
                         if self.net.has_exit("ring", st := (self.street + k - 1) % N_STREETS + 1))

    def receive(self, msg: Inform) -> None:
        '''(Void) Suma un conteo en el rol propio con la acción del rival en el encuentro.'''
        if msg.topic == "merge_action":
            own_role = ROLE_B if msg.content["role"] == ROLE_A else ROLE_A
            self.counts[own_role, msg.content["action"]] += 1

    # Entrar a un carril
    def enter_lane(self, lane_id: str, s: float) -> None:
        '''(Void) Pasa al carril lane_id en s y actualiza la ruta si llega a una calle.'''
        prev = self.lane_id
        self.lane_id, self.s, self.crossed = lane_id, s, False
        self.change_timer = 0.0
        lane = self.lane
        if not lane.loop:
            if prev:
                self.model.finish_trip(self, "ring" if prev == "ring" else "etoile")
            self.street = lane.street
            if self.street == self.goal:
                self.goal = 0
            if not self.goal:
                self.goal = self.roll_street(lane.end_lane)
            self.dest = self.goal
            if lane.end_lane == "ring":
                self.plan_detour()
            self.trip_start, self.trip_wait = self.model.time, 0.0
        elif lane_id == "etoile_0" and prev.endswith("_in"):
            self.laps = 0
            self.target_lane = sum((self.dest - self.street) % N_STREETS >= cut for cut in LANE_BY_STREETS)

    # Decidir (con la foto del inicio del paso)
    def decide(self) -> None:
        '''(Void) Decide cruce, carril, aceleración y estado.'''
        if self.change_timer > 0:
            self.change_timer = max(0.0, self.change_timer - SIM_DT)

        # La línea de ceda dura hasta que el entrante cruza
        if self.yield_line is not None:
            _, entrant, since = self.yield_line
            e = entrant.encounter
            if (entrant.crossed or e is None or e["rival"] is not self or e["winner"] == ROLE_A
                    or self.model.time - since > YIELD_TIMEOUT):
                self.yield_line = None

        if not self.lane.loop and not self.crossed:
            self.may_cross = self.decide_crossing()
        if self.etoile_k is not None:
            self.lane_change()

        gap, v_lead, constraint = self.binding_gap()
        a = idm_acceleration(self.v, gap, v_lead)
        self.v = max(0.0, min(MAX_SPEED, self.v + a * SIM_DT))
        self._gap = gap

        if self.change_timer > 0:
            self.state = CHANGING_LANE
        elif constraint in (YIELDING, STOPPED) and gap < LOOKAHEAD:
            self.state = constraint
        else:
            self.state = DRIVING
        self.send_approach_inform()

    def decide_crossing(self) -> bool:
        '''(Bool) Retorna si puede cruzar su línea de ceda/alto: juego en la Étoile, semáforo en el anillo.'''
        lane = self.lane
        dist_stop = lane.stop_s - self.s
        end_idx = self.model.index[lane.end_lane]
        front = lane.end_s + CAR_LENGTH + MIN_GAP

        if lane.end_lane == "ring":                       # radio saliente: manda el semáforo
            light = self.model.light_of[self.lane_id]
            return light.allows("MERGE", dist_stop, self.v) and not self.merge_blocked()

        if dist_stop > DECISION_DIST or not self.is_first():   # todavía no decide: se acerca
            self.encounter = None
            return True
        # Sin espacio en el radio de salida debe ceder: evita el atasco total
        exit_id = self.exit_from("etoile_0")
        exit_idx, exit_lane = self.model.index[exit_id], self.net.lanes[exit_id]
        if (exit_idx.window(0.0, EXIT_SPACE)
                or len(exit_idx.cars) * (CAR_LENGTH + IDM_S0) > exit_lane.length - EXIT_SPACE):
            self.encounter = None
            return False

        if self.encounter is not None and not self.rival_coming():
            self.encounter = None                         # el rival ya pasó, salió o cambió de carril
        e = self.encounter
        waiting_rival = e["rival"] if e is not None and e["winner"] != ROLE_A else None
        blocked = end_idx.window(lane.end_s - lane.tail_len - MIN_RIVAL_DIST, front, exclude=waiting_rival)
        if e is None:
            if blocked:
                return False
            rival = self.find_rival()
            if rival is None:
                return True
            e = self.encounter = self.model.start_encounter(self, rival)
        elif e["winner"] == ROLE_B and e["rival"].yield_line is None:
            e["winner"] = ROLE_A                          # A se cansó de esperar
        elif e["winner"] is None and self.model.time >= e["retry_at"]:
            self.model.play_merge(self)
        return e["winner"] == ROLE_B and not blocked

    def merge_blocked(self) -> bool:
        '''(Bool) Retorna si hay conflicto en el anillo para incorporarse con verde.'''
        lane = self.lane
        idx = self.model.index["ring"]
        ring_len = idx.lane.length
        downstream = CAR_LENGTH + MIN_GAP
        upstream = lane.tail_len + CAR_LENGTH
        for s, car in zip(idx.s, idx.cars):
            if car.lane_id == self.lane_id:
                continue                                 # los de su radio los sigue el IDM
            past = (s - lane.end_s) % ring_len           # m después del punto de incorporación
            if past <= downstream:                       # quien ya pasó solo estorba si está detenido
                if car.v < STOP_EPS:
                    return True
            elif past >= ring_len - upstream:
                return True
        return False

    def is_first(self) -> bool:
        '''(Bool) Retorna si es el primero de su radio que aún no cruza la línea.'''
        return not any(c is not self and not c.crossed and c.s > self.s for c in self.model.index[self.lane_id].cars)

    def rival_coming(self) -> bool:
        '''(Bool) Retorna si el rival sigue en el carril 0 y aún no llega a la incorporación.'''
        rival = self.encounter["rival"]
        ring_len = self.net.lanes["etoile_0"].length
        return rival.lane_id == "etoile_0" and (self.lane.end_s - rival.s) % ring_len < ring_len / 2

    def find_rival(self) -> CarAgent | None:
        '''(None|Object) Retorna el coche A del carril 0 que llega en menos de T_CONFLICT s.'''
        lane = self.lane
        ring = self.net.lanes["etoile_0"]
        idx = self.model.index["etoile_0"]
        best, best_t = None, math.inf
        for s, car in zip(idx.s, idx.cars):
            if car.lane_id != "etoile_0":
                continue                                   # proyección de otro entrante
            d = (lane.end_s - s) % ring.length
            if d < lane.tail_len + MIN_RIVAL_DIST or d > MAX_SPEED * T_CONFLICT + lane.tail_len + MIN_RIVAL_DIST:
                continue
            ex = car.exit_s()
            if ex is not None and (ex - s) % ring.length < d:
                continue                                   # sale antes de llegar
            t = d / max(car.v, 0.1)
            if t < T_CONFLICT and t < best_t:
                best, best_t = car, t
        return best

    def lane_change(self) -> None:
        '''(Void) Cambia un carril a la vez hacia el objetivo, reservando arco para volver al 0.'''
        k = self.etoile_k
        if self.change_timer > 0:
            return
        rem = self.remaining_angle()
        if k > 0 and rem <= k * LANE_CHANGE_ARC:
            dest = f"etoile_{k - 1}"
        elif k < self.target_lane and rem > (k + 1) * LANE_CHANGE_ARC:
            dest = f"etoile_{k + 1}"
        else:
            return
        s_new = self.s * self.net.lanes[dest].length / self.lane.length   # mismo ángulo
        dest_idx = self.model.index[dest]
        if dest_idx.window(s_new - GAP_BACK, s_new + GAP_FRONT, exclude=self):
            return
        self.model.index[self.lane_id].remove(self)
        self.prev_lane = self.lane_id
        self.lane_id, self.s = dest, s_new
        dest_idx.add(s_new, self)
        self.change_timer = LANE_CHANGE_TIME

    def binding_gap(self) -> tuple[float, float, str]:
        '''(Tuple) Retorna (distancia, velocidad del líder, restricción) más restrictiva.'''
        lane = self.lane
        idx = self.model.index
        best = (math.inf, MAX_SPEED, DRIVING)

        def consider(gap: float, v_lead: float, kind: str) -> None:
            nonlocal best
            if gap < best[0]:
                best = (gap, v_lead, kind)

        if lane.loop:
            d, car = idx[self.lane_id].ahead(self.s, self, LOOKAHEAD)
            exits_here = self.dest in lane.exits
            d_exit = (self.exit_s() - self.s) % lane.length if exits_here else math.inf
            if car is not None and d <= d_exit + CAR_LENGTH:
                consider(d - CAR_LENGTH, car.v, DRIVING)
            if d_exit < LOOKAHEAD:
                d2, car2 = idx[self.exit_id].ahead(-1e-9, self, LOOKAHEAD - d_exit)
                if car2 is not None:
                    consider(d_exit + d2 - CAR_LENGTH, car2.v, DRIVING)
            if self.lane_id == "ring":
                light, d_stop = self.model.next_ring_light(self.s)
                if (light is not None and d_stop < min(LOOKAHEAD, d_exit)
                        and not light.allows("RING", d_stop, self.v)):
                    consider(d_stop, 0.0, STOPPED)
            if self.yield_line is not None:
                d_y = (self.yield_line[0] - self.s) % lane.length
                if d_y < LOOKAHEAD:
                    consider(d_y, 0.0, YIELDING)
        else:
            d, car = idx[self.lane_id].ahead(self.s, self, LOOKAHEAD)
            if car is not None:
                consider(d - CAR_LENGTH, car.v, DRIVING)
            if not self.crossed and not self.may_cross:
                consider(lane.stop_s - self.s, 0.0, STOPPED if lane.end_lane == "ring" else YIELDING)
            elif self.crossed:                             # en la curva final: ya cuenta el anillo
                end_len = self.net.lanes[lane.end_lane].length
                d2, car2 = idx[lane.end_lane].ahead(self.projected_s() % end_len, self, LOOKAHEAD)
                if car2 is not None:
                    consider(d2 - CAR_LENGTH, car2.v, DRIVING)
        return best

    def send_approach_inform(self) -> None:
        '''(Void) Manda INFORM al semáforo si está en su zona de aproximación.'''
        if self.lane_id == "ring":
            light, d_stop = self.model.next_ring_light(self.s)
            if light is not None and d_stop < APPROACH_DIST:
                light.receive(Inform(self.id, "approach", {"phase": "RING", "dist": d_stop, "v": self.v}))
        elif self.lane_id.endswith("_out") and not self.crossed:
            d_stop = self.lane.stop_s - self.s
            if d_stop < APPROACH_DIST:
                self.model.light_of[self.lane_id].receive(
                    Inform(self.id, "approach", {"phase": "MERGE", "dist": d_stop, "v": self.v}))

    # Moverse
    def move(self) -> None:
        '''(Void) Avanza ds y cambia de carril al llegar al final o a su salida.'''
        ds = self.v * SIM_DT
        if ds > self._gap - MIN_GAP:                       # nunca hay traslapes
            ds = max(0.0, self._gap - MIN_GAP)
            self.v = ds / SIM_DT
        self.odometer += ds
        if self.v < STOP_EPS:
            self.trip_wait += SIM_DT
        lane = self.lane
        s_old, s_new = self.s, self.s + ds

        if not lane.loop:
            if not self.crossed and s_new >= lane.stop_s and self.may_cross:
                self.crossed = True
                self.encounter = None
            if s_new >= lane.length:
                end_len = self.net.lanes[lane.end_lane].length
                self.enter_lane(lane.end_lane, (lane.end_s + s_new - lane.length) % end_len)
            else:
                self.s = s_new
            return

        if self.dest in lane.exits:
            d_exit = (self.exit_s() - s_old) % lane.length
            if d_exit <= ds:
                self.enter_lane(self.exit_id, ds - d_exit)
                return
        before = self.remaining_angle() if self.etoile_k else None
        self.s = s_new % lane.length
        if before is not None and self.remaining_angle() > before + np.pi:   # otra vuelta
            self.laps += 1

    # Dibujo (solo lectura)
    def render_pose(self) -> tuple[float, float, float, float]:
        '''(Tuple) Retorna (x, z, ψ, δ): posición, rumbo y giro de llantas, δ = atan(L·κ).'''
        x, z, psi, kappa = self.lane.pose(self.s)
        if self.change_timer > 0 and self.prev_lane:
            prev = self.net.lanes[self.prev_lane]                   # mismo ángulo en el carril anterior
            xo, zo, _, _ = prev.pose(self.s * prev.length / self.lane.length)
            w = 1 - self.change_timer / LANE_CHANGE_TIME   # 0 = aún en el carril anterior
            f, df, ddf = 3 * w**2 - 2 * w**3, 6 * w * (1 - w), 6 - 12 * w   # smoothstep
            # Desvío lateral e = (1 − f)·offset hacia la izquierda: ψ += atan(e'), κ += e''
            offset = -(xo - x) * math.sin(psi) - (zo - z) * math.cos(psi)
            x, z = x + (1 - f) * (xo - x), z + (1 - f) * (zo - z)
            v = max(self.v, LANE_CHANGE_MIN_V)
            psi += math.atan(-offset * df / (LANE_CHANGE_TIME * v))
            kappa += -offset * ddf / (LANE_CHANGE_TIME * v) ** 2
        steer = math.atan(WHEELBASE * kappa)
        return x, z, psi, max(-MAX_STEER, min(MAX_STEER, steer))

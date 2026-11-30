# A01739410 – Franco De Escondrillas
# A01739769 – Enrique Jiménez
# 2026-11-30

from agents.traffic_light import TrafficLight, TrafficLightAgent, intersection_heads
from agents.game_theory import C, D, OUTCOMES, ROLE_A, ROLE_B, Inform, belief, play
from environment.road_network import ETOILE_LANES, LaneIndex, RoadNetwork
from config import CAR_LENGTH, MAX_SPEED, N_CARS, SEED, SIM_DT
from agents.car_agent import IDM_S0, STATES, CarAgent
from dataclasses import dataclass
from collections import Counter
from pathlib import Path
import agentpy as ap
import numpy as np
import json
import math

START_SPEED = MAX_SPEED / 2
SPAWN_MARGIN = 5.0       # m libres en cada extremo del radio
SPAWN_SPACING = CAR_LENGTH + 2 * IDM_S0 + 3.0   # m
LIGHT_STOP_BACK = 6.0    # m antes de la curva del radio
RETRY_TIME = 1.5         # s entre rondas si empatan
YIELD_BACK = 4.0         # m detrás de la proyección del entrante
YIELD_DECEL = 4.0        # m/s²: si tendría que frenar más fuerte, el de la glorieta pasa sin jugar


@dataclass
class SchoolLog:
    '''Bitácora del curso de manejo.'''

    actions: np.ndarray          # (rondas, coches, 2), NaN si no jugó ese rol
    outcomes: list[Counter]      # por ronda: "CC", "A", "B", "DD"


class CityModel(ap.Model):
    '''La ciudad: red vial, coches persistentes y semáforos BDI.'''

    def setup(self) -> None:
        self.network = RoadNetwork()
        self.time = 0.0
        self.trip_times: dict[str, list[float]] = {"etoile": [], "ring": []}   # por glorieta
        self.trip_waits: list[float] = []
        self.missed_exits = 0                # pasadas por la Étoile con otra vuelta
        self.encounters = 0
        self.outcomes = Counter()            # jugadas en la calle
        self.setup_lights()
        self.setup_cars()
        self.trained = self.load_drivers(self.p.get("drivers"))
        self.build_index()

    def setup_lights(self) -> None:
        '''(Void) Crea un semáforo por radio saliente, con su línea de alto en el anillo.'''
        heads = intersection_heads()
        outs = self.network.spokes("out")
        self.lights = ap.AgentList(self, len(outs), TrafficLightAgent)
        self.light_of: dict[str, TrafficLightAgent] = {}
        ring_len = self.network.lanes["ring"].length
        for light, sid in zip(self.lights, outs):
            spoke = self.network.lanes[sid]
            light.avenue = spoke.avenue
            light.ring_stop_s = (spoke.end_s - spoke.tail_len - LIGHT_STOP_BACK) % ring_len
            light.heads = heads.pop(spoke.avenue)
            light.sync_heads()
            self.light_of[sid] = light
        # Mac-Mahon no tiene radio saliente: nadie se incorpora y el anillo siempre pasa
        for static in heads.values():
            for approach, head in static.items():
                head.set_state("green" if approach == "ring" else "red")
        self.light_heads: list[TrafficLight] = (
            [h for light in self.lights for h in light.heads.values()]
            + [h for static in heads.values() for h in static.values()])

    def setup_cars(self) -> None:
        '''(Void) Reparte los coches sin traslapes en los 22 radios.'''
        slots = [(lane_id, s) for lane_id, lane in self.network.lanes.items() if not lane.loop
                 for s in np.arange(SPAWN_MARGIN, lane.stop_s - SPAWN_MARGIN, SPAWN_SPACING)]
        n_cars = self.p.get("n_cars", N_CARS)
        if n_cars > len(slots):
            raise ValueError(f"caben a lo más {len(slots)} coches")
        self.cars = ap.AgentList(self, n_cars, CarAgent)
        for car, (lane_id, s) in zip(self.cars, self.random.sample(slots, n_cars)):
            car.v = START_SPEED
            car.enter_lane(lane_id, s)

    def load_drivers(self, path: str | None) -> bool:
        '''(Bool) Carga los conteos del curso de manejo; sin archivo quedan novatos.'''
        if not path or not Path(path).exists():
            return False
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        counts = np.array(data["counts"], dtype=float)
        if len(counts) != len(self.cars):
            raise ValueError(f"{path} tiene {len(counts)} conductores y el modelo {len(self.cars)}: "
                             "vuelve a correr train.ipynb con el mismo número de coches")
        for car, c in zip(self.cars, counts):
            car.counts = c.copy()
        return True

    # Juego de dos roles
    def warmup(self, rounds: int) -> SchoolLog:
        '''(Object) Corre el curso de manejo: rondas en parejas, sin gráficos.'''
        cars = list(self.cars)
        n = len(cars)
        actions = np.full((rounds, n, 2), np.nan)
        outcomes: list[Counter] = []
        for r in range(rounds):
            order = self.random.sample(range(n), n)            # si n es impar, uno descansa
            tally = Counter()
            for i, j in zip(order[::2], order[1::2]):
                a, b = self.encounter(cars[i], cars[j])
                actions[r, i, ROLE_A], actions[r, j, ROLE_B] = a, b
                tally[OUTCOMES[a, b]] += 1
            outcomes.append(tally)
        return SchoolLog(actions, outcomes)

    def encounter(self, car_a: CarAgent, car_b: CarAgent) -> tuple[int, int]:
        '''(Tuple) Juega una ronda y cada coche aprende de lo que vio.'''
        a, b = play(car_a.counts, car_b.counts, self.random)
        car_a.receive(Inform(car_b.id, "merge_action", {"role": ROLE_B, "action": b}))
        car_b.receive(Inform(car_a.id, "merge_action", {"role": ROLE_A, "action": a}))
        return a, b

    def start_encounter(self, entrant: CarAgent, rival: CarAgent) -> dict:
        '''(Dict) Abre un encuentro en la calle.'''
        lane = entrant.lane
        entrant.encounter = {"rival": rival, "winner": None, "retry_at": self.time}
        ring_len = self.network.lanes["etoile_0"].length
        room = (lane.end_s - rival.s) % ring_len - lane.tail_len - YIELD_BACK
        if room < rival.v ** 2 / (2 * YIELD_DECEL):
            entrant.encounter["winner"] = ROLE_A        # A ya no alcanza a frenar: pasa sin jugar
        else:
            self.encounters += 1
            self.play_merge(entrant)
        return entrant.encounter

    def play_merge(self, entrant: CarAgent) -> None:
        '''(Void) Juega el encuentro de un entrante y aplica el resultado.'''
        e, lane = entrant.encounter, entrant.lane
        rival = e["rival"]
        a, b = self.encounter(rival, entrant)
        self.outcomes[OUTCOMES[a, b]] += 1
        stop_s = lane.end_s - lane.tail_len - YIELD_BACK       # detrás de donde aparecerá el entrante
        rival.yield_line = None if (a, b) == (D, C) else (stop_s, entrant, self.time)
        if a != b:
            e["winner"] = ROLE_A if a == D else ROLE_B
            return
        e["retry_at"] = self.time + RETRY_TIME
        if a == D:                                             # sin física de choques: frenan de golpe
            entrant.v = rival.v = 0.0

    # Utilidades
    def build_index(self) -> None:
        '''(Void) Ordena los coches de cada carril por s.'''
        self.index = {lid: LaneIndex(lane) for lid, lane in self.network.lanes.items()}
        for car in self.cars:
            self.index[car.lane_id].add(car.s, car)
            lane = car.lane
            if not lane.loop and car.crossed:              # en la curva final ya cuenta en el anillo
                end_len = self.network.lanes[lane.end_lane].length
                self.index[lane.end_lane].add(car.projected_s() % end_len, car)

    def next_ring_light(self, s: float) -> tuple[TrafficLightAgent | None, float]:
        '''(Tuple) Retorna el siguiente semáforo del anillo desde s y la distancia a su línea de alto.'''
        ring_len = self.network.lanes["ring"].length
        best, best_d = None, math.inf
        for light in self.lights:
            d = (light.ring_stop_s - s) % ring_len
            if d < best_d:
                best, best_d = light, d
        return best, best_d

    def finish_trip(self, car: CarAgent, ring: str) -> None:
        '''(Void) Registra un viaje entre dos calles por la glorieta `ring` ("etoile" o "ring").'''
        self.trip_times[ring].append(self.time - car.trip_start)
        self.trip_waits.append(car.trip_wait)
        if ring == "etoile" and car.laps > 0:
            self.missed_exits += 1

    def min_gap(self) -> float:
        '''(Float) Retorna la distancia mínima entre defensas del mismo carril (≥ 0).'''
        worst = math.inf
        for idx in self.index.values():
            cars = sorted(c.s for c in idx.cars if c.lane_id == idx.lane.id)
            for s1, s2 in zip(cars, cars[1:]):
                worst = min(worst, s2 - s1 - CAR_LENGTH)
            if idx.lane.loop and len(cars) > 1:
                worst = min(worst, cars[0] + idx.lane.length - cars[-1] - CAR_LENGTH)
        return worst

    @property
    def trips(self) -> int:
        '''(Int) Retorna los viajes de calle a calle completados.'''
        return len(self.trip_times["etoile"]) + len(self.trip_times["ring"])

    # Ciclo de AgentPy
    def step(self) -> None:
        self.lights.step()
        for head in self.light_heads:
            head.state_time += SIM_DT
        self.build_index()
        for car in self.cars:
            car.decide()
        for car in self.cars:
            car.move()
        self.time += SIM_DT

    def update(self) -> None:
        if self.t == 0:
            return
        self.build_index()
        etoile = [sum(1 for c in self.cars if c.lane_id == f"etoile_{k}") for k in range(ETOILE_LANES)]
        n_etoile = max(1, sum(etoile))
        self.record("time", self.time)
        self.record("trips", self.trips)
        self.record("etoile_trips", len(self.trip_times["etoile"]))
        self.record("encounters", self.encounters)
        for key in OUTCOMES.values():
            self.record(f"plays_{key}", self.outcomes[key])
        self.record("mean_speed", float(np.mean([c.v for c in self.cars])))
        for role, name in ((ROLE_A, "A"), (ROLE_B, "B")):
            self.record(f"belief_{name}", float(np.mean([belief(c.counts[role]) for c in self.cars])))
        self.record("min_gap", self.min_gap())
        self.record("max_merge_queue", max(l.queues["MERGE"] for l in self.lights))
        for state in STATES:
            self.record(f"n_{state}", sum(1 for c in self.cars if c.state == state))
        for k in range(ETOILE_LANES):
            self.record(f"lane_share_{k}", etoile[k] / n_etoile)

    def end(self) -> None:
        def mean(xs: list[float]) -> float:
            return float(np.mean(xs)) if xs else math.nan

        plays = max(1, sum(self.outcomes.values()))
        self.report("trips", self.trips)
        self.report("etoile_trip_time", mean(self.trip_times["etoile"]))
        self.report("ring_trip_time", mean(self.trip_times["ring"]))
        self.report("mean_trip_wait", mean(self.trip_waits))
        self.report("missed_exit_share", self.missed_exits / max(1, len(self.trip_times["etoile"])))
        self.report("encounters", self.encounters)
        for key in OUTCOMES.values():
            self.report(f"share_{key}", self.outcomes[key] / plays)


if __name__ == "__main__":
    from config import DRIVERS_FILE

    minutes = 10
    model = CityModel({"n_cars": N_CARS, "seed": SEED, "drivers": DRIVERS_FILE,
                       "steps": int(minutes * 60 / SIM_DT)})
    results = model.run(display=False)
    df = results.variables.CityModel
    last_minute = int(60 / SIM_DT)
    print(f"conductores: {'con curso' if model.trained else 'novatos'}")
    print(results.reporters.T)
    print(f"distancia mínima entre defensas: {df['min_gap'].min():.2f} m")
    print(f"viajes en el último minuto: {int(df['trips'].iloc[-1] - df['trips'].iloc[-1 - last_minute])}")
    assert df["min_gap"].min() >= -1e-6, "hay traslapes"
    assert df["trips"].iloc[-1] > df["trips"].iloc[-1 - last_minute], "atasco total: nadie completa viajes"
    print("OK")

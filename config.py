# A01739410 – Franco De Escondrillas
# A01739769 – Enrique Jiménez
# 2026-11-30

from pathlib import Path

ROOT = Path(__file__).resolve().parent

# - Simulación -
DRIVERS_FILE = str(ROOT / "training/training.json")
WARMUP_ROUNDS = 100
SIM_DT = 0.1        # s
N_CARS = 100
SEED = 0
ETOILE_DETOUR = 5        # calles máximas por el anillo; más lejos se desvía por la Étoile (None = nunca)

# - Coches -
MAX_SPEED = 50 / 3.6     # m/s
CAR_LENGTH = 4.5         # m

# - Semáforos BDI -
CYCLE_TIME = 30.0        # s de verde entre fases
MIN_GREEN = 5.0          # s

# - Ventana -
SCREEN_WIDTH = 1200
SCREEN_HEIGHT = 800
FPS = 60

# - Cámara -
# Vista 1
ORBIT_TARGET = (0.0, 25.0, 0.0)   # m
ORBIT_DISTANCE = 416.0            # m
ORBIT_ELEVATION = 33.0            # º
ORBIT_START_ANGLE = 38.0          # º
ORBIT_STEP = 0.2                  # º por cuadro
# Vistas 2 a 4
CAMERA_VIEWS = {
    2: ((-2.37, 232.0,  0.94), (-2.37, 0.0,  0.94), (0.0, 0.0, -1.0)),  # Étoile
    3: ((100.0,  30.0,  95.0), ( 45.0, 0.0,  25.0), (0.0, 1.0,  0.0)),  # Intersección
    4: (( 55.0,  15.0, 140.0), ( 77.5, 3.5, 148.5), (0.0, 1.0,  0.0)),  # Semáforo
}
# Vista 5
CHASE_BACK = 14.0     # m
CHASE_HEIGHT = 6.0    # m
CHASE_AHEAD = 6.0     # m

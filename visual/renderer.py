# A01739410 – Franco De Escondrillas
# A01739769 – Enrique Jiménez
# 2026-11-30

from config import (
  CAMERA_VIEWS,
  CAR_LENGTH,
  CHASE_AHEAD,
  CHASE_BACK,
  CHASE_HEIGHT,
  ORBIT_DISTANCE,
  ORBIT_ELEVATION,
  ORBIT_START_ANGLE,
  ORBIT_STEP,
  ORBIT_TARGET,
  ROOT,
  SCREEN_HEIGHT,
  SCREEN_WIDTH,
)
from math import atan2, cos, radians, sin, tau
from agents.car_agent import STOPPED, YIELDING
from visual.objloader import OBJ
from visual.sky import Sky
from OpenGL.arrays import vbo
from OpenGL.GLU import *
from OpenGL.GL import *
import numpy as np
import colorsys
import os

# OpenGL
FOVY = 45.0
ZNEAR = 1.0
ZFAR = 2000.0
CLEAR_COLOR = (0.55, 0.7, 0.85, 1.0)  # cielo
LIGHT_DIFFUSE = (0.6, 0.6, 0.6, 1.0)
LIGHT_DIRECTION = (0.3, 1.0, 0.5, 0.0)  # w = 0: direccional, en coordenadas del mundo

# Mapa
MAP_OBJ = str(ROOT / "assets/arc_de_triomphe/arc_de_triomphe.obj")

# Semáforo
TRAFFIC_LIGHT_OBJ = str(ROOT / "assets/traffic_light/traffic_light.obj")
TRAFFIC_LIGHT_HEIGHT = 6.0  # m, altura del poste ya escalado
# El OBJ no trae .mtl: cada foco se reconoce por su color de vértice exportado
LAMP_MESH_COLORS = {
  "red": (0.847059, 0.376471, 0.376471),
  "yellow": (0.941176, 0.984314, 0.419608),
  "green": (0.423529, 1.0, 0.898039),
}
LAMP_COLOR_TOLERANCE = 1e-3
LAMP_ON_COLORS = {
  "red": (1.0, 0.12, 0.08),
  "yellow": (1.0, 0.85, 0.1),
  "green": (0.15, 1.0, 0.6),
}
GREEN_BLINK_PERIOD = 0.5    # s encendido y s apagado del verde parpadeante
LAMP_OFF_FACTOR = 0.25      # brillo del foco apagado
LAMP_HALO_SCALE = 1.5       # radio del halo / radio del foco
LAMP_HALO_ALPHA = 0.6       # opacidad del halo al centro
LAMP_HALO_SEGMENTS = 24
LAMP_HALO_OFFSET = -0.15    # m delante de la cara frontal (evita z-fighting)

# Coche: unidades del .obj con swapyz, X = largo (frente +X), Y = alto, Z = ancho
CAR_DIR = str(ROOT / "assets/car")
CAR_PARTS = ("carroceria.obj", "llanta_FL.obj", "llanta_FR.obj", "llantas_traseras.obj")
CAR_HUES = 12                       # tonos de carrocería (0 = rojo del .mtl)
CAR_MESH_LENGTH = 9.85              # largo de la carrocería, unidades del .obj
CAR_SCALE = CAR_LENGTH / CAR_MESH_LENGTH
TIRE_RADIUS = 0.71
REAR_AXLE = (-2.5, -0.5, 0.0)       # centro de llantas_traseras.obj
FRONT_TIRE = (3.35, -0.5, 1.6)      # llanta delantera izquierda; la derecha espeja Z
ROAD_Y = 0.15                       # m, superficie de las calles en el mapa
# Luces en unidades del .obj, una por lado (espejo en Z)
TAIL_LAMP = (-4.62, 0.5, 1.15)
FRONT_LAMP = (5.05, 0.3, 1.3)
CAR_LAMP_SIZE = 0.25                # medio lado del cuadro, unidades del .obj
BRAKE_COLOR = (1.0, 0.05, 0.05)
BLINKER_COLOR = (1.0, 0.6, 0.0)
BLINKER_PERIOD = 0.4                # s encendido y s apagado

Vec3 = tuple[float, float, float]
Vertex = tuple[Vec3, Vec3, Vec3]  # posición, normal, color
Triangle = tuple[Vertex, Vertex, Vertex]


def _read_vertex_color_obj(path: str) -> list[tuple[list[int], list[Triangle]]]:
  '''(List) Retorna los triángulos de un OBJ con color por vértice, con los índices de sus vértices.'''
  obj = OBJ(path)
  positions, normals = _to_map_frame(obj.vertices, obj.normals)
  triangles = []
  for face, norms, _, _ in obj.faces:
    corners = [(v - 1, n - 1 if n > 0 else None) for v, n in zip(face, norms)]
    # Abanico: acepta también polígonos
    for k in range(1, len(corners) - 1):
      tri = (corners[0], corners[k], corners[k + 1])
      triangles.append((
        [v for v, _ in tri],
        tuple((positions[v], normals[n] if n is not None else (0.0, 0.0, 1.0), obj.colors[v]) for v, n in tri),
      ))
  return triangles


def _to_map_frame(positions: list[Vec3], normals: list[Vec3]) -> tuple[list[Vec3], list[Vec3]]:
  '''(Tuple) Pasa del marco exportado al del mapa: base en el origen, Y arriba, altura en m.'''
  low = min(p[2] for p in positions)
  high = max(p[2] for p in positions)
  base = [p for p in positions if p[2] == low]
  x0 = sum(p[0] for p in base) / len(base)
  y0 = sum(p[1] for p in base) / len(base)
  s = TRAFFIC_LIGHT_HEIGHT / (high - low)
  positions = [((x - x0) * s, (z - low) * s, -(y - y0) * s) for x, y, z in positions]
  normals = [(x, z, -y) for x, y, z in normals]
  return positions, normals


def _lamp_of(color: Vec3) -> str | None:
  for name, lamp_color in LAMP_MESH_COLORS.items():
    if max(abs(a - b) for a, b in zip(color, lamp_color)) < LAMP_COLOR_TOLERANCE:
      return name
  return None


def _connected_pieces(triangles: list[tuple[list[int], Triangle]]) -> list[list[Triangle]]:
  '''(List) Retorna los triángulos separados en piezas conexas (un foco cada una).'''
  parent = {}

  def find(a):
    while parent.setdefault(a, a) != a:
      parent[a] = parent[parent[a]]
      a = parent[a]
    return a

  for ids, _ in triangles:
    for v in ids[1:]:
      parent[find(v)] = find(ids[0])
  pieces = {}
  for ids, tri in triangles:
    pieces.setdefault(find(ids[0]), []).append(tri)
  return list(pieces.values())


class _Mesh:
  '''Triángulos en un VBO intercalado: posición, normal y, si `with_color`, color.'''

  def __init__(self, triangles: list[Triangle], with_color: bool) -> None:
    # VBO: ≈ 2.4× más rápido que las display lists, que en macOS no llegan a 30 FPS
    rows = [(*p, *n, *c) if with_color else (*p, *n) for tri in triangles for p, n, c in tri]
    self._with_color = with_color
    self._stride = (9 if with_color else 6) * 4  # bytes por vértice (float32)
    self._count = len(rows)
    self._buffer = vbo.VBO(np.array(rows, dtype=np.float32))

  def draw(self) -> None:
    self._buffer.bind()
    glEnableClientState(GL_VERTEX_ARRAY)
    glEnableClientState(GL_NORMAL_ARRAY)
    glVertexPointer(3, GL_FLOAT, self._stride, self._buffer)
    glNormalPointer(GL_FLOAT, self._stride, self._buffer + 12)
    if self._with_color:
      glEnableClientState(GL_COLOR_ARRAY)
      glColorPointer(3, GL_FLOAT, self._stride, self._buffer + 24)
    glDrawArrays(GL_TRIANGLES, 0, self._count)
    glDisableClientState(GL_COLOR_ARRAY)
    glDisableClientState(GL_NORMAL_ARRAY)
    glDisableClientState(GL_VERTEX_ARRAY)
    self._buffer.unbind()

  def free(self) -> None:
    self._buffer.delete()


def _read_material_obj(path: str, swapyz: bool) -> list[Triangle]:
  '''(List) Retorna los triángulos de un OBJ con `.mtl`, con el color difuso de su material.'''
  obj = OBJ(path, swapyz=swapyz)
  triangles = []
  for face, norms, _, material in obj.faces:
    color = tuple(obj.mtl[material]["Kd"][:3]) if material in obj.mtl else (1.0, 1.0, 1.0)
    corners = [(obj.vertices[v - 1], obj.normals[n - 1] if n > 0 else (0.0, 1.0, 0.0), color)
               for v, n in zip(face, norms)]
    for k in range(1, len(corners) - 1):
      triangles.append((corners[0], corners[k], corners[k + 1]))
  return triangles


def shift_hue(color: Vec3, shift: float) -> Vec3:
  '''(Tuple) Retorna `color` con el tono girado `shift` vueltas (0..1) en HSV.'''
  h, s, v = colorsys.rgb_to_hsv(*color)
  return colorsys.hsv_to_rgb((h + shift) % 1.0, s, v)


def _compile_halos(pieces: list[list[Triangle]], color: Vec3, front_z: float) -> int:
  '''(Int) Compila una display list con un halo degradado delante de cada foco.'''
  gl_list = glGenLists(1)
  glNewList(gl_list, GL_COMPILE)
  for piece in pieces:
    xs = [p[0] for tri in piece for p, _, _ in tri]
    ys = [p[1] for tri in piece for p, _, _ in tri]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    r = (max(xs) - min(xs)) / 2 * LAMP_HALO_SCALE
    z = front_z + LAMP_HALO_OFFSET
    glBegin(GL_TRIANGLE_FAN)
    glColor4f(*color, LAMP_HALO_ALPHA)
    glVertex3f(cx, cy, z)
    glColor4f(*color, 0.0)
    for k in range(LAMP_HALO_SEGMENTS + 1):
      a = tau * k / LAMP_HALO_SEGMENTS
      glVertex3f(cx + r * cos(a), cy + r * sin(a), z)
    glEnd()
  glEndList()
  return gl_list


class TrafficLightMesh:
  '''Semáforo 3D cuyos focos se encienden por código.'''

  def __init__(self) -> None:
    # Los focos se reconocen por color de vértice; con luz eso requiere GL_COLOR_MATERIAL
    triangles = _read_vertex_color_obj(TRAFFIC_LIGHT_OBJ)
    front_z = max(p[2] for _, tri in triangles for p, _, _ in tri)
    body = []
    lamps = {name: [] for name in LAMP_MESH_COLORS}
    for ids, tri in triangles:
      name = _lamp_of(tri[0][2])
      (lamps[name] if name else body).append((ids, tri))

    self._body = _Mesh([tri for _, tri in body], with_color=True)
    self._lamps = {name: _Mesh([tri for _, tri in tris], with_color=False) for name, tris in lamps.items()}
    self._halos = {
      name: _compile_halos(_connected_pieces(tris), LAMP_ON_COLORS[name], front_z)
      for name, tris in lamps.items()
    }

  def draw(self, lit: str | None = None) -> None:
    '''(Void) Dibuja el semáforo con el foco `lit` encendido.'''
    self._body.draw()
    for name, mesh in self._lamps.items():
      if name != lit:
        glColor3f(*(c * LAMP_OFF_FACTOR for c in LAMP_MESH_COLORS[name]))
        mesh.draw()
    if lit is None:
      return

    glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT | GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
    # Sin luz el foco sale a color pleno: parece emitir
    glDisable(GL_LIGHTING)
    glDisable(GL_TEXTURE_2D)
    glColor3f(*LAMP_ON_COLORS[lit])
    self._lamps[lit].draw()
    # Mezcla aditiva sin escribir profundidad: no tapa lo de atrás
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE)
    glDepthMask(GL_FALSE)
    glCallList(self._halos[lit])
    glPopAttrib()

  def free(self) -> None:
    self._body.free()
    for mesh in self._lamps.values():
      mesh.free()
    for gl_list in self._halos.values():
      glDeleteLists(gl_list, 1)


def lit_lamp(state: str, seconds_in_state: float) -> str | None:
  '''(Object) Retorna el foco encendido del estado, o None si está apagado.'''
  if state == "blinking_green":
    return "green" if int(seconds_in_state / GREEN_BLINK_PERIOD) % 2 == 0 else None
  return state


def setup_gl() -> None:
  glClearColor(*CLEAR_COLOR)
  glEnable(GL_DEPTH_TEST)
  glMatrixMode(GL_PROJECTION)
  glLoadIdentity()
  gluPerspective(FOVY, SCREEN_WIDTH / SCREEN_HEIGHT, ZNEAR, ZFAR)
  glMatrixMode(GL_MODELVIEW)
  glLightfv(GL_LIGHT0, GL_AMBIENT, (0.5, 0.5, 0.5, 1.0))
  glLightfv(GL_LIGHT0, GL_DIFFUSE, LIGHT_DIFFUSE)
  glEnable(GL_LIGHTING)
  glEnable(GL_LIGHT0)
  glEnable(GL_COLOR_MATERIAL)
  glEnable(GL_NORMALIZE)  # los coches usan glScalef; sin esto la luz falla


class Camera:
  '''Cámara con vistas fijas que se eligen con las teclas 1 a 5.'''

  def __init__(self) -> None:
    self.view = 1
    self.angle = ORBIT_START_ANGLE  # grados
    self.followed = -1  # índice del coche de la vista 5

  def select(self, view: int) -> None:
    if view == 5:
      self.followed += 1
    self.view = view

  def apply(self, model, pose_of) -> None:
    glLoadIdentity()
    if self.view == 1:
      self.angle += ORBIT_STEP
      gluLookAt(*self._orbit_eye(), *ORBIT_TARGET, 0.0, 1.0, 0.0)
    elif self.view == 5 and model.cars:
      gluLookAt(*self._chase(pose_of(model.cars[self.followed % len(model.cars)])), 0.0, 1.0, 0.0)
    else:
      eye, target, up = CAMERA_VIEWS[self.view]
      gluLookAt(*eye, *target, *up)
    # La luz va después de la cámara: queda en coordenadas del mundo
    glLightfv(GL_LIGHT0, GL_POSITION, LIGHT_DIRECTION)

  def _orbit_eye(self) -> Vec3:
    ground = ORBIT_DISTANCE * cos(radians(ORBIT_ELEVATION))  # radio horizontal de la órbita
    return (
      ORBIT_TARGET[0] + ground * sin(radians(self.angle)),
      ORBIT_TARGET[1] + ORBIT_DISTANCE * sin(radians(ORBIT_ELEVATION)),
      ORBIT_TARGET[2] + ground * cos(radians(self.angle)),
    )

  @staticmethod
  def _chase(pose) -> tuple[float, ...]:
    '''(Tuple) Retorna ojo y objetivo detrás del coche; su frente (+X) apunta a (cos ψ, −sin ψ).'''
    x, z, psi, _, _ = pose
    fx, fz = cos(psi), -sin(psi)
    return (x - CHASE_BACK * fx, ROAD_Y + CHASE_HEIGHT, z - CHASE_BACK * fz,
            x + CHASE_AHEAD * fx, ROAD_Y + 1.0, z + CHASE_AHEAD * fz)


def _compile_by_material(path: str) -> int:
  '''(Int) Compila una display list de un OBJ con un glBegin por material.'''
  # Un GL_POLYGON por cara, como en el ejemplo de clase, baja el mapa (~100k caras) de 10 FPS
  obj = OBJ(path)
  by_material = {}
  for face, norms, texs, material in obj.faces:
    for k in range(1, len(face) - 1):
      by_material.setdefault(material, []).extend(
        (face[i] - 1, norms[i] - 1 if norms[i] > 0 else None, texs[i] - 1 if texs[i] > 0 else None)
        for i in (0, k, k + 1)
      )
  gl_list = glGenLists(1)
  glNewList(gl_list, GL_COMPILE)
  for material, corners in by_material.items():
    mtl = obj.mtl.get(material, {})
    if "texture_Kd" in mtl:
      # En blanco la textura no se oscurece
      glEnable(GL_TEXTURE_2D)
      glBindTexture(GL_TEXTURE_2D, mtl["texture_Kd"])
      glColor3f(1.0, 1.0, 1.0)
    else:
      glDisable(GL_TEXTURE_2D)
      glColor3fv(mtl.get("Kd", (1.0, 1.0, 1.0)))
    glBegin(GL_TRIANGLES)
    for v, n, t in corners:
      if n is not None:
        glNormal3fv(obj.normals[n])
      if t is not None:
        glTexCoord2fv(obj.texcoords[t])
      glVertex3fv(obj.vertices[v])
    glEnd()
  glDisable(GL_TEXTURE_2D)
  glEndList()
  return gl_list


# Matrices S·R·T por columnas, como las espera glMultMatrixf
def _body_matrix(x: float, y: float, z: float, yaw: float, scale: float) -> tuple[float, ...]:
  '''(Tuple) Retorna T(x, y, z) · R_y(yaw) · S(scale) del coche.'''
  c, n = scale * cos(yaw), scale * sin(yaw)
  return (c,   0.0,   -n,  0.0,
          0.0, scale, 0.0, 0.0,
          n,   0.0,   c,   0.0,
          x,   y,     z,   1.0)


def _wheel_matrix(center: Vec3, steer: float, spin: float) -> tuple[float, ...]:
  '''(Tuple) Retorna T(center) · R_y(steer) · R_z(spin) de la llanta.'''
  cs, ss, cr, sr = cos(steer), sin(steer), cos(spin), sin(spin)
  return (cs * cr,  sr, -ss * cr, 0.0,
          -cs * sr, cr, ss * sr,  0.0,
          ss,       0.0, cs,      0.0,
          *center, 1.0)


def _light_matrix(x: float, z: float, yaw: float) -> tuple[float, ...]:
  '''(Tuple) Retorna T(x, 0, z) · R_y(yaw) · S(−1, 1, 1) del semáforo.'''
  # Espejo en X: el brazo apunta a la derecha del conductor
  c, n = cos(yaw), sin(yaw)
  return (-c,  0.0, n,   0.0,
          0.0, 1.0, 0.0, 0.0,
          n,   0.0, c,   0.0,
          x,   0.0, z,   1.0)


class CarMesh:
  '''Coche por piezas: carrocería, llantas traseras y delanteras (con dirección), y luces.'''

  def __init__(self) -> None:
    body, *wheels = (_read_material_obj(os.path.join(CAR_DIR, part), swapyz=True) for part in CAR_PARTS)
    self._front_left, self._front_right, self._rear = (_Mesh(tris, with_color=True) for tris in wheels)
    self._body_triangles = body
    self._bodies: dict[int, _Mesh] = {}  # una carrocería por tono, creada al pedirla
    self._lift = (TIRE_RADIUS - REAR_AXLE[1]) * CAR_SCALE  # m, del origen del modelo al piso

  def draw(self, car, pose, time: float) -> None:
    x, z, psi, steer, odometer = pose
    spin = -odometer / (TIRE_RADIUS * CAR_SCALE)  # rad; negativo: rueda hacia adelante
    glPushMatrix()
    glMultMatrixf(_body_matrix(x, ROAD_Y + self._lift, z, psi, CAR_SCALE))
    self._body(car.hue).draw()
    self._wheel(self._rear, REAR_AXLE, 0.0, spin)
    self._wheel(self._front_left, FRONT_TIRE, steer, spin)
    self._wheel(self._front_right, (FRONT_TIRE[0], FRONT_TIRE[1], -FRONT_TIRE[2]), steer, spin)
    self._lamps(car, time)
    glPopMatrix()

  def _body(self, hue: float) -> _Mesh:
    '''(Object) Retorna la carrocería con el tono más cercano a `hue`.'''
    step = round(hue * CAR_HUES) % CAR_HUES
    if step not in self._bodies:
      shift = step / CAR_HUES
      self._bodies[step] = _Mesh(
        [tuple((p, n, shift_hue(c, shift)) for p, n, c in tri) for tri in self._body_triangles], with_color=True
      )
    return self._bodies[step]

  @staticmethod
  def _wheel(mesh: _Mesh, center: Vec3, steer: float, spin: float) -> None:
    glPushMatrix()
    glMultMatrixf(_wheel_matrix(center, steer, spin))
    mesh.draw()
    glPopMatrix()

  @staticmethod
  def _lamps(car, time: float) -> None:
    lamps = []
    if car.state in (YIELDING, STOPPED):
      lamps += [(TAIL_LAMP, side, BRAKE_COLOR) for side in (1, -1)]
    if car.change_timer > 0 and int(time / BLINKER_PERIOD) % 2 == 0:
      # Hacia la Étoile (índice mayor) es izquierda: −Z en el modelo
      side = -1 if int(car.lane_id[-1]) > int(car.prev_lane[-1]) else 1
      lamps += [(TAIL_LAMP, side, BLINKER_COLOR), (FRONT_LAMP, side, BLINKER_COLOR)]
    if not lamps:
      return
    glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT)
    glDisable(GL_LIGHTING)
    glDisable(GL_TEXTURE_2D)
    glBegin(GL_QUADS)
    for (lx, ly, lz), side, color in lamps:
      glColor3f(*color)
      cz = lz * side
      for dy, dz in ((-1, -1), (-1, 1), (1, 1), (1, -1)):
        glVertex3f(lx, ly + dy * CAR_LAMP_SIZE, cz + dz * CAR_LAMP_SIZE)
    glEnd()
    glPopAttrib()

  def free(self) -> None:
    for mesh in (*self._bodies.values(), self._front_left, self._front_right, self._rear):
      mesh.free()


class CityRenderer:
  '''Dibuja el mapa, los semáforos y los coches de un `CityModel` sin modificarlo.'''

  def __init__(self) -> None:
    self._sky = Sky()
    self._sky.enable_fog()
    self._map = _compile_by_material(MAP_OBJ)
    self._light = TrafficLightMesh()
    self._car = CarMesh()
    self._prev: dict[int, tuple[float, ...]] = {}
    self._alpha = 1.0

  @staticmethod
  def _pose(car) -> tuple[float, ...]:
    return (*car.render_pose(), car.odometer)

  def snapshot(self, model) -> None:
    '''(Void) Guarda la pose de cada coche antes de un paso de simulación.'''
    self._prev = {car.id: self._pose(car) for car in model.cars}

  def blend(self, alpha: float) -> None:
    '''(Void) Fija qué fracción del paso en curso se dibuja: 0 = pose anterior, 1 = actual.'''
    self._alpha = min(max(alpha, 0.0), 1.0)

  def pose(self, car) -> tuple[float, ...]:
    '''(Tuple) Retorna (x, z, ψ, δ, odómetro) interpolado entre el paso anterior y el actual.'''
    cur = self._pose(car)
    old = self._prev.get(car.id)
    if old is None:
      return cur
    a = self._alpha
    x, z, psi, steer, odo = (o + a * (c - o) for o, c in zip(old, cur))
    psi = old[2] + a * atan2(sin(cur[2] - old[2]), cos(cur[2] - old[2]))  # por el giro más corto
    return x, z, psi, steer, odo

  def draw(self, model) -> None:
    self._sky.draw()
    glCallList(self._map)
    for light in model.light_heads:
      glPushMatrix()
      glMultMatrixf(_light_matrix(light.x, light.z, light.yaw))
      self._light.draw(lit_lamp(light.state, light.state_time))
      glPopMatrix()
    for car in model.cars:
      self._car.draw(car, self.pose(car), model.time)

  def free(self) -> None:
    glDeleteLists(self._map, 1)
    self._sky.free()
    self._light.free()
    self._car.free()

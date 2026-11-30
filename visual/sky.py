# A01739410 – Franco De Escondrillas
# A01739769 – Enrique Jiménez
# 2026-11-30

from config import (
  FOG_END,
  FOG_START,
  ROOF_TILE,
  ROOFTOPS_TEXTURE,
  SKY_CENTER,
  SKY_GROUND_Y,
  SKY_HEIGHT,
  SKY_RADIUS,
  SKY_SEGMENTS,
  SKY_TEXTURE,
)
from math import cos, sin, tau
from OpenGL.GLU import gluBuild2DMipmaps
from OpenGL.GL import *
import pygame


def load_texture(surface: pygame.Surface, wrap_t: int = GL_REPEAT) -> int:
  """Textura con mipmaps: sin ellos, el pavimento y las fachadas lejanas parpadean."""
  data = pygame.image.tostring(surface, "RGBA", True)
  w, h = surface.get_size()
  tex = glGenTextures(1)
  glBindTexture(GL_TEXTURE_2D, tex)
  glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT)
  glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrap_t)
  glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR)
  glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
  gluBuild2DMipmaps(GL_TEXTURE_2D, GL_RGBA, w, h, GL_RGBA, GL_UNSIGNED_BYTE, data)
  return tex


class Sky:
  """Cilindro con el cielo, disco de techos hasta el horizonte y niebla del color del horizonte."""

  def __init__(self) -> None:
    sky = pygame.image.load(SKY_TEXTURE)
    w, h = sky.get_size()
    base = pygame.transform.average_color(sky, pygame.Rect(0, h - 4, w, 4))
    self.horizon = tuple(c / 255.0 for c in base[:3])
    self._textures = (
      load_texture(sky, wrap_t=GL_CLAMP_TO_EDGE),
      load_texture(pygame.image.load(ROOFTOPS_TEXTURE)),
    )
    self._list = glGenLists(1)
    glNewList(self._list, GL_COMPILE)
    glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT)
    glDisable(GL_LIGHTING)
    glEnable(GL_TEXTURE_2D)
    glColor3f(1.0, 1.0, 1.0)
    self._ground(self._textures[1])
    glDisable(GL_FOG) # el cielo ya trae su bruma pintada
    self._cylinder(self._textures[0])
    glPopAttrib()
    glEndList()

  def enable_fog(self) -> None:
    glEnable(GL_FOG)
    glFogi(GL_FOG_MODE, GL_LINEAR)
    glFogfv(GL_FOG_COLOR, (*self.horizon, 1.0))
    glFogf(GL_FOG_START, FOG_START)
    glFogf(GL_FOG_END, FOG_END)

  @staticmethod
  def _ring(theta: float) -> tuple[float, float]:
    return SKY_CENTER[0] + SKY_RADIUS * cos(theta), SKY_CENTER[1] - SKY_RADIUS * sin(theta)

  def _ground(self, texture: int) -> None:
    glBindTexture(GL_TEXTURE_2D, texture)
    glBegin(GL_TRIANGLE_FAN)
    glTexCoord2f(SKY_CENTER[0] / ROOF_TILE, SKY_CENTER[1] / ROOF_TILE)
    glVertex3f(SKY_CENTER[0], SKY_GROUND_Y, SKY_CENTER[1])
    for i in range(SKY_SEGMENTS + 1):
      x, z = self._ring(tau * i / SKY_SEGMENTS)
      glTexCoord2f(x / ROOF_TILE, z / ROOF_TILE)
      glVertex3f(x, SKY_GROUND_Y, z)
    glEnd()

  def _cylinder(self, texture: int) -> None:
    glBindTexture(GL_TEXTURE_2D, texture)
    glBegin(GL_QUAD_STRIP)
    for i in range(SKY_SEGMENTS + 1):
      u = i / SKY_SEGMENTS
      x, z = self._ring(tau * u)
      glTexCoord2f(u, 0.0)
      glVertex3f(x, SKY_GROUND_Y, z)
      glTexCoord2f(u, 1.0)
      glVertex3f(x, SKY_HEIGHT, z)
    glEnd()

  def draw(self) -> None:
    glCallList(self._list)

  def free(self) -> None:
    glDeleteLists(self._list, 1)
    glDeleteTextures(list(self._textures))

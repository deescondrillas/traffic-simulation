# A01739410 – Franco De Escondrillas
# A01739769 – Enrique Jiménez
# 2026-11-30

from OpenGL.GLU import gluBuild2DMipmaps
from OpenGL.GL import *
import pygame
import os


def load_texture(surface: pygame.Surface, wrap_t: int = GL_REPEAT) -> int:
  '''(Int) Crea una textura con mipmaps.'''
  # Sin mipmaps, el pavimento y las fachadas lejanas parpadean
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


class OBJ:
  '''OBJ Wavefront leído en listas; el dibujo lo arma visual/renderer.py.'''

  @classmethod
  def loadMaterial(cls, filename):
    contents = {}
    mtl = None
    dirname = os.path.dirname(filename)

    for line in open(filename, "r"):
      if line.startswith('#'): continue
      values = line.split()
      if not values: continue
      if values[0] == 'newmtl':
        mtl = contents[values[1]] = {}
      elif mtl is None:
        raise ValueError("mtl file doesn't start with newmtl stmt")
      elif values[0] == 'map_Kd':
        mtl[values[0]] = values[1]
        imagefile = os.path.join(dirname, mtl['map_Kd'])
        mtl['texture_Kd'] = load_texture(pygame.image.load(imagefile))
      else:
        mtl[values[0]] = list(map(float, values[1:]))
    return contents


  def __init__(self, filename, swapyz=False):
    self.vertices = []
    self.colors = []
    self.normals = []
    self.texcoords = []
    self.faces = []
    self.mtl = {}
    dirname = os.path.dirname(filename)

    material = None
    for line in open(filename, "r"):
      if line.startswith('#'): continue
      values = line.split()
      if not values: continue
      if values[0] == 'v':
        v = list(map(float, values[1:4]))
        if swapyz:
          v = v[0], v[2], v[1]
        self.vertices.append(v)
        # Color por vértice (`v x y z r g b`) para OBJ sin .mtl
        self.colors.append(list(map(float, values[4:7])) if len(values) >= 7 else [1.0, 1.0, 1.0])
      elif values[0] == 'vn':
        v = list(map(float, values[1:4]))
        if swapyz:
          v = v[0], v[2], v[1]
        self.normals.append(v)
      elif values[0] == 'vt':
        self.texcoords.append(list(map(float, values[1:3])))
      elif values[0] in ('usemtl', 'usemat'):
        material = values[1]
      elif values[0] == 'mtllib':
        self.mtl = self.loadMaterial(os.path.join(dirname, values[1]))
      elif values[0] == 'f':
        face = []
        texcoords = []
        norms = []
        for v in values[1:]:
          w = v.split('/')
          face.append(int(w[0]))
          if len(w) >= 2 and len(w[1]) > 0:
            texcoords.append(int(w[1]))
          else:
            texcoords.append(0)
          if len(w) >= 3 and len(w[2]) > 0:
            norms.append(int(w[2]))
          else:
            norms.append(0)
        self.faces.append((face, norms, texcoords, material))

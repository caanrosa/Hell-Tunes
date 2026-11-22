"""Balas: movimiento vectorial, colisión circular y sprites cacheados.

Las balas del juego original eran rectángulos que se movían a saltos
(``rect.x += dx`` por frame). Aquí usan posición en coma flotante, velocidad en
píxeles/segundo y colisión por radio, que es lo correcto en un bullet hell:
percibir colisiones justas es parte de la diversión.
"""

from __future__ import annotations

import math
from functools import lru_cache

import pygame

TAU = math.tau


def _lighten(color: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    return tuple(min(255, int(c + (255 - c) * amount)) for c in color)


@lru_cache(maxsize=256)
def _orb_sprite(color: tuple[int, int, int], radius: int) -> pygame.Surface:
    """Dibuja una vez cada combinación color/tamaño y reutiliza la superficie."""
    pad = max(6, radius)
    size = (radius + pad) * 2
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    pygame.draw.circle(surf, (*color, 38), (c, c), radius + pad - 1)
    pygame.draw.circle(surf, (*color, 90), (c, c), radius + max(2, radius // 2))
    pygame.draw.circle(surf, (*color, 225), (c, c), radius)
    pygame.draw.circle(surf, (*_lighten(color, 0.65), 255), (c, c), max(2, radius // 2))
    return surf


@lru_cache(maxsize=256)
def _dart_sprite(color: tuple[int, int, int], radius: int, angle_step: int) -> pygame.Surface:
    """Dardo apuntando en una de 16 direcciones (rotación precalculada)."""
    length = radius * 3
    size = length * 2
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    points = [(c, c - length), (c + radius, c + length // 2), (c, c + radius),
              (c - radius, c + length // 2)]
    pygame.draw.polygon(surf, (*color, 45), [(c + (x - c) * 1.25, c + (y - c) * 1.25) for x, y in points])
    pygame.draw.polygon(surf, color, points)
    pygame.draw.polygon(surf, _lighten(color, 0.7),
                        [(c, c - length + 4), (c + radius // 2, c), (c - radius // 2, c)])
    return pygame.transform.rotate(surf, angle_step * (360 / 16))


class Bullet:
    """Una bala. Puede acelerar, girar, ondear o perseguir al jugador."""

    __slots__ = ("x", "y", "vx", "vy", "radius", "color", "style", "from_player",
                 "damage", "accel", "curve", "wave_amp", "wave_freq", "homing",
                 "life", "age", "grazed", "dead")

    def __init__(self, x: float, y: float, vx: float, vy: float,
                 from_player: bool = False, color: tuple[int, int, int] | None = None,
                 radius: int = 6, style: str = "orb", damage: int = 1,
                 accel: float = 0.0, curve: float = 0.0, wave_amp: float = 0.0,
                 wave_freq: float = 2.0, homing: float = 0.0, life: float = 12.0):
        self.x, self.y = float(x), float(y)
        self.vx, self.vy = float(vx), float(vy)
        self.radius = radius
        self.color = color or ((80, 240, 255) if from_player else (255, 80, 210))
        self.style = style
        self.from_player = from_player
        self.damage = damage
        self.accel = accel
        self.curve = curve
        self.wave_amp = wave_amp
        self.wave_freq = wave_freq
        self.homing = homing
        self.life = life
        self.age = 0.0
        self.grazed = False
        self.dead = False

    @classmethod
    def from_angle(cls, x: float, y: float, angle: float, speed: float, **kwargs) -> "Bullet":
        return cls(x, y, math.cos(angle) * speed, math.sin(angle) * speed, **kwargs)

    @property
    def rect(self) -> pygame.Rect:
        """Compatible con código antiguo; la colisión real usa ``collides``."""
        return pygame.Rect(int(self.x - self.radius), int(self.y - self.radius),
                           self.radius * 2, self.radius * 2)

    @property
    def speed(self) -> float:
        return math.hypot(self.vx, self.vy)

    def collides(self, x: float, y: float, radius: float) -> bool:
        dx, dy = self.x - x, self.y - y
        r = self.radius + radius
        return dx * dx + dy * dy <= r * r

    def distance_to(self, x: float, y: float) -> float:
        return math.hypot(self.x - x, self.y - y)

    def update(self, dt: float, target=None, bounds=None) -> None:
        angle = math.atan2(self.vy, self.vx)
        speed = math.hypot(self.vx, self.vy)

        if self.curve:
            angle += self.curve * dt
        if self.homing and target is not None:
            desired = math.atan2(target.rect.centery - self.y, target.rect.centerx - self.x)
            diff = (desired - angle + math.pi) % TAU - math.pi
            angle += max(-self.homing * dt, min(self.homing * dt, diff))
        if self.accel:
            speed *= 1.0 + self.accel * dt
        speed = min(speed, 780.0)

        self.vx, self.vy = math.cos(angle) * speed, math.sin(angle) * speed
        self.x += self.vx * dt
        self.y += self.vy * dt

        if self.wave_amp:
            offset = math.sin(self.age * self.wave_freq * TAU) * self.wave_amp * dt
            self.x += -math.sin(angle) * offset
            self.y += math.cos(angle) * offset

        self.age += dt
        if self.age >= self.life:
            self.dead = True
        if bounds is not None:
            left, top, right, bottom = bounds
            margin = 80
            if self.x < left - margin or self.x > right + margin or \
               self.y < top - margin or self.y > bottom + margin:
                self.dead = True

    def draw(self, screen: pygame.Surface) -> None:
        if self.style == "dart":
            angle = math.atan2(self.vy, self.vx)
            step = int((angle % TAU) / TAU * 16) % 16
            sprite = _dart_sprite(self.color, max(3, self.radius - 2), step)
        else:
            sprite = _orb_sprite(self.color, self.radius)
        rect = sprite.get_rect(center=(int(self.x), int(self.y)))
        screen.blit(sprite, rect)

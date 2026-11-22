"""Partículas y gestor de partículas.

Se usan para impactos, explosiones de fase, estelas del jugador y feedback
visual de los beats. El gestor mantiene una sola lista y reutiliza objetos
vivos, en vez de crear/destruir listas en el bucle principal.
"""

from __future__ import annotations

import math
import random

import pygame


class Particle:
    def __init__(self, x: float, y: float, color: tuple[int, int, int],
                 speed: float = 140.0, lifetime: float = 0.6, radius: float = 4.0,
                 angle: float | None = None, drag: float = 1.5,
                 gravity: float = 0.0, glow: bool = False):
        if angle is None:
            angle = random.uniform(0, math.tau)
        self.x, self.y = x, y
        self.vx = math.cos(angle) * speed
        self.vy = math.sin(angle) * speed
        self.color = color
        self.lifetime = lifetime
        self.max_lifetime = lifetime
        self.radius = radius
        self.drag = drag
        self.gravity = gravity
        self.glow = glow
        self.dead = False

    def update(self, dt: float) -> None:
        factor = max(0.0, 1.0 - self.drag * dt)
        self.vx *= factor
        self.vy = self.vy * factor + self.gravity * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.lifetime -= dt
        self.dead = self.lifetime <= 0

    def draw(self, screen: pygame.Surface) -> None:
        if self.dead:
            return
        t = max(0.0, self.lifetime / self.max_lifetime)
        color = tuple(int(c * (0.35 + 0.65 * t)) for c in self.color)
        r = max(1, int(self.radius * (0.4 + 0.6 * t)))
        if self.glow:
            pygame.draw.circle(screen, tuple(c // 3 for c in color),
                               (int(self.x), int(self.y)), r + 3)
        pygame.draw.circle(screen, color, (int(self.x), int(self.y)), r)


class ParticleSystem:
    """Contenedor de partículas con funciones de efecto listas para usar."""

    def __init__(self, limit: int = 700):
        self.items: list[Particle] = []
        self.limit = limit

    def _add(self, particle: Particle) -> None:
        if len(self.items) < self.limit:
            self.items.append(particle)

    def burst(self, x: float, y: float, color: tuple[int, int, int],
              count: int = 12, speed: float = 180.0, lifetime: float = 0.55,
              radius: float = 4.0, glow: bool = True) -> None:
        for _ in range(count):
            self._add(Particle(x, y, color, speed * random.uniform(0.35, 1.0),
                               lifetime * random.uniform(0.6, 1.3),
                               radius * random.uniform(0.6, 1.3), glow=glow))

    def trail(self, x: float, y: float, color: tuple[int, int, int]) -> None:
        self._add(Particle(x, y, color, speed=random.uniform(10, 45),
                           lifetime=0.28, radius=random.uniform(2, 4),
                           angle=math.pi / 2 + random.uniform(-0.3, 0.3),
                           drag=3.0))

    def ring(self, x: float, y: float, color: tuple[int, int, int],
             count: int = 28, speed: float = 260.0) -> None:
        for i in range(count):
            self._add(Particle(x, y, color, speed, 0.9, 4.5,
                               angle=math.tau * i / count, drag=1.1, glow=True))

    def update(self, dt: float) -> None:
        for p in self.items:
            p.update(dt)
        if any(p.dead for p in self.items):
            self.items = [p for p in self.items if not p.dead]

    def draw(self, screen: pygame.Surface) -> None:
        for p in self.items:
            p.draw(screen)

    def clear(self) -> None:
        self.items.clear()

    def __len__(self) -> int:
        return len(self.items)

"""Bot heurístico de esquiva para el informe de alcanzabilidad (B2a).

El bot no juega para ganar: sirve para comprobar que, con la velocidad real
del jugador y las colisiones reales del juego, existe al menos una ruta que
sobrevive a una canción. Si el bot recibe un golpe, ese momento pasa al
informe con los patrones activos y las opciones que tenía.

No usa aleatoriedad ni conoce el futuro: en cada frame prueba 17 respuestas
(posiciones en 8 direcciones, con y sin foco, más quedarse) y elige la que
maximiza el margen mínimo frente a las balas durante un horizonte corto.
"""

from __future__ import annotations

import math

import numpy as np
import pygame

from config import PLAYER_HITBOX

TAU = math.tau
FOCUS_MULT = 0.42
DEFAULT_HORIZON = 0.4
DEFAULT_SAFETY = 2.5
EDGE_MARGIN = 140.0

# 8 direcciones; el jugador normaliza las diagonales en Player.update.
_RAW_DIRECTIONS = (
    (0.0, 0.0),
    (1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0),
    (0.70710678, 0.70710678), (0.70710678, -0.70710678),
    (-0.70710678, 0.70710678), (-0.70710678, -0.70710678),
)


class DodgeBot:
    """Política de esquiva local y determinista.

    ``safe_options`` y ``min_clearance`` quedan disponibles después de
    ``choose`` para que el informe pueda medir cuántas salidas veía el bot.
    """

    def __init__(self, horizon: float = DEFAULT_HORIZON,
                 safety: float = DEFAULT_SAFETY, shoot: bool = True):
        self.horizon = max(0.05, float(horizon))
        self.safety = max(0.0, float(safety))
        self.shoot = shoot
        self.last_dir = (0.0, 0.0)
        self.last_focus = False
        self.safe_options = 17
        self.min_clearance = 999.0
        self.best_direction = (0.0, 0.0)
        self.best_focus = False

    # ------------------------------------------------------------------
    # Instantánea de balas
    # ------------------------------------------------------------------
    @staticmethod
    def _snapshot(bullets):
        """Arrays paralelos con la posición, velocidad y vida de las balas."""
        n = len(bullets)
        if n == 0:
            empty = np.empty(0, dtype=np.float64)
            return empty, empty, empty, empty, empty, empty
        x = np.fromiter((b.x for b in bullets), dtype=np.float64, count=n)
        y = np.fromiter((b.y for b in bullets), dtype=np.float64, count=n)
        vx = np.fromiter((b.vx for b in bullets), dtype=np.float64, count=n)
        vy = np.fromiter((b.vy for b in bullets), dtype=np.float64, count=n)
        radius = np.fromiter((b.radius for b in bullets), dtype=np.float64, count=n)
        life = np.fromiter((max(0.0, b.life - b.age) for b in bullets),
                           dtype=np.float64, count=n)
        return x, y, vx, vy, radius, life

    def _project_velocities(self, bullets, bx, by, bvx, bvy, px, py):
        """Velocidad media de cada bala durante el horizonte.

        Aproxima curva, aceleración y persecución. El movimiento ondulado se
        omite porque su desplazamiento acumulado es pequeño (unos pocos px).
        """
        if bx.size == 0:
            return bvx, bvy
        speed = np.hypot(bvx, bvy)
        angle = np.arctan2(bvy, bvx)
        curve = np.fromiter((b.curve for b in bullets), dtype=np.float64,
                            count=len(bullets))
        accel = np.fromiter((b.accel for b in bullets), dtype=np.float64,
                            count=len(bullets))
        homing = np.fromiter((b.homing for b in bullets), dtype=np.float64,
                             count=len(bullets))

        angle = angle + curve * self.horizon * 0.5
        speed = np.minimum(780.0, speed * (1.0 + accel * self.horizon * 0.5))

        if np.any(homing > 0.0):
            desired = np.arctan2(py - by, px - bx)
            diff = (desired - angle + math.pi) % TAU - math.pi
            turn = np.clip(diff, -homing * self.horizon * 0.6,
                           homing * self.horizon * 0.6)
            angle = angle + turn

        return np.cos(angle) * speed, np.sin(angle) * speed

    # ------------------------------------------------------------------
    # Evaluación de una respuesta
    # ------------------------------------------------------------------
    def _candidate_score(self, px, py, vx, vy,
                         bx, by, bvx, bvy, brad, life):
        """Margen mínimo y peligro acumulado de una ruta linealizada."""
        if bx.size == 0:
            return 999.0, 0.0
        rx = bx - px
        ry = by - py
        rvx = bvx - vx
        rvy = bvy - vy
        vv = rvx * rvx + rvy * rvy
        t = -((rx * rvx + ry * rvy) / np.maximum(vv, 1e-9))
        t = np.clip(t, 0.0, np.minimum(self.horizon, life))
        dist = np.hypot(rx + rvx * t, ry + rvy * t)
        gap = dist - brad - PLAYER_HITBOX - self.safety
        min_gap = float(np.min(gap))
        danger = float(np.sum(np.maximum(0.0, 14.0 - gap) ** 2))
        return min_gap, danger

    def choose(self, game, dt: float = 1.0 / 60.0) -> dict[int, bool]:
        """Devuelve las teclas que el jugador debe pulsar este frame."""
        player = game.player
        bullets = game.enemy.bullets
        px, py = float(player.centerx), float(player.centery)
        bx, by, bvx, bvy, brad, life = self._snapshot(bullets)
        bvx, bvy = self._project_velocities(bullets, bx, by, bvx, bvy, px, py)

        half_w = player.rect.width / 2
        half_h = player.rect.height / 2
        max_x = player.screen_width - half_w
        max_y = player.screen_height - half_h

        best = None
        safe_options = 0
        for dx, dy in _RAW_DIRECTIONS:
            for focused in (False, True):
                if focused and dx == 0.0 and dy == 0.0:
                    continue
                mult = FOCUS_MULT if focused else 1.0
                ex = min(max(px + dx * player.speed * mult * self.horizon,
                             half_w), max_x)
                ey = min(max(py + dy * player.speed * mult * self.horizon,
                             half_h), max_y)
                cvx = (ex - px) / self.horizon
                cvy = (ey - py) / self.horizon
                gap, danger = self._candidate_score(
                    px, py, cvx, cvy, bx, by, bvx, bvy, brad, life)

                if gap > 0.0:
                    safe_options += 1

                # Mantener una franja central evita que el bot se encierre
                # solo en una esquina; el borde se penaliza con fuerza.
                center_x = 1.0 - min(
                    1.0, abs(ex - player.screen_width / 2)
                    / (player.screen_width / 2))
                center_y = 1.0 - min(
                    1.0, abs(ey - player.screen_height * 0.78)
                    / (player.screen_height * 0.78))
                edge = min(ex, player.screen_width - ex,
                           ey, player.screen_height - ey)
                edge_cost = max(0.0, EDGE_MARGIN - edge) * 1.5
                inertia = 3.0 if ((dx, dy) == self.last_dir
                                  and focused == self.last_focus) else 0.0
                cost = (gap + inertia + center_x * 1.5 + center_y * 3.0
                        - edge_cost - danger * 0.015)
                if best is None or cost > best[0]:
                    best = (cost, dx, dy, focused, gap)

        assert best is not None
        _, dx, dy, focused, gap = best
        self.min_clearance = gap
        self.safe_options = safe_options
        self.best_direction = (dx, dy)
        self.best_focus = focused
        self.last_dir = (dx, dy)
        self.last_focus = focused

        keys: dict[int, bool] = {}
        if self.shoot:
            keys[pygame.K_z] = True
        if dx > 0.1:
            keys[pygame.K_RIGHT] = True
        elif dx < -0.1:
            keys[pygame.K_LEFT] = True
        if dy > 0.1:
            keys[pygame.K_DOWN] = True
        elif dy < -0.1:
            keys[pygame.K_UP] = True
        if focused:
            keys[pygame.K_LSHIFT] = True
        return keys

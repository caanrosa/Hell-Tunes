"""Jugador: nave con hitbox pequeña, modo concentración y bomba.

Novedades respecto a la versión original: vidas, movimiento independiente del
framerate, disparo automático, graze (rozar balas suma puntos), modo enfoque
(Shift) con hitbox visible y una bomba que limpia la pantalla.
"""

from __future__ import annotations

import math

import pygame

from Bullet import Bullet
from config import (CYAN, GREEN, PLAYER_GRAZE_PER_POWER, PLAYER_HITBOX,
                    PLAYER_INVULNERABLE, PLAYER_SHOOT_INTERVAL, WHITE, YELLOW)


class Player:
    def __init__(self, x: float, y: float, size: int, speed: float,
                 screen_width: int, screen_height: int, sound_manager,
                 lives: int = 3, graze_radius: int = 20, particles=None,
                 homing: bool = False):
        self.rect = pygame.Rect(int(x), int(y), size, size)
        self.size = size
        self.speed = speed
        self.screen_width = screen_width
        self.screen_height = screen_height
        self.sound = sound_manager
        self.particles = particles

        self.lives = lives
        self.max_lives = lives
        self.alive = True
        self.invuln = 0.0
        # El modo práctica puede activar invulnerabilidad total (no es un
        # simple escudo temporal: ``take_damage`` siempre devuelve False).
        self.invulnerable = False
        self.cooldown = 0.0
        self.bomb_cooldown = 0.0
        self.bomb_requested = False
        self.focused = False
        self.power = 1
        self.graze = 0
        # El disparo teledirigido es una ayuda exclusiva de FÁCIL (tecla C).
        self.homing = homing
        self.bullets: list[Bullet] = []
        self._trail_timer = 0.0

    @property
    def centerx(self) -> float:
        return self.rect.centerx

    @property
    def centery(self) -> float:
        return self.rect.centery

    def update(self, dt: float, keys, music_state=None, target=None) -> None:
        self.cooldown = max(0.0, self.cooldown - dt)
        self.bomb_cooldown = max(0.0, self.bomb_cooldown - dt)
        self.invuln = max(0.0, self.invuln - dt)

        self.focused = bool(keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT])
        speed = self.speed * (0.42 if self.focused else 1.0)
        dx = int(bool(keys[pygame.K_RIGHT] or keys[pygame.K_d])) - int(bool(keys[pygame.K_LEFT] or keys[pygame.K_a]))
        dy = int(bool(keys[pygame.K_DOWN] or keys[pygame.K_s])) - int(bool(keys[pygame.K_UP] or keys[pygame.K_w]))
        if dx and dy:
            inv = 1 / math.sqrt(2)
            dx, dy = dx * inv, dy * inv
        self.rect.x += dx * speed * dt
        self.rect.y += dy * speed * dt
        self.rect.clamp_ip(pygame.Rect(0, 0, self.screen_width, self.screen_height))

        if (keys[pygame.K_SPACE] or keys[pygame.K_z]) and self.cooldown <= 0 and self.alive:
            self.shoot()
            self.cooldown = PLAYER_SHOOT_INTERVAL

        if (keys[pygame.K_x] or keys[pygame.K_LCTRL]) and self.bomb_cooldown <= 0 and self.alive:
            self.bomb_requested = True
            self.bomb_cooldown = 9.0

        self._trail_timer -= dt
        if self._trail_timer <= 0 and self.particles is not None and self.alive:
            self._trail_timer = 0.035
            self.particles.trail(self.rect.centerx, self.rect.bottom, CYAN)

        for bullet in self.bullets:
            bullet.update(dt, target, bounds=(0, 0, self.screen_width, self.screen_height))
        self.bullets = [b for b in self.bullets if not b.dead]

    def consume_bomb(self) -> bool:
        value = self.bomb_requested
        self.bomb_requested = False
        return value

    def shoot(self) -> None:
        x, y = self.rect.centerx, self.rect.top
        speed = 760.0
        # Sin teledirigido hay que apuntar con la nave. Solo FÁCIL puede
        # activarlo (C) como ayuda para quien empieza.
        aim = {"from_player": True, "radius": 5,
               "homing": 2.4 if self.homing else 0.0, "life": 4.0}
        if self.power == 1:
            self.bullets.append(Bullet(x, y, 0, -speed, **aim))
        elif self.power == 2:
            self.bullets.append(Bullet(x - 9, y, 0, -speed, **aim))
            self.bullets.append(Bullet(x + 9, y, 0, -speed, **aim))
        else:
            for offset in (-15, 0, 15):
                angle = -math.pi / 2 + (offset / 15) * 0.10
                self.bullets.append(Bullet.from_angle(x + offset, y, angle, speed, **aim))
        self.sound.play("player_shot")

    def take_damage(self) -> bool:
        """Devuelve True si la bala causó daño real."""
        if self.invulnerable or self.invuln > 0 or not self.alive:
            return False
        self.lives -= 1
        self.invuln = PLAYER_INVULNERABLE
        self.power = max(1, self.power - 1)
        if self.lives <= 0:
            self.lives = 0
            self.alive = False
        return True

    def add_graze(self) -> None:
        self.graze += 1
        if self.graze % PLAYER_GRAZE_PER_POWER == 0:
            self.power = min(3, self.power + 1)

    def draw(self, screen: pygame.Surface) -> None:
        for bullet in self.bullets:
            bullet.draw(screen)
        if not self.alive:
            return

        # Parpadeo mientras dura la invulnerabilidad.
        if self.invuln > 0 and int(self.invuln * 14) % 2 == 0:
            return

        cx, cy = self.rect.center
        w, h = self.rect.size
        body = [(cx, cy - h * 0.55), (cx + w * 0.42, cy + h * 0.42),
                (cx + w * 0.16, cy + h * 0.25), (cx, cy + h * 0.52),
                (cx - w * 0.16, cy + h * 0.25), (cx - w * 0.42, cy + h * 0.42)]
        pygame.draw.polygon(screen, (10, 30, 50), [(cx + (x - cx) * 1.18, cy + (y - cy) * 1.18) for x, y in body])
        pygame.draw.polygon(screen, CYAN, body)
        pygame.draw.polygon(screen, WHITE,
                            [(cx, cy - h * 0.42), (cx + w * 0.12, cy + h * 0.16),
                             (cx - w * 0.12, cy + h * 0.16)])
        pygame.draw.polygon(screen, YELLOW,
                            [(cx - w * 0.30, cy + h * 0.34), (cx - w * 0.16, cy + h * 0.18),
                             (cx - w * 0.16, cy + h * 0.44)])

        if self.invulnerable:
            pulse = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() * 0.006)
            pygame.draw.circle(screen, GREEN, (int(cx), int(cy)),
                               int(self.size * 1.05 + pulse * 4), 2)
            pygame.draw.circle(screen, (60, 120, 90), (int(cx), int(cy)),
                               int(self.size * 0.78), 1)
        elif self.invuln > 0:
            pygame.draw.circle(screen, GREEN, (int(cx), int(cy)), int(self.size * 0.85), 2)
        if self.focused:
            pygame.draw.circle(screen, (180, 255, 220), (int(cx), int(cy)), 14, 1)
            pygame.draw.line(screen, WHITE, (cx - 20, cy), (cx - 7, cy), 1)
            pygame.draw.line(screen, WHITE, (cx + 7, cy), (cx + 20, cy), 1)
            pygame.draw.line(screen, WHITE, (cx, cy - 20), (cx, cy - 7), 1)
            pygame.draw.line(screen, WHITE, (cx, cy + 7), (cx, cy + 20), 1)
        pygame.draw.circle(screen, YELLOW if self.focused else WHITE,
                           (int(cx), int(cy)), int(PLAYER_HITBOX))

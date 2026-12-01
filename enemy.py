"""Jefe musical.

El jefe ya no cambia de patrón con un contador de frames: ataca en los beats
que le entrega el Conductor, y elige patrones según la intensidad real de la
canción. Sus fases siguen ligadas a la vida, pero el ``tier`` musical decide
qué patrón toca en cada momento.
"""

from __future__ import annotations

import math
import os
import random
from collections import deque

import pygame

from Bullet import Bullet
from config import BOSS_IMAGE, BOSS_PHASE_HP, BOSS_TRANSITION, MAGENTA, PHASE_COLORS, RED, WHITE
from patterns import RingAttack, fire_accent, pick_attacks

MAX_BULLETS = 1100


def _fallback_boss_surface(width: int, height: int) -> pygame.Surface:
    surf = pygame.Surface((width, height), pygame.SRCALPHA)
    pygame.draw.ellipse(surf, (55, 20, 90, 240), (4, 4, width - 8, height - 8))
    pygame.draw.ellipse(surf, MAGENTA, (4, 4, width - 8, height - 8), 3)
    pygame.draw.ellipse(surf, (255, 90, 200), (width * 0.18, height * 0.28, width * 0.26, height * 0.24))
    pygame.draw.ellipse(surf, (255, 90, 200), (width * 0.56, height * 0.28, width * 0.26, height * 0.24))
    return surf


class Enemy:
    def __init__(self, x: float, y: float, width: int, height: int, max_health: int,
                 sound_manager, player, conductor=None, particles=None,
                 screen_width: int = 1200, bullet_speed_mult: float = 1.0,
                 density_mult: float = 1.0):
        self.rect = pygame.Rect(int(x), int(y), width, height)
        self.anchor_x = self.rect.centerx
        self.anchor_y = self.rect.centery
        self.rect.width, self.rect.height = width, height
        self.max_health = max_health
        self.health = max_health
        self.sound = sound_manager
        self.player = player
        self.conductor = conductor
        self.particles = particles
        self.screen_width = screen_width
        self.bullet_speed_mult = bullet_speed_mult
        self.density_mult = density_mult

        self.bullets: list[Bullet] = []
        self.active_attacks: list = []
        self.rng = random.Random()
        # Historial de patrones: evita repetir el inmediatamente anterior y
        # penaliza los dos anteriores (ver patterns.pick_attacks).
        self.recent_attacks: deque[tuple[int, type]] = deque(maxlen=6)
        self.attack_history: list[str] = []
        self.angle = 0.0
        self.time = 0.0
        self.phase = 1
        self.transition = 0.0
        self.hit_flash = 0.0
        self.flash = 0.0
        self.dead = False
        self._last_beat = -1
        self._last_tier = 0
        self.accent_count = 0

        try:
            self.image = pygame.image.load(BOSS_IMAGE).convert_alpha()
            self.image = pygame.transform.smoothscale(self.image, (self.rect.width, self.rect.height))
        except Exception as exc:
            print(f"[jefe] No se pudo cargar Boss.png ({exc}); usando sprite procedural.")
            self.image = _fallback_boss_surface(self.rect.width, self.rect.height)
        # Blanqueamos solo el RGB: BLEND_RGB_MAX deja el alpha intacto, así
        # que el parpadeo recubre el sprite y no dibuja un rectángulo opaco.
        self.flash_image = self.image.copy()
        self.flash_image.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGB_MAX)

    # ------------------------------------------------------------------
    # Disparo
    # ------------------------------------------------------------------
    def shoot_sound(self) -> None:
        self.sound.play("enemy_shot")

    def spawn(self, angle: float, speed: float, x: float | None = None,
              y: float | None = None, center: bool = False, **kwargs) -> Bullet | None:
        if len(self.bullets) >= MAX_BULLETS:
            return None
        bullet = Bullet.from_angle(
            self.rect.centerx if x is None else x,
            (self.rect.centery if center else self.rect.bottom) if y is None else y,
            angle, speed, from_player=False,
            color=kwargs.pop("color", PHASE_COLORS[self.phase - 1]),
            radius=kwargs.pop("radius", 5),
            life=kwargs.pop("life", 10.0),
            **kwargs,
        )
        self.bullets.append(bullet)
        return bullet

    def clear_bullets(self) -> int:
        count = len(self.bullets)
        if self.particles is not None:
            for bullet in self.bullets[::10]:
                self.particles.burst(bullet.x, bullet.y, bullet.color, 3, 70, 0.35, 2)
        self.bullets.clear()
        self.active_attacks.clear()
        # El historial se conserva: limpiarlo en un cambio de fase permitiría
        # repetir justo el patrón que se acababa de disparar.
        return count

    # ------------------------------------------------------------------
    # Fases
    # ------------------------------------------------------------------
    def _check_phase(self) -> None:
        ratio = self.health / self.max_health
        new_phase = 3 if ratio <= BOSS_PHASE_HP[1] else 2 if ratio <= BOSS_PHASE_HP[0] else 1
        if new_phase > self.phase:
            self.phase = new_phase
            self.transition = BOSS_TRANSITION
            self.flash = 0.6
            self.clear_bullets()
            self.sound.play("phase")
            if self.particles is not None:
                self.particles.ring(self.rect.centerx, self.rect.centery, WHITE, 46, 340)
                self.particles.burst(self.rect.centerx, self.rect.centery,
                                     PHASE_COLORS[self.phase - 1], 60, 300, 1.0, 6)
            return True
        return False

    # ------------------------------------------------------------------
    # Bucle
    # ------------------------------------------------------------------
    def update(self, dt: float, screen_width: int, screen_height: int, music_state=None):
        self.screen_width = screen_width
        self.time += dt
        self.hit_flash = max(0.0, self.hit_flash - dt)
        self.flash = max(0.0, self.flash - dt)
        self.transition = max(0.0, self.transition - dt)

        # Movimiento senoidal: se mantiene en la zona alta de la pantalla.
        span = max(80.0, screen_width * 0.38 - self.rect.width)
        self.rect.centerx = screen_width / 2 + math.sin(self.time * 0.45) * span
        self.rect.centery = 92 + math.sin(self.time * 1.15) * 20
        self.rect.clamp_ip(pygame.Rect(0, 0, screen_width, screen_height // 2))

        for attack in self.active_attacks:
            attack.update(dt)
        self.active_attacks = [a for a in self.active_attacks if not a.done]

        if music_state is not None:
            # En las partes tranquilas se ataca una vez por compás; en el
            # clímax, en cada beat (o dos patrones a la vez).
            spawn_every = (4, 2, 1, 1)[music_state.tier]
            if (music_state.beat and music_state.beat_index != self._last_beat
                    and music_state.beat_index % spawn_every == 0
                    and self.transition <= 0):
                for attack in pick_attacks(self, music_state, self.rng):
                    self.active_attacks.append(attack)
                    cls = type(attack)
                    self.recent_attacks.append((music_state.beat_index, cls))
                    self.attack_history.append(cls.name)
                self.angle += 0.28
            self._last_beat = music_state.beat_index

            if music_state.tier > self._last_tier and self.transition <= 0:
                # Un "drop" musical se nota: destello y un anillo extra.
                self.flash = 0.35
                # El anillo del drop es un acento musical, no un patrón
                # elegido: no entra en el historial para no enmascarar el
                # último patrón real y permitir que se repita.
                RingAttack(self, music_state).fire(0.0)
            self._last_tier = music_state.tier

            # Acento musical: micro-ráfaga en el golpe real, no en el beat.
            if (music_state.accent and self.transition <= 0
                    and music_state.intensity >= 0.28
                    and len(self.bullets) < MAX_BULLETS * 0.85):
                fire_accent(self, music_state)
                self.accent_count += 1
                if self.particles is not None:
                    self.particles.burst(self.rect.centerx, self.rect.centery,
                                         PHASE_COLORS[self.phase - 1],
                                         3, 90, 0.22, 2.5)

        bounds = (-40, -40, screen_width + 40, screen_height + 40)
        for bullet in self.bullets:
            bullet.update(dt, self.player, bounds)
        self.bullets = [b for b in self.bullets if not b.dead]

    def take_damage(self, amount: int) -> int:
        if self.dead or self.transition > 0:
            return 0
        before = self.health
        self.health = max(0, self.health - amount)
        self.hit_flash = 0.10  # parpadeo breve; se apaga solo, sin rectángulo
        self._check_phase()
        if self.health <= 0:
            self.dead = True
            self.clear_bullets()
        return before - self.health

    def is_dead(self) -> bool:
        return self.dead

    # ------------------------------------------------------------------
    # Dibujo
    # ------------------------------------------------------------------
    def draw(self, screen: pygame.Surface, music_state=None) -> None:
        color = PHASE_COLORS[self.phase - 1]
        cx, cy = self.rect.center
        energy = music_state.energy if music_state else 0.5
        pulse = 1.0 - (music_state.beat_phase if music_state else 0.0)
        aura = int(58 + energy * 34 + pulse * 16)
        dark = tuple(c // 4 for c in color)
        pygame.draw.circle(screen, dark, (int(cx), int(cy)), aura, 2)
        pygame.draw.circle(screen, tuple(c // 2 for c in color),
                           (int(cx), int(cy)), aura - 12, 1)

        screen.blit(self.flash_image if self.hit_flash > 0 else self.image, self.rect)
        if self.transition > 0:
            alpha = int(120 * (0.5 + 0.5 * math.sin(self.transition * 30)))
            overlay = pygame.Surface(self.rect.size, pygame.SRCALPHA)
            overlay.fill((*WHITE, alpha))
            screen.blit(overlay, self.rect)

        self.draw_health_bar(screen)
        for bullet in self.bullets:
            bullet.draw(screen)

    def draw_health_bar(self, screen: pygame.Surface) -> None:
        bar_width = max(120, self.rect.width * 2)
        fill = int(bar_width * self.health / self.max_health)
        x = self.rect.centerx - bar_width // 2
        y = self.rect.top - 26
        pygame.draw.rect(screen, (40, 12, 30), (x, y, bar_width, 9))
        pygame.draw.rect(screen, RED, (x, y, fill, 9))
        pygame.draw.rect(screen, WHITE, (x - 1, y - 1, bar_width + 2, 11), 1)

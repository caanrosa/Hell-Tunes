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
from dataclasses import replace

import pygame

from Bullet import Bullet
from config import (BOSS_IMAGE, BOSS_PHASE_HEALTH_RATIO, BOSS_PHASE_HP,
                    BOSS_TRANSITION, MAGENTA, PHASE_COLORS, RED, WHITE)
from patterns import (SETPIECE_KINDS, RingAttack, fire_accent, fire_setpiece,
                      pick_attacks, song_seed)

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
                 density_mult: float = 1.0, max_tier: int = 3,
                 homing_cap: int = 24, pattern_budget: int = 2):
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
        # Techo de patrones por dificultad (0..3). La música sigue marcando el
        # tier real; el jefe solo usa hasta ``max_tier``.
        self.max_tier = max(0, min(3, int(max_tier)))
        self.last_tier = 0
        # Tope de balas perseguidoras simultáneas (0 = ninguna).
        self.homing_cap = max(0, int(homing_cap))
        # Presupuesto de patrones vivos: al llenarse no se encadenan más.
        self.pattern_budget = max(1, int(pattern_budget))
        # Tiempo acumulado en ventanas de recuperación (para el informe).
        self.recovery_time = 0.0
        self.last_recovery = False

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
        self.medium_accent_count = 0
        self.weak_accent_count = 0
        self.setpiece_count = 0
        # Veces que la matriz de roles bloqueó un patrón por combinación
        # ilegible (muro + perseguidor, dos muros...). Para el informe.
        self.role_blocked = 0
        self.role_rejected = 0
        # Acentos fuertes: se telegrafían con un anillo y disparan poco después.
        self._accent_timer = 0.0
        self._accent_strength = 0.0
        # Setpieces de sección: también avisan antes de disparar.
        self._setpiece_timer = 0.0
        self._setpiece_kind: str | None = None
        self._setpiece_cooldown = 6.0
        # Movimiento sincronizado: se elige un destino en cada downbeat.
        self.base_y = 92
        self._move_from_x = float(self.rect.centerx)
        self._move_to_x = float(self.rect.centerx)
        self._move_t = 1.0
        self._move_dur = 0.5
        self._last_move_bar = -1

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
        # Los perseguidores se acumulan y pueden cerrar todas las salidas.
        # Si se alcanza el tope de la dificultad, la bala sale recta.
        if kwargs.get("homing"):
            if (self.homing_cap <= 0
                    or sum(1 for b in self.bullets if b.homing) >= self.homing_cap):
                kwargs["homing"] = 0.0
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
    def set_phase(self, phase: int) -> None:
        """Coloca al jefe en la fase pedida (1..3) para practicar.

        Se ajusta también la vida al umbral de esa fase para que el siguiente
        disparo no rebote automáticamente a otra. No se usa en partida normal.
        """
        phase = max(1, min(3, int(phase)))
        self.phase = phase
        ratio = BOSS_PHASE_HEALTH_RATIO[phase - 1]
        self.health = max(1, int(self.max_health * ratio))
        self.dead = False
        self.transition = 0.0
        self.hit_flash = 0.0
        self.flash = 0.0
        self._last_beat = -1
        self._last_tier = 0
        self._accent_timer = 0.0
        self._setpiece_timer = 0.0
        self._setpiece_kind = None
        self._setpiece_cooldown = max(self._setpiece_cooldown, 2.0)
        self.clear_bullets()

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
        # Techo de dificultad: rebind local a una copia con el tier recortado.
        # El resto del método no necesita saber que existe un límite.
        if music_state is not None:
            if music_state.tier > self.max_tier:
                music_state = replace(music_state, tier=self.max_tier)
            self.last_tier = music_state.tier
        # ``MusicState.__post_init__`` ya desactiva la recuperación si el tier
        # efectivo (tras el recorte por dificultad) es menor que 2.
        self.last_recovery = bool(getattr(music_state, "recovery", False))
        if self.last_recovery:
            self.recovery_time += dt
        self.time += dt
        self.hit_flash = max(0.0, self.hit_flash - dt)
        self.flash = max(0.0, self.flash - dt)
        self.transition = max(0.0, self.transition - dt)
        self._setpiece_cooldown = max(0.0, self._setpiece_cooldown - dt)

        # Movimiento sincronizado con los compases: en cada downbeat se elige
        # un destino y se interpola hasta él; el balanceo vertical sigue al
        # beat. Sin música (menú/muerte) se usa la senoide de siempre.
        span = max(80.0, screen_width * 0.38 - self.rect.width)
        if music_state is not None:
            bpm = max(music_state.bpm, 1.0)
            if (music_state.downbeat and self.transition <= 0
                    and music_state.bar != self._last_move_bar):
                self._last_move_bar = music_state.bar
                phase = music_state.bar * 1.618 + music_state.section_index * 0.7
                target = screen_width / 2 + math.sin(phase) * span
                if music_state.bar % 4 == 3:
                    # Cada 4 compases vuelve cerca del centro: respiro visual.
                    target = screen_width / 2 + math.sin(phase) * span * 0.3
                self._move_from_x = float(self.rect.centerx)
                self._move_to_x = target
                self._move_t = 0.0
                self._move_dur = max(0.18, min(0.85, 120.0 / bpm))
            if self._move_t < 1.0:
                self._move_t = min(1.0, self._move_t + dt / max(self._move_dur, 1e-3))
                ease = self._move_t * self._move_t * (3.0 - 2.0 * self._move_t)
                x = self._move_from_x + (self._move_to_x - self._move_from_x) * ease
            else:
                x = self._move_to_x
            self.rect.centerx = int(x)
            energy = 0.35 + 0.65 * music_state.energy
            bob = 14.0 * (1.0 - music_state.beat_phase) ** 2 * energy
            self.rect.centery = int(self.base_y + bob)
        else:
            self.rect.centerx = screen_width / 2 + math.sin(self.time * 0.45) * span
            self.rect.centery = 92 + math.sin(self.time * 1.15) * 20
        self.rect.clamp_ip(pygame.Rect(0, 0, screen_width, screen_height // 2))

        for attack in self.active_attacks:
            attack.update(dt)
        self.active_attacks = [a for a in self.active_attacks if not a.done]

        if music_state is not None:
            # En las partes tranquilas se ataca una vez por compás; en el
            # clímax, en cada beat. Un patrón dura 1-2 s, así que en los picos
            # se solapan varios; el techo de tier limita el catálogo, no la
            # superposición (eso se ajustará con el presupuesto de patrones).
            spawn_every = (4, 2, 1, 1)[music_state.tier]
            if (music_state.beat and music_state.beat_index != self._last_beat
                    and music_state.beat_index % spawn_every == 0
                    and self.transition <= 0
                    and not music_state.recovery
                    and len(self.active_attacks) < self.pattern_budget):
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

            # Setpiece: cambio de sección o frase de 16 compases. Se avisa
            # con un anillo y dispara 0.55 s después, así que es legible.
            trigger = music_state.section_change or music_state.phrase_event
            if (trigger and self.transition <= 0
                    and self._setpiece_cooldown <= 0.0
                    and self._setpiece_timer <= 0.0
                    and len(self.bullets) < MAX_BULLETS * 0.55):
                seed = song_seed(self)
                index = ((seed + music_state.section_index + music_state.bar)
                         % len(SETPIECE_KINDS))
                self._setpiece_kind = SETPIECE_KINDS[index]
                self._setpiece_timer = 0.55
                self.flash = max(self.flash, 0.18)
                if self.particles is not None:
                    self.particles.ring(self.rect.centerx, self.rect.centery,
                                        WHITE, 30, 250)
                    self.particles.burst(self.rect.centerx, self.rect.centery,
                                         PHASE_COLORS[self.phase - 1],
                                         10, 150, 0.5, 3)

            # Acento musical: los golpes débiles y medios solo pulsan; los
            # fuertes se telegrafían y lanzan una micro-ráfaga. Así el beat se
            # ve, pero no se convierte en una ametralladora de balas apuntadas.
            if (music_state.accent and self.transition <= 0
                    and music_state.intensity >= 0.28
                    and len(self.bullets) < MAX_BULLETS * 0.85):
                strength = music_state.accent_strength
                if strength >= 0.62:
                    if self._accent_timer <= 0.0:
                        self._accent_timer = 0.14
                        self._accent_strength = strength
                        self.flash = max(self.flash, 0.12)
                        if self.particles is not None:
                            self.particles.ring(self.rect.centerx,
                                                self.rect.centery,
                                                WHITE, 18, 190)
                elif strength >= 0.22:
                    # Acento medio: pulso visible, sin balas extra.
                    self.medium_accent_count += 1
                    if self.particles is not None:
                        self.particles.ring(self.rect.centerx,
                                            self.rect.centery,
                                            PHASE_COLORS[self.phase - 1],
                                            12, 130)
                        self.particles.burst(self.rect.centerx, self.rect.centery,
                                             PHASE_COLORS[self.phase - 1],
                                             3, 80, 0.20, 2.2)
                else:
                    self.weak_accent_count += 1
                    if self.particles is not None:
                        self.particles.burst(self.rect.centerx, self.rect.centery,
                                             PHASE_COLORS[self.phase - 1],
                                             2, 60, 0.18, 2.0)

            # Temporizadores de los ataques telegrafiados.
            if self._accent_timer > 0.0:
                self._accent_timer -= dt
                if self._accent_timer <= 0.0:
                    self._accent_timer = 0.0
                    if (self.transition <= 0
                            and len(self.bullets) < MAX_BULLETS * 0.9):
                        fire_accent(self, music_state, self._accent_strength)
                        self.accent_count += 1
                        if self.particles is not None:
                            self.particles.burst(self.rect.centerx,
                                                 self.rect.centery,
                                                 PHASE_COLORS[self.phase - 1],
                                                 5, 140, 0.3, 3.5)

            if self._setpiece_timer > 0.0:
                self._setpiece_timer -= dt
                if self._setpiece_timer <= 0.0:
                    self._setpiece_timer = 0.0
                    if (self.transition <= 0
                            and len(self.bullets) < MAX_BULLETS):
                        fire_setpiece(self, music_state, self._setpiece_kind)
                        self.setpiece_count += 1
                        self._setpiece_cooldown = 18.0
                    self._setpiece_kind = None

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
        accent = getattr(music_state, "accent_strength", 0.0) if music_state else 0.0
        aura = int(58 + energy * 34 + pulse * 16 + accent * 18)
        dark = tuple(c // 4 for c in color)
        pygame.draw.circle(screen, dark, (int(cx), int(cy)), aura, 2)
        pygame.draw.circle(screen, tuple(c // 2 for c in color),
                           (int(cx), int(cy)), aura - 12, 1)

        screen.blit(self.flash_image if self.hit_flash > 0 else self.image, self.rect)
        if self.transition > 0:
            alpha = int(120 * (0.5 + 0.5 * math.sin(self.transition * 30)))
            screen.blit(self._sprite_tint(alpha), self.rect)

        self.draw_health_bar(screen)
        for bullet in self.bullets:
            bullet.draw(screen)

    def _sprite_tint(self, alpha: int) -> pygame.Surface:
        """Devuelve el sprite en blanco recortado a su silueta.

        Antes el cambio de fase cubría todo el ``rect`` con un rectángulo
        blanco semitransparente: se veía la hitbox completa en vez del dibujo.
        Ahora se reutiliza la silueta (alpha intacto) y solo se ajusta la
        opacidad del blit.
        """
        overlay = self.flash_image.copy()
        overlay.set_alpha(max(0, min(255, int(alpha))))
        return overlay

    def draw_health_bar(self, screen: pygame.Surface) -> None:
        bar_width = max(120, self.rect.width * 2)
        fill = int(bar_width * self.health / self.max_health)
        x = self.rect.centerx - bar_width // 2
        y = self.rect.top - 26
        pygame.draw.rect(screen, (40, 12, 30), (x, y, bar_width, 9))
        pygame.draw.rect(screen, RED, (x, y, fill, 9))
        pygame.draw.rect(screen, WHITE, (x - 1, y - 1, bar_width + 2, 11), 1)

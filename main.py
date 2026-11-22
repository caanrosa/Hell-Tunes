"""Hell Tunes — bullet hell sincronizado con la música.

Punto de entrada. La clase :class:`Game` contiene las máquinas de estados
(título, partida, pausa, derrota, victoria), el bucle con delta-time, las
colisiones y el dibujo. Los ataques viven en ``patterns.py`` y la información
musical en ``conductor.py``.
"""

from __future__ import annotations

import os
import random
import sys

import pygame

from audio_analysis import get_analysis
from conductor import Conductor
from config import (ASSETS_DIR, BG, DEFAULT_MUSIC, DIFFICULTIES, DIFFICULTY_ORDER,
                    FPS, GRID, HEIGHT, MAGENTA, MAX_DT, PLAYER_HITBOX,
                    BOMB_DAMAGE, WIDTH, WHITE)
from Enemy import Enemy
from Particles import ParticleSystem
from Player import Player
from SoundManager import SoundManager
from ui import (draw_game_over, draw_hud, draw_pause, draw_title,
                draw_victory, text)

TITLE, PLAYING, PAUSED, GAME_OVER, VICTORY = range(5)
BEST_PATH = os.path.join(ASSETS_DIR, ".helltunes_best.txt")


class Game:
    def __init__(self):
        pygame.mixer.pre_init(frequency=44100, size=-16, channels=2, buffer=512)
        pygame.init()
        pygame.display.set_caption("Hell Tunes — rhythm bullet hell")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.world = pygame.Surface((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()
        self.running = True

        # Pantalla de carga: analizar la canción puede tardar un segundo.
        self.screen.fill(BG)
        text(self.screen, "Analizando la música…", WIDTH // 2, HEIGHT // 2,
             28, WHITE, "center")
        pygame.display.flip()

        self.sound = SoundManager(DEFAULT_MUSIC)
        self.analysis = get_analysis(DEFAULT_MUSIC)
        self.conductor = Conductor(self.analysis)
        self.particles = ParticleSystem()

        self.state = TITLE
        self.difficulty_index = 1
        self.best = self._load_best()
        self.debug = False
        self.muted = False
        self.elapsed = 0.0
        self.shake = 0.0
        self.flash = 0.0
        self.death_timer = 0.0
        self.score = 0
        self.combo = 1.0
        self.combo_timer = 0.0
        self.stars = [
            {"x": random.uniform(0, WIDTH), "y": random.uniform(0, HEIGHT),
             "speed": random.uniform(18, 70), "size": random.choice((1, 1, 2))}
            for _ in range(110)
        ]

        self.player: Player | None = None
        self.enemy: Enemy | None = None
        self.new_run(start_state=TITLE)
        self.sound.play_music(DEFAULT_MUSIC)
        print("[juego] controles: flechas/WASD, Z o ESPACIO, SHIFT, X, P, M, F3")

    # ------------------------------------------------------------------
    # Persistencia y partida
    # ------------------------------------------------------------------
    @staticmethod
    def _load_best() -> int:
        try:
            with open(BEST_PATH, "r", encoding="utf-8") as fh:
                return int(fh.read().strip())
        except (OSError, ValueError):
            return 0

    @staticmethod
    def _save_best(score: int) -> None:
        try:
            with open(BEST_PATH, "w", encoding="utf-8") as fh:
                fh.write(str(score))
        except OSError:
            pass

    @property
    def difficulty_name(self) -> str:
        return DIFFICULTY_ORDER[self.difficulty_index]

    def new_run(self, start_state: int = PLAYING) -> None:
        cfg = DIFFICULTIES[self.difficulty_name]
        self.particles.clear()
        self.conductor.reset()
        self.player = Player(WIDTH // 2, HEIGHT - 100, 30, cfg["player_speed"],
                             WIDTH, HEIGHT, self.sound, lives=cfg["lives"],
                             graze_radius=cfg["graze_radius"],
                             particles=self.particles)
        self.enemy = Enemy(WIDTH // 2 - 55, 50, *self._boss_size(), cfg["boss_hp"],
                           self.sound, self.player, conductor=self.conductor,
                           particles=self.particles, screen_width=WIDTH,
                           bullet_speed_mult=cfg["bullet_speed"],
                           density_mult=cfg["density"])
        self.score = 0
        self.combo = 1.0
        self.combo_timer = 0.0
        self.death_timer = 0.0
        self.shake = 0.0
        self.flash = 0.0
        self.state = start_state
        if start_state == PLAYING:
            # Primero se reinicia la canción y después el reloj musical.
            self.sound.play_music(DEFAULT_MUSIC)
            self.conductor.reset()

    @staticmethod
    def _boss_size():
        from config import BOSS_SIZE
        return BOSS_SIZE

    def finish_run(self, victory: bool) -> None:
        if victory:
            bonus = 20_000 + self.player.lives * 5_000
            self.score += bonus
            self.state = VICTORY
        else:
            self.state = GAME_OVER
        if self.score > self.best:
            self.best = self.score
            self._save_best(self.best)

    # ------------------------------------------------------------------
    # Eventos
    # ------------------------------------------------------------------
    def handle_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                return
            if event.type != pygame.KEYDOWN:
                continue
            key = event.key

            if key == pygame.K_F3:
                self.debug = not self.debug
            if key == pygame.K_m:
                self.muted = not self.muted
                self.sound.set_music_volume(0.0 if self.muted else 0.22)
            if key == pygame.K_f:
                pygame.display.toggle_fullscreen()

            if self.state == TITLE:
                if key == pygame.K_LEFT:
                    self.difficulty_index = (self.difficulty_index - 1) % len(DIFFICULTY_ORDER)
                elif key == pygame.K_RIGHT:
                    self.difficulty_index = (self.difficulty_index + 1) % len(DIFFICULTY_ORDER)
                elif key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_z):
                    self.new_run()
            elif self.state == PLAYING:
                if key in (pygame.K_p, pygame.K_ESCAPE):
                    self.state = PAUSED
                    self.sound.pause_music(True)
            elif self.state == PAUSED:
                if key in (pygame.K_p, pygame.K_ESCAPE):
                    self.state = PLAYING
                    self.sound.pause_music(False)
                elif key == pygame.K_r:
                    self.new_run()
            elif self.state in (GAME_OVER, VICTORY):
                if key in (pygame.K_r, pygame.K_RETURN, pygame.K_SPACE):
                    self.new_run()
                elif key == pygame.K_ESCAPE:
                    self.state = TITLE

    # ------------------------------------------------------------------
    # Actualización
    # ------------------------------------------------------------------
    def update(self, dt: float) -> None:
        self.elapsed += dt
        self.shake = max(0.0, self.shake - dt * 34)
        self.flash = max(0.0, self.flash - dt * 2.2)

        for star in self.stars:
            star["y"] += star["speed"] * (1 + self.conductor.state.intensity * 1.8) * dt
            if star["y"] > HEIGHT:
                star["y"] = -4
                star["x"] = random.uniform(0, WIDTH)

        # El conductor corre también en el menú: el fondo late con la canción.
        music = self.conductor.update(dt)

        if self.state != PLAYING:
            self.particles.update(dt)
            if self.state == VICTORY or self.state == GAME_OVER:
                self.death_timer = max(0.0, self.death_timer - dt)
            return

        keys = pygame.key.get_pressed()
        self.player.update(dt, keys, music, target=self.enemy)
        if self.player.consume_bomb():
            self.use_bomb()

        if self.enemy.dead:
            self.death_timer -= dt
            self.enemy.update(dt, WIDTH, HEIGHT, None)
            self.particles.update(dt)
            if self.death_timer <= 0:
                self.finish_run(True)
            return

        self.enemy.update(dt, WIDTH, HEIGHT, music)
        self.particles.update(dt)
        self.resolve_collisions()

        if self.enemy.dead and self.death_timer <= 0:
            self.death_timer = 2.2
            for _ in range(5):
                self.particles.ring(
                    self.enemy.rect.centerx + random.uniform(-70, 70),
                    self.enemy.rect.centery + random.uniform(-40, 40),
                    (255, 200, 90), 34, 300,
                )
            self.particles.burst(self.enemy.rect.centerx, self.enemy.rect.centery,
                                 WHITE, 90, 420, 1.4, 8)
            self.shake = 26
            self.flash = 1.0
            self.sound.play("phase")

        if not self.player.alive:
            self.particles.burst(self.player.centerx, self.player.centery, MAGENTA,
                                 70, 320, 1.2, 7)
            self.shake = 22
            self.flash = 0.8
            self.sound.play("player_hit")
            self.finish_run(False)

        if self.combo_timer > 0:
            self.combo_timer -= dt
            if self.combo_timer <= 0:
                self.combo = 1.0

    def resolve_collisions(self) -> None:
        player, enemy = self.player, self.enemy
        boss_radius = min(enemy.rect.width, enemy.rect.height) * 0.48
        prev_phase = enemy.phase

        for bullet in player.bullets:
            if bullet.dead:
                continue
            if bullet.collides(enemy.rect.centerx, enemy.rect.centery, boss_radius):
                dealt = enemy.take_damage(bullet.damage)
                if dealt:
                    bullet.dead = True
                    self.score += int(14 * self.combo)
                    self.combo = min(4.0, self.combo + 0.018)
                    self.combo_timer = 1.8
                    self.particles.burst(bullet.x, bullet.y, (255, 220, 90), 4, 110, 0.35, 3)
                    self.sound.play("enemy_hit")

        if enemy.phase != prev_phase:
            self.score += int(5_000 * self.combo)
            self.shake = 16
            self.flash = 0.55

        graze_radius = DIFFICULTIES[self.difficulty_name]["graze_radius"]
        for bullet in enemy.bullets:
            if bullet.dead or not player.alive:
                continue
            distance = bullet.distance_to(player.centerx, player.centery)
            if bullet.collides(player.centerx, player.centery, PLAYER_HITBOX):
                bullet.dead = True
                if player.take_damage():
                    self.particles.burst(bullet.x, bullet.y, MAGENTA, 28, 220, 0.8, 5)
                    self.sound.play("player_hit")
                    self.shake = 18
                    self.flash = 0.6
                    self.combo = 1.0
            elif not bullet.grazed and distance < graze_radius + bullet.radius:
                bullet.grazed = True
                player.add_graze()
                self.score += 70
                if self.particles is not None:
                    self.particles.burst(player.centerx, player.centery, (255, 255, 255),
                                         2, 45, 0.25, 2, glow=False)

        player.bullets = [b for b in player.bullets if not b.dead]
        enemy.bullets = [b for b in enemy.bullets if not b.dead]

    def use_bomb(self) -> None:
        cleared = self.enemy.clear_bullets()
        dealt = self.enemy.take_damage(BOMB_DAMAGE)
        self.score += cleared * 8 + int(dealt * 12)
        self.player.invuln = max(self.player.invuln, 1.4)
        self.particles.ring(self.player.centerx, self.player.centery, WHITE, 52, 480)
        self.particles.burst(self.player.centerx, self.player.centery, (120, 220, 255),
                             60, 380, 0.9, 6)
        self.shake = 20
        self.flash = 0.9
        self.sound.play("bomb")

    # ------------------------------------------------------------------
    # Dibujo
    # ------------------------------------------------------------------
    def draw_background(self, music) -> None:
        s = self.world
        s.fill(BG)
        energy = music.energy
        grid_color = tuple(int(c * (0.45 + energy * 0.9)) for c in GRID)
        offset = int(self.elapsed * 26 * (0.4 + energy)) % 48
        for y in range(-48 + offset, HEIGHT, 48):
            pygame.draw.line(s, grid_color, (0, y), (WIDTH, y))
        for x in range(0, WIDTH, 60):
            pygame.draw.line(s, grid_color, (x, 0), (x, HEIGHT))
        for star in self.stars:
            shade = int(90 + 140 * energy)
            pygame.draw.rect(s, (shade // 2, shade, shade),
                             (int(star["x"]), int(star["y"]), star["size"], star["size"]))

    def draw(self, fps: int = 0) -> None:
        music = self.conductor.state
        self.draw_background(music)

        if self.player is not None and self.state != TITLE:
            self.enemy.draw(self.world, music)
            self.player.draw(self.world)
            self.particles.draw(self.world)

        dx = dy = 0
        if self.shake > 0:
            dx = random.uniform(-self.shake, self.shake)
            dy = random.uniform(-self.shake, self.shake)
        self.screen.blit(self.world, (dx, dy))

        if self.flash > 0:
            alpha = int(min(150, self.flash * 150))
            veil = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            veil.fill((255, 255, 255, alpha))
            self.screen.blit(veil, (0, 0))

        if self.state == TITLE:
            draw_title(self.screen, self.difficulty_name, self.best, self.elapsed)
        else:
            draw_hud(self.screen, score=self.score, combo=self.combo,
                     lives=self.player.lives, max_lives=self.player.max_lives,
                     graze=self.player.graze,
                     bomb_ready=self.player.bomb_cooldown <= 0,
                     boss=self.enemy, music=music, difficulty=self.difficulty_name,
                     debug=self.debug, fps=fps)
            if self.state == PAUSED:
                draw_pause(self.screen)
            elif self.state == GAME_OVER:
                draw_game_over(self.screen, self.score, self.player.graze, self.best)
            elif self.state == VICTORY:
                draw_victory(self.screen, self.score, self.player.graze, self.best)

        pygame.display.flip()

    def run(self) -> None:
        while self.running:
            dt = min(self.clock.tick(FPS) / 1000.0, MAX_DT)
            self.handle_events()
            self.update(dt)
            self.draw(int(self.clock.get_fps()))
        pygame.quit()


def main() -> None:
    Game().run()


if __name__ == "__main__":
    main()

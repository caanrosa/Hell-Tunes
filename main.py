"""Hell Tunes — bullet hell sincronizado con la música.

Punto de entrada. La clase :class:`Game` contiene las máquinas de estados
(título, partida, pausa, derrota, victoria), el bucle con delta-time, las
colisiones y el dibujo. Los ataques viven en ``patterns.py`` y la información
musical en ``conductor.py``.
"""

from __future__ import annotations

import json
import os
import random

import pygame

from audio_analysis import get_analysis
from conductor import Conductor
from config import (BG, BEST_PATH, BEST_PATH_LEGACY, DEFAULT_MUSIC,
                    DEFAULT_SETTINGS, DIFFICULTIES,
                    DIFFICULTY_ORDER, FPS_OPTIONS, GRID, HEIGHT, MAGENTA,
                    MAX_DT, PLAYER_HITBOX, BOMB_DAMAGE, SETTINGS_PATH,
                    WIDTH, WHITE)
from Enemy import Enemy
from Particles import ParticleSystem
from Player import Player
from SoundManager import SoundManager
from songs import discover_songs, open_songs_folder, song_title
from ui import (draw_hud, draw_level_select, draw_options, draw_pause,
                draw_practice_menu, draw_practice_overlay, draw_results,
                draw_scrubber, draw_title, folder_button_rect,
                level_arrow_rects, text)

TITLE, PLAYING, PAUSED, GAME_OVER, VICTORY, OPTIONS, LEVEL_SELECT, PRACTICE_MENU = range(8)

# Filas del menú de práctica (debe coincidir con ui.draw_practice_menu).
PRACTICE_ROWS = ("phase", "time", "invulnerable", "start", "back")

# Orden de las filas de opciones (debe coincidir con ui.draw_options).
OPTION_KEYS = ("music_volume", "sfx_volume", "fps", "fullscreen",
               "audio_offset_ms")


class Game:
    def __init__(self):
        pygame.mixer.pre_init(frequency=44100, size=-16, channels=2, buffer=512)
        pygame.init()
        pygame.display.set_caption("Hell Tunes — rhythm bullet hell")
        self.settings = self._load_settings()
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.frame = pygame.Surface((WIDTH, HEIGHT))   # resolución lógica 1200x900
        self.world = pygame.Surface((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()
        self.running = True
        self.target_fps = self.settings["fps"]
        self.fullscreen = False
        self.options_index = 0
        self.options_return = TITLE
        self.set_display_mode(self.settings["fullscreen"])

        # Los "niveles" son las canciones de assets/songs. El análisis musical
        # genera el nivel; aquí solo construimos el acceso visual.
        self.level_paths = discover_songs()
        if not self.level_paths and os.path.isfile(DEFAULT_MUSIC):
            self.level_paths = [DEFAULT_MUSIC]
        self.level_index = 0
        if DEFAULT_MUSIC in self.level_paths:
            self.level_index = self.level_paths.index(DEFAULT_MUSIC)
        self.song_path = (self.level_paths[self.level_index]
                          if self.level_paths else DEFAULT_MUSIC)
        self.song_title = song_title(self.song_path)

        # Pantalla de carga: analizar la canción puede tardar un segundo.
        self.screen.fill(BG)
        text(self.screen, "Analizando la música…",
             self.screen.get_width() // 2, self.screen.get_height() // 2,
             28, WHITE, "center")
        pygame.display.flip()

        self.sound = SoundManager(self.song_path)
        self.sound.set_music_volume(self.settings["music_volume"])
        self.sound.set_sfx_volume(self.settings["sfx_volume"])
        self.analysis = get_analysis(self.song_path)
        self.conductor = Conductor(self.analysis)
        self.conductor.set_audio_offset(self.settings["audio_offset_ms"] / 1000.0)
        self.particles = ParticleSystem()

        self.state = TITLE
        self.difficulty_index = 1
        self.best_scores = self._load_bests()
        self._set_current_best()
        self.debug = False
        # Modo práctica: no guarda récords y permite saltar fase/minuto.
        self.practice_mode = False
        self.practice_phase = 1
        self.practice_time = 0.0
        self.practice_invulnerable = True
        self.practice_menu_index = 0
        self.practice_return = TITLE
        # Auto-repetición al mantener 1/2/3/4 (debug), coma/punto (minuto)
        # o ←/→ sobre la fila MINUTO del panel de práctica.
        self._scrub_hold_key: int | None = None
        self._scrub_hold_timer = 0.0
        self._minute_hold_dir = 0
        self._minute_hold_timer = 0.0
        self._menu_hold_dir = 0
        self._menu_hold_timer = 0.0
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
        self.sound.play_music(self.song_path)
        print("[juego] controles: flechas/WASD, Z/ESPACIO, SHIFT, X, P, O, Q, M, F, F11")
        print("[juego] ENTER en el título abre la lista de niveles; P abre práctica")
        print("[juego] TAB depuración: 1/2 ±1 beat, 3/4 ±5 s (mantén), L reanudar")
        print("[juego] práctica: 1/2/3 fase, coma/punto ±10 s, I invulnerable")

    # ------------------------------------------------------------------
    # Persistencia y partida
    # ------------------------------------------------------------------
    @staticmethod
    def _load_bests() -> dict[str, int]:
        """Récord por canción. La clave es el nombre del archivo."""
        bests: dict[str, int] = {}
        try:
            with open(BEST_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            bests = {str(k): int(v) for k, v in data.items()}
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        # Migración: versiones anteriores guardaban un único récord global.
        try:
            with open(BEST_PATH_LEGACY, "r", encoding="utf-8") as fh:
                legacy = int(fh.read().strip())
        except (OSError, ValueError):
            return bests
        key = os.path.basename(DEFAULT_MUSIC)
        if legacy > bests.get(key, 0):
            bests[key] = legacy
            Game._save_bests(bests)
        return bests

    @staticmethod
    def _save_bests(bests: dict[str, int]) -> None:
        try:
            with open(BEST_PATH, "w", encoding="utf-8") as fh:
                json.dump(bests, fh, indent=2, ensure_ascii=False)
        except OSError:
            pass

    def best_for(self, path: str) -> int:
        return self.best_scores.get(os.path.basename(path), 0)

    def _set_current_best(self) -> None:
        self.best = self.best_for(self.song_path)

    # ------------------------------------------------------------------
    # Ajustes (volumen, FPS y pantalla)
    # ------------------------------------------------------------------
    @staticmethod
    def _load_settings() -> dict:
        settings = dict(DEFAULT_SETTINGS)
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                settings.update({k: v for k, v in loaded.items() if k in DEFAULT_SETTINGS})
        except (OSError, ValueError, TypeError):
            pass
        settings["music_volume"] = min(1.0, max(0.0, float(settings["music_volume"])))
        settings["sfx_volume"] = min(1.0, max(0.0, float(settings["sfx_volume"])))
        settings["fps"] = min(FPS_OPTIONS, key=lambda f: abs(f - int(settings["fps"])))
        settings["fullscreen"] = bool(settings["fullscreen"])
        settings["audio_offset_ms"] = min(150, max(-150, int(settings["audio_offset_ms"])))
        return settings

    def _save_settings(self) -> None:
        try:
            with open(SETTINGS_PATH, "w", encoding="utf-8") as fh:
                json.dump(self.settings, fh, indent=2)
        except OSError:
            pass

    @staticmethod
    def _desktop_size() -> tuple[int, int]:
        try:
            sizes = pygame.display.get_desktop_sizes()
            if sizes:
                return tuple(sizes[0])
        except Exception:
            pass
        modes = pygame.display.list_modes()
        if isinstance(modes, list) and modes:
            return tuple(max(modes))
        return WIDTH, HEIGHT

    def set_display_mode(self, fullscreen: bool) -> None:
        """Pantalla completa a la resolución nativa, o ventana 4:3."""
        try:
            dw, dh = self._desktop_size()
            if fullscreen:
                size, flags = (dw, dh), pygame.FULLSCREEN
            else:
                scale = min(1.0, (dw - 80) / WIDTH, (dh - 120) / HEIGHT)
                size = (max(640, int(WIDTH * scale)), max(480, int(HEIGHT * scale)))
                flags = 0
            self.screen = pygame.display.set_mode(size, flags)
            self.fullscreen = fullscreen
            self.settings["fullscreen"] = fullscreen
            self._save_settings()
        except Exception as exc:
            print(f"[pantalla] No se pudo cambiar el modo: {exc}")

    def _window_to_frame(self, pos: tuple[int, int]) -> tuple[float, float]:
        """Traduce un clic de la ventana a las coordenadas lógicas 1200x900."""
        sw, sh = self.screen.get_size()
        scale = min(sw / WIDTH, sh / HEIGHT)
        if scale <= 0:
            return (0.0, 0.0)
        ox = (sw - WIDTH * scale) / 2
        oy = (sh - HEIGHT * scale) / 2
        return ((pos[0] - ox) / scale, (pos[1] - oy) / scale)

    def open_options(self, return_state: int) -> None:
        self.options_return = return_state
        self.options_index = 0
        self.state = OPTIONS

    def close_options(self) -> None:
        self.state = self.options_return

    def adjust_option(self, direction: int) -> None:
        key = OPTION_KEYS[self.options_index]
        if key in ("music_volume", "sfx_volume"):
            current = self.settings[key]
            value = round(min(1.0, max(0.0, current + direction * 0.05)), 2)
            self.settings[key] = value
            if key == "music_volume":
                self.sound.set_music_volume(value)
            else:
                self.sound.set_sfx_volume(value)
        elif key == "fps":
            index = FPS_OPTIONS.index(self.settings["fps"])
            self.settings["fps"] = FPS_OPTIONS[(index + direction) % len(FPS_OPTIONS)]
            self.target_fps = self.settings["fps"]
        elif key == "audio_offset_ms":
            value = self.settings["audio_offset_ms"] + direction * 10
            value = max(-150, min(150, value))
            self.settings["audio_offset_ms"] = value
            self.conductor.set_audio_offset(value / 1000.0)
        else:
            self.set_display_mode(not self.settings["fullscreen"])
        self._save_settings()

    # ------------------------------------------------------------------
    # Modo práctica
    # ------------------------------------------------------------------
    def _duration(self) -> float:
        return max(0.0, float(self.analysis.duration))

    def open_practice_menu(self, return_state: int) -> None:
        """Abre el panel de práctica desde el título o desde la pausa.

        Si se entra desde la pausa, los valores iniciales son la fase y el
        minuto que se están jugando. Desde el título se empieza en 0.
        """
        self.practice_return = return_state
        self.practice_menu_index = 0
        self._menu_hold_dir = 0
        self._scrub_hold_key = None
        self._minute_hold_dir = 0
        if return_state == PAUSED and self.conductor is not None:
            self.practice_time = self.conductor.state.time % max(self._duration(), 0.001)
            self.practice_phase = self.enemy.phase if self.enemy is not None else 1
            self.practice_invulnerable = (
                bool(self.player.invulnerable) if self.player is not None else True)
        elif not self.practice_mode:
            self.practice_time = 0.0
            self.practice_phase = 1
            self.practice_invulnerable = True
        self.state = PRACTICE_MENU

    def close_practice_menu(self) -> None:
        # La música la gestiona cada pantalla: en pausa sigue detenida y en el
        # título/lista sigue sonando, igual que al abrir/cerrar opciones.
        self._menu_hold_dir = 0
        self.state = self.practice_return

    def _begin_menu_hold(self, direction: int) -> None:
        """Activa la repetición de ←/→ solo en la fila MINUTO del panel."""
        if PRACTICE_ROWS[self.practice_menu_index] == "time":
            self._menu_hold_dir = direction
            self._menu_hold_timer = 0.35
        else:
            self._menu_hold_dir = 0

    def adjust_practice_option(self, direction: int) -> None:
        row = PRACTICE_ROWS[self.practice_menu_index]
        duration = self._duration()
        if row == "phase":
            self.practice_phase = max(1, min(3, self.practice_phase + direction))
        elif row == "time":
            step = 10.0 * direction
            self.practice_time = max(0.0, min(max(duration - 1.0, 0.0),
                                               self.practice_time + step))
        elif row == "invulnerable":
            self.practice_invulnerable = not self.practice_invulnerable

    def activate_practice_option(self) -> None:
        row = PRACTICE_ROWS[self.practice_menu_index]
        if row == "start":
            self.start_practice()
        elif row == "back":
            self.close_practice_menu()

    def start_practice(self) -> None:
        """Inicia una sesión de práctica sin tocar récords ni puntuación."""
        self._menu_hold_dir = 0
        self._scrub_hold_key = None
        self._minute_hold_dir = 0
        if not self.level_paths:
            self.new_run()
            return
        # Si se eligió otro nivel en el carrusel, se carga antes de empezar.
        path = self.level_paths[self.level_index]
        if path != self.song_path:
            self._show_loading()
            try:
                analysis = get_analysis(path)
            except Exception as exc:
                print(f"[práctica] No se pudo analizar {path}: {exc}")
                return
            self.analysis = analysis
            self.conductor = Conductor(analysis)
            self.conductor.set_audio_offset(self.settings["audio_offset_ms"] / 1000.0)
            self.song_path = path
            self.song_title = song_title(path)
            self._set_current_best()

        self.practice_mode = True
        start_time = max(0.0, min(self._duration() - 0.5, self.practice_time))
        self.sound.stop_music()
        self.new_run(start_state=PLAYING, start_time=start_time)
        if self.player is not None:
            self.player.invulnerable = self.practice_invulnerable
        self.apply_practice_phase(self.practice_phase)

    def exit_practice(self) -> None:
        self.practice_mode = False
        if self.player is not None:
            self.player.invulnerable = False

    def apply_practice_phase(self, phase: int) -> None:
        if self.enemy is None:
            return
        self.enemy.set_phase(phase)
        self.practice_phase = self.enemy.phase

    def toggle_invulnerable(self) -> None:
        self.practice_invulnerable = not self.practice_invulnerable
        if self.player is not None:
            self.player.invulnerable = self.practice_invulnerable

    def seek_practice(self, seconds: float) -> None:
        """Salta a un minuto concreto y reanuda la música desde ahí."""
        if not self.practice_mode:
            return
        target = max(0.0, min(self._duration() - 0.5, float(seconds)))
        self.conductor.seek(target)
        self.resume_scrub()
        self.practice_time = target
        if self.enemy is not None:
            self.enemy.clear_bullets()
            self.enemy._last_beat = -1

    def _nudge_practice(self, delta: float) -> None:
        """Desplaza el minuto sin recargar la pista (auto-repetición de , .).

        La música se detiene durante el desplazamiento y se reanuda al soltar
        la tecla; así mantener pulsado no recarga el archivo en cada paso.
        """
        if not self.practice_mode:
            return
        target = max(0.0, min(self._duration() - 0.5,
                              self.practice_time + delta))
        self.conductor.seek(target)
        self.sound.stop_music()
        self.practice_time = target
        if self.enemy is not None:
            self.enemy.clear_bullets()
            self.enemy._last_beat = -1

    def _award(self, points: int) -> None:
        """Suma puntos solo si la partida es normal (práctica no puntúa)."""
        if not self.practice_mode:
            self.score += points

    def return_to_menu(self) -> None:
        self.exit_practice()
        self.sound.pause_music(False)
        self.new_run(start_state=TITLE)
        self.sound.play_music(self.song_path)

    def return_to_levels(self) -> None:
        self.exit_practice()
        self.sound.pause_music(False)
        self.new_run(start_state=LEVEL_SELECT)
        self.sound.play_music(self.song_path)

    def refresh_levels(self) -> None:
        """Vuelve a leer assets/songs sin perder la canción seleccionada."""
        current = self.song_path
        paths = discover_songs()
        if not paths and os.path.isfile(DEFAULT_MUSIC):
            paths = [DEFAULT_MUSIC]
        self.level_paths = paths
        if current in paths:
            self.level_index = paths.index(current)
        elif paths:
            self.level_index = min(self.level_index, len(paths) - 1)
        else:
            self.level_index = 0

    def open_level_select(self) -> None:
        self.refresh_levels()
        if not self.level_paths:
            self.new_run()
            return
        self.state = LEVEL_SELECT
        self.sound.pause_music(False)

    def change_level(self, direction: int) -> None:
        if self.level_paths:
            self.level_index = ((self.level_index + direction)
                                % len(self.level_paths))

    def change_difficulty(self, direction: int) -> None:
        self.difficulty_index = ((self.difficulty_index + direction)
                                 % len(DIFFICULTY_ORDER))

    def open_songs_dir(self) -> None:
        open_songs_folder()
        self.refresh_levels()

    def _show_loading(self, message: str = "Analizando la música…") -> None:
        self.screen.fill(BG)
        text(self.screen, message, self.screen.get_width() // 2,
             self.screen.get_height() // 2, 28, WHITE, "center")
        pygame.display.flip()

    def start_selected_level(self) -> None:
        if not self.level_paths:
            self.new_run()
            return
        path = self.level_paths[self.level_index]
        if path != self.song_path:
            self._show_loading()
            try:
                analysis = get_analysis(path)
            except Exception as exc:
                print(f"[canciones] No se pudo analizar {path}: {exc}")
                return
            self.analysis = analysis
            self.conductor = Conductor(analysis)
            self.conductor.set_audio_offset(self.settings["audio_offset_ms"] / 1000.0)
            self.song_path = path
            self.song_title = song_title(path)
            self._set_current_best()
        self.sound.stop_music()
        self.exit_practice()
        self.new_run(start_state=PLAYING)

    # ------------------------------------------------------------------
    # Scrubber de depuración (TAB / F3)
    # ------------------------------------------------------------------
    def scrub(self, delta: float) -> None:
        """Salta en la canción y limpia las balas para ver solo el nuevo patrón."""
        if self.state == PAUSED:
            self.state = PLAYING
        was_scrubbing = self.conductor.scrubbing
        self.conductor.scrub(delta)
        # Detenemos la pista una sola vez al entrar en scrub. Repetir
        # stop_music() en cada repetición automática sería innecesario.
        if not was_scrubbing:
            self.sound.stop_music()
        if self.enemy is not None:
            self.enemy.clear_bullets()
            self.enemy._last_beat = -1

    def resume_scrub(self) -> None:
        """Vuelve a sincronizar el reloj musical con la reproducción."""
        position = self.conductor.resume()
        # La música arranca en ``position``, pero get_pos() empieza en 0:
        # el offset mantiene el tiempo musical en el minuto correcto.
        self.conductor.set_start_offset(position)
        self.sound.play_music(self.song_path, start=position)

    def restart_run(self) -> None:
        """Reinicia respetando el minuto/fase si estamos en práctica."""
        if self.practice_mode:
            self.sound.stop_music()
            self.new_run(start_state=PLAYING, start_time=self.practice_time)
            self.apply_practice_phase(self.practice_phase)
        else:
            self.new_run()

    @property
    def difficulty_name(self) -> str:
        return DIFFICULTY_ORDER[self.difficulty_index]

    def new_run(self, start_state: int = PLAYING, start_time: float = 0.0) -> None:
        cfg = DIFFICULTIES[self.difficulty_name]
        self.particles.clear()
        self.conductor.reset()
        self.player = Player(WIDTH // 2, HEIGHT - 100, 30, cfg["player_speed"],
                             WIDTH, HEIGHT, self.sound, lives=cfg["lives"],
                             graze_radius=cfg["graze_radius"],
                             particles=self.particles,
                             homing=(self.difficulty_name == "FÁCIL"))
        self.enemy = Enemy(WIDTH // 2 - 55, 50, *self._boss_size(), cfg["boss_hp"],
                           self.sound, self.player, conductor=self.conductor,
                           particles=self.particles, screen_width=WIDTH,
                           bullet_speed_mult=cfg["bullet_speed"],
                           density_mult=cfg["density"],
                           max_tier=cfg["tier_cap"],
                           homing_cap=cfg["homing_cap"],
                           pattern_budget=cfg["pattern_budget"])
        self.score = 0
        self.combo = 1.0
        self.combo_timer = 0.0
        self.run_time = 0.0
        self.hits_taken = 0
        self.max_combo = 1.0
        self.new_best = False
        self.death_timer = 0.0
        self.shake = 0.0
        self.flash = 0.0
        self.state = start_state
        if self.practice_mode:
            self.player.invulnerable = self.practice_invulnerable
        if start_state == PLAYING:
            # Primero se reinicia la canción y después el reloj musical.
            start_time = max(0.0, min(self._duration() - 0.5, float(start_time)))
            self.conductor.reset()
            self.conductor.set_start_offset(start_time)
            self.sound.play_music(self.song_path, start=start_time)

    @staticmethod
    def _boss_size():
        from config import BOSS_SIZE
        return BOSS_SIZE

    def finish_run(self, victory: bool) -> None:
        if victory:
            if not self.practice_mode:
                self._award(20_000 + self.player.lives * 5_000)
            self.state = VICTORY
        else:
            self.state = GAME_OVER
        # La práctica no compite con los récords normales.
        self.new_best = (not self.practice_mode and self.score > self.best)
        if self.new_best:
            self.best = self.score
            self.best_scores[os.path.basename(self.song_path)] = self.score
            self._save_bests(self.best_scores)

    # ------------------------------------------------------------------
    # Eventos
    # ------------------------------------------------------------------
    def _scrub_spec(self, key: int) -> tuple[bool, float]:
        """Devuelve (hacia_atrás, segundos) para una tecla de scrub."""
        if key in (pygame.K_1, pygame.K_2, pygame.K_COMMA, pygame.K_PERIOD):
            step = 60.0 / max(self.analysis.bpm, 1.0)
        else:
            step = 5.0
        backwards = key in (pygame.K_1, pygame.K_3, pygame.K_COMMA)
        return backwards, step

    def _begin_scrub_hold(self, key: int) -> None:
        backwards, step = self._scrub_spec(key)
        self.scrub(-step if backwards else step)
        self._scrub_hold_key = key
        self._scrub_hold_timer = 0.35

    def _update_holds(self, dt: float) -> None:
        """Auto-repetición al mantener scrub, minuto o ←/→ en el panel."""
        keys = pygame.key.get_pressed()

        # En el panel de práctica solo se repite la fila MINUTO. La fase usa
        # pulsaciones sueltas para que no parpadee entre 1 y 3.
        if self.state == PRACTICE_MENU:
            self._scrub_hold_key = None
            self._minute_hold_dir = 0
            if self._menu_hold_dir:
                if PRACTICE_ROWS[self.practice_menu_index] != "time":
                    self._menu_hold_dir = 0
                else:
                    hold_key = (pygame.K_RIGHT if self._menu_hold_dir > 0
                                else pygame.K_LEFT)
                    if not keys[hold_key]:
                        self._menu_hold_dir = 0
                    else:
                        self._menu_hold_timer -= dt
                        if self._menu_hold_timer <= 0.0:
                            self._menu_hold_timer += 0.13
                            self.adjust_practice_option(self._menu_hold_dir)
            return
        self._menu_hold_dir = 0

        if self.state not in (PLAYING, PAUSED):
            self._scrub_hold_key = None
            self._minute_hold_dir = 0
            return

        if self._scrub_hold_key is not None:
            if not keys[self._scrub_hold_key]:
                self._scrub_hold_key = None
            else:
                self._scrub_hold_timer -= dt
                if self._scrub_hold_timer <= 0.0:
                    self._scrub_hold_timer += 0.075
                    backwards, step = self._scrub_spec(self._scrub_hold_key)
                    self.scrub(-step if backwards else step)

        if self._minute_hold_dir and self.practice_mode:
            hold_key = (pygame.K_PERIOD if self._minute_hold_dir > 0
                        else pygame.K_COMMA)
            if not keys[hold_key]:
                self._minute_hold_dir = 0
                if self.conductor.scrubbing:
                    # Soltar la tecla reanuda la música en el punto elegido.
                    self.resume_scrub()
            else:
                self._minute_hold_timer -= dt
                if self._minute_hold_timer <= 0.0:
                    self._minute_hold_timer += 0.14
                    self._nudge_practice(10.0 * self._minute_hold_dir)
        else:
            self._minute_hold_dir = 0

    def handle_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.state == LEVEL_SELECT:
                    point = self._window_to_frame(event.pos)
                    if folder_button_rect(self.frame).collidepoint(point):
                        self.open_songs_dir()
                    else:
                        left, right = level_arrow_rects(self.frame)
                        if left.collidepoint(point):
                            self.change_level(-1)
                        elif right.collidepoint(point):
                            self.change_level(1)
                continue
            if event.type != pygame.KEYDOWN:
                continue
            key = event.key

            # Teclas globales. TAB (o F/F3) abre depuración; F11, pantalla completa.
            if key in (pygame.K_TAB, pygame.K_F3, pygame.K_f):
                self.debug = not self.debug
                if not self.debug:
                    self._scrub_hold_key = None
            if key == pygame.K_m:
                self.sound.toggle_mute()
            if key == pygame.K_F11:
                self.set_display_mode(not self.fullscreen)

            # Práctica: fase, minuto e invulnerabilidad en plena partida.
            if self.practice_mode and self.state in (PLAYING, PAUSED):
                if key == pygame.K_i:
                    self.toggle_invulnerable()
                    continue
                if key in (pygame.K_COMMA, pygame.K_PERIOD):
                    direction = 1 if key == pygame.K_PERIOD else -1
                    self.seek_practice(self.conductor.state.time + 10.0 * direction)
                    self._minute_hold_dir = direction
                    self._minute_hold_timer = 0.35
                    continue
                if not self.debug and key in (pygame.K_1, pygame.K_2, pygame.K_3):
                    phase = {pygame.K_1: 1, pygame.K_2: 2, pygame.K_3: 3}[key]
                    self.apply_practice_phase(phase)
                    continue

            # Scrubber: 1/2 = ±1 beat, 3/4 = ±5 s; coma/punto son alias de
            # un beat (salvo en práctica, donde ya se usan para ±10 s).
            if self.debug and self.state in (PLAYING, PAUSED):
                if key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4,
                           pygame.K_COMMA, pygame.K_PERIOD):
                    self._begin_scrub_hold(key)
                    continue
                if key in (pygame.K_l, pygame.K_0) and self.conductor.scrubbing:
                    self.resume_scrub()
                    continue

            # Teledirigido: solo en FÁCIL y con C.
            if (key == pygame.K_c and self.difficulty_name == "FÁCIL"
                    and self.state in (PLAYING, PAUSED) and self.player is not None):
                self.player.homing = not self.player.homing
                continue

            if self.state == OPTIONS:
                if key == pygame.K_UP:
                    self.options_index = (self.options_index - 1) % len(OPTION_KEYS)
                elif key == pygame.K_DOWN:
                    self.options_index = (self.options_index + 1) % len(OPTION_KEYS)
                elif key == pygame.K_LEFT:
                    self.adjust_option(-1)
                elif key == pygame.K_RIGHT:
                    self.adjust_option(1)
                elif key in (pygame.K_RETURN, pygame.K_ESCAPE, pygame.K_SPACE):
                    self.close_options()

            elif self.state == PRACTICE_MENU:
                if key == pygame.K_UP:
                    self.practice_menu_index = ((self.practice_menu_index - 1)
                                                % len(PRACTICE_ROWS))
                    self._menu_hold_dir = 0
                elif key == pygame.K_DOWN:
                    self.practice_menu_index = ((self.practice_menu_index + 1)
                                                % len(PRACTICE_ROWS))
                    self._menu_hold_dir = 0
                elif key == pygame.K_LEFT:
                    self.adjust_practice_option(-1)
                    self._begin_menu_hold(-1)
                elif key == pygame.K_RIGHT:
                    self.adjust_practice_option(1)
                    self._begin_menu_hold(1)
                elif key in (pygame.K_RETURN, pygame.K_SPACE):
                    self._menu_hold_dir = 0
                    self.activate_practice_option()
                elif key == pygame.K_ESCAPE:
                    self._menu_hold_dir = 0
                    self.close_practice_menu()

            elif self.state == TITLE:
                if key == pygame.K_LEFT:
                    self.difficulty_index = (self.difficulty_index - 1) % len(DIFFICULTY_ORDER)
                elif key == pygame.K_RIGHT:
                    self.difficulty_index = (self.difficulty_index + 1) % len(DIFFICULTY_ORDER)
                elif key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_z):
                    self.open_level_select()
                elif key == pygame.K_p:
                    self.open_practice_menu(TITLE)
                elif key == pygame.K_o:
                    self.open_options(TITLE)
                elif key == pygame.K_ESCAPE:
                    self.running = False  # salir del juego desde el menú

            elif self.state == LEVEL_SELECT:
                if key in (pygame.K_LEFT, pygame.K_a):
                    self.change_level(-1)
                elif key in (pygame.K_RIGHT, pygame.K_d):
                    self.change_level(1)
                elif key in (pygame.K_UP, pygame.K_w):
                    self.change_difficulty(-1)
                elif key in (pygame.K_DOWN, pygame.K_s):
                    self.change_difficulty(1)
                elif key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_z):
                    self.start_selected_level()
                elif key == pygame.K_p:
                    self.open_practice_menu(LEVEL_SELECT)
                elif key == pygame.K_o:
                    self.open_options(LEVEL_SELECT)
                elif key == pygame.K_r:
                    self.refresh_levels()
                elif key == pygame.K_ESCAPE:
                    self.state = TITLE

            elif self.state == PLAYING:
                if key in (pygame.K_p, pygame.K_ESCAPE):
                    self.state = PAUSED
                    self.sound.pause_music(True)
                elif key == pygame.K_o:
                    # Las opciones también se pueden abrir en plena partida.
                    self.state = PAUSED
                    self.sound.pause_music(True)
                    self.open_options(PAUSED)

            elif self.state == PAUSED:
                if key in (pygame.K_ESCAPE, pygame.K_RETURN):
                    self.state = PLAYING
                    self.sound.pause_music(False)
                elif key == pygame.K_p:
                    self.open_practice_menu(PAUSED)
                elif key == pygame.K_r:
                    self.restart_run()
                elif key == pygame.K_o:
                    self.open_options(PAUSED)
                elif key == pygame.K_q:
                    self.return_to_menu()

            elif self.state in (GAME_OVER, VICTORY):
                if key in (pygame.K_r, pygame.K_RETURN, pygame.K_SPACE):
                    self.restart_run()
                elif key == pygame.K_ESCAPE:
                    self.return_to_levels()

    # ------------------------------------------------------------------
    # Actualización
    # ------------------------------------------------------------------
    def update(self, dt: float) -> None:
        self.elapsed += dt
        self.shake = max(0.0, self.shake - dt * 34)
        self.flash = max(0.0, self.flash - dt * 2.2)
        self._update_holds(dt)

        for star in self.stars:
            star["y"] += star["speed"] * (1 + self.conductor.state.intensity * 1.8) * dt
            if star["y"] > HEIGHT:
                star["y"] = -4
                star["x"] = random.uniform(0, WIDTH)

        # El conductor corre también en el menú: el fondo late con la canción.
        music = self.conductor.update(dt)

        if self.practice_mode and self.state != PRACTICE_MENU:
            # Mantener sincronizados los valores que ofrece el menú de pausa,
            # salvo mientras el panel de práctica los está editando.
            self.practice_time = music.time % max(music.duration, 0.001)
            if self.player is not None:
                self.player.invulnerable = self.practice_invulnerable
            if self.enemy is not None:
                self.practice_phase = self.enemy.phase

        if self.state != PLAYING:
            self.particles.update(dt)
            if self.state == VICTORY or self.state == GAME_OVER:
                self.death_timer = max(0.0, self.death_timer - dt)
            return

        self.run_time += dt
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
                    self._award(int(14 * self.combo))
                    self.combo = min(4.0, self.combo + 0.018)
                    self.max_combo = max(self.max_combo, self.combo)
                    self.combo_timer = 1.8
                    self.particles.burst(bullet.x, bullet.y, (255, 220, 90), 4, 110, 0.35, 3)
                    self.sound.play("enemy_hit")

        if enemy.phase != prev_phase:
            self._award(int(5_000 * self.combo))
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
                    self.hits_taken += 1
                    self.particles.burst(bullet.x, bullet.y, MAGENTA, 28, 220, 0.8, 5)
                    self.sound.play("player_hit")
                    self.shake = 18
                    self.flash = 0.6
                    self.combo = 1.0
            elif not bullet.grazed and distance < graze_radius + bullet.radius:
                bullet.grazed = True
                player.add_graze()
                self._award(70)
                if self.particles is not None:
                    self.particles.burst(player.centerx, player.centery, (255, 255, 255),
                                         2, 45, 0.25, 2, glow=False)

        player.bullets = [b for b in player.bullets if not b.dead]
        enemy.bullets = [b for b in enemy.bullets if not b.dead]

    def use_bomb(self) -> None:
        cleared = self.enemy.clear_bullets()
        dealt = self.enemy.take_damage(BOMB_DAMAGE) if BOMB_DAMAGE > 0 else 0
        self._award(cleared * 8 + int(dealt * 12))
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

        if self.player is not None and self.state in (PLAYING, PAUSED,
                                                       GAME_OVER, VICTORY):
            self.enemy.draw(self.world, music)
            self.player.draw(self.world)
            self.particles.draw(self.world)

        dx = dy = 0
        if self.shake > 0:
            dx = random.uniform(-self.shake, self.shake)
            dy = random.uniform(-self.shake, self.shake)
        self.frame.blit(self.world, (dx, dy))

        if self.flash > 0:
            alpha = int(min(150, self.flash * 150))
            veil = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            veil.fill((255, 255, 255, alpha))
            self.frame.blit(veil, (0, 0))

        if self.state == TITLE:
            draw_title(self.frame, self.difficulty_name, self.best, self.elapsed)
        elif self.state == LEVEL_SELECT:
            selected_best = (self.best_for(self.level_paths[self.level_index])
                             if self.level_paths else 0)
            draw_level_select(
                self.frame,
                [song_title(path) for path in self.level_paths],
                self.level_index,
                self.difficulty_name,
                selected_best,
                self.elapsed,
            )
        elif self.state == OPTIONS:
            draw_options(self.frame, self.settings, self.options_index, self.sound.muted)
        elif self.state == PRACTICE_MENU:
            draw_practice_menu(
                self.frame,
                song=self.song_title,
                phase=self.practice_phase,
                time=self.practice_time,
                duration=self._duration(),
                invulnerable=self.practice_invulnerable,
                index=self.practice_menu_index,
                difficulty=self.difficulty_name,
            )
        else:
            draw_hud(self.frame, score=self.score, combo=self.combo,
                     lives=self.player.lives, max_lives=self.player.max_lives,
                     graze=self.player.graze,
                     bomb_ready=self.player.bomb_cooldown <= 0,
                     boss=self.enemy, music=music, difficulty=self.difficulty_name,
                     debug=self.debug, fps=fps, practice=self.practice_mode,
                     invulnerable=self.player.invulnerable,
                     homing=(self.player.homing if self.difficulty_name == "FÁCIL" else None))
            if (self.practice_mode and self.state in (PLAYING, PAUSED)
                    and not self.debug):
                draw_practice_overlay(self.frame, music=music,
                                      phase=self.enemy.phase,
                                      invulnerable=self.player.invulnerable)
            if self.state == PAUSED:
                draw_pause(self.frame, practice=self.practice_mode)
            elif self.state in (GAME_OVER, VICTORY):
                damage = max(0, self.enemy.max_health - max(0, self.enemy.health))
                draw_results(
                    self.frame,
                    victory=self.state == VICTORY,
                    song=self.song_title,
                    difficulty=self.difficulty_name,
                    score=self.score,
                    best=self.best,
                    new_best=self.new_best,
                    run_time=self.run_time,
                    graze=self.player.graze,
                    hits=self.hits_taken,
                    max_combo=self.max_combo,
                    phases=self.enemy.phase,
                    damage=damage,
                    boss_max_hp=self.enemy.max_health,
                    practice=self.practice_mode,
                )
            if self.debug:
                draw_scrubber(self.frame, music, self.conductor.scrubbing)

        # Escalado con barras negras: el juego siempre es 1200x900 por dentro,
        # pero se adapta a cualquier resolución sin deformarse.
        sw, sh = self.screen.get_size()
        if (sw, sh) != (WIDTH, HEIGHT):
            scale = min(sw / WIDTH, sh / HEIGHT)
            size = (int(WIDTH * scale), int(HEIGHT * scale))
            scaled = pygame.transform.smoothscale(self.frame, size)
            self.screen.fill((0, 0, 0))
            self.screen.blit(scaled, ((sw - size[0]) // 2, (sh - size[1]) // 2))
        else:
            self.screen.blit(self.frame, (0, 0))
        pygame.display.flip()

    def run(self) -> None:
        while self.running:
            dt = min(self.clock.tick(self.target_fps) / 1000.0, MAX_DT)
            self.handle_events()
            self.update(dt)
            self.draw(int(self.clock.get_fps()))
        pygame.quit()


def main() -> None:
    Game().run()


if __name__ == "__main__":
    main()

"""Gestor de sonido tolerante a fallos.

El original asumía que los cinco archivos de sonido existían y que el mixer
estaba disponible: bastaba un archivo movido para que el juego no arrancara.
Ahora cada sonido tiene un sustituto silencioso y las reproducciones se
limitan para no saturar el mixer cuando hay cientos de balas.
"""

from __future__ import annotations

import os
import time

import pygame

from config import SOUND_FILES, SOUNDS_DIR

VOLUMES = {
    "player_shot": 0.10,
    "enemy_shot": 0.10,
    "enemy_hit": 0.08,
    "player_hit": 0.28,
    "phase": 0.22,
    "bomb": 0.30,
}

MIN_GAP = {
    "player_shot": 0.045,
    "enemy_shot": 0.070,
    "enemy_hit": 0.030,
    "player_hit": 0.20,
    "phase": 0.30,
    "bomb": 0.30,
}


class SoundManager:
    def __init__(self, music_path: str | None = None):
        self.enabled = False
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            self.enabled = True
        except Exception as exc:
            print(f"[sonido] Mixer no disponible: {exc}. El juego seguirá sin audio.")

        self.sounds: dict[str, pygame.mixer.Sound | None] = {}
        self._last_played: dict[str, float] = {}
        self._silent = self._make_silent_sound() if self.enabled else None

        for name, filename in SOUND_FILES.items():
            path = os.path.join(SOUNDS_DIR, filename)
            try:
                sound = pygame.mixer.Sound(path) if self.enabled else None
                if sound is not None:
                    sound.set_volume(VOLUMES.get(name, 0.15))
                self.sounds[name] = sound
            except Exception as exc:
                print(f"[sonido] No se pudo cargar {filename}: {exc}")
                self.sounds[name] = self._silent

        self.music_path = music_path
        self.music_volume = 0.22
        self.sfx_volume = 1.0
        self.base_volumes = dict(VOLUMES)
        self.muted = False
        self.music_paused = False

    @staticmethod
    def _make_silent_sound():
        try:
            import numpy as np
            import pygame.sndarray
            return pygame.sndarray.make_sound(np.zeros((512, 2), dtype=np.int16))
        except Exception:
            return None

    def play(self, name: str) -> None:
        if not self.enabled:
            return
        now = time.perf_counter()
        if now - self._last_played.get(name, -1.0) < MIN_GAP.get(name, 0.05):
            return
        sound = self.sounds.get(name)
        if sound is not None:
            sound.play()
            self._last_played[name] = now

    def play_music(self, path: str | None = None, loops: int = -1,
                   start: float = 0.0) -> bool:
        path = path or self.music_path
        self.music_path = path
        if not self.enabled or not path or not os.path.isfile(path):
            print(f"[sonido] No se reproducirá música: {path}")
            return False
        try:
            pygame.mixer.music.load(path)
            self._apply_volumes()
            pygame.mixer.music.play(loops, max(0.0, float(start)))
            self.music_paused = False
            return True
        except Exception as exc:
            print(f"[sonido] No se pudo reproducir la música: {exc}")
            return False

    def stop_music(self) -> None:
        if self.enabled:
            pygame.mixer.music.stop()
            self.music_paused = False

    def pause_music(self, pause: bool) -> None:
        if not self.enabled:
            return
        # Solo se toca el mixer cuando cambia el estado: ``unpause`` sobre una
        # pista que nunca se pausó puede bloquear con algunos drivers.
        if pause:
            if not self.music_paused and pygame.mixer.music.get_busy():
                pygame.mixer.music.pause()
                self.music_paused = True
        elif self.music_paused:
            pygame.mixer.music.unpause()
            self.music_paused = False

    def set_music_volume(self, volume: float) -> None:
        self.music_volume = max(0.0, min(1.0, volume))
        self._apply_volumes()

    def set_sfx_volume(self, volume: float) -> None:
        """Volumen maestro de efectos: escala el nivel propio de cada sonido."""
        self.sfx_volume = max(0.0, min(1.0, volume))
        self._apply_volumes()

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        self._apply_volumes()
        return self.muted

    def _apply_volumes(self) -> None:
        if not self.enabled:
            return
        factor = 0.0 if self.muted else 1.0
        pygame.mixer.music.set_volume(self.music_volume * factor)
        for name, sound in self.sounds.items():
            if sound is not None:
                sound.set_volume(self.base_volumes.get(name, 0.15) * self.sfx_volume * factor)

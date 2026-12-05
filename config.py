"""Configuración central de Hell Tunes.

Todas las constantes compartidas viven aquí para no tener números mágicos
repetidos en los distintos módulos.
"""

from __future__ import annotations

import os
import sys

# ---------------------------------------------------------------------------
# Rutas
# ---------------------------------------------------------------------------
# En un ejecutable (PyInstaller) los recursos viajan dentro del paquete y
# pueden quedar en una carpeta de solo lectura. Los ajustes, récords y cachés
# se guardan aparte, en una carpeta escribible del usuario.
FROZEN = bool(getattr(sys, "frozen", False))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR) if FROZEN else BASE_DIR
ASSETS_DIR = os.path.join(RESOURCE_DIR, "assets")
SONGS_DIR = os.path.join(ASSETS_DIR, "songs")
SOUNDS_DIR = os.path.join(ASSETS_DIR, "sounds")
AUDIO_EXTENSIONS = (".mp3", ".ogg", ".wav", ".flac")


def _writable_dir() -> str:
    """Carpeta de datos del usuario; en desarrollo sigue siendo assets/."""
    override = os.environ.get("HELLTUNES_DATA_DIR")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    if not FROZEN:
        return ASSETS_DIR
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "HellTunes")


DATA_DIR = _writable_dir()
CACHE_DIR = (os.path.join(DATA_DIR, "cache")
             if os.path.abspath(DATA_DIR) != os.path.abspath(ASSETS_DIR)
             else "")
if DATA_DIR != ASSETS_DIR:
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        if CACHE_DIR:
            os.makedirs(CACHE_DIR, exist_ok=True)
    except OSError:
        pass

DEFAULT_MUSIC = os.path.join(SONGS_DIR, "Battle_Againts_A_True_Hero.mp3")
BOSS_IMAGE = os.path.join(ASSETS_DIR, "Boss.png")
SETTINGS_PATH = os.path.join(DATA_DIR, ".helltunes_settings.json")
BEST_PATH = os.path.join(DATA_DIR, ".helltunes_best.json")
BEST_PATH_LEGACY = os.path.join(DATA_DIR, ".helltunes_best.txt")

SOUND_FILES = {
    "player_shot": "mus_sfx_a_bullet.wav",
    "enemy_shot": "snd_spearappear.wav",
    "enemy_hit": "snd_mtt_hit.wav",
    "player_hit": "snd_hurt1.wav",
    "phase": "snd_spearappear.wav",
    "bomb": "snd_hurt1.wav",
}

# ---------------------------------------------------------------------------
# Pantalla
# ---------------------------------------------------------------------------
WIDTH = 1200
HEIGHT = 900
FPS = 60
FPS_OPTIONS = (30, 60, 120, 144)
MAX_DT = 1 / 30  # evita "tunelización" si el juego se congela un instante

# Opciones guardadas entre partidas.
DEFAULT_SETTINGS = {
    "music_volume": 0.22,
    "sfx_volume": 1.0,
    "fps": 60,
    "fullscreen": False,
    # Compensación de latencia de audio en milisegundos (-150..150).
    "audio_offset_ms": 0,
}

# ---------------------------------------------------------------------------
# Paleta (neón)
# ---------------------------------------------------------------------------
BG = (8, 6, 20)
GRID = (38, 26, 74)
WHITE = (238, 240, 255)
CYAN = (80, 240, 255)
MAGENTA = (255, 80, 210)
YELLOW = (255, 220, 90)
ORANGE = (255, 150, 60)
RED = (255, 70, 90)
GREEN = (110, 255, 170)
PURPLE = (150, 110, 255)

PHASE_COLORS = (CYAN, ORANGE, RED)

# ---------------------------------------------------------------------------
# Dificultad
# ---------------------------------------------------------------------------
DIFFICULTIES = {
    "FÁCIL": {
        "lives": 6,
        "boss_hp": 1000,
        "bullet_speed": 0.80,
        "density": 0.70,
        "graze_radius": 26,
        "player_speed": 330,
        # Techo musical: FÁCIL no desbloquea los patrones de tier 2/3.
        # Además reduce la cadencia a un patrón cada 2 beats en los picos.
        "tier_cap": 1,
        # Sin perseguidores enemigos: el homing queda para DIFÍCIL.
        "homing_cap": 0,
        # Presupuesto de patrones simultáneos: cuántos ataques pueden estar
        # vivos a la vez. Al llenarse, el jefe espera a que terminen.
        "pattern_budget": 2,
    },
    "NORMAL": {
        "lives": 4,
        "boss_hp": 700,
        "bullet_speed": 1.00,
        "density": 1.00,
        "graze_radius": 20,
        "player_speed": 350,
        # NORMAL llega a los patrones de tier 2, pero no al catálogo de tier 3
        # (tormenta, lluvia cruzada, látigo, cometas). DIFÍCIL conserva todo.
        "tier_cap": 2,
        # Los perseguidores se acumulan; este tope evita que llenen la pantalla.
        "homing_cap": 10,
        # Tres patrones vivos como máximo: picos legibles sin muro continuo.
        "pattern_budget": 3,
    },
    "DIFÍCIL": {
        "lives": 3,
        "boss_hp": 900,
        "bullet_speed": 1.18,
        "density": 1.35,
        "graze_radius": 16,
        "player_speed": 360,
        "tier_cap": 3,
        # Los perseguidores se acumulan; este tope evita que llenen la pantalla.
        "homing_cap": 22,
        # El clímax puede solapar hasta tres patrones, nunca más.
        "pattern_budget": 3,
    },
}
DIFFICULTY_ORDER = tuple(DIFFICULTIES)

# ---------------------------------------------------------------------------
# Jugador
# ---------------------------------------------------------------------------
PLAYER_HITBOX = 4.5          # hitbox real: mucho menor que el sprite
PLAYER_SHOOT_INTERVAL = 0.075
PLAYER_GRAZE_PER_POWER = 20  # roces necesarios para subir un nivel de disparo
PLAYER_INVULNERABLE = 2.5
BOMB_COOLDOWN = 9.0
BOMB_DAMAGE = 0  # la bomba solo despeja balas: no recorta la vida del jefe

# ---------------------------------------------------------------------------
# Jefe
# ---------------------------------------------------------------------------
BOSS_SIZE = (110, 84)
BOSS_PHASE_HP = (0.66, 0.33)  # umbrales de vida para fase 2 y 3
BOSS_TRANSITION = 1.6         # segundos de invulnerabilidad al cambiar de fase
# Ventana de respiro: en cada grupo de 8 compases, el último no lanza
# patrones nuevos (los que ya están vivos terminan). Solo en tier >= 2.
RECOVERY_EVERY_BARS = 8
RECOVERY_BAR = 7
# Salud objetivo del jefe por fase (0..1). Útil para saltos de práctica.
BOSS_PHASE_HEALTH_RATIO = (1.0, 0.66, 0.33)

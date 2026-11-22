"""Interfaz: HUD reactivo, menús y pantallas de fin de partida."""

from __future__ import annotations

import math
from functools import lru_cache

import pygame

from config import (CYAN, DIFFICULTY_ORDER, GREEN, MAGENTA, ORANGE, RED,
                    WHITE, YELLOW)


@lru_cache(maxsize=64)
def get_font(size: int, bold: bool = False) -> pygame.font.Font:
    for name in ("Consolas", "Lucida Console", "DejaVu Sans Mono"):
        try:
            return pygame.font.SysFont(name, size, bold=bold)
        except Exception:
            continue
    return pygame.font.Font(None, size)


def text(screen: pygame.Surface, value: str, x: float, y: float, size: int = 22,
         color=WHITE, align: str = "topleft", bold: bool = False) -> None:
    surf = get_font(size, bold).render(value, True, color)
    rect = surf.get_rect(**{align: (int(x), int(y))})
    screen.blit(surf, rect)


def panel(screen: pygame.Surface, title: str, lines: list[str], accent=CYAN) -> None:
    w, h = screen.get_size()
    overlay = pygame.Surface((w, h), pygame.SRCALPHA)
    overlay.fill((4, 3, 14, 205))
    screen.blit(overlay, (0, 0))

    box_w, box_h = min(760, w - 80), min(560, h - 80)
    box = pygame.Rect((w - box_w) // 2, (h - box_h) // 2, box_w, box_h)
    pygame.draw.rect(screen, (16, 12, 34), box, border_radius=14)
    pygame.draw.rect(screen, accent, box, 2, border_radius=14)
    pygame.draw.line(screen, accent, (box.left + 40, box.top + 82),
                     (box.right - 40, box.top + 82), 2)

    text(screen, title, w // 2, box.top + 38, 46, accent, "center", True)
    for i, line in enumerate(lines):
        size = 24 if i else 28
        color = WHITE if i else (200, 205, 235)
        text(screen, line, w // 2, box.top + 120 + i * 46, size, color, "center")


def draw_title(screen: pygame.Surface, difficulty: str, best: int, t: float) -> None:
    w, h = screen.get_size()
    pulse = 0.5 + 0.5 * math.sin(t * 3)
    text(screen, "HELL", w // 2 - 10, h // 2 - 250, 96, CYAN, "center", True)
    text(screen, "TUNES", w // 2 + 10, h // 2 - 160, 96, MAGENTA, "center", True)
    text(screen, "los ataques siguen la música", w // 2, h // 2 - 70, 24, WHITE, "center")

    arrow = "«" if difficulty == DIFFICULTY_ORDER[0] else "‹"
    text(screen, f"{arrow}   {difficulty}   ›", w // 2, h // 2 + 6,
         38, YELLOW, "center", True)
    text(screen, "← → cambia la dificultad", w // 2, h // 2 + 56, 18, (160, 160, 190), "center")

    text(screen, "ENTRAR / ESPACIO  —  empezar", w // 2, h // 2 + 126,
         28, tuple(int(c * (0.7 + 0.3 * pulse)) for c in GREEN), "center", True)
    text(screen, "Flechas / WASD: mover     Z / ESPACIO: disparar     SHIFT: concentrar     X: bomba",
         w // 2, h - 92, 19, WHITE, "center")
    text(screen, "P para pausar     M para silenciar     F3 para depurar",
         w // 2, h - 60, 17, (150, 150, 185), "center")
    if best:
        text(screen, f"MEJOR PUNTUACIÓN  {best:,}", w // 2, h - 28, 17, ORANGE, "center")


def draw_pause(screen: pygame.Surface) -> None:
    panel(screen, "PAUSA", ["Pulsa P o ESC para continuar", "R para reiniciar la partida"], CYAN)


def draw_game_over(screen: pygame.Surface, score: int, graze: int, best: int) -> None:
    panel(screen, "GAME OVER", [
        f"PUNTUACIÓN  {score:,}",
        f"ROCES (graze)  {graze}",
        f"MEJOR  {best:,}",
        "",
        "R o ENTER para volver a intentarlo",
    ], RED)


def draw_victory(screen: pygame.Surface, score: int, graze: int, best: int) -> None:
    panel(screen, "¡JEFE DERROTADO!", [
        "La música y tus reflejos estuvieron a la altura",
        f"PUNTUACIÓN FINAL  {score:,}",
        f"ROCES (graze)  {graze}",
        f"MEJOR  {best:,}",
        "",
        "R o ENTER para tocar otra vez",
    ], YELLOW)


def draw_hud(screen: pygame.Surface, *, score: int, combo: float, lives: int,
             max_lives: int, graze: int, bomb_ready: bool, boss, music,
             difficulty: str, debug: bool = False, fps: int = 0) -> None:
    w, h = screen.get_size()

    # Esquina superior izquierda.
    text(screen, f"{score:,}", 22, 16, 34, WHITE, "topleft", True)
    text(screen, "PUNTOS", 22, 54, 15, (150, 155, 190))
    text(screen, f"ROCES  {graze}", 22, 78, 18, CYAN)
    if combo > 1.0:
        text(screen, f"x{combo:.1f} COMBO", 22, 106, 20, YELLOW, "topleft", True)

    # Vidas y bomba.
    for i in range(max_lives):
        x, y = 26 + i * 26, h - 34
        color = GREEN if i < lives else (55, 60, 80)
        pygame.draw.polygon(screen, color, [(x, y - 10), (x + 9, y + 8), (x - 9, y + 8)])
    text(screen, "BOMBA LISTA" if bomb_ready else "BOMBA CARGANDO",
         max_lives * 26 + 46, h - 38, 17, GREEN if bomb_ready else (110, 110, 140))

    # Barra del jefe y estado musical.
    bar_w = min(560, w - 500)
    bx = (w - bar_w) // 2
    text(screen, f"JEFE  —  FASE {boss.phase}/3", w // 2, 16, 18, WHITE, "center", True)
    pygame.draw.rect(screen, (36, 20, 36), (bx, 42, bar_w, 12))
    fill = int(bar_w * boss.health / boss.max_health)
    pygame.draw.rect(screen, (255, 70, 110), (bx, 42, fill, 12))
    pygame.draw.rect(screen, WHITE, (bx - 1, 41, bar_w + 2, 14), 1)
    for i in range(1, 3):
        pygame.draw.line(screen, WHITE, (bx + bar_w * (0.66 if i == 1 else 0.33), 40),
                         (bx + bar_w * (0.66 if i == 1 else 0.33), 56), 2)

    text(screen, f"{music.section}   {music.bpm:.0f} BPM   {difficulty}",
         w // 2, 64, 16, (180, 185, 220), "center")
    text(screen, f"INTENSIDAD MUSICAL  {int(music.intensity * 100):3d}%",
         w // 2, 86, 15, ORANGE if music.tier >= 2 else CYAN, "center")

    # Medidor de intensidad y pulso del beat.
    segments = 16
    seg_w = 12
    total_w = segments * (seg_w + 3)
    sx = w - total_w - 24
    for i in range(segments):
        level = i / segments
        color = GREEN if level < 0.35 else YELLOW if level < 0.7 else RED
        active = music.intensity >= level
        pygame.draw.rect(screen, color if active else (45, 45, 65),
                         (sx + i * (seg_w + 3), 24, seg_w, 14))
    text(screen, "ENERGÍA", w - 24, 44, 14, (160, 160, 195), "topright")
    beat_radius = 9 + (1 - music.beat_phase) * 7
    beat_color = tuple(int(c * (0.45 + 0.55 * (1 - music.beat_phase))) for c in WHITE)
    pygame.draw.circle(screen, beat_color, (w - 34, 78), int(beat_radius), 2)

    # Progreso de la canción con marcas de compás.
    progress = (music.time % music.duration) / max(music.duration, 1)
    pygame.draw.rect(screen, (30, 30, 50), (0, h - 8, w, 8))
    pygame.draw.rect(screen, MAGENTA, (0, h - 8, int(w * progress), 8))
    for i in range(1, 4):
        pygame.draw.line(screen, WHITE, (w * i // 4, h - 9), (w * i // 4, h - 1), 1)

    if debug:
        text(screen, f"FPS {fps}   balas {len(boss.bullets)}   tier {music.tier}   "
             f"beat {music.beat_index}   energía {music.energy:.2f}",
             22, 128, 16, YELLOW)

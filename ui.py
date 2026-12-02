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
    if difficulty == "FÁCIL":
        text(screen, "C: disparo teledirigido ON/OFF (solo en FÁCIL)",
             w // 2, h // 2 + 88, 17, GREEN, "center")

    text(screen, "ENTRAR / ESPACIO  —  elegir nivel", w // 2, h // 2 + 126,
         28, tuple(int(c * (0.7 + 0.3 * pulse)) for c in GREEN), "center", True)
    text(screen, "P  —  modo práctica (elige fase y minuto)", w // 2,
         h // 2 + 166, 19, CYAN, "center", True)
    text(screen, "Flechas / WASD: mover     Z / ESPACIO: disparar     SHIFT: concentrar     X: bomba",
         w // 2, h - 92, 19, WHITE, "center")
    text(screen, "O: opciones     P: práctica     M: silenciar     F11: pantalla     TAB: depurar     ESC: salir",
         w // 2, h - 60, 17, (150, 150, 185), "center")
    if best:
        text(screen, f"MEJOR PUNTUACIÓN  {best:,}", w // 2, h - 28, 17, ORANGE, "center")


def folder_button_rect(screen: pygame.Surface) -> pygame.Rect:
    w, h = screen.get_size()
    return pygame.Rect(w // 2 - 140, h - 260, 280, 52)


def level_arrow_rects(screen: pygame.Surface) -> tuple[pygame.Rect, pygame.Rect]:
    w, _ = screen.get_size()
    return (pygame.Rect(70, 285, 80, 130),
            pygame.Rect(w - 150, 285, 80, 130))


def draw_level_select(screen: pygame.Surface, titles: list[str], index: int,
                      difficulty: str, best: int, t: float) -> None:
    """Carrusel de niveles: cada canción es un nivel generado por su análisis."""
    w, h = screen.get_size()
    overlay = pygame.Surface((w, h), pygame.SRCALPHA)
    overlay.fill((4, 3, 14, 95))
    screen.blit(overlay, (0, 0))

    text(screen, "NIVELES", w // 2, 76, 54, CYAN, "center", True)
    text(screen, "elige una canción y entra a jugar",
         w // 2, 132, 20, (180, 185, 220), "center")

    if not titles:
        text(screen, "No hay canciones en assets/songs.",
             w // 2, h // 2 - 20, 30, RED, "center", True)
        text(screen, "Agrega archivos MP3, OGG, WAV o FLAC y pulsa R.",
             w // 2, h // 2 + 24, 20, WHITE, "center")
    else:
        index = max(0, min(index, len(titles) - 1))
        accent = (CYAN, MAGENTA, ORANGE, GREEN)[index % 4]
        card = pygame.Rect((w - 700) // 2, 185, 700, 330)
        pygame.draw.rect(screen, (10, 8, 24),
                         card.move(0, 8), border_radius=18)
        pygame.draw.rect(screen, (16, 12, 34), card, border_radius=18)
        pygame.draw.rect(screen, accent, card, 3, border_radius=18)

        text(screen, f"NIVEL {index + 1:02d} / {len(titles):02d}",
             w // 2, card.top + 44, 18, (170, 175, 210), "center", True)
        title = titles[index]
        title_size = 42 if len(title) <= 24 else 34 if len(title) <= 38 else 28
        text(screen, title, w // 2, card.top + 104, title_size, WHITE, "center", True)
        pygame.draw.line(screen, accent, (card.left + 60, card.top + 150),
                         (card.right - 60, card.top + 150), 1)
        text(screen, f"DIFICULTAD  {difficulty}",
             w // 2, card.top + 188, 24, accent, "center", True)
        text(screen, "Patrones generados por el análisis musical",
             w // 2, card.top + 228, 17, (175, 180, 215), "center")
        pulse = 0.5 + 0.5 * math.sin(t * 3.2)
        text(screen, "ENTER para jugar", w // 2, card.top + 282,
             22, tuple(int(c * (0.65 + 0.35 * pulse)) for c in GREEN),
             "center", True)

        left, right = level_arrow_rects(screen)
        text(screen, "‹", left.centerx, left.centery, 92, accent, "center", True)
        text(screen, "›", right.centerx, right.centery, 92, accent, "center", True)

        dots_y = 548
        dot_gap = 26
        start_x = w // 2 - (len(titles) - 1) * dot_gap // 2
        for i in range(len(titles)):
            color = accent if i == index else (70, 75, 105)
            pygame.draw.circle(screen, color, (start_x + i * dot_gap, dots_y),
                               7 if i == index else 5)

        if best:
            text(screen, f"MEJOR EN ESTE NIVEL  {best:,}",
                 w // 2, 590, 18, ORANGE, "center")

    button = folder_button_rect(screen)
    pygame.draw.rect(screen, (20, 16, 42), button, border_radius=10)
    pygame.draw.rect(screen, CYAN, button, 2, border_radius=10)
    text(screen, "ABRIR CARPETA", button.centerx, button.centery,
         22, CYAN, "center", True)
    text(screen, "← → nivel     ↑ ↓ dificultad     ENTER jugar     P práctica     R actualizar     ESC volver",
         w // 2, h - 76, 18, (180, 185, 220), "center")


def draw_pause(screen: pygame.Surface, practice: bool = False) -> None:
    if practice:
        lines = [
            "ESC / ENTER ...... continuar",
            "P ................ ajustar práctica (fase/minuto)",
            "R ................ reiniciar desde el punto elegido",
            "I ................ invulnerabilidad ON/OFF",
            "1 / 2 / 3 ........ fase del jefe",
            "[ / ] ............ ±10 s en la canción",
            "O ................ opciones",
            "Q ................ menú principal",
        ]
    else:
        lines = [
            "ESC / ENTER ...... continuar",
            "P ................ modo práctica",
            "R ................ reiniciar la partida",
            "O ................ opciones (volumen, FPS, pantalla)",
            "Q ................ volver al menú principal",
            "M / F11 .......... silenciar / pantalla completa",
            "TAB .............. depuración (F3 alias)",
            "1/2/3/4 .......... recorrer la canción (con TAB)",
        ]
    panel(screen, "PAUSA", lines, CYAN)


def draw_practice_menu(screen: pygame.Surface, *, song: str, phase: int,
                       time: float, duration: float, invulnerable: bool,
                       index: int, difficulty: str) -> None:
    """Panel de práctica: fase del jefe y minuto, sin tocar los récords."""
    w, h = screen.get_size()
    overlay = pygame.Surface((w, h), pygame.SRCALPHA)
    overlay.fill((4, 3, 14, 215))
    screen.blit(overlay, (0, 0))

    box_w, box_h = min(760, w - 80), min(610, h - 80)
    box = pygame.Rect((w - box_w) // 2, (h - box_h) // 2, box_w, box_h)
    pygame.draw.rect(screen, (16, 12, 34), box, border_radius=14)
    pygame.draw.rect(screen, CYAN, box, 2, border_radius=14)
    text(screen, "PRÁCTICA", w // 2, box.top + 30, 42, CYAN, "center", True)
    text(screen, song, w // 2, box.top + 80, 20, WHITE, "center")
    text(screen, f"{difficulty}   ·   sin puntuación ni récord", w // 2,
         box.top + 108, 16, (165, 170, 205), "center")

    rows = [
        ("FASE DEL JEFE", f"{phase} / 3"),
        ("MINUTO", _clock(time)),
        ("INVULNERABLE", "SÍ" if invulnerable else "NO"),
        ("EMPEZAR", ""),
        ("VOLVER", ""),
    ]
    for i, (label, value) in enumerate(rows):
        y = box.top + 158 + i * 70
        selected = i == index
        if selected:
            pygame.draw.rect(screen, (48, 42, 26),
                             (box.left + 42, y - 12, box_w - 84, 58),
                             border_radius=8)
        color = YELLOW if selected else WHITE
        text(screen, label, box.left + 64, y, 24, color, bold=True)
        if i == 0:
            # Tres píldoras para dejar claro qué fase está elegida.
            for n in range(1, 4):
                pip = pygame.Rect(box.right - 200 + (n - 1) * 58, y - 2, 46, 32)
                active = n == phase
                pygame.draw.rect(screen, CYAN if active else (55, 55, 78), pip,
                                 border_radius=7)
                text(screen, str(n), pip.centerx, pip.centery, 20,
                     (12, 10, 24) if active else (190, 195, 225), "center", True)
        elif i == 1:
            text(screen, _clock(time), box.right - 64, y, 26, color,
                 "topright", True)
            bar = pygame.Rect(box.left + 64, y + 38, box_w - 128, 8)
            pygame.draw.rect(screen, (45, 45, 65), bar)
            ratio = 0.0 if duration <= 0 else min(1.0, max(0.0, time / duration))
            pygame.draw.rect(screen, CYAN, (bar.left, bar.top, int(bar.w * ratio), bar.h))
        elif i == 2:
            text(screen, value, box.right - 64, y, 26,
                 GREEN if invulnerable else (150, 155, 190), "topright", True)
        else:
            text(screen, "ENTER", box.right - 64, y + 2, 18,
                 GREEN if selected else (130, 160, 145), "topright", True)

    text(screen, "↑ ↓ elegir     ← → ajustar     ENTER aceptar     ESC volver",
         w // 2, box.bottom - 34, 17, (180, 185, 220), "center")


def draw_practice_overlay(screen: pygame.Surface, *, music, phase: int,
                          invulnerable: bool) -> None:
    """Recordatorio compacto y semitransparente de los atajos de práctica."""
    w, h = screen.get_size()
    box = pygame.Rect(w - 392, h - 96, 372, 76)
    overlay = pygame.Surface(box.size, pygame.SRCALPHA)
    overlay.fill((6, 5, 18, 145))
    screen.blit(overlay, box.topleft)
    pygame.draw.rect(screen, CYAN, box, 1, border_radius=8)
    text(screen, f"PRÁCTICA · FASE {phase}/3 · {_clock(music.time % max(music.duration, 1.0))}",
         box.left + 14, box.top + 8, 15, CYAN, bold=True)
    text(screen, "1/2/3 fase    [ ] ±10 s    I invuln",
         box.left + 14, box.top + 30, 14, (185, 190, 225))
    status = "INVULNERABLE" if invulnerable else "TAB depurar    P pausa"
    text(screen, status, box.left + 14, box.top + 50, 14,
         GREEN if invulnerable else (150, 155, 190), bold=invulnerable)


def draw_options(screen: pygame.Surface, settings: dict, index: int, muted: bool) -> None:
    """Menú de ajustes con barras para los volúmenes."""
    w, h = screen.get_size()
    overlay = pygame.Surface((w, h), pygame.SRCALPHA)
    overlay.fill((4, 3, 14, 215))
    screen.blit(overlay, (0, 0))

    box_w, box_h = min(700, w - 80), min(540, h - 80)
    box = pygame.Rect((w - box_w) // 2, (h - box_h) // 2, box_w, box_h)
    pygame.draw.rect(screen, (16, 12, 34), box, border_radius=14)
    pygame.draw.rect(screen, YELLOW, box, 2, border_radius=14)
    text(screen, "OPCIONES", w // 2, box.top + 32, 42, YELLOW, "center", True)

    rows = [
        ("MÚSICA", f"{int(settings['music_volume'] * 100):3d}%" if not muted else "SILENCIADO",
         settings["music_volume"]),
        ("EFECTOS", f"{int(settings['sfx_volume'] * 100):3d}%", settings["sfx_volume"]),
        ("FPS", f"{settings['fps']} FPS", None),
        ("PANTALLA", "COMPLETA" if settings["fullscreen"] else "VENTANA", None),
        ("SINCRONÍA", f"{settings['audio_offset_ms']:+d} ms", None),
    ]
    for i, (label, value, ratio) in enumerate(rows):
        y = box.top + 118 + i * 76
        color = YELLOW if i == index else WHITE
        if i == index:
            pygame.draw.rect(screen, (50, 42, 24), (box.left + 40, y - 12, box_w - 80, 58), border_radius=8)
        text(screen, label, box.left + 62, y, 26, color, bold=True)
        text(screen, value, box.right - 62, y, 26, color, "topright", True)
        if ratio is not None:
            bar_x, bar_y, bar_w = box.left + 62, y + 36, box_w - 124
            pygame.draw.rect(screen, (45, 45, 65), (bar_x, bar_y, bar_w, 10))
            pygame.draw.rect(screen, CYAN if i == 0 else MAGENTA,
                             (bar_x, bar_y, int(bar_w * ratio), 10))
        else:
            text(screen, "‹        ›", box.right - 62, y + 32, 18,
                 color, "topright")

    text(screen, "↑ ↓ elegir     ← → ajustar     ENTER / ESC volver",
         w // 2, box.bottom - 40, 18, (180, 185, 220), "center")


def draw_results(screen: pygame.Surface, *, victory: bool, song: str,
                 difficulty: str, score: int, best: int, new_best: bool,
                 run_time: float, graze: int, hits: int, max_combo: float,
                 phases: int, damage: int, boss_max_hp: int,
                 practice: bool = False) -> None:
    """Resumen de la partida con datos útiles para ajustar el balance."""
    w, h = screen.get_size()
    overlay = pygame.Surface((w, h), pygame.SRCALPHA)
    overlay.fill((4, 3, 14, 215))
    screen.blit(overlay, (0, 0))

    box_w, box_h = min(820, w - 80), min(620, h - 80)
    box = pygame.Rect((w - box_w) // 2, (h - box_h) // 2, box_w, box_h)
    accent = YELLOW if victory else RED
    title = "¡JEFE DERROTADO!" if victory else "GAME OVER"
    pygame.draw.rect(screen, (16, 12, 34), box, border_radius=14)
    pygame.draw.rect(screen, accent, box, 2, border_radius=14)

    text(screen, title, w // 2, box.top + 34, 44, accent, "center", True)
    text(screen, song, w // 2, box.top + 92, 22, WHITE, "center")
    text(screen, f"{difficulty}   ·   FASE {phases}/3",
         w // 2, box.top + 124, 18, (180, 185, 220), "center")
    if practice:
        text(screen, "MODO PRÁCTICA  ·  NO CUENTA PARA EL RÉCORD",
             w // 2, box.top + 148, 16, ORANGE, "center", True)
    pygame.draw.line(screen, accent, (box.left + 45, box.top + 172),
                     (box.right - 45, box.top + 172), 1)

    left_x = box.left + 74
    right_x = box.left + box_w // 2 + 26
    dps = damage / max(run_time, 0.1)
    left = [
        ("TIEMPO", _clock(run_time)),
        ("DAÑO AL JEFE", f"{damage:,} / {boss_max_hp:,}"),
        ("DPS PROMEDIO", f"{dps:.1f}/s"),
    ]
    right = [
        ("ROCES", f"{graze:,}"),
        ("GOLPES", f"{hits}"),
        ("COMBO MÁX", f"x{max_combo:.1f}"),
    ]
    for i, ((label_a, value_a), (label_b, value_b)) in enumerate(zip(left, right)):
        y = box.top + 188 + i * 66
        text(screen, label_a, left_x, y, 16, (155, 160, 195))
        text(screen, value_a, left_x, y + 22, 28, WHITE, bold=True)
        text(screen, label_b, right_x, y, 16, (155, 160, 195))
        text(screen, value_b, right_x, y + 22, 28, WHITE, bold=True)

    if practice:
        text(screen, "PUNTUACIÓN (PRÁCTICA)", w // 2, box.top + 396, 18,
             (155, 160, 195), "center")
        text(screen, "—", w // 2, box.top + 432, 48, accent, "center", True)
        text(screen, "SIN RÉCORD EN PRÁCTICA", w // 2, box.top + 500, 20,
             CYAN, "center", True)
    else:
        text(screen, "PUNTUACIÓN", w // 2, box.top + 396, 18, (155, 160, 195), "center")
        text(screen, f"{score:,}", w // 2, box.top + 432, 48, accent, "center", True)
        if new_best:
            text(screen, "NUEVO RÉCORD", w // 2, box.top + 500, 20, ORANGE, "center", True)
        else:
            text(screen, f"MEJOR  {best:,}", w // 2, box.top + 500, 20, ORANGE, "center")

    text(screen, "R / ENTER: reintentar      ESC: niveles",
         w // 2, box.bottom - 40, 19, (180, 185, 220), "center")


def draw_hud(screen: pygame.Surface, *, score: int, combo: float, lives: int,
             max_lives: int, graze: int, bomb_ready: bool, boss, music,
             difficulty: str, debug: bool = False, fps: int = 0,
             homing: bool | None = None, practice: bool = False,
             invulnerable: bool = False) -> None:
    w, h = screen.get_size()

    # Esquina superior izquierda. En práctica se sustituye el marcador por
    # una etiqueta clara: la partida no compite con los récords.
    if practice:
        text(screen, "PRÁCTICA", 22, 14, 30, CYAN, "topleft", True)
        text(screen, "SIN PUNTUACIÓN", 22, 52, 14, (150, 155, 190))
    else:
        text(screen, f"{score:,}", 22, 16, 34, WHITE, "topleft", True)
        text(screen, "PUNTOS", 22, 54, 15, (150, 155, 190))
    text(screen, f"ROCES  {graze}", 22, 78, 18, CYAN)
    if combo > 1.0:
        text(screen, f"x{combo:.1f} COMBO", 22, 106, 20, YELLOW, "topleft", True)
    if homing is not None:
        text(screen, f"TELEDIRIGIDO {'ON' if homing else 'OFF'}  (C)",
             22, 132, 16, GREEN if homing else (150, 155, 190))
    if invulnerable:
        text(screen, "INVULNERABLE", 22, 158 if homing is not None else 132,
             16, GREEN, bold=True)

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
        recovery = "   RESPIRO" if getattr(boss, "last_recovery", False) else ""
        text(screen, f"FPS {fps}   balas {len(boss.bullets)}   "
             f"tier {boss.last_tier}/{boss.max_tier} (música {music.tier})   "
             f"patrones {len(boss.active_attacks)}/{boss.pattern_budget}{recovery}   "
             f"beat {music.beat_index}   energía {music.energy:.2f}",
             22, 186, 16, YELLOW)


def _clock(seconds: float) -> str:
    value = max(0, int(seconds))
    return f"{value // 60:02d}:{value % 60:02d}"


def draw_scrubber(screen: pygame.Surface, music, scrubbing: bool) -> None:
    """Línea de tiempo de depuración compacta y semitransparente."""
    w, h = screen.get_size()
    x, y, bar_w = 40, h - 94, w - 80
    box = pygame.Rect(x - 12, y - 30, bar_w + 24, 68)
    accent = YELLOW if scrubbing else CYAN
    overlay = pygame.Surface(box.size, pygame.SRCALPHA)
    overlay.fill((6, 5, 18, 135))
    screen.blit(overlay, box.topleft)
    pygame.draw.rect(screen, accent, box, 1, border_radius=8)

    duration = max(music.duration, 1.0)
    progress = (music.time % duration) / duration
    pygame.draw.rect(screen, (50, 50, 74), (x, y, bar_w, 8))
    pygame.draw.rect(screen, accent, (x, y, int(bar_w * progress), 8))
    for i in range(1, 16):
        px = x + bar_w * i / 16
        pygame.draw.line(screen, (120, 120, 155), (px, y - 2), (px, y + 10), 1)
    marker = x + bar_w * progress
    pygame.draw.line(screen, WHITE, (marker, y - 5), (marker, y + 13), 2)

    text(screen, f"{_clock(music.time % duration)} / {_clock(duration)}"
         f"   beat {music.beat_index}   compás {music.bar}   tier {music.tier}"
         f"   {music.section}   frase {music.phrase}"
         f"   G {music.bass:.2f}  M {music.mid:.2f}  A {music.high:.2f}",
         x, y - 24, 14, WHITE)
    hint = ("1/2 ±1 beat   3/4 ±5 s (mantén)   L reanudar" if scrubbing
            else "TAB: depuración   1/2 ±1 beat   3/4 ±5 s")
    text(screen, hint, x, y + 14, 13, accent if scrubbing else (170, 175, 210))

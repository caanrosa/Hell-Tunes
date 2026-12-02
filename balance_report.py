"""Informe de balance de los ataques, sin ventana ni audio real.

Simula una canción con el jugador quieto en el centro e invulnerable, y mide
la presión que genera el jefe: patrones activos, balas en pantalla, balas
perseguidoras, darts y rachas de saturación. Sirve como línea base para
comparar cambios de balance con los mismos parámetros.

Ejemplos:
    python balance_report.py --difficulty normal --song 1 --seconds 60
    python balance_report.py --difficulty facil --song all --seconds 60
    python balance_report.py --difficulty dificil --song 1 --seconds 0 --json out.json

``--seconds 0`` simula la canción completa. El jugador no dispara daño (el
jefe es inmune) para que la simulación dure siempre lo mismo. No guarda
récords ni modifica ajustes.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from collections import Counter, defaultdict

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from config import DIFFICULTY_ORDER  # noqa: E402
from Main import PLAYING, Game  # noqa: E402

DT = 1 / 60

# Umbrales de "presión alta". Son deliberadamente simples y fijos para que
# las comparaciones entre dificultades y versiones sean equivalentes.
ACTIVE_PRESSURE = 3          # 3 o más patrones vivos a la vez
BULLET_PRESSURE = 300        # 300 o más balas de jefe en pantalla

DIFFICULTY_ALIASES = {
    "facil": "FÁCIL", "fácil": "FÁCIL",
    "normal": "NORMAL",
    "dificil": "DIFÍCIL", "difícil": "DIFÍCIL",
}


def resolve_difficulty(value: str) -> str:
    key = value.strip().lower()
    if key in DIFFICULTY_ALIASES:
        return DIFFICULTY_ALIASES[key]
    for name in DIFFICULTY_ORDER:
        if name.lower() == key:
            return name
    raise SystemExit(f"Dificultad desconocida: {value}. "
                     f"Opciones: {', '.join(DIFFICULTY_ORDER)}")


def resolve_songs(value: str, total: int) -> list[int]:
    value = value.strip().lower()
    if value in ("all", "todas", "*"):
        return list(range(total))
    indices: list[int] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            index = int(part) - 1
        except ValueError:
            raise SystemExit(f"Índice de canción inválido: {part}") from None
        if not 0 <= index < total:
            raise SystemExit(f"Canción {part} fuera de rango (1..{total})")
        indices.append(index)
    if not indices:
        raise SystemExit("No se indicó ninguna canción")
    return indices


def simulate(game: Game, index: int, difficulty: str,
             seconds: float, seed: int) -> dict:
    """Ejecuta una canción y devuelve sus métricas de presión."""
    game.difficulty_index = DIFFICULTY_ORDER.index(difficulty)
    game.open_level_select()
    game.level_index = index
    game.start_selected_level()
    if game.state != PLAYING:
        raise SystemExit(f"No se pudo iniciar la canción {index + 1}")

    # Reloj determinista: el audio real no interviene en la simulación.
    clock = [0.0]
    game.conductor.set_time_fn(lambda: clock[0])

    # El jugador no muere y el jefe no baja de vida: medimos ataques, no skill.
    game.player.invulnerable = True
    game.player.lives = 999
    game.enemy.take_damage = lambda amount: 0  # type: ignore[method-assign]
    random.seed(seed)
    game.enemy.rng.seed(seed)

    duration = game._duration()
    frames = int(duration / DT) if seconds <= 0 else int(seconds / DT)

    active_hist: Counter[int] = Counter()
    tier_frames: Counter[int] = Counter()
    active_sum = bullets_sum = 0
    homing_sum = darts_sum = 0
    max_active = max_bullets = 0
    max_homing = max_darts = 0
    frames_active = frames_bullets = frames_both = 0
    streak_active = streak_bullets = streak_both = 0
    longest_active = longest_bullets = longest_both = 0

    for _ in range(frames):
        clock[0] += DT
        game.update(DT)

        enemy = game.enemy
        bullets = enemy.bullets
        n_bullets = len(bullets)
        n_active = len(enemy.active_attacks)
        n_homing = sum(1 for b in bullets if b.homing)
        n_darts = sum(1 for b in bullets if b.style == "dart")
        tier = getattr(enemy, "last_tier", game.conductor.state.tier)

        active_hist[n_active] += 1
        tier_frames[tier] += 1
        active_sum += n_active
        bullets_sum += n_bullets
        homing_sum += n_homing
        darts_sum += n_darts
        max_active = max(max_active, n_active)
        max_bullets = max(max_bullets, n_bullets)
        max_homing = max(max_homing, n_homing)
        max_darts = max(max_darts, n_darts)

        if n_active >= ACTIVE_PRESSURE:
            frames_active += 1
            streak_active += 1
            longest_active = max(longest_active, streak_active)
        else:
            streak_active = 0

        if n_bullets >= BULLET_PRESSURE:
            frames_bullets += 1
            streak_bullets += 1
            longest_bullets = max(longest_bullets, streak_bullets)
        else:
            streak_bullets = 0

        if n_active >= ACTIVE_PRESSURE and n_bullets >= BULLET_PRESSURE:
            frames_both += 1
            streak_both += 1
            longest_both = max(longest_both, streak_both)
        else:
            streak_both = 0

    simulated = frames * DT
    history = game.enemy.attack_history
    return {
        "song": game.song_title,
        "path": game.song_path,
        "difficulty": difficulty,
        "seed": seed,
        "seconds": simulated,
        "song_duration": duration,
        "max_tier": max(tier_frames) if tier_frames else 0,
        "tier_time": {tier: count * DT for tier, count in sorted(tier_frames.items())},
        "max_active": max_active,
        "mean_active": active_sum / max(frames, 1),
        "active_hist": dict(sorted(active_hist.items())),
        "max_bullets": max_bullets,
        "mean_bullets": bullets_sum / max(frames, 1),
        "max_homing": max_homing,
        "mean_homing": homing_sum / max(frames, 1),
        "max_darts": max_darts,
        "mean_darts": darts_sum / max(frames, 1),
        "active_seconds": frames_active * DT,
        "longest_active": longest_active * DT,
        "bullet_seconds": frames_bullets * DT,
        "longest_bullets": longest_bullets * DT,
        "both_seconds": frames_both * DT,
        "longest_both": longest_both * DT,
        "pattern_budget": game.enemy.pattern_budget,
        "recovery_seconds": game.enemy.recovery_time,
        "role_blocked": getattr(game.enemy, "role_blocked", 0),
        "role_rejected": getattr(game.enemy, "role_rejected", 0),
        "accent_count": game.enemy.accent_count,
        "medium_accent_count": getattr(game.enemy, "medium_accent_count", 0),
        "weak_accent_count": game.enemy.weak_accent_count,
        "setpiece_count": game.enemy.setpiece_count,
        "attacks": len(history),
        "distinct_attacks": len(set(history)),
    }


def print_report(result: dict) -> None:
    seconds = max(result["seconds"], 1e-6)
    hist = result["active_hist"]
    total = sum(hist.values())
    hist_text = "  ".join(
        f"{count}+ {100.0 * frames / total:4.1f}%"
        for count, frames in sorted(hist.items()) if count <= 4
    )
    tier_time = result["tier_time"]
    tier_text = "  ".join(f"T{tier} {t:4.1f}s" for tier, t in tier_time.items())
    print(f"[balance] {result['song'][:34]:34} | {result['difficulty']:7} | "
          f"{seconds:5.0f}s | tier máx {result['max_tier']} | "
          f"{tier_text}")
    print(f"          patrones: máx {result['max_active']}  media "
          f"{result['mean_active']:.2f}  presupuesto {result['pattern_budget']}  "
          f"respiro {result['recovery_seconds']:5.1f}s  "
          f"roles rechazados {result['role_rejected']:3}  "
          f"bloqueos {result['role_blocked']:3}  |  {hist_text}")
    print(f"          balas: máx {result['max_bullets']:4}  media "
          f"{result['mean_bullets']:5.1f}  |  homing máx "
          f"{result['max_homing']:2} (media {result['mean_homing']:4.1f})  "
          f"darts máx {result['max_darts']:3} (media "
          f"{result['mean_darts']:5.1f})")
    print(f"          presión: ≥{ACTIVE_PRESSURE} patrones "
          f"{result['active_seconds']:5.1f}s (racha {result['longest_active']:4.1f}s) | "
          f"≥{BULLET_PRESSURE} balas {result['bullet_seconds']:5.1f}s "
          f"(racha {result['longest_bullets']:4.1f}s) | ambas "
          f"{result['both_seconds']:5.1f}s (racha {result['longest_both']:4.1f}s)")
    print(f"          acentos: fuertes {result['accent_count']:3}  "
          f"medios silenciados {result['medium_accent_count']:3}  "
          f"débiles {result['weak_accent_count']:3}  |  setpieces "
          f"{result['setpiece_count']:2}  |  patrones {result['attacks']:3} "
          f"({result['distinct_attacks']} distintos)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--difficulty", default="normal",
                        help="FÁCIL, NORMAL o DIFÍCIL (por defecto NORMAL)")
    parser.add_argument("--song", default="all",
                        help="1, 2, 3… o 'all' (por defecto all)")
    parser.add_argument("--seconds", type=float, default=60.0,
                        help="segundos a simular; 0 = canción completa")
    parser.add_argument("--seed", type=int, default=1234,
                        help="semilla para ataques aleatorios")
    parser.add_argument("--json", default=None,
                        help="ruta opcional para volcar las métricas")
    args = parser.parse_args()

    difficulty = resolve_difficulty(args.difficulty)

    keys: dict[int, bool] = defaultdict(bool)
    pygame.key.get_pressed = lambda: keys  # type: ignore[assignment]

    game = Game()
    songs = resolve_songs(args.song, len(game.level_paths))
    results = [simulate(game, index, difficulty, args.seconds, args.seed)
               for index in songs]

    for result in results:
        print_report(result)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=2)
        print(f"[balance] métricas guardadas en {args.json}")

    pygame.quit()


if __name__ == "__main__":
    sys.exit(main())

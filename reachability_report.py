"""Informe de alcanzabilidad con un jugador automático (B2a).

A diferencia de ``balance_report.py``, aquí el jugador no es invulnerable: un
bot heurístico intenta esquivar con la velocidad real de cada dificultad. El
jefe sigue siendo inmune para que la canción se simule completa y todas las
secciones pasen por las mismas condiciones.

Mide:

- golpes recibidos y en qué momento,
- margen mínimo frente a las balas,
- segundos en "casi golpe" y en peligro,
- cuántas respuestas seguras veía el bot (0 = sin salida local),
- patrones activos en cada golpe o en el peor momento.

Ejemplos:
    python reachability_report.py --difficulty normal --song all --seconds 60
    python reachability_report.py --difficulty dificil --song 1 --seconds 0
    python reachability_report.py --difficulty facil --song 1 --seconds 120 --json bot.json

``--seconds 0`` simula la canción completa. No guarda récords ni modifica
ajustes.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
from collections import defaultdict

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

import patterns as patterns_module  # noqa: E402
from config import DIFFICULTIES, DIFFICULTY_ORDER, PLAYER_HITBOX  # noqa: E402
from dodge_bot import DodgeBot  # noqa: E402
from Main import PLAYING, Game  # noqa: E402

DT = 1 / 60
NEAR_GAP = 6.0       # px entre el borde de la bala y la hitbox
DANGER_GAP = 14.0    # px: margen que ya obliga a corregir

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


def bullet_gap(player, bullets) -> float:
    """Distancia libre entre la hitbox y la bala más cercana."""
    if not bullets:
        return 999.0
    best = 999.0
    px, py = player.centerx, player.centery
    for bullet in bullets:
        dx = bullet.x - px
        dy = bullet.y - py
        gap = math.hypot(dx, dy) - bullet.radius - PLAYER_HITBOX
        if gap < best:
            best = gap
    return best


def _context(game, bot: DodgeBot, time: float) -> dict:
    enemy = game.enemy
    return {
        "time": round(time, 3),
        "bullets": len(enemy.bullets),
        "homing": sum(1 for b in enemy.bullets if b.homing),
        "active": [type(a).name for a in enemy.active_attacks],
        "tier": enemy.last_tier,
        "recovery": bool(enemy.last_recovery),
        "safe_options": bot.safe_options,
        "predicted_gap": round(bot.min_clearance, 1),
        "player": [game.player.centerx, game.player.centery],
    }


def simulate(game: Game, index: int, difficulty: str,
             seconds: float, seed: int, horizon: float,
             near_gap: float, danger_gap: float,
             shoot: bool = True) -> dict:
    """Simula una canción con el bot y devuelve sus métricas."""
    game.difficulty_index = DIFFICULTY_ORDER.index(difficulty)
    game.open_level_select()
    game.level_index = index
    game.start_selected_level()
    if game.state != PLAYING:
        raise SystemExit(f"No se pudo iniciar la canción {index + 1}")

    clock = [0.0]
    game.conductor.set_time_fn(lambda: clock[0])

    # El jugador puede recibir golpes (es lo que medimos), pero no queremos
    # que la partida termine: las vidas altas permiten ver todos los fallos.
    game.player.invulnerable = False
    game.player.lives = 999
    game.enemy.take_damage = lambda amount: 0  # type: ignore[method-assign]
    # Las estrellas son solo decorativas, pero consumen el RNG global. Se
    # vacían para que una misma semilla produzca exactamente la misma partida.
    game.stars = []
    game.enemy.rng.seed(seed)
    random.seed(seed)
    # patterns.py usa el RNG global en varias ráfagas. Lo aislado aquí para
    # que partículas y otros efectos no alteren la secuencia de ataques.
    saved_pattern_random = patterns_module.random
    patterns_module.random = random.Random(seed)

    bot = DodgeBot(horizon=horizon, shoot=shoot)
    duration = game._duration()
    frames = int(duration / DT) if seconds <= 0 else int(seconds / DT)

    keys: dict[int, bool] = defaultdict(bool)
    previous_get_pressed = pygame.key.get_pressed
    pygame.key.get_pressed = lambda: keys  # type: ignore[assignment]

    hits_before = game.hits_taken
    hit_times: list[float] = []
    hit_contexts: list[dict] = []
    longest_hitless = 0.0
    last_hit_time = 0.0

    min_gap = 999.0
    near_frames = danger_frames = 0
    longest_near = longest_danger = 0
    streak_near = streak_danger = 0
    sealed_frames = one_option_frames = 0
    longest_sealed = longest_one_option = 0
    streak_sealed = streak_one_option = 0
    safe_min = 99
    safe_sum = 0
    max_bullets = max_active = max_homing = 0
    max_tier = 0
    worst = None

    sim_steps = 0
    try:
        for _ in range(frames):
            keys.clear()
            keys.update(bot.choose(game, DT))
            clock[0] += DT
            game.update(DT)
            sim_steps += 1

            enemy = game.enemy
            bullets = enemy.bullets
            gap = bullet_gap(game.player, bullets)
            min_gap = min(min_gap, gap)
            safe_min = min(safe_min, bot.safe_options)
            safe_sum += bot.safe_options
            max_bullets = max(max_bullets, len(bullets))
            max_active = max(max_active, len(enemy.active_attacks))
            max_homing = max(max_homing,
                             sum(1 for b in bullets if b.homing))
            max_tier = max(max_tier, enemy.last_tier)

            if gap < near_gap:
                near_frames += 1
                streak_near += 1
                longest_near = max(longest_near, streak_near)
            else:
                streak_near = 0
            if gap < danger_gap:
                danger_frames += 1
                streak_danger += 1
                longest_danger = max(longest_danger, streak_danger)
            else:
                streak_danger = 0

            if bot.safe_options <= 0:
                sealed_frames += 1
                streak_sealed += 1
                longest_sealed = max(longest_sealed, streak_sealed)
            else:
                streak_sealed = 0
            if bot.safe_options <= 1:
                one_option_frames += 1
                streak_one_option += 1
                longest_one_option = max(longest_one_option, streak_one_option)
            else:
                streak_one_option = 0

            if worst is None or gap < worst["gap"]:
                worst = _context(game, bot, clock[0])
                worst["gap"] = round(gap, 1)

            if game.hits_taken > hits_before:
                hits_before = game.hits_taken
                hit_times.append(clock[0])
                context = _context(game, bot, clock[0])
                context["gap"] = round(gap, 1)
                hit_contexts.append(context)
                longest_hitless = max(longest_hitless,
                                      clock[0] - last_hit_time)
                last_hit_time = clock[0]

            if game.state != PLAYING:
                break
    finally:
        pygame.key.get_pressed = previous_get_pressed  # type: ignore[assignment]
        patterns_module.random = saved_pattern_random

    simulated = sim_steps * DT
    longest_hitless = max(longest_hitless, simulated - last_hit_time)
    history = game.enemy.attack_history
    lives = DIFFICULTIES[difficulty]["lives"]
    hits = game.hits_taken

    return {
        "song": game.song_title,
        "path": game.song_path,
        "difficulty": difficulty,
        "seed": seed,
        "seconds": simulated,
        "song_duration": duration,
        "horizon": horizon,
        "lives": lives,
        "hits": hits,
        "survives": hits < lives,
        "first_hit": round(hit_times[0], 3) if hit_times else None,
        "hit_times": [round(t, 3) for t in hit_times],
        "hit_contexts": hit_contexts,
        "longest_hitless": round(longest_hitless, 3),
        "min_gap": round(min_gap, 1),
        "near_gap": near_gap,
        "near_seconds": round(near_frames * DT, 3),
        "longest_near": round(longest_near * DT, 3),
        "danger_gap": danger_gap,
        "danger_seconds": round(danger_frames * DT, 3),
        "longest_danger": round(longest_danger * DT, 3),
        "safe_min": safe_min if safe_min < 99 else 0,
        "safe_mean": round(safe_sum / max(sim_steps, 1), 2),
        "sealed_seconds": round(sealed_frames * DT, 3),
        "longest_sealed": round(longest_sealed * DT, 3),
        "one_option_seconds": round(one_option_frames * DT, 3),
        "longest_one_option": round(longest_one_option * DT, 3),
        "max_bullets": max_bullets,
        "max_active": max_active,
        "max_homing": max_homing,
        "max_tier": max_tier,
        "attacks": len(history),
        "distinct_attacks": len(set(history)),
        "worst": worst,
        "score": game.score,
        "graze": game.player.graze,
    }


def _fmt_time(value) -> str:
    return "—" if value is None else f"{value:5.1f}s"


def _fmt_context(context: dict | None) -> str:
    if not context:
        return "—"
    active = ", ".join(context["active"]) or "ninguno"
    return (f"t={context['time']:.1f}s gap={context.get('gap', '?')}px "
            f"balas={context['bullets']} homing={context['homing']} "
            f"tier={context['tier']} {'RESPIRO ' if context['recovery'] else ''}"
            f"opciones={context['safe_options']} [{active}]")


def print_report(result: dict) -> None:
    state = "sobrevive" if result["survives"] else "MUERE"
    print(f"[reach] {result['song'][:34]:34} | {result['difficulty']:7} | "
          f"{result['seconds']:5.0f}s | golpes {result['hits']:2} | "
          f"vidas {result['lives']} ({state}) | "
          f"primer golpe {_fmt_time(result['first_hit'])}")
    print(f"        margen mín {result['min_gap']:5.1f}px | "
          f"cerca <{result['near_gap']:.0f}px {result['near_seconds']:5.2f}s "
          f"(racha {result['longest_near']:4.2f}s) | "
          f"peligro <{result['danger_gap']:.0f}px "
          f"{result['danger_seconds']:5.2f}s "
          f"(racha {result['longest_danger']:4.2f}s)")
    print(f"        opciones seguras: mín {result['safe_min']:2} "
          f"media {result['safe_mean']:5.1f} | "
          f"sin salida {result['sealed_seconds']:5.2f}s "
          f"(racha {result['longest_sealed']:4.2f}s) | "
          f"1 opción {result['one_option_seconds']:5.2f}s "
          f"(racha {result['longest_one_option']:4.2f}s)")
    print(f"        balas máx {result['max_bullets']:4} | "
          f"patrones máx {result['max_active']} | homing máx "
          f"{result['max_homing']:2} | tier máx {result['max_tier']} | "
          f"ataques {result['attacks']:3} "
          f"({result['distinct_attacks']} distintos)")
    print(f"        peor momento: {_fmt_context(result['worst'])}")
    for context in result["hit_contexts"]:
        print(f"        GOLPE: {_fmt_context(context)}")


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
    parser.add_argument("--horizon", type=float, default=0.4,
                        help="segundos de previsión del bot (0.2..1.5)")
    parser.add_argument("--near", type=float, default=NEAR_GAP,
                        help="margen (px) para contar un casi-golpe")
    parser.add_argument("--danger", type=float, default=DANGER_GAP,
                        help="margen (px) para contar peligro")
    parser.add_argument("--no-shoot", action="store_true",
                        help="el bot no dispara (solo mide esquiva)")
    parser.add_argument("--json", default=None,
                        help="ruta opcional para volcar las métricas")
    args = parser.parse_args()

    difficulty = resolve_difficulty(args.difficulty)
    game = Game()
    songs = resolve_songs(args.song, len(game.level_paths))
    results = [simulate(game, index, difficulty, args.seconds, args.seed,
                        args.horizon, args.near, args.danger,
                        shoot=not args.no_shoot)
               for index in songs]

    for result in results:
        print_report(result)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=2)
        print(f"[reach] métricas guardadas en {args.json}")

    pygame.quit()


if __name__ == "__main__":
    sys.exit(main())

"""Informe de alcanzabilidad con un jugador automático (B2a + B3a + B3b).

A diferencia de ``balance_report.py``, aquí el jugador no es invulnerable: un
bot heurístico intenta esquivar con la velocidad real de cada dificultad. El
jefe sigue siendo inmune para que la canción se simule completa y todas las
secciones pasen por las mismas condiciones.

Mide:

- golpes recibidos y en qué momento,
- margen mínimo frente a las balas,
- segundos en "casi golpe" y en peligro,
- cuántas respuestas seguras veía el bot (0 = sin salida local),
- patrones activos en cada golpe o en el peor momento,
- qué patrón/rol concentraba el peligro en cada frame (B3a).

B3a añade varias semillas por partida, un resumen agregado y una línea base
contra la que comparar futuros cambios de balance.
B3b añade perfiles de jugador (novato/medio/experto) para medir la misma
canción con limitaciones humanas controladas.

Ejemplos:
    python reachability_report.py --difficulty normal --song all --seconds 60
    python reachability_report.py --difficulty dificil --song 1 --seconds 0
    python reachability_report.py --seeds 7,42,123 --song all --seconds 0 --summary
    python reachability_report.py --profile novato --difficulty all --song all --seconds 30
    python reachability_report.py --profile all --difficulty normal --song 1 --seconds 30 --summary
    python reachability_report.py --difficulty all --seeds 7,42 --write-baseline balance_baseline.json
    python reachability_report.py --difficulty all --seeds 7,42 --fail-on balance_baseline.json

``--seconds 0`` simula la canción completa. No guarda récords ni modifica
ajustes.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import statistics
import sys
from collections import defaultdict

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

import patterns as patterns_module  # noqa: E402
from config import DIFFICULTIES, DIFFICULTY_ORDER, PLAYER_HITBOX  # noqa: E402
from dodge_bot import DodgeBot, PROFILES, resolve_profiles  # noqa: E402
from Main import PLAYING, Game  # noqa: E402

DT = 1 / 60
NEAR_GAP = 6.0       # px entre el borde de la bala y la hitbox
DANGER_GAP = 14.0    # px: margen que ya obliga a corregir

# Tolerancias al comparar con la línea base. Unos píxeles de ruido son
# normales incluso con la misma semilla por diferencias de redondeo.
BASELINE_TOLERANCE = {
    "hits": 0,
    "sealed_seconds": 0.05,
    "longest_sealed": 0.05,
    "danger_seconds": 0.5,
    "min_gap": 1.0,
    "max_bullets": 10,
}
BASELINE_VERSION = 1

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


def resolve_difficulties(value: str) -> list[str]:
    """Una dificultad, una lista separada por comas o ``all`` (B3a)."""
    key = value.strip().lower()
    if key in ("all", "todas", "*"):
        return list(DIFFICULTY_ORDER)
    parts = [part.strip() for part in value.split(",") if part.strip()]
    if not parts:
        raise SystemExit("No se indicó ninguna dificultad")
    resolved: list[str] = []
    for part in parts:
        difficulty = resolve_difficulty(part)
        if difficulty not in resolved:
            resolved.append(difficulty)
    return resolved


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


def parse_seeds(value: str) -> list[int]:
    """Semillas separadas por comas. ``--seed`` sigue admitiendo una sola."""
    seeds: list[int] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            seeds.append(int(part))
        except ValueError:
            raise SystemExit(f"Semilla inválida: {part!r}") from None
    if not seeds:
        raise SystemExit("No se indicó ninguna semilla")
    return seeds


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


def _active_names(enemy) -> list[str]:
    return [type(attack).name for attack in enemy.active_attacks]


def _active_roles(enemy) -> list[str]:
    return [patterns_module.role_of(type(attack))
            for attack in enemy.active_attacks]


def _frame_bucket(names: list[str]) -> str:
    """Clave compacta para agrupar peligro por combinación activa."""
    if not names:
        return "<sin ataque>"
    return "|".join(sorted(names))


def _context(game, bot: DodgeBot, time: float) -> dict:
    enemy = game.enemy
    names = _active_names(enemy)
    roles = _active_roles(enemy)
    return {
        "time": round(time, 3),
        "bullets": len(enemy.bullets),
        "homing": sum(1 for b in enemy.bullets if b.homing),
        "active": names,
        "roles": roles,
        "tier": enemy.last_tier,
        "recovery": bool(enemy.last_recovery),
        "safe_options": bot.safe_options,
        "predicted_gap": round(bot.min_clearance, 1),
        "player": [game.player.centerx, game.player.centery],
    }


def _finalize_bucket(store: dict[str, dict[str, float | int]],
                     dt: float,
                     name_roles: dict[str, str] | None = None) -> dict:
    """Convierte contadores de frames en segundos legibles."""
    final: dict = {}
    for key, row in store.items():
        entry = {
            "active_seconds": round(row["exposure_frames"] * dt, 2),
            "danger_seconds": round(row["danger_frames"] * dt, 3),
            "near_seconds": round(row["near_frames"] * dt, 3),
            "sealed_seconds": round(row["sealed_frames"] * dt, 3),
            "hits": int(row["hits"]),
        }
        if name_roles is not None:
            entry["role"] = name_roles.get(key, "<sin rol>")
        final[key] = entry
    return final


def simulate(game: Game, index: int, difficulty: str,
             seconds: float, seed: int, horizon: float,
             near_gap: float, danger_gap: float,
             shoot: bool = True, profile: str = "experto") -> dict:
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

    bot = DodgeBot(horizon=horizon, shoot=shoot, profile=profile, seed=seed)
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

    # B3a: atribución por patrón/rol/combinación activa.
    pattern_stats: dict[str, dict[str, float | int]] = {}
    role_stats: dict[str, dict[str, float | int]] = {}
    combo_stats: dict[str, dict[str, float | int]] = {}
    name_roles: dict[str, str] = {}

    def bump(store: dict[str, dict[str, float | int]], key: str,
             field: str, amount: float | int = 1) -> None:
        row = store.setdefault(key, {
            "exposure_frames": 0, "danger_frames": 0,
            "near_frames": 0, "sealed_frames": 0, "hits": 0,
        })
        row[field] = row.get(field, 0) + amount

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
            names = _active_names(enemy)
            roles = _active_roles(enemy)
            max_active = max(max_active, len(names))
            max_homing = max(max_homing,
                             sum(1 for b in bullets if b.homing))
            max_tier = max(max_tier, enemy.last_tier)

            near = gap < near_gap
            danger = gap < danger_gap
            sealed = bot.safe_options <= 0

            for name, role in zip(names, roles):
                name_roles.setdefault(name, role)
                bump(pattern_stats, name, "exposure_frames")
                if danger:
                    bump(pattern_stats, name, "danger_frames")
                if near:
                    bump(pattern_stats, name, "near_frames")
                if sealed:
                    bump(pattern_stats, name, "sealed_frames")
            for role in set(roles):
                bump(role_stats, role, "exposure_frames")
                if danger:
                    bump(role_stats, role, "danger_frames")
                if near:
                    bump(role_stats, role, "near_frames")
                if sealed:
                    bump(role_stats, role, "sealed_frames")
            combo = _frame_bucket(names)
            bump(combo_stats, combo, "exposure_frames")
            if danger:
                bump(combo_stats, combo, "danger_frames")
            if near:
                bump(combo_stats, combo, "near_frames")
            if sealed:
                bump(combo_stats, combo, "sealed_frames")

            if near:
                near_frames += 1
                streak_near += 1
                longest_near = max(longest_near, streak_near)
            else:
                streak_near = 0
            if danger:
                danger_frames += 1
                streak_danger += 1
                longest_danger = max(longest_danger, streak_danger)
            else:
                streak_danger = 0

            if sealed:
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
                for name in names:
                    bump(pattern_stats, name, "hits")
                for role in set(roles):
                    bump(role_stats, role, "hits")
                bump(combo_stats, combo, "hits")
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

    pattern_danger = _finalize_bucket(pattern_stats, DT, name_roles)
    role_danger = _finalize_bucket(role_stats, DT)
    combo_danger = _finalize_bucket(combo_stats, DT)

    return {
        "song": game.song_title,
        "song_index": index,
        "path": game.song_path,
        "difficulty": difficulty,
        "profile": profile,
        "seed": seed,
        "seconds": simulated,
        "song_duration": duration,
        "horizon": bot.horizon,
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
        "pattern_danger": pattern_danger,
        "role_danger": role_danger,
        "combo_danger": combo_danger,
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
    profile = result.get("profile", "experto")
    label = PROFILES.get(profile, {}).get("label", profile)
    print(f"[reach] {result['song'][:34]:34} | {label:7} | "
          f"{result['difficulty']:7} | "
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
    print_pattern_breakdown(result)


def _merge_buckets(rows: list[dict], field: str) -> list[dict]:
    """Suma contadores de varios seed y devuelve los peores primero."""
    merged: dict[str, dict] = {}
    for row in rows:
        for name, stats in row.get(field, {}).items():
            entry = merged.setdefault(name, {
                "role": stats.get("role", ""),
                "active_seconds": 0.0,
                "danger_seconds": 0.0,
                "near_seconds": 0.0,
                "sealed_seconds": 0.0,
                "hits": 0,
            })
            for key in ("active_seconds", "danger_seconds", "near_seconds",
                        "sealed_seconds"):
                entry[key] += stats.get(key, 0.0)
            entry["hits"] += stats.get("hits", 0)
    for entry in merged.values():
        for key in ("active_seconds", "danger_seconds", "near_seconds",
                    "sealed_seconds"):
            entry[key] = round(entry[key], 3)
    return sorted(merged.items(),
                  key=lambda item: (item[1]["hits"],
                                    item[1]["sealed_seconds"],
                                    item[1]["danger_seconds"]),
                  reverse=True)


def print_pattern_breakdown(result: dict, limit: int = 5) -> None:
    """Muestra qué patrones concentraron el peligro de una partida."""
    patterns = _merge_buckets([result], "pattern_danger")
    if not patterns:
        return
    top = patterns[:limit]
    text = []
    for name, stats in top:
        text.append(
            f"{name} ({stats['role']}) golpes={stats['hits']} "
            f"cierre={stats['sealed_seconds']:.2f}s "
            f"peligro={stats['danger_seconds']:.2f}s")
    print("        patrones: " + " | ".join(text))
    combos = _merge_buckets([result], "combo_danger")[:3]
    if combos:
        text = [f"{name} cierre={stats['sealed_seconds']:.2f}s "
                f"peligro={stats['danger_seconds']:.2f}s"
                for name, stats in combos]
        print("        combos:   " + " | ".join(text))


def run_matrix(game: Game, songs: list[int], difficulty: str,
               seconds: float, seeds: list[int], horizon: float,
               near_gap: float, danger_gap: float,
               shoot: bool = True, profile: str = "experto") -> list[dict]:
    """Simula cada canción con cada semilla."""
    results: list[dict] = []
    for index in songs:
        for seed in seeds:
            results.append(simulate(game, index, difficulty, seconds, seed,
                                    horizon, near_gap, danger_gap,
                                    shoot=shoot, profile=profile))
    return results


def summarize(results: list[dict]) -> list[dict]:
    """Agrega partidas por difficulty+canción+perfil: mediana y peor caso."""
    groups: dict[tuple[str, str, int], list[dict]] = defaultdict(list)
    for result in results:
        groups[(result["difficulty"], result.get("profile", "experto"),
                result["song_index"])].append(result)

    summaries: list[dict] = []
    for (difficulty, profile, index), rows in groups.items():
        patterns = _merge_buckets(rows, "pattern_danger")
        roles = _merge_buckets(rows, "role_danger")
        seeds = sorted({row["seed"] for row in rows})
        first_hits = [row["first_hit"] for row in rows
                      if row["first_hit"] is not None]
        summaries.append({
            "song": rows[0]["song"],
            "song_index": index,
            "difficulty": difficulty,
            "profile": profile,
            "seeds": seeds,
            "runs": len(rows),
            "seconds": max(row["seconds"] for row in rows),
            "hits_median": statistics.median(row["hits"] for row in rows),
            "hits_worst": max(row["hits"] for row in rows),
            "first_hit_median": (round(statistics.median(first_hits), 3)
                                 if first_hits else None),
            "first_hit_earliest": (round(min(first_hits), 3)
                                   if first_hits else None),
            "survived_runs": sum(1 for row in rows if row["survives"]),
            "sealed_worst": max(row["sealed_seconds"] for row in rows),
            "longest_sealed_worst": max(
                row["longest_sealed"] for row in rows),
            "min_gap_worst": min(row["min_gap"] for row in rows),
            "danger_worst": max(row["danger_seconds"] for row in rows),
            "max_bullets_worst": max(row["max_bullets"] for row in rows),
            "survives": all(row["survives"] for row in rows),
            "patterns": [{"name": name, **stats} for name, stats in patterns],
            "roles": [{"name": name, **stats} for name, stats in roles],
        })
    summaries.sort(key=lambda item: (
        item["song_index"], item["difficulty"], item["profile"]))
    return summaries


def print_summary(summaries: list[dict]) -> None:
    for item in summaries:
        seeds = ",".join(str(seed) for seed in item["seeds"])
        state = "sobrevive" if item["survives"] else "MUERE"
        profile = item.get("profile", "experto")
        label = PROFILES.get(profile, {}).get("label", profile)
        print(f"[summary] {item['song'][:32]:32} | {label:7} | "
              f"{item['difficulty']:7} | semillas {seeds:12} | "
              f"golpes med {item['hits_median']:g} peor {item['hits_worst']:2} "
              f"({state})")
        print(f"          sin salida peor {item['sealed_worst']:5.2f}s "
              f"(racha {item['longest_sealed_worst']:4.2f}s) | "
              f"margen mín {item['min_gap_worst']:5.1f}px | "
              f"peligro peor {item['danger_worst']:5.2f}s | "
              f"balas máx {item['max_bullets_worst']:4}")
        print(f"          sobrevive {item['survived_runs']}/{item['runs']} | "
              f"primer golpe med "
              f"{_fmt_time(item['first_hit_median']).strip()} | "
              f"más pronto "
              f"{_fmt_time(item['first_hit_earliest']).strip()}")
        top = item["patterns"][:4]
        if top:
            text = [f"{entry['name']}({entry['hits']} golpes, "
                    f"{entry['sealed_seconds']:.2f}s cerrado)" for entry in top]
            print("          patrones: " + " | ".join(text))


def _baseline_key(item: dict) -> str:
    profile = item.get("profile", "experto")
    return f"{profile}|{item['difficulty']}|{item['song_index'] + 1}"


def build_baseline(results: list[dict], settings: dict) -> dict:
    """Crea la línea base a partir de los peores valores observados."""
    entries: dict[str, dict] = {}
    for item in summarize(results):
        entries[_baseline_key(item)] = {
            "song": item["song"],
            "seeds": item["seeds"],
            "seconds": item["seconds"],
            "hits": item["hits_worst"],
            "sealed_seconds": item["sealed_worst"],
            "longest_sealed": item["longest_sealed_worst"],
            "min_gap": item["min_gap_worst"],
            "danger_seconds": item["danger_worst"],
            "max_bullets": item["max_bullets_worst"],
        }
    return {
        "version": BASELINE_VERSION,
        "settings": settings,
        "tolerance": BASELINE_TOLERANCE,
        "entries": entries,
    }


def write_baseline(path: str, baseline: dict) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(baseline, handle, ensure_ascii=False, indent=2)


def load_baseline(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            baseline = json.load(handle)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"No se pudo leer la línea base {path}: {exc}") from None
    if baseline.get("version") != BASELINE_VERSION:
        raise SystemExit(f"Versión de línea base desconocida: "
                         f"{baseline.get('version')}")
    return baseline


def check_baseline(results: list[dict], baseline: dict) -> list[str]:
    """Devuelve infracciones de la línea base (vacío = todo bien)."""
    tolerance = {**BASELINE_TOLERANCE, **baseline.get("tolerance", {})}
    entries = baseline.get("entries", {})
    violations: list[str] = []
    for item in summarize(results):
        key = _baseline_key(item)
        base = entries.get(key)
        if base is None and item.get("profile", "experto") == "experto":
            # Compatibilidad con la línea base B3a, que no llevaba perfil.
            legacy = f"{item['difficulty']}|{item['song_index'] + 1}"
            base = entries.get(legacy)
        if base is None:
            violations.append(f"{item['song']} [{item['difficulty']}]: "
                              "sin entrada en la línea base")
            continue
        checks = (
            ("golpes", item["hits_worst"], base["hits"],
             tolerance["hits"], True),
            ("sin salida", item["sealed_worst"], base["sealed_seconds"],
             tolerance["sealed_seconds"], True),
            ("racha cerrada", item["longest_sealed_worst"],
             base["longest_sealed"], tolerance["longest_sealed"], True),
            ("peligro", item["danger_worst"], base["danger_seconds"],
             tolerance["danger_seconds"], True),
            ("margen", item["min_gap_worst"], base["min_gap"],
             tolerance["min_gap"], False),
            ("balas", item["max_bullets_worst"], base["max_bullets"],
             tolerance["max_bullets"], True),
        )
        for label, current, expected, margin, higher_is_worse in checks:
            bad = (current > expected + margin if higher_is_worse
                   else current < expected - margin)
            if bad:
                violations.append(
                    f"{item['song']} [{item['difficulty']}] semilla "
                    f"{','.join(str(s) for s in item['seeds'])}: "
                    f"{label} {current} vs línea base {expected}")
    return violations


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--difficulty", default="normal",
                        help="FÁCIL, NORMAL, DIFÍCIL, all o lista separada "
                             "por comas (por defecto NORMAL)")
    parser.add_argument("--song", default="all",
                        help="1, 2, 3… o 'all' (por defecto all)")
    parser.add_argument("--seconds", type=float, default=60.0,
                        help="segundos a simular; 0 = canción completa")
    parser.add_argument("--seed", type=int, default=1234,
                        help="semilla para ataques aleatorios")
    parser.add_argument("--seeds", default=None,
                        help="lista de semillas separadas por comas (B3a)")
    parser.add_argument("--profile", default="experto",
                        help="novato, medio, experto, all o lista por comas "
                             "(B3b)")
    parser.add_argument("--horizon", type=float, default=0.4,
                        help="segundos de previsión del bot (0.2..1.5); si no "
                             "se cambia, cada perfil usa el suyo")
    parser.add_argument("--near", type=float, default=NEAR_GAP,
                        help="margen (px) para contar un casi-golpe")
    parser.add_argument("--danger", type=float, default=DANGER_GAP,
                        help="margen (px) para contar peligro")
    parser.add_argument("--no-shoot", action="store_true",
                        help="el bot no dispara (solo mide esquiva)")
    parser.add_argument("--summary", action="store_true",
                        help="imprime el resumen agregado por canción")
    parser.add_argument("--write-baseline", default=None,
                        help="guarda una línea base JSON con el peor caso")
    parser.add_argument("--fail-on", default=None,
                        help="compara contra una línea base JSON y falla si empeora")
    parser.add_argument("--json", default=None,
                        help="ruta opcional para volcar las métricas")
    args = parser.parse_args()

    difficulties = resolve_difficulties(args.difficulty)
    try:
        profiles = resolve_profiles(args.profile)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    seeds = parse_seeds(args.seeds) if args.seeds is not None else [args.seed]
    game = Game()
    songs = resolve_songs(args.song, len(game.level_paths))
    results: list[dict] = []
    for difficulty in difficulties:
        for profile in profiles:
            results.extend(run_matrix(
                game, songs, difficulty, args.seconds, seeds, args.horizon,
                args.near, args.danger, shoot=not args.no_shoot,
                profile=profile))

    for result in results:
        print_report(result)

    summaries = summarize(results)
    if args.summary or len(seeds) > 1 or args.write_baseline or args.fail_on:
        print_summary(summaries)

    settings = {
        "difficulties": difficulties,
        "profiles": profiles,
        "song": args.song,
        "seconds": args.seconds,
        "seeds": seeds,
        "horizon": args.horizon,
        "near": args.near,
        "danger": args.danger,
        "shoot": not args.no_shoot,
    }

    if args.write_baseline:
        baseline = build_baseline(results, settings)
        write_baseline(args.write_baseline, baseline)
        print(f"[reach] línea base guardada en {args.write_baseline}")

    violations: list[str] = []
    if args.fail_on:
        baseline = load_baseline(args.fail_on)
        violations = check_baseline(results, baseline)
        if violations:
            print("[reach] FALLÓ la comparación con la línea base:")
            for violation in violations:
                print(f"  - {violation}")
        else:
            print(f"[reach] OK: dentro de la línea base ({args.fail_on})")

    if args.json:
        payload = {
            "settings": settings,
            "results": results,
            "summary": summaries,
        }
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        print(f"[reach] métricas guardadas en {args.json}")

    pygame.quit()
    if violations:
        raise SystemExit(1)


if __name__ == "__main__":
    sys.exit(main())

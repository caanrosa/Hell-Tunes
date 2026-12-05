"""Prueba de humo sin ventana ni audio real.

Ejecutar:  python test_smoke.py

Simula 30 segundos de partida con un reloj musical propio, comprueba que
aparezcan balas, que el jefe reciba daño, que haya cambios de fase y que las
pantallas de victoria/derrota se alcancen sin excepciones.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402
import pygame.surfarray as surfarray  # noqa: E402

from config import (BOMB_DAMAGE, FPS_OPTIONS, HEIGHT,
                    PLAYER_GRAZE_PER_POWER, WIDTH)  # noqa: E402
from Main import (GAME_OVER, LEVEL_SELECT, OPTIONS, PAUSED, PLAYING,
                  PRACTICE_MENU, TITLE, VICTORY, Game)  # noqa: E402

DT = 1 / 60


def main() -> None:
    game = Game()
    original_settings = dict(game.settings)  # la prueba no debe cambiar tus ajustes
    clock = [0.0]
    game.conductor.set_time_fn(lambda: clock[0])

    from collections import defaultdict

    keys: dict[int, bool] = defaultdict(bool)
    pygame.key.get_pressed = lambda: keys  # type: ignore[assignment]

    def step(frames: int, draw_every: int = 0) -> None:
        for frame in range(frames):
            clock[0] += DT
            game.handle_events()
            game.update(DT)
            if draw_every and frame % draw_every == 0:
                game.draw(60)

    # Menú -> selección de nivel -> partida. FÁCIL tiene teledirigido, así que
    # el piloto automático puede hacer daño suficiente para comprobar el resto.
    game.difficulty_index = 0
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(10, 10)
    assert game.state == LEVEL_SELECT, f"no se abrió la lista de niveles: {game.state}"
    assert len(game.level_paths) >= 3, "faltan canciones/niveles en assets/songs"
    from audio_analysis import _cache_path
    assert _cache_path(game.level_paths[0]) != _cache_path(game.level_paths[1]), \
        "la caché de análisis se comparte entre canciones"
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
    step(2)
    assert game.level_index == 1, "la flecha derecha no cambió de nivel"
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT))
    step(2)
    assert game.level_index == 0, "la flecha izquierda no volvió al nivel anterior"
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(10, 10)
    assert game.state == PLAYING, f"estado inesperado: {game.state}"
    from audio_analysis import SECTION_NAMES
    # El análisis debe traer estructura y fuerza de onsets.
    assert game.analysis.onset_strength is not None, "faltan fuerzas de onset"
    assert len(game.analysis.onset_strength) == len(game.analysis.onset_times), \
        "las fuerzas de onset no están alineadas"
    assert game.analysis.section_times is not None and len(game.analysis.section_times), \
        "faltan secciones detectadas"
    assert all(b > a for a, b in zip(game.analysis.section_times,
                                     game.analysis.section_times[1:])), \
        "las secciones no están ordenadas"
    assert game.conductor.state.section in SECTION_NAMES, \
        f"sección desconocida: {game.conductor.state.section}"
    # El piloto automático no esquiva: vidas altas para que la prueba no
    # dependa de la suerte y se centre en patrones, daño y estados.
    game.player.lives = 99

    # Disparar y esquivar durante 30 s musicales.
    keys[pygame.K_z] = True
    max_enemy_bullets = 0
    for frame in range(1800):
        # Piloto automático elemental: colocarse bajo el jefe para disparar.
        target = game.enemy.rect.centerx
        keys[pygame.K_RIGHT] = game.player.centerx < target - 12
        keys[pygame.K_LEFT] = game.player.centerx > target + 12
        clock[0] += DT
        game.update(DT)
        if frame % 15 == 0:
            game.draw(60)
        max_enemy_bullets = max(max_enemy_bullets, len(game.enemy.bullets))

    print(f"[smoke] balas jefe máx: {max_enemy_bullets}")
    print(f"[smoke] vida jefe: {game.enemy.health}/{game.enemy.max_health}, "
          f"puntos: {game.score}, roces: {game.player.graze}, "
          f"vidas: {game.player.lives}, estado: {game.state}")
    assert max_enemy_bullets > 20, "el jefe no disparó patrones"
    assert game.enemy.health < game.enemy.max_health * 0.8, "el jugador no hizo daño suficiente"
    assert game.conductor.state.beat_index > 50, "no se detectaron beats"
    assert game.enemy.accent_count > 0, "los onsets no dispararon acentos"
    assert game.conductor.state.accent_strength >= 0.0
    assert game.enemy.max_tier == 1, "FÁCIL no aplicó su techo de tier"
    assert game.enemy.homing_cap == 0, "FÁCIL no bloqueó los perseguidores"

    # Setpiece de sección: se agenda con aviso y dispara tras el retardo.
    game.enemy.bullets.clear()
    game.enemy.transition = 0.0
    game.enemy._setpiece_cooldown = 0.0
    fake_state = game.conductor.state
    fake_state.section_change = True
    fake_state.phrase_event = True
    game.enemy.update(DT, WIDTH, HEIGHT, fake_state)
    assert game.enemy._setpiece_timer > 0, "el setpiece no se agendó"
    for _ in range(50):
        game.enemy.update(DT, WIDTH, HEIGHT, fake_state)
    assert game.enemy.setpiece_count > 0, "el setpiece no llegó a disparar"
    game.enemy.bullets.clear()
    game.enemy._setpiece_timer = 0.0
    game.enemy._setpiece_kind = None

    # Tempo: la corrección de octavas debe rescatar canciones lentas a 43 BPM.
    from audio_analysis import _normalize_bpm
    assert abs(_normalize_bpm(43.05) - 172.2) < 0.1, "no se corrigió el submúltiplo"
    assert abs(_normalize_bpm(75.0) - 150.0) < 0.1, "no se corrigió el tempo lento"
    assert abs(_normalize_bpm(280.0) - 140.0) < 0.1, "no se corrigió el tempo rápido"

    # Catálogo: todos los patrones declarados deben tener preferencia musical.
    from patterns import BAND_OF_CLASS, BY_TIER
    catalog = {cls for classes in BY_TIER.values() for cls in classes}
    assert len(catalog) >= 18, f"catálogo corto: {len(catalog)} patrones"
    assert catalog == set(BAND_OF_CLASS), "hay patrones sin banda asignada"

    # Bandas espectrales: el analysis nuevo debe traer graves/medios/agudos.
    bands = game.analysis.bands
    assert bands is not None and bands.shape[1] == 3, "faltan bandas espectrales"
    assert len(bands) == len(game.analysis.energy), "bandas desalineadas con la energía"
    music = game.conductor.state
    assert all(0.0 <= v <= 1.0 for v in (music.bass, music.mid, music.high))

    # Anti-repetición: variedad y nunca el mismo patrón dos veces seguidas.
    history = game.enemy.attack_history
    assert len(set(history)) >= 4, f"poca variedad de patrones: {history[:20]}"
    repeats = [(i, a) for i, (a, b) in enumerate(zip(history, history[1:])) if a == b]
    assert not repeats, f"patrón repetido seguido en {repeats}: {history}"

    # El parpadeo del jefe debe recortarse a su sprite (mismo alpha), no un rectángulo.
    assert (surfarray.array_alpha(game.enemy.flash_image)
            == surfarray.array_alpha(game.enemy.image)).all(), "flash con rectángulo opaco"
    # También el tinte del cambio de fase.
    assert (surfarray.array_alpha(game.enemy._sprite_tint(120))
            == surfarray.array_alpha(game.enemy.image)).all(), \
        "el cambio de fase vuelve a pintar la hitbox completa"

    # Los ataques circulares salen del centro del sprite.
    from patterns import RingAttack

    game.enemy.bullets.clear()
    RingAttack(game.enemy, game.conductor.state).fire(0.0)
    assert game.enemy.bullets, "el anillo no disparó"
    assert all(abs(b.y - game.enemy.rect.centery) < 1 for b in game.enemy.bullets)

    # La bomba limpia balas pero no toca la vida del jefe.
    assert BOMB_DAMAGE == 0
    hp_before = game.enemy.health
    game.use_bomb()
    assert game.enemy.health == hp_before, "la bomba sigue haciendo daño al jefe"

    # Teledirigido en FÁCIL: la tecla C lo activa y desactiva.
    assert game.player.homing
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_c))
    step(2)
    assert not game.player.homing
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_c))
    step(2)
    assert game.player.homing

    # El power sube más rápido: cada 20 roces.
    game.player.power = 1
    game.player.graze = PLAYER_GRAZE_PER_POWER - 1
    game.player.add_graze()
    assert game.player.power == 2, "el power no subió al llegar a 20 roces"

    # Fase 2 y victoria (se aísla al jugador para que no muera por balas
    # residuales mientras comprobamos las transiciones del jefe).
    game.player.invuln = 30.0
    game.enemy.health = int(game.enemy.max_health * 0.6)
    game.enemy.take_damage(int(game.enemy.max_health * 0.1))
    step(10, 5)
    assert game.enemy.phase == 2, f"fase inesperada: {game.enemy.phase}"
    game.enemy.transition = 0.0  # la bomba pudo dejar invulnerabilidad activa
    game.enemy.take_damage(10**6)
    step(180, 30)
    assert game.state == VICTORY, f"no se llegó a victoria: {game.state}"
    assert game.run_time > 0, "no se registró el tiempo de partida"
    assert game.max_combo >= 1.0, "combo máximo inválido"
    song_key = os.path.basename(game.song_path)
    assert game.best_scores.get(song_key, 0) == game.best, \
        "el récord no quedó guardado por canción"

    # Reinicio y derrota.
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r))
    step(10, 5)
    assert game.state == PLAYING
    game.player.lives = 1
    game.player.invuln = 0
    assert game.player.take_damage()
    step(2, 1)
    assert game.state == GAME_OVER, f"no se llegó a game over: {game.state}"

    # Opciones: volumen, FPS, silencio y navegación.
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    step(2)
    assert game.state == LEVEL_SELECT
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    step(2)
    assert game.state == TITLE
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_o))
    step(2)
    assert game.state == OPTIONS

    music_before = game.settings["music_volume"]
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
    step(2)
    assert game.settings["music_volume"] > music_before
    for _ in range(2):  # fila de FPS
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN))
    step(4)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
    step(2)
    assert game.settings["fps"] in FPS_OPTIONS
    assert game.target_fps == game.settings["fps"]

    # Sincronía: la última fila ajusta el offset de audio en pasos de 10 ms.
    game.settings["audio_offset_ms"] = 0
    game.conductor.set_audio_offset(0.0)
    game.options_index = 4
    game.adjust_option(1)
    assert game.settings["audio_offset_ms"] == 10, "la sincronía no subió"
    assert abs(game.conductor.audio_offset - 0.01) < 1e-6, \
        "el offset no llegó al conductor"
    game.adjust_option(-1)
    assert game.settings["audio_offset_ms"] == 0, "la sincronía no volvió a 0"

    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m))
    step(2)
    assert game.sound.muted
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m))
    step(2)
    assert not game.sound.muted
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    step(2)
    assert game.state == TITLE

    # Pausa -> menú principal.
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(2)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(2)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p))
    step(2)
    assert game.state == PAUSED, "no se entró en pausa"
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_q))
    step(2)
    assert game.state == TITLE

    # Scrubber de depuración: saltos de un beat y de 5 s, y reanudación.
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(2)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(2)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB))
    step(2)
    assert game.debug
    beat_len = 60.0 / game.analysis.bpm
    before = game.conductor.state.time
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2, mod=0))
    step(2)
    assert game.conductor.scrubbing, "no se entró en modo scrub"
    assert abs((game.conductor.state.time - before) - beat_len) < 0.5
    game.draw(60)  # el overlay del scrubber también debe dibujar
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_3, mod=0))
    step(2)
    assert abs(game.conductor.state.time - (before + beat_len - 5.0)) < 0.6
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_l))
    step(2)
    assert not game.conductor.scrubbing, "L no reanudó el reloj"

    # Auto-repetición: mantener 2 hace que el salto de beat se repita solo.
    game.debug = True
    hold_before = game.conductor.state.time
    keys[pygame.K_2] = True
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2, mod=0))
    step(1)
    first_jump = game.conductor.state.time
    assert abs((first_jump - hold_before) - beat_len) < 0.5, \
        "el primer salto con 2 no fue de un beat"
    step(40)  # ~0.67 s: supera el retardo y repite varias veces
    keys[pygame.K_2] = False
    step(1)
    assert game.conductor.state.time > first_jump + beat_len * 2, \
        "mantener 2 no repitió el salto automáticamente"
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_l))
    step(2)
    assert not game.conductor.scrubbing

    # Pantalla completa y vuelta a ventana con resolución del escritorio.
    game.set_display_mode(True)
    assert game.fullscreen
    game.draw(60)
    game.set_display_mode(False)
    assert not game.fullscreen
    game.draw(60)

    # En NORMAL el teledirigido no existe ni con C.
    game.difficulty_index = 1
    game.new_run(start_state=TITLE)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(2)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(2)
    assert not game.player.homing
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_c))
    step(2)
    assert not game.player.homing

    # ------------------------------------------------------------------
    # Techo de tier y tope de homing por dificultad.
    # ------------------------------------------------------------------
    from dataclasses import replace

    from config import DIFFICULTIES, DIFFICULTY_ORDER

    high = replace(game.conductor.state, tier=3, intensity=1.0, beat=False,
                   downbeat=False, accent=False, section_change=False,
                   phrase_event=False)
    for name, expected in (("FÁCIL", 1), ("NORMAL", 2), ("DIFÍCIL", 3)):
        game.difficulty_index = DIFFICULTY_ORDER.index(name)
        game.new_run(start_state=PLAYING)
        cfg = DIFFICULTIES[name]
        assert cfg["tier_cap"] == expected
        assert game.enemy.max_tier == expected, f"{name} no recibió su techo"
        assert game.enemy.homing_cap == cfg["homing_cap"]
        assert game.enemy.pattern_budget == cfg["pattern_budget"], \
            f"{name} no recibió su presupuesto de patrones"

        # Un estado musical de tier 3 debe recortarse al techo del nivel.
        game.enemy.update(DT, WIDTH, HEIGHT, high)
        assert game.enemy.last_tier == expected, \
            f"{name} usó tier {game.enemy.last_tier} en vez de {expected}"

        # El tope de perseguidores se respeta; el excedente sale recto.
        game.enemy.bullets.clear()
        if cfg["homing_cap"] <= 0:
            bullet = game.enemy.spawn(0.0, 100.0, homing=1.0)
            assert bullet is not None and bullet.homing == 0.0, \
                f"{name} permitió homing con tope 0"
        else:
            for _ in range(cfg["homing_cap"]):
                game.enemy.spawn(0.0, 100.0, homing=1.0)
            extra = game.enemy.spawn(0.0, 100.0, homing=1.0)
            assert extra is not None and extra.homing == 0.0, \
                f"{name} superó su tope de homing"

    # Los acentos medios solo se ven; los fuertes disparan tras el aviso.
    game.difficulty_index = DIFFICULTY_ORDER.index("DIFÍCIL")
    game.new_run(start_state=PLAYING)
    game.enemy.bullets.clear()
    game.enemy._last_tier = game.enemy.max_tier  # evita el anillo de "drop"
    medium = replace(high, accent=True, accent_strength=0.42)
    game.enemy.update(DT, WIDTH, HEIGHT, medium)
    assert game.enemy.medium_accent_count == 1
    assert not game.enemy.bullets, "un acento medio disparó balas"

    strong = replace(high, accent=True, accent_strength=0.9)
    game.enemy.update(DT, WIDTH, HEIGHT, strong)
    assert game.enemy._accent_timer > 0.0, "el acento fuerte no se telegrafió"
    for _ in range(12):
        game.enemy.update(DT, WIDTH, HEIGHT, strong)
    assert game.enemy.accent_count > 0 and game.enemy.bullets, \
        "el acento fuerte no llegó a disparar"

    # ------------------------------------------------------------------
    # A1: histéresis de tier, presupuesto de patrones y ventana de respiro.
    # ------------------------------------------------------------------
    from conductor import TIER_DOWN, TIER_UP, next_tier

    # Dentro de la banda de histéresis el tier no cambia; fuera, sí.
    assert next_tier(0, TIER_UP[0]) == 1
    assert next_tier(1, TIER_UP[1] - 0.01) == 1
    assert next_tier(1, TIER_DOWN[0] - 0.01) == 0
    assert next_tier(2, TIER_UP[2] - 0.01) == 2
    assert next_tier(2, TIER_UP[2]) == 3
    assert next_tier(2, TIER_DOWN[1] - 0.01) == 1
    assert next_tier(3, TIER_DOWN[2] + 0.01) == 3
    assert next_tier(3, TIER_DOWN[2] - 0.01) == 2

    # La recuperación solo sobrevive si el tier efectivo llega a 2.
    assert not replace(game.conductor.state, tier=1, recovery=True).recovery
    assert replace(game.conductor.state, tier=2, recovery=True).recovery

    class _BusyAttack:
        """Patrón vivo mínimo para llenar el presupuesto sin disparar."""

        done = False

        def update(self, dt: float) -> None:
            pass

    for name in ("FÁCIL", "NORMAL", "DIFÍCIL"):
        game.difficulty_index = DIFFICULTY_ORDER.index(name)
        game.new_run(start_state=PLAYING)
        enemy = game.enemy
        enemy._last_tier = enemy.max_tier
        enemy._last_beat = -1
        enemy.active_attacks = [_BusyAttack()
                                for _ in range(enemy.pattern_budget)]
        beat = replace(high, tier=enemy.max_tier, beat=True, beat_index=8,
                       recovery=False)
        history_before = len(enemy.attack_history)
        enemy.update(DT, WIDTH, HEIGHT, beat)
        assert len(enemy.active_attacks) == enemy.pattern_budget, \
            f"{name} superó su presupuesto de patrones"
        assert len(enemy.attack_history) == history_before, \
            f"{name} encadenó un patrón con el presupuesto lleno"

    # En el compás de respiro no se lanzan patrones nuevos.
    for name in ("NORMAL", "DIFÍCIL"):
        game.difficulty_index = DIFFICULTY_ORDER.index(name)
        game.new_run(start_state=PLAYING)
        enemy = game.enemy
        enemy._last_tier = enemy.max_tier
        enemy._last_beat = -1
        enemy.active_attacks.clear()
        recovery = replace(high, tier=enemy.max_tier, beat=True,
                           beat_index=8, recovery=True)
        history_before = len(enemy.attack_history)
        enemy.update(DT, WIDTH, HEIGHT, recovery)
        assert enemy.last_recovery is True
        assert len(enemy.attack_history) == history_before, \
            f"{name} encadenó patrones durante el respiro"

    # ------------------------------------------------------------------
    # A3: matriz de roles. A4: patrones de riesgo retocados.
    # ------------------------------------------------------------------
    import random as _random

    import patterns as _patterns
    from patterns import (BarrierAttack, CurtainAttack, HomingCometAttack,
                          HomingFanAttack, ROLE_CAP, pick_attacks,
                          role_allows, role_of)

    # Reglas puras: topes por rol y conflictos que cierran todas las salidas.
    assert role_of(BarrierAttack) == "wall"
    assert role_of(CurtainAttack) == "wall"
    assert role_of(HomingCometAttack) == "homing"
    assert role_of(HomingFanAttack) == "homing"
    assert ROLE_CAP["wall"] == 1 and ROLE_CAP["homing"] == 1
    assert not role_allows("wall", ["wall"])
    assert not role_allows("homing", ["homing"])
    assert not role_allows("wall", ["homing"])
    assert not role_allows("homing", ["wall"])
    assert role_allows("radial", ["wall"])
    assert role_allows("rain", ["wall", "radial"])
    assert not role_allows("rain", ["rain", "rain"])

    state2 = replace(high, tier=2, beat=False, downbeat=False)
    state3 = replace(high, tier=3, beat=False, downbeat=False)
    game.difficulty_index = DIFFICULTY_ORDER.index("NORMAL")
    game.new_run(start_state=PLAYING)
    enemy = game.enemy

    # Con un muro vivo no se elige otro muro ni un perseguidor.
    enemy.active_attacks = [BarrierAttack(enemy, state2)]
    expected_rejected = sum(
        1 for cls in _patterns.BY_TIER[2]
        if not role_allows(role_of(cls), ["wall"]))
    assert expected_rejected >= 3, "el pool de NORMAL no ejercita la matriz"
    rejected_before = enemy.role_rejected
    for seed in range(8):
        chosen = pick_attacks(enemy, state2, _random.Random(seed))
        assert chosen, "la matriz dejó el tier 2 sin opciones con un muro vivo"
        assert all(role_of(type(a)) not in ("wall", "homing")
                   for a in chosen), "la matriz permitió muro + perseguidor"
    assert enemy.role_rejected - rejected_before == expected_rejected * 8

    # Si solo quedan roles bloqueados, el beat se salta y se contabiliza.
    saved_pool = _patterns.BY_TIER[2]
    _patterns.BY_TIER[2] = (BarrierAttack,)
    try:
        before = enemy.role_blocked
        assert pick_attacks(enemy, state2, _random.Random(0)) == []
        assert enemy.role_blocked == before + 1
    finally:
        _patterns.BY_TIER[2] = saved_pool

    # La integración en Enemy.update también respeta la matriz.
    game.new_run(start_state=PLAYING)
    enemy = game.enemy
    enemy._last_tier = 2
    enemy._last_beat = -1
    enemy.active_attacks = [BarrierAttack(enemy, state2)]
    beat2 = replace(state2, beat=True, beat_index=8)
    enemy.update(DT, WIDTH, HEIGHT, beat2)
    assert len(enemy.active_attacks) == 2, \
        "el jefe no encadenó un patrón compatible con el muro"
    assert role_of(type(enemy.active_attacks[-1])) not in ("wall", "homing")

    # A4: la barrera deja más margen y la cortina menos escalones.
    assert BarrierAttack.interval >= 1.2
    assert CurtainAttack.interval >= 1.2

    game.difficulty_index = DIFFICULTY_ORDER.index("DIFÍCIL")
    game.new_run(start_state=PLAYING)
    enemy = game.enemy

    enemy.bullets.clear()
    BarrierAttack(enemy, state2).fire(0.0)
    xs = sorted(b.x for b in enemy.bullets)
    biggest_gap = max(b - a for a, b in zip(xs, xs[1:]))
    assert biggest_gap >= 150, "la barrera sigue teniendo un hueco demasiado justo"

    enemy.bullets.clear()
    CurtainAttack(enemy, state2).fire(0.0)
    ys = [b.y for b in enemy.bullets]
    assert max(ys) - min(ys) <= 90, "la cortina conserva demasiados escalones"

    # Los perseguidores giran y viven menos: presión clara, no órbita eterna.
    for attack, max_turn, max_life in ((HomingCometAttack, 0.85, 5.5),
                                       (HomingFanAttack, 0.7, 4.5)):
        enemy.bullets.clear()
        attack(enemy, state3).fire(0.0)
        homers = [b for b in enemy.bullets if b.homing]
        assert homers, f"{attack.name} no lanzó perseguidores"
        assert max(b.homing for b in homers) <= max_turn + 1e-9
        assert max(b.life for b in homers) <= max_life + 1e-9

    # ------------------------------------------------------------------
    # Modo práctica: entrada desde título y pausa, fase, minuto e invuln.
    # ------------------------------------------------------------------
    game.return_to_menu()
    assert game.state == TITLE and not game.practice_mode
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p))
    step(2)
    assert game.state == PRACTICE_MENU, "P no abrió la práctica desde el título"
    game.draw(60)  # el panel de práctica debe dibujarse sin errores
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    step(2)
    assert game.state == TITLE

    # Pausa -> práctica (los valores iniciales salen de la partida actual).
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(2)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(2)
    assert game.state == PLAYING
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p))
    step(2)
    assert game.state == PAUSED
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p))
    step(2)
    assert game.state == PRACTICE_MENU, "P no abrió la práctica desde la pausa"

    # Elegir fase 2, minuto 30 s e invulnerabilidad desde el panel.
    game.practice_menu_index = 0
    game.practice_phase = 1
    game.adjust_practice_option(1)
    assert game.practice_phase == 2, "la fase no subió"
    game.practice_menu_index = 1
    game.practice_time = 30.0
    game.adjust_practice_option(1)
    assert abs(game.practice_time - 40.0) < 1e-6, "el minuto no avanzó 10 s"

    # Mantener →/← en MINUTO repite el salto; en FASE no debe repetirse.
    game.practice_menu_index = 0
    game.practice_phase = 1
    keys[pygame.K_RIGHT] = True
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
    step(1)
    first_phase = game.practice_phase
    step(30)
    keys[pygame.K_RIGHT] = False
    step(2)
    assert first_phase == 2 and game.practice_phase == 2, \
        "mantener → repitió el cambio de fase"

    game.practice_menu_index = 1
    game.practice_time = 10.0
    keys[pygame.K_RIGHT] = True
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
    step(1)
    assert game.practice_time >= 19.5, "→ no movió el minuto"
    hold_from = game.practice_time
    step(30)
    assert game.practice_time > hold_from + 9.0, \
        "mantener → no repitió el salto de minuto"
    keys[pygame.K_RIGHT] = False
    step(2)
    stopped = game.practice_time
    step(10)
    assert abs(game.practice_time - stopped) < 1e-6, \
        "soltar → no detuvo la repetición"

    keys[pygame.K_LEFT] = True
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT))
    step(30)
    keys[pygame.K_LEFT] = False
    step(2)
    assert 0.0 <= game.practice_time <= game._duration() - 1.0
    game.practice_phase = 2
    game.practice_time = 40.0

    game.practice_menu_index = 2
    game.practice_invulnerable = False
    game.adjust_practice_option(1)
    assert game.practice_invulnerable, "la invulnerabilidad no se activó"

    game.practice_menu_index = 3  # EMPEZAR
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    game.handle_events()
    assert game.state == PLAYING, "no arrancó la práctica"
    assert game.practice_mode, "la partida no quedó marcada como práctica"
    assert game.enemy.phase == 2, f"fase de práctica inesperada: {game.enemy.phase}"
    assert game.player.invulnerable, "la invulnerabilidad no llegó al jugador"
    # El reloj de prueba es independiente del offset de arranque: se alinea.
    clock[0] = game.practice_time
    step(3)
    assert game.practice_time >= 39.5, "la práctica no arrancó en el minuto elegido"
    game.draw(60)  # overlay de práctica + HUD con etiqueta PRÁCTICA
    game.state = PAUSED
    game.draw(60)  # panel de pausa en modo práctica
    game.state = PLAYING

    # La práctica no suma puntos ni daña al jugador si está invulnerable.
    game.score = 0
    game._award(10_000)
    assert game.score == 0, "la práctica sigue sumando puntos"
    game.use_bomb()
    assert game.score == 0, "la bomba puntúa en práctica"
    lives_before = game.player.lives
    game.player.invuln = 0.0
    assert not game.player.take_damage(), "el jugador invulnerable recibió daño"
    assert game.player.lives == lives_before

    # Atajos en partida: I alterna invulnerabilidad, 1/2/3 cambia la fase y
    # ] salta 10 s (en práctica, sin depuración activa).
    game.debug = False
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_i))
    step(1)
    assert not game.player.invulnerable
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_i))
    step(1)
    assert game.player.invulnerable

    for key, expected in ((pygame.K_1, 1), (pygame.K_2, 2), (pygame.K_3, 3)):
        game.enemy.bullets.clear()
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
        step(1)
        assert game.enemy.phase == expected, f"la tecla {key} no puso la fase {expected}"

    before_time = game.practice_time
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_PERIOD))
    game.handle_events()
    assert game.practice_time >= before_time + 9.0, " . no saltó 10 s"
    clock[0] = game.practice_time
    step(1)

    # La coma retrocede 10 s con el mismo límite de la canción.
    forward_time = game.practice_time
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_COMMA))
    game.handle_events()
    assert game.practice_time <= forward_time - 9.0, " , no retrocedió 10 s"
    clock[0] = game.practice_time
    step(1)

    # Mantener . repite el salto de 10 s sin recargar la pista en cada paso.
    hold_start = game.practice_time
    keys[pygame.K_PERIOD] = True
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_PERIOD))
    step(1)
    step(30)  # supera el retardo y encadena varios pasos de 10 s
    assert game.practice_time > hold_start + 10.0, \
        "mantener . no repitió el salto de minuto"
    keys[pygame.K_PERIOD] = False
    step(2)
    assert not game.conductor.scrubbing, " . no reanudó la música al soltar"
    clock[0] = game.practice_time

    # Reabrir el panel desde una práctica pausada no debe sobrescribir el
    # minuto que se acaba de elegir con ←/→.
    game.state = PAUSED
    game.open_practice_menu(PAUSED)
    game.practice_menu_index = 1
    game.practice_time = 20.0
    game.adjust_practice_option(1)
    assert abs(game.practice_time - 30.0) < 1e-6
    step(2)
    assert abs(game.practice_time - 30.0) < 1e-6, \
        "el panel de práctica sobrescribió el minuto elegido"
    game.close_practice_menu()
    game.state = PLAYING
    step(1)

    # TAB alterna la depuración (F3 queda como alias).
    game.debug = False
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB))
    step(1)
    assert game.debug, "TAB no activó la depuración"
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB))
    step(1)
    assert not game.debug

    # Resultado de práctica: no guarda récord ni modifica el mejor.
    game.practice_mode = True
    game.score = 12_345
    best_before = game.best
    bests_before = dict(game.best_scores)
    game.finish_run(True)
    assert game.state == VICTORY
    assert not game.new_best, "la práctica marcó un récord"
    assert game.best == best_before, "la práctica cambió el mejor"
    assert game.best_scores == bests_before, "la práctica tocó la tabla de récords"

    game.return_to_menu()
    assert game.state == TITLE and not game.practice_mode

    # ------------------------------------------------------------------
    # B2: bot de alcanzabilidad (esquiva local + informe).
    # B3a: multi-semilla, resumen y atribución por patrón.
    # ------------------------------------------------------------------
    from types import SimpleNamespace

    from Bullet import Bullet as _Bullet
    from dodge_bot import PROFILES, DodgeBot, resolve_profiles
    from reachability_report import (
        bullet_gap,
        build_baseline,
        check_baseline,
        resolve_difficulties,
        run_matrix as _run_matrix,
        simulate as _simulate,
        summarize as _summarize,
    )

    fake_player = SimpleNamespace(
        centerx=600, centery=700, speed=350,
        screen_width=WIDTH, screen_height=HEIGHT,
        rect=pygame.Rect(585, 685, 30, 30),
    )
    # Una bala que pasaría por encima del jugador: quedarse quieto colisiona.
    threat = _Bullet(600, 660, 0, 300, radius=6, life=5)
    fake_game = SimpleNamespace(player=fake_player,
                                enemy=SimpleNamespace(bullets=[threat]))
    bot = DodgeBot(horizon=0.4)
    chosen = bot.choose(fake_game)
    assert any(chosen.get(key) for key in
               (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN)), \
        "el bot no se apartó de una bala que iba a impactar"
    assert bot.safe_options < 17, "el bot contó como segura una ruta con impacto"

    safe_game = SimpleNamespace(player=fake_player,
                                enemy=SimpleNamespace(bullets=[]))
    bot = DodgeBot(horizon=0.4)
    chosen = bot.choose(safe_game)
    assert chosen.get(pygame.K_z), "el bot no dispara por defecto"
    assert bot.safe_options == 17, "sin balas deberían quedar todas las opciones"

    # Margen de colisión: el radio de la bala y la hitbox del jugador restan.
    gap = bullet_gap(fake_player, [threat])
    expected_gap = 40.0 - 6 - 4.5
    assert abs(gap - expected_gap) < 1e-6, f"margen de bala inesperado: {gap}"

    # Integración corta: el informe inicia la canción, simula y devuelve
    # métricas sin guardar récords.
    game.return_to_menu()
    result = _simulate(game, 0, "NORMAL", 3.0, seed=7, horizon=0.4,
                       near_gap=6.0, danger_gap=14.0, shoot=False)
    assert abs(result["seconds"] - 3.0) < 1e-6, "el bot no simuló 3 s"
    assert result["max_bullets"] > 0, "el bot no vio balas enemigas"
    assert result["safe_mean"] > 0, "el bot no registró opciones seguras"
    assert result["hits"] <= 1, f"demasiados golpes en 3 s: {result['hits']}"
    game.return_to_menu()

    # La misma semilla debe producir exactamente la misma partida: el
    # informe no depende del RNG global ni del orden de las partículas.
    repeat = _simulate(game, 0, "NORMAL", 3.0, seed=7, horizon=0.4,
                       near_gap=6.0, danger_gap=14.0, shoot=False)
    assert repeat["hits"] == result["hits"], "la simulación no es reproducible"
    assert repeat["min_gap"] == result["min_gap"], "margen no reproducible"
    assert repeat["max_bullets"] == result["max_bullets"], \
        "las balas de la simulación no son reproducibles"
    game.return_to_menu()

    # B3a: el desglose debe señalar qué estaba activo y sumar el golpe.
    blame = _simulate(game, 3, "DIFÍCIL", 60.0, seed=7, horizon=0.4,
                      near_gap=6.0, danger_gap=14.0, shoot=False)
    assert blame["hits"] >= 1, "la semilla fija debería producir un caso difícil"
    assert blame["pattern_danger"], "faltó el desglose por patrón"
    assert blame["role_danger"], "faltó el desglose por rol"
    total_hits = sum(item["hits"] for item in blame["pattern_danger"].values())
    assert total_hits >= blame["hits"], "los golpes no se atribuyeron a patrones"
    assert blame["hit_contexts"][0]["active"], \
        "el contexto del golpe no guardó patrones"
    game.return_to_menu()

    # B3a: varias semillas, resumen agregado y comparación con línea base.
    assert resolve_difficulties("all") == ["FÁCIL", "NORMAL", "DIFÍCIL"]
    assert resolve_difficulties("normal,dificil") == ["NORMAL", "DIFÍCIL"]
    matrix = _run_matrix(game, [0], "NORMAL", 3.0, [7, 42], horizon=0.4,
                         near_gap=6.0, danger_gap=14.0, shoot=False)
    assert len(matrix) == 2, "la matriz no ejecutó todas las semillas"
    summary = _summarize(matrix)
    assert summary[0]["runs"] == 2 and summary[0]["seeds"] == [7, 42]
    baseline = build_baseline(matrix, {"difficulty": "NORMAL"})
    assert check_baseline(matrix, baseline) == []
    # La línea base B3a no incluía perfil: debe seguir siendo compatible.
    legacy = dict(baseline)
    legacy["entries"] = {
        key.split("|", 1)[1]: value
        for key, value in baseline["entries"].items()
    }
    assert check_baseline(matrix, legacy) == [], \
        "la línea base antigua sin perfil dejó de ser compatible"
    bad = dict(matrix[0])
    bad["hits"] = bad["hits"] + 5
    violations = check_baseline([bad], baseline)
    assert violations, "la línea base no detectó una regresión"
    game.return_to_menu()

    # B3b: perfiles con limitaciones humanas y resumen separado por perfil.
    assert resolve_profiles("all") == ["novato", "medio", "experto"]
    assert resolve_profiles("beginner,hard") == ["novato", "experto"]
    novice_bot = DodgeBot(profile="novato", seed=7)
    assert novice_bot.reaction_delay > 0.0, "el novato no tiene reacción"
    assert novice_bot.allow_focus is False, "el novato no debería usar foco"
    assert novice_bot.horizon == PROFILES["novato"]["horizon"]
    novice = _simulate(game, 0, "NORMAL", 2.0, seed=7, horizon=0.4,
                       near_gap=6.0, danger_gap=14.0, shoot=False,
                       profile="novato")
    assert novice["profile"] == "novato", "el perfil no llegó al resultado"
    assert novice["horizon"] == PROFILES["novato"]["horizon"]
    mixed = _summarize(matrix + [novice])
    assert {item["profile"] for item in mixed} == {"experto", "novato"}
    mixed_baseline = build_baseline(
        matrix + [novice], {"difficulty": "NORMAL"})
    assert check_baseline(matrix + [novice], mixed_baseline) == []
    assert "bombs_used_worst" in mixed[0]
    game.return_to_menu()

    # B3c: política de bombas y métricas de muerte con/sin bomba disponible.
    bomber = DodgeBot(profile="experto", seed=7)
    fake_player.alive = True
    fake_player.bomb_cooldown = 0.0
    bomber.safe_options = 0
    assert bomber.wants_bomb(fake_player, 999.0), \
        "el experto no usa la bomba cuando no ve salida"
    fake_player.bomb_cooldown = 2.0
    assert not bomber.wants_bomb(fake_player, 999.0), \
        "el bot gastó una bomba en recarga"
    fake_player.bomb_cooldown = 0.0
    bomber.safe_options = 5
    assert not bomber.wants_bomb(fake_player, 999.0), \
        "el bot gastó la bomba sin necesidad"
    no_bombs = DodgeBot(profile="experto", use_bombs=False)
    no_bombs.safe_options = 0
    assert not no_bombs.wants_bomb(fake_player, 999.0), \
        "--no-bomb no desactivó la bomba"
    novice_bot.safe_options = 0
    assert not novice_bot.wants_bomb(fake_player, 20.0), \
        "el novato razonó la bomba como un experto"
    assert novice_bot.wants_bomb(fake_player, 6.0), \
        "el novato no reaccionó con la bala a punto de tocar"
    # La decisión debe llegar a las teclas: una bala a ~6 px de la hitbox
    # (el hueco que percibe el perfil) tiene que producir una pulsación de X.
    bomber_game = SimpleNamespace(
        player=fake_player,
        enemy=SimpleNamespace(
            bullets=[_Bullet(600, 683, 0, 0, radius=6, life=5)]))
    assert novice_bot.choose(bomber_game).get(pygame.K_x), \
        "el novato no pulsó X con una bala encima"

    no_bomb = _simulate(game, 0, "DIFÍCIL", 4.0, seed=7, horizon=0.4,
                        near_gap=6.0, danger_gap=14.0, shoot=False,
                        profile="experto", bombs=False)
    assert no_bomb["bombs_used"] == 0, "el modo sin bombas usó una bomba"
    assert no_bomb["bomb_available_seconds"] > 0.0
    assert no_bomb["died"] == (no_bomb["hits"] >= no_bomb["lives"])
    assert (no_bomb["died_with_bomb"] + no_bomb["died_without_bomb"]
            == int(no_bomb["died"]))
    game.return_to_menu()

    game.settings.update(original_settings)
    game.conductor.set_audio_offset(game.settings["audio_offset_ms"] / 1000.0)
    game._save_settings()
    print("[smoke] OK: análisis, niveles, práctica, patrones, fases, victoria, "
          "derrota y opciones")
    pygame.quit()


if __name__ == "__main__":
    main()

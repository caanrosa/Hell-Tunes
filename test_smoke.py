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

from Main import GAME_OVER, PLAYING, VICTORY, Game  # noqa: E402

DT = 1 / 60


def main() -> None:
    game = Game()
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

    # Menú -> partida.
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    step(10, 10)
    assert game.state == PLAYING, f"estado inesperado: {game.state}"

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

    # Fase 2 y victoria (se aísla al jugador para que no muera por balas
    # residuales mientras comprobamos las transiciones del jefe).
    game.player.invuln = 30.0
    game.enemy.health = int(game.enemy.max_health * 0.6)
    game.enemy.take_damage(int(game.enemy.max_health * 0.1))
    step(10, 5)
    assert game.enemy.phase == 2, f"fase inesperada: {game.enemy.phase}"
    game.enemy.take_damage(10**6)
    step(180, 30)
    assert game.state == VICTORY, f"no se llegó a victoria: {game.state}"

    # Reinicio y derrota.
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r))
    step(10, 5)
    assert game.state == PLAYING
    game.player.lives = 1
    game.player.invuln = 0
    assert game.player.take_damage()
    step(2, 1)
    assert game.state == GAME_OVER, f"no se llegó a game over: {game.state}"

    print("[smoke] OK: análisis, patrones, fases, victoria y game over sin errores")
    pygame.quit()


if __name__ == "__main__":
    main()

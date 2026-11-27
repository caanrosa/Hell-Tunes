"""Patrones de ataque orientados a la música.

Cada patrón es un objeto con una duración corta (1-3 s) que dispara varias
ráfagas. El jefe crea uno nuevo en cada beat fuerte; el tipo de patrón y su
densidad dependen del ``tier`` calculado por el Conductor. Así, la misma
canción produce ataques tranquilos en las estrofas y un muro de balas en el
clímax, sin cambiar una sola línea del bucle principal.
"""

from __future__ import annotations

import math
import random

from config import CYAN, MAGENTA, ORANGE, PURPLE, RED, YELLOW

TAU = math.tau
DOWN = math.pi / 2


class Attack:
    """Base para los patrones con varias ráfagas a lo largo del tiempo."""

    name = "ataque"
    tier = 0

    def __init__(self, boss, state):
        self.boss = boss
        self.state = state
        self.elapsed = 0.0
        self.next_shot = 0.0
        self.done = False
        self.density = boss.density_mult * (0.70 + 0.35 * state.intensity)
        self.speed = boss.bullet_speed_mult * (0.85 + 0.20 * state.intensity)
        # Variante discreta: espejo + ligero giro. El patrón se reconoce,
        # pero no se ve exactamente igual dos veces seguidas.
        rng = getattr(boss, "rng", None)
        self.mirror = (1 if rng.random() < 0.5 else -1) if rng else 1
        self.twist = rng.uniform(-0.4, 0.4) if rng else 0.0

    def count(self, base: int) -> int:
        return max(3, int(base * self.density))

    def update(self, dt: float) -> None:
        self.elapsed += dt
        while self.next_shot <= self.elapsed and not self.done:
            self.fire(self.next_shot)
            self.next_shot += self.interval
        if self.elapsed >= self.duration:
            self.done = True

    def fire(self, t: float) -> None:
        raise NotImplementedError

    interval = 0.2
    duration = 0.2


def _aim(boss) -> float:
    return math.atan2(boss.player.rect.centery - boss.rect.centery,
                      boss.player.rect.centerx - boss.rect.centerx)


# ---------------------------------------------------------------------------
# Nivel 0: patrones legibles, para entrar en calor.
# ---------------------------------------------------------------------------
class RingAttack(Attack):
    """Anillos radiales que giran ligeramente entre ráfagas."""

    name = "anillo"
    tier = 0
    interval = 0.75
    duration = 1.6

    def fire(self, t: float) -> None:
        n = self.count(15)
        offset = self.mirror * t * 0.9 + self.boss.angle
        for i in range(n):
            self.boss.spawn(offset + TAU * i / n, 150 * self.speed,
                            color=CYAN, radius=6, center=True)
        self.boss.shoot_sound()


class FanAttack(Attack):
    """Abanico apuntado al jugador; obliga a esquivar hacia un lado."""

    name = "abanico"
    tier = 0
    interval = 0.45
    duration = 0.95

    def fire(self, t: float) -> None:
        n = self.count(5)
        base = _aim(self.boss)
        spread = 0.95 + self.twist
        for i in range(n):
            angle = base + (i / (n - 1) - 0.5) * spread
            self.boss.spawn(angle, 215 * self.speed, color=YELLOW, radius=6, style="dart")
        self.boss.shoot_sound()


class WaveAttack(Attack):
    """Lluvia en arco con trayectorias ondeadas."""

    name = "ola"
    tier = 0
    interval = 0.40
    duration = 1.6

    def fire(self, t: float) -> None:
        n = self.count(7)
        for i in range(n):
            angle = DOWN + (i / (n - 1) - 0.5) * 1.5
            phase = i * 0.4 + self.mirror * t * 3
            self.boss.spawn(angle, 165 * self.speed, color=(110, 200, 255),
                            radius=5, wave_amp=34 + 12 * math.sin(phase), wave_freq=1.6)
        self.boss.shoot_sound()


# ---------------------------------------------------------------------------
# Nivel 1: el patrón cambia de forma.
# ---------------------------------------------------------------------------
class SpiralAttack(Attack):
    """Espiral de brazos múltiples: hay que girar alrededor de las balas."""

    name = "espiral"
    tier = 1
    interval = 0.11
    duration = 1.7

    def fire(self, t: float) -> None:
        arms = 2 if self.state.intensity < 0.6 else 3
        for i in range(arms):
            angle = self.boss.angle + i * TAU / arms + self.mirror * t * 2.2
            curve = (0.35 if self.state.tier >= 2 else 0.0) * self.mirror
            self.boss.spawn(angle, 205 * self.speed, color=MAGENTA, radius=5,
                            curve=curve, center=True)
        self.boss.angle += 0.32
        if int(t * 18) % 4 == 0:
            self.boss.shoot_sound()


class FlowerAttack(Attack):
    """Pétalos: pares de balas que se curvan en sentidos opuestos."""

    name = "flor"
    tier = 1
    interval = 0.65
    duration = 1.6

    def fire(self, t: float) -> None:
        petals = self.count(6)
        offset = random.random() * TAU
        curve_a, curve_b = (1.5, -1.2) if self.mirror > 0 else (-1.5, 1.2)
        for i in range(petals):
            angle = offset + TAU * i / petals
            self.boss.spawn(angle, 175 * self.speed, color=(255, 140, 220),
                            radius=5, curve=curve_a, life=8, center=True)
            self.boss.spawn(angle, 215 * self.speed, color=PURPLE,
                            radius=4, curve=curve_b, life=8, center=True)
        self.boss.shoot_sound()


class CrossBurstAttack(Attack):
    """Explosiones en cruz que giran y se aceleran."""

    name = "cruz"
    tier = 1
    interval = 0.45
    duration = 1.2

    def fire(self, t: float) -> None:
        offset = self.mirror * t * 0.55 + self.boss.angle
        arms = 8 if self.state.tier < 2 else 10
        for i in range(arms):
            angle = offset + TAU * i / arms
            self.boss.spawn(angle, 140 * self.speed, color=ORANGE, radius=5,
                            accel=0.55, life=7, center=True)
        self.boss.shoot_sound()


# ---------------------------------------------------------------------------
# Nivel 2 y 3: muros, perseguidores y presión constante.
# ---------------------------------------------------------------------------
class BarrierAttack(Attack):
    """Muro horizontal con un hueco cerca del jugador: hay que atravesarlo."""

    name = "barrera"
    tier = 2
    interval = 1.0
    duration = 1.8

    def fire(self, t: float) -> None:
        gap_center = self.boss.player.rect.centerx + random.uniform(-70, 70) + self.twist * 90
        gap_center = max(90, min(self.boss.screen_width - 90, gap_center))
        gap = 105 - 18 * self.state.tier
        for x in range(30, self.boss.screen_width - 20, 42):
            if abs(x - gap_center) < gap:
                continue
            self.boss.spawn(DOWN, 210 * self.speed, x=x, y=-20,
                            color=RED, radius=6, style="dart", life=8)
        self.boss.shoot_sound()


class ScatterAttack(Attack):
    """Lluvia aleatoria que acelera: castiga quedarse quieto."""

    name = "lluvia"
    tier = 2
    interval = 0.20
    duration = 1.5

    def fire(self, t: float) -> None:
        n = max(1, self.count(2))
        for _ in range(n):
            x = random.uniform(60, self.boss.screen_width - 60)
            angle = DOWN + random.uniform(-0.75, 0.75) + self.twist * 0.3
            self.boss.spawn(angle, 120 * self.speed, x=x, y=-15,
                            color=YELLOW, radius=4, accel=0.9, life=7)
        if int(t * 8) % 3 == 0:
            self.boss.shoot_sound()


class HomingCometAttack(Attack):
    """Cometas que persiguen al jugador, acompañadas de un anillo."""

    name = "cometas"
    tier = 3
    interval = 0.8
    duration = 1.2

    def fire(self, t: float) -> None:
        for i in range(2):
            angle = _aim(self.boss) + (i - 0.5) * 0.8 * self.mirror
            self.boss.spawn(angle, 165 * self.speed, color=(255, 255, 255),
                            radius=7, homing=1.1, life=7)
        n = self.count(12)
        for i in range(n):
            self.boss.spawn(TAU * i / n + self.mirror * t, 195 * self.speed,
                            color=RED, radius=5, center=True)
        self.boss.shoot_sound()


class DoubleRingAttack(Attack):
    """Dos anillos contrarrotantes con balas que ondean."""

    name = "doble anillo"
    tier = 2
    interval = 0.6
    duration = 1.3

    def fire(self, t: float) -> None:
        n = self.count(12)
        for i in range(n):
            a = TAU * i / n + self.mirror * t * 0.8
            self.boss.spawn(a, 185 * self.speed, color=CYAN, radius=5,
                            wave_amp=18, wave_freq=3.0, center=True)
            self.boss.spawn(-a + self.mirror * t, 155 * self.speed,
                            color=MAGENTA, radius=5, curve=0.6 * self.mirror,
                            center=True)
        self.boss.shoot_sound()


BY_TIER = {
    0: (RingAttack, FanAttack, WaveAttack),
    1: (RingAttack, SpiralAttack, FlowerAttack, CrossBurstAttack, FanAttack),
    2: (SpiralAttack, FlowerAttack, CrossBurstAttack, BarrierAttack,
        ScatterAttack, DoubleRingAttack),
    3: (BarrierAttack, HomingCometAttack, DoubleRingAttack,
        SpiralAttack, ScatterAttack),
}

# Cuanto más alto el tier, más patrones simultáneos (en Enemy).
SIMULTANEOUS = (1, 1, 1, 1)


# Preferencia musical: los graves "pesan" (anillos y muros), los agudos
# "chispean" (espirales y lluvia), los medios mantienen el resto.
BAND_PREFERENCE = {
    "bass": (RingAttack, BarrierAttack, CrossBurstAttack, DoubleRingAttack),
    "high": (SpiralAttack, FanAttack, WaveAttack, ScatterAttack),
    "mid": (FlowerAttack, HomingCometAttack),
}
BAND_OF_CLASS = {cls: band for band, classes in BAND_PREFERENCE.items() for cls in classes}


def dominant_band(state) -> str:
    """Etiqueta de color de la música en este frame."""
    bass = getattr(state, "bass", 0.5)
    high = getattr(state, "high", 0.5)
    # Las bandas están correlacionadas: basta una diferencia pequeña para
    # que el color musical cambie (0.045 ≈ terciles tras equilibrar bandas).
    if high - bass > 0.045:
        return "high"
    if bass - high > 0.045:
        return "bass"
    return "mid"


def pick_attacks(boss, state, rng: random.Random | None = None) -> list[Attack]:
    """Elige patrones con sesgo por banda y sin repetir los recientes."""
    rng = rng or random
    options = list(BY_TIER[max(0, min(3, state.tier))])
    active = {type(a) for a in boss.active_attacks}
    recent = getattr(boss, "recent_attacks", ())
    band = dominant_band(state)

    last_cls = recent[-1][1] if recent else None
    weighted: list[tuple[type[Attack], float]] = []
    for cls in options:
        weight = 2.2 if BAND_OF_CLASS.get(cls) == band else 0.5
        # Un patrón ya activo se penaliza, pero no se prohibe: si no hubiera
        # alternativa, mejor solaparlo que repetir el inmediatamente anterior.
        if cls in active:
            weight *= 0.35
        if cls is last_cls:
            weight = 0.0
        else:
            for i, (_, recent_cls) in enumerate(recent):
                if recent_cls is cls:
                    age = len(recent) - i
                    weight *= {2: 0.12, 3: 0.4}.get(age, 0.8)
                    break
        weighted.append((cls, weight))

    if sum(w for _, w in weighted) <= 1e-6:
        # No hay alternativa (tier con un solo patrón): se permite repetir.
        weighted = [(cls, 1.0) for cls in options]

    count = min(SIMULTANEOUS[state.tier], len(weighted))
    pool = list(weighted)
    chosen: list[type[Attack]] = []
    for _ in range(count):
        roll = rng.random() * sum(w for _, w in pool)
        accumulated = 0.0
        for i, (cls, weight) in enumerate(pool):
            accumulated += weight
            if roll <= accumulated:
                chosen.append(cls)
                pool.pop(i)
                break
        else:
            chosen.append(pool.pop(0)[0])
    return [cls(boss, state) for cls in chosen]

"""Patrones de ataque orientados a la música.

Cada patrón es un objeto con una duración corta (1-3 s) que dispara varias
ráfagas. El jefe crea uno nuevo en cada beat fuerte; el tipo de patrón y su
densidad dependen del ``tier`` calculado por el Conductor. Así, la misma
canción produce ataques tranquilos en las estrofas y un muro de balas en el
clímax, sin cambiar una sola línea del bucle principal.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections import Counter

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


class GapRingAttack(Attack):
    """Anillo con un hueco apuntado al jugador: enseña a colocarse."""

    name = "anillo roto"
    tier = 0
    interval = 0.80
    duration = 1.6

    def fire(self, t: float) -> None:
        n = self.count(17)
        base = _aim(self.boss)
        gap = 0.50 + 0.18 * self.state.intensity
        offset = self.boss.angle * 0.2 + self.mirror * t * 0.35
        for i in range(n):
            angle = offset + TAU * i / n
            diff = (angle - base + math.pi) % TAU - math.pi
            if abs(diff) < gap:
                continue
            self.boss.spawn(angle, 150 * self.speed, color=CYAN,
                            radius=6, center=True)
        self.boss.shoot_sound()


class TwinFanAttack(Attack):
    """Dos abanicos que se abren a los lados, dejando el centro estrecho."""

    name = "doble abanico"
    tier = 0
    interval = 0.55
    duration = 1.1

    def fire(self, t: float) -> None:
        base = _aim(self.boss)
        n = max(2, self.count(4))
        spread = 0.42 + 0.12 * self.state.intensity
        for side in (-1, 1):
            for i in range(n):
                angle = (base + side * (0.16 + spread * i / (n - 1))
                         + self.twist * 0.25)
                self.boss.spawn(angle, 205 * self.speed, color=YELLOW,
                                radius=5, style="dart")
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


class PinwheelAttack(Attack):
    """Molinete de cuatro brazos con curvatura alterna."""

    name = "molinete"
    tier = 1
    interval = 0.30
    duration = 1.5

    def fire(self, t: float) -> None:
        arms = 4
        for k in range(arms):
            angle = self.boss.angle + k * TAU / arms + self.mirror * t * 1.4
            curve = (0.8 if k % 2 == 0 else -0.8) * self.mirror
            self.boss.spawn(angle, 180 * self.speed, color=(120, 255, 220),
                            radius=5, curve=curve, life=7, center=True)
        self.boss.angle += 0.16
        if int(t * 10) % 3 == 0:
            self.boss.shoot_sound()


class SideRainAttack(Attack):
    """Dardos que entran desde los bordes laterales y cruzan la pantalla."""

    name = "lluvia lateral"
    tier = 1
    interval = 0.24
    duration = 1.4

    def fire(self, t: float) -> None:
        for _ in range(max(1, self.count(2))):
            side = -1 if random.random() < 0.5 else 1
            x = -18 if side < 0 else self.boss.screen_width + 18
            y = random.uniform(40, 330)
            angle = (0 if side < 0 else math.pi)
            angle += random.uniform(-0.28, 0.28) + self.twist * 0.15
            self.boss.spawn(angle, 185 * self.speed, x=x, y=y,
                            color=(110, 200, 255), radius=5, style="dart")
        if int(t * 12) % 3 == 0:
            self.boss.shoot_sound()


# ---------------------------------------------------------------------------
# Nivel 2 y 3: muros, perseguidores y presión constante.
# ---------------------------------------------------------------------------
class BarrierAttack(Attack):
    """Muro horizontal con un hueco cerca del jugador: hay que atravesarlo."""

    name = "barrera"
    tier = 2
    # A4: dos muros con 1.25 s de margen (antes 1.0) y algo más lentos.
    interval = 1.25
    duration = 1.8

    def fire(self, t: float) -> None:
        gap_center = self.boss.player.rect.centerx + random.uniform(-55, 55) + self.twist * 80
        gap_center = max(90, min(self.boss.screen_width - 90, gap_center))
        # ``gap`` es el medio hueco: 80 px en tier 2 y 65 en tier 3.
        gap = 110 - 15 * self.state.tier
        for x in range(30, self.boss.screen_width - 20, 42):
            if abs(x - gap_center) < gap:
                continue
            self.boss.spawn(DOWN, 200 * self.speed, x=x, y=-20,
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
            # A4: giro más suave y vida más corta; siguen presionando, pero
            # ya no orbitan al jugador durante 7 s.
            self.boss.spawn(angle, 155 * self.speed, color=(255, 255, 255),
                            radius=7, homing=0.85, life=5.5)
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


class CurtainAttack(Attack):
    """Cortina escalonada desde arriba, con un hueco que hay que cruzar."""

    name = "cortina"
    tier = 2
    # A4: más espacio entre cortinas y menos escalones verticales.
    interval = 1.3
    duration = 1.8

    def fire(self, t: float) -> None:
        gap_center = (self.boss.player.rect.centerx
                      + random.uniform(-70, 70) + self.twist * 90)
        gap_center = max(90, min(self.boss.screen_width - 90, gap_center))
        # Hueco efectivo de ~104 px en tier 2 y ~94 en tier 3.
        gap = 124 - 10 * self.state.tier
        for i, x in enumerate(range(24, self.boss.screen_width - 10, 44)):
            if abs(x - gap_center) < gap * 0.5:
                continue
            y = -20 - (i % 4) * 22
            self.boss.spawn(DOWN, 210 * self.speed, x=x, y=y,
                            color=RED, radius=5, style="dart", life=8)
        self.boss.shoot_sound()


class HomingFanAttack(Attack):
    """Abanico de orbes lentos que corrigen el rumbo, con anillo de apoyo."""

    name = "perseguidores"
    tier = 2
    interval = 0.95
    duration = 1.3

    def fire(self, t: float) -> None:
        base = _aim(self.boss)
        n = max(2, self.count(3))
        for i in range(n):
            angle = base + (i / (n - 1) - 0.5) * 0.9
            # A4: corrección de rumbo más lenta y vida más corta.
            self.boss.spawn(angle, 125 * self.speed, color=(255, 255, 255),
                            radius=6, homing=0.7, life=4.5)
        ring = self.count(9)
        for i in range(ring):
            self.boss.spawn(TAU * i / ring + self.mirror * t, 170 * self.speed,
                            color=MAGENTA, radius=4, center=True)
        self.boss.shoot_sound()


class StarBurstAttack(Attack):
    """Dos anillos alternados que dibujan una estrella al cruzar."""

    name = "estrella"
    tier = 2
    interval = 0.75
    duration = 1.5

    def fire(self, t: float) -> None:
        n = self.count(11)
        offset = self.boss.angle + self.mirror * t * 0.4
        for i in range(n):
            angle = offset + TAU * i / n
            self.boss.spawn(angle, 190 * self.speed, color=CYAN,
                            radius=5, center=True)
            self.boss.spawn(angle + math.pi / n, 120 * self.speed,
                            color=MAGENTA, radius=5, center=True)
        self.boss.angle += 0.22
        self.boss.shoot_sound()


class SpiralStormAttack(Attack):
    """Espiral densa de tres brazos con curvatura: el clímax del catálogo."""

    name = "tormenta"
    tier = 3
    interval = 0.09
    duration = 1.5

    def fire(self, t: float) -> None:
        arms = 3
        for i in range(arms):
            angle = self.boss.angle + i * TAU / arms + self.mirror * t * 2.8
            color = (255, 90, 90) if i % 2 == 0 else (255, 220, 90)
            self.boss.spawn(angle, 215 * self.speed, color=color, radius=4,
                            curve=0.45 * self.mirror, center=True)
        self.boss.angle += 0.38
        if int(t * 20) % 5 == 0:
            self.boss.shoot_sound()


class CrossRainAttack(Attack):
    """Dardos desde las esquinas superiores que se cruzan hacia el jugador."""

    name = "lluvia cruzada"
    tier = 3
    interval = 0.30
    duration = 1.5

    def fire(self, t: float) -> None:
        for _ in range(max(1, self.count(2))):
            side = -1 if random.random() < 0.5 else 1
            x = -20 if side < 0 else self.boss.screen_width + 20
            y = random.uniform(-10, 150)
            target_x = (self.boss.player.rect.centerx
                        - side * random.uniform(60, 300))
            target_y = random.uniform(480, 760)
            angle = math.atan2(target_y - y, target_x - x)
            self.boss.spawn(angle, 235 * self.speed, x=x, y=y,
                            color=ORANGE, radius=5, style="dart")
        if int(t * 10) % 3 == 0:
            self.boss.shoot_sound()


class WhipAttack(Attack):
    """Látigo de balas que ondulan con fuerza de un lado a otro."""

    name = "látigo"
    tier = 3
    interval = 0.12
    duration = 1.4

    def fire(self, t: float) -> None:
        base = DOWN + self.mirror * 0.9 * math.sin(t * 6.5)
        for k in range(max(1, self.count(1))):
            angle = base + (k - 0.5) * 0.35
            self.boss.spawn(angle, 225 * self.speed, color=(255, 120, 255),
                            radius=5, wave_amp=50, wave_freq=2.6, life=7)
        if int(t * 25) % 6 == 0:
            self.boss.shoot_sound()


BY_TIER = {
    0: (RingAttack, FanAttack, WaveAttack, GapRingAttack, TwinFanAttack),
    1: (RingAttack, SpiralAttack, FlowerAttack, CrossBurstAttack, FanAttack,
        PinwheelAttack, SideRainAttack),
    2: (SpiralAttack, FlowerAttack, CrossBurstAttack, BarrierAttack,
        ScatterAttack, DoubleRingAttack, CurtainAttack, HomingFanAttack,
        StarBurstAttack),
    3: (BarrierAttack, HomingCometAttack, DoubleRingAttack, SpiralAttack,
        ScatterAttack, SpiralStormAttack, CrossRainAttack, WhipAttack),
}

# Patrones que pick_attacks puede elegir en un mismo beat. La superposición
# real viene de que cada patrón dura 1-2 s y se encadena con el siguiente.
SIMULTANEOUS = (1, 1, 1, 1)


# ---------------------------------------------------------------------------
# Matriz de roles: evita combinaciones que cierran todas las salidas.
# ---------------------------------------------------------------------------
# Rol táctico de cada patrón. No cambia cómo dispara: solo decide con qué
# otros patrones puede convivir sin volver la esquiva injusta.
ROLE = {
    RingAttack: "radial",
    FanAttack: "aimed",
    WaveAttack: "rain",
    GapRingAttack: "radial",
    TwinFanAttack: "aimed",
    SpiralAttack: "spiral",
    FlowerAttack: "radial",
    CrossBurstAttack: "radial",
    PinwheelAttack: "spiral",
    SideRainAttack: "rain",
    BarrierAttack: "wall",
    ScatterAttack: "rain",
    HomingCometAttack: "homing",
    DoubleRingAttack: "radial",
    CurtainAttack: "wall",
    HomingFanAttack: "homing",
    StarBurstAttack: "radial",
    SpiralStormAttack: "spiral",
    CrossRainAttack: "rain",
    WhipAttack: "rain",
}

# Cuántos patrones de cada rol pueden estar vivos a la vez. Los muros, los
# abanicos apuntados y los perseguidores son los que más cierran salidas.
ROLE_CAP = {
    "wall": 1,
    "aimed": 1,
    "homing": 1,
    "rain": 2,
    "radial": 2,
    "spiral": 2,
}

# Pares prohibidos: un muro con un perseguidor obliga a cruzar el hueco
# mientras algo te sigue, sin margen para corregir.
ROLE_CONFLICT = {
    frozenset(("wall", "homing")),
}

# Pares permitidos pero penalizados: se pueden dar, no son la norma.
ROLE_DISCOURAGE = {
    frozenset(("wall", "aimed")),   # el abanico empuja hacia el muro
    frozenset(("wall", "rain")),    # la lluvia tapa el hueco
    frozenset(("homing", "aimed")), # dos cosas apuntando a la vez
}


def role_of(cls: type) -> str:
    """Rol táctico de un patrón (radial por defecto)."""
    return ROLE.get(cls, "radial")


def role_allows(role: str, active_roles) -> bool:
    """True si un patrón de *role* cabe junto a los roles ya activos."""
    counts = Counter(active_roles)
    if counts[role] >= ROLE_CAP.get(role, 2):
        return False
    for other in counts:
        if frozenset((role, other)) in ROLE_CONFLICT:
            return False
    return True


def role_penalty(role: str, active_roles) -> float:
    """Factor de peso para combinaciones permitidas pero poco deseables."""
    penalty = 1.0
    for other in set(active_roles):
        if frozenset((role, other)) in ROLE_DISCOURAGE:
            penalty *= 0.3
    return penalty


# Preferencia musical: los graves "pesan" (anillos y muros), los agudos
# "chispean" (espirales y lluvia), los medios mantienen el resto.
BAND_PREFERENCE = {
    "bass": (RingAttack, BarrierAttack, CrossBurstAttack, DoubleRingAttack,
             CurtainAttack, StarBurstAttack),
    "high": (SpiralAttack, FanAttack, WaveAttack, ScatterAttack,
             PinwheelAttack, SideRainAttack, SpiralStormAttack,
             CrossRainAttack),
    "mid": (FlowerAttack, HomingCometAttack, GapRingAttack, TwinFanAttack,
            HomingFanAttack, WhipAttack),
}
BAND_OF_CLASS = {cls: band for band, classes in BAND_PREFERENCE.items() for cls in classes}


def song_seed(boss) -> int:
    """Semilla estable a partir de la canción, para darle una firma propia."""
    analysis = getattr(getattr(boss, "conductor", None), "analysis", None)
    source = getattr(analysis, "source", "") or ""
    if not source:
        return 0
    return int(hashlib.sha1(source.encode("utf-8")).hexdigest()[:8], 16)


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


def fire_accent(boss, state, strength: float = 0.5) -> None:
    """Micro-ráfaga que cae exactamente en un onset real de la canción.

    No es un patrón completo: son 2-5 balas y el jefe solo la usa cuando la
    intensidad musical es suficiente. Los onsets fuertes añaden una bala y
    algo más de velocidad; los débiles apenas se ven. Sirve para que los
    golpes fuertes se noten aunque el patrón grande siga su propio compás.
    """
    strength = max(0.0, min(1.0, strength))
    strong = strength >= 0.62
    band = dominant_band(state)
    aim = _aim(boss)
    power = (0.55 + 0.75 * state.intensity) * (0.88 + 0.22 * strength)
    speed = boss.bullet_speed_mult * power
    if band == "bass":
        n = 3 + (1 if strong else 0)
        for i in range(n):
            angle = aim + (i - (n - 1) / 2) * 0.17
            boss.spawn(angle, 175 * speed, color=RED, radius=5, style="dart")
    elif band == "high":
        n = 2 + int(state.intensity * 2) + (1 if strong else 0)
        for i in range(n):
            angle = aim + (i - (n - 1) / 2) * 0.13
            boss.spawn(angle, 245 * speed, color=CYAN, radius=4, style="dart")
    else:
        n = 4 + (1 if strength >= 0.65 else 0)
        for i in range(n):
            angle = DOWN + (i / (n - 1) - 0.5) * 0.9
            boss.spawn(angle, 165 * speed, color=MAGENTA, radius=4,
                       wave_amp=16, wave_freq=3.0)
    boss.shoot_sound()


SETPIECE_KINDS = ("muro", "barrido", "anillo")


def fire_setpiece(boss, state, kind: str | None = None) -> str:
    """Ataque grande y legible que marca un cambio de sección o de frase.

    Se elige de forma estable por canción/sección/compás, así que no cae al
    azar: cada tema desarrolla sus propios "momentos". El jefe lo telegrafía
    con un anillo antes de dispararlo.
    """
    seed = song_seed(boss)
    if kind not in SETPIECE_KINDS:
        kind = SETPIECE_KINDS[(seed + state.section_index
                               + state.bar) % len(SETPIECE_KINDS)]
    power = boss.bullet_speed_mult * (0.85 + 0.25 * state.intensity)
    aim = _aim(boss)
    if kind == "muro":
        gap_center = boss.player.rect.centerx
        gap = max(90, 132 - 14 * state.tier)
        for x in range(24, boss.screen_width - 12, 40):
            if abs(x - gap_center) < gap:
                continue
            boss.spawn(DOWN, 150 * power, x=x, y=-30, color=RED,
                       radius=6, style="dart", life=9)
    elif kind == "barrido":
        n = 18 + 4 * state.tier
        for i in range(n):
            angle = aim - 1.4 + 2.8 * i / (n - 1)
            boss.spawn(angle, 185 * power, color=ORANGE, radius=5,
                       style="dart", life=7)
    else:  # anillo
        n = 24 + 4 * state.tier
        offset = boss.angle * 0.4
        gap = 0.45 + 0.08 * state.tier
        for i in range(n):
            angle = offset + TAU * i / n
            diff = (angle - aim + math.pi) % TAU - math.pi
            if abs(diff) < gap:
                continue
            boss.spawn(angle, 165 * power, color=CYAN, radius=6, center=True)
    boss.shoot_sound()
    return kind


def pick_attacks(boss, state, rng: random.Random | None = None) -> list[Attack]:
    """Elige patrones con sesgo por banda, roles y sin repetir los recientes."""
    rng = rng or random
    options = list(BY_TIER[max(0, min(3, state.tier))])
    active = {type(a) for a in boss.active_attacks}
    # A3: roles que ya están vivos. La matriz evita combinaciones que cierran
    # todas las salidas (muro + perseguidor, dos muros, etc.).
    active_roles = [role_of(type(a)) for a in boss.active_attacks]
    recent = getattr(boss, "recent_attacks", ())
    band = dominant_band(state)

    # Firma de la canción: dos motivos estables del pool actual. No son
    # patrones exclusivos; solo hacen que cada tema tenga preferencias
    # reconocibles aunque compartan el mismo catálogo.
    seed = song_seed(boss)
    signatures = {options[(seed + i * 2) % len(options)]
                  for i in range(min(2, len(options)))}

    # Si el presupuesto está lleno de muros o perseguidores, este beat no
    # lanza nada: es preferible esperar a forzar una combinación injusta.
    allowed: list[type[Attack]] = []
    for cls in options:
        if role_allows(role_of(cls), active_roles):
            allowed.append(cls)
        else:
            boss.role_rejected = getattr(boss, "role_rejected", 0) + 1
    if not allowed:
        boss.role_blocked = getattr(boss, "role_blocked", 0) + 1
        return []

    last_cls = recent[-1][1] if recent else None
    weighted: list[tuple[type[Attack], float]] = []
    for cls in allowed:
        weight = 2.2 if BAND_OF_CLASS.get(cls) == band else 0.5
        if cls in signatures:
            weight *= 1.6
        # Combinaciones permitidas pero poco legibles: siguen existiendo,
        # pero dejan de ser la opción habitual.
        weight *= role_penalty(role_of(cls), active_roles)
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
        weighted = [(cls, 1.0) for cls in allowed]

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
                # El patrón elegido ocupa su rol en este mismo beat.
                active_roles.append(role_of(cls))
                break
        else:
            chosen.append(pool.pop(0)[0])
    return [cls(boss, state) for cls in chosen]

"""El director de orquesta: convierte el audio en eventos de juego.

Es el puente entre ``audio_analysis`` y los patrones de ataque. Expone en cada
frame un objeto :class:`MusicState` con la posición de la canción, beats,
intensidad y el "nivel de locura" (tier) que usan los patrones.
"""

from __future__ import annotations

import bisect
import time
from dataclasses import dataclass

import pygame

from audio_analysis import MusicAnalysis
from config import RECOVERY_BAR, RECOVERY_EVERY_BARS

# Umbrales con histéresis: subir de tier es inmediato, bajar exige un margen.
TIER_UP = (0.32, 0.55, 0.78)
TIER_DOWN = (0.26, 0.47, 0.68)


def next_tier(current: int, intensity: float) -> int:
    """Tier siguiente con histéresis (evita parpadeos en los umbrales)."""
    tier = max(0, min(3, int(current)))
    if tier < 3 and intensity >= TIER_UP[tier]:
        return tier + 1
    if tier > 0 and intensity < TIER_DOWN[tier - 1]:
        return tier - 1
    return tier


@dataclass
class MusicState:
    """Estado de la música en un frame determinado."""

    time: float
    duration: float
    bpm: float
    energy: float
    intensity: float
    beat: bool
    downbeat: bool
    halfbeat: bool
    beat_index: int
    bar: int
    beat_phase: float
    tier: int
    section: str
    # Valores por defecto para analyses antiguos sin bandas.
    bass: float = 0.5
    mid: float = 0.5
    high: float = 0.5
    # True si en este frame la reproducción cruzó un onset real.
    accent: bool = False
    # Fuerza 0..1 del onset cruzado (los golpes fuertes se notan más).
    accent_strength: float = 0.0
    # Estructura: índice de sección, cambio de sección y frase de 16 compases.
    section_index: int = 0
    section_change: bool = False
    phrase: int = 0
    phrase_event: bool = False
    # Ventana de respiro: el jefe reduce la presión en vez de encadenar.
    recovery: bool = False

    def __post_init__(self) -> None:
        # La recuperación solo tiene sentido en los tiers altos; se recalcula
        # aquí para que un ``replace(tier=...)`` no deje un estado incoherente.
        self.recovery = self.recovery and self.tier >= 2


class Conductor:
    """Sigue la reproducción y emite eventos musicales."""

    def __init__(self, analysis: MusicAnalysis, time_fn=None):
        self.analysis = analysis
        self._time_fn = time_fn
        self._started = False
        self._start_perf = 0.0
        self._last_pos = -1.0
        self._loops = 0
        self._last_beat_index = -1
        self._last_half = -1
        self._intensity = 0.0
        self._scrub_time: float | None = None  # None = reloj normal de la canción
        # Cuando la música arranca desde un minuto concreto, get_pos() vuelve
        # a 0. Este offset mantiene el tiempo musical en la posición real.
        self._start_offset = 0.0
        # Seguimiento de onsets para los acentos (micro-ráfagas en los golpes).
        self._last_onset_pos: float | None = None
        self._last_accent_time = -1.0
        # Estructura de la canción: el primer frame no cuenta como cambio.
        self._last_section_index = -1
        self._last_phrase = -1
        # Histéresis del tier: evita que la intensidad oscile en el umbral y
        # cambie el catálogo/ritmo de spawn varias veces por segundo.
        self._tier = 0
        # Retardo de audio configurable (compensa la latencia del dispositivo).
        self.audio_offset = 0.0
        bass, mid, high = analysis.sample_bands(0.0)
        self.state = MusicState(0.0, analysis.duration, analysis.bpm, 0.5, 0.0,
                                False, False, False, -1, 0, 0.0, 0, "INTRO",
                                bass, mid, high)

    def set_time_fn(self, fn) -> None:
        """Permite inyectar un reloj propio (útil en pruebas o para seeks)."""
        self._time_fn = fn

    def set_audio_offset(self, seconds: float) -> None:
        """Desplaza los eventos musicales respecto al reloj de reproducción.

        Un valor positivo retrasa los ataques: útil cuando el dispositivo
        reproduce el sonido con latencia y los golpes se oyen más tarde.
        """
        self.audio_offset = max(-0.15, min(0.15, float(seconds)))

    def start(self) -> None:
        self._started = True
        self._start_perf = time.perf_counter()
        self._last_pos = -1.0
        self._loops = 0
        self._last_beat_index = -1
        self._last_half = -1
        self._last_onset_pos = None
        self._last_accent_time = -1.0
        self._last_section_index = -1
        self._last_phrase = -1
        self._tier = 0

    def reset(self) -> None:
        self._started = False
        self._intensity = 0.0
        self._tier = 0
        self._scrub_time = None
        self._start_offset = 0.0
        self.start()

    def set_start_offset(self, seconds: float) -> None:
        """Fija el minuto del archivo desde el que arrancó la reproducción.

        Se usa después de ``reset()`` y antes de ``play_music(start=...)``.
        En el primer bucle se suma a ``get_pos()``; cuando la canción vuelve
        a empezar desde cero, el offset se descarta automáticamente.
        """
        duration = max(self.analysis.duration, 0.001)
        self._start_offset = max(0.0, min(duration, float(seconds)))

    @property
    def scrubbing(self) -> bool:
        return self._scrub_time is not None

    def seek(self, seconds: float) -> float:
        """Mueve el reloj musical a *seconds* (modo depuración)."""
        duration = max(self.analysis.duration, 0.001)
        self._scrub_time = min(duration - 0.01, max(0.0, float(seconds)))
        # Forzamos un beat nuevo en la posición de destino para que el jefe
        # dispare al saltar, en vez de esperar al siguiente beat natural.
        target = self._beat_index_at(self._scrub_time % duration)
        self._last_beat_index = target - 1 if target > 0 else 1
        self._last_half = -1
        self._last_onset_pos = None
        self._last_accent_time = -1.0
        self._last_section_index = -1
        self._last_phrase = -1
        return self._scrub_time

    def scrub(self, delta: float) -> float:
        """Salta *delta* segundos desde la posición actual (o desde 0)."""
        current = self._scrub_time if self._scrub_time is not None else (
            self._time_fn() if self._time_fn else self._music_clock()
        )
        return self.seek(current + delta)

    def resume(self) -> float:
        """Suelta el reloj manual y vuelve a seguir la reproducción real."""
        position = self._scrub_time or 0.0
        self._scrub_time = None
        # La reproducción se reinicia en ``position`` con un offset nuevo:
        # los bucles anteriores ya no cuentan para el reloj.
        self._loops = 0
        self._last_pos = -1.0  # evita contar el salto como un bucle
        self._last_beat_index = -1
        self._last_half = -1
        self._last_onset_pos = None
        self._last_accent_time = -1.0
        self._last_section_index = -1
        self._last_phrase = -1
        return position

    def _music_clock(self) -> float:
        """Posición real de reproducción, con soporte para bucles."""
        pos_ms = pygame.mixer.music.get_pos()
        if pos_ms >= 0:
            pos = pos_ms / 1000.0
            if pos + 0.75 < self._last_pos:  # la canción volvió a empezar
                self._loops += 1
                self._start_offset = 0.0
            self._last_pos = pos
            return self._start_offset + self._loops * self.analysis.duration + pos
        # Si no hay mixer (o no se pudo reproducir), avanzamos por tiempo real,
        # también desde el minuto elegido.
        return self._start_offset + max(0.0, time.perf_counter() - self._start_perf)

    def _beat_index_at(self, local_time: float) -> int:
        beats = self.analysis.beat_times
        if len(beats) == 0:
            return int(local_time * self.analysis.bpm / 60.0)
        return bisect.bisect_right(beats, local_time) - 1

    def update(self, dt: float) -> MusicState:
        if not self._started:
            self.start()
        song_time = (self._scrub_time if self._scrub_time is not None
                     else self._time_fn() if self._time_fn else self._music_clock())
        duration = max(self.analysis.duration, 0.001)
        # El offset positivo retrasa los eventos: si el audio se oye tarde,
        # los ataques esperan lo mismo y vuelven a caer sobre el golpe oído.
        local_time = (song_time - self.audio_offset) % duration

        # Acento: la reproducción cruzó al menos un onset real desde el frame
        # anterior. El cooldown evita ráfagas cuando los onsets están muy
        # juntos; el jefe decide después si tiene intensidad suficiente.
        accent = False
        accent_strength = 0.0
        onsets = self.analysis.onset_times
        if len(onsets):
            prev = self._last_onset_pos
            if prev is None or local_time < prev:
                # Primera actualización o salto atrás (bucle/scrub): no
                # disparamos una ráfaga por todos los onsets saltados.
                self._last_onset_pos = local_time
                if prev is not None and local_time < prev:
                    self._last_accent_time = -1.0
            else:
                lo = bisect.bisect_right(onsets, prev)
                hi = bisect.bisect_right(onsets, local_time)
                # 0.45 s entre acentos: los onsets muy seguidos ya no encadenan
                # micro-ráfagas (el pulso visual lo pone el jefe igualmente).
                if hi > lo and local_time - self._last_accent_time >= 0.45:
                    accent = True
                    self._last_accent_time = local_time
                    strengths = self.analysis.onset_strength
                    if strengths is not None and len(strengths):
                        a = max(0, min(lo, len(strengths) - 1))
                        b = max(a + 1, min(hi, len(strengths)))
                        accent_strength = max(
                            0.0, min(1.0, float(max(strengths[a:b]))))
                    else:
                        accent_strength = 0.6
                self._last_onset_pos = local_time

        energy, target = self.analysis.sample(local_time)
        bass, mid, high = self.analysis.sample_bands(local_time)
        # Ataque rápido, liberación lenta: la intensidad "sube" con la música
        # pero no cae en picado entre dos golpes.
        rate = 3.5 if target > self._intensity else 1.3
        self._intensity += (target - self._intensity) * min(1.0, rate * dt)

        beat_index = max(0, self._beat_index_at(local_time))
        beat = beat_index != self._last_beat_index and self._last_beat_index >= 0
        downbeat = beat and beat_index % 4 == 0

        beats = self.analysis.beat_times
        if 0 <= beat_index < len(beats):
            beat_start = float(beats[beat_index])
            beat_end = float(beats[beat_index + 1]) if beat_index + 1 < len(beats) else duration
        else:
            period = 60.0 / max(self.analysis.bpm, 1.0)
            beat_start = beat_index * period
            beat_end = beat_start + period
        beat_phase = min(1.0, max(0.0, (local_time - beat_start) / max(beat_end - beat_start, 1e-3)))
        half = int(beat_phase * 2)
        halfbeat = half != self._last_half and self._last_half >= 0
        self._last_half = half
        self._last_beat_index = beat_index

        intensity = self._intensity
        # Histéresis: subir de tier es inmediato, bajar requiere caer por debajo
        # del umbral anterior menos un margen. Así el catálogo no parpadea.
        tier = next_tier(self._tier, intensity)
        self._tier = tier

        # Sección real de la canción (intro, creciendo, clímax, calma, outro).
        section_index, section = self.analysis.section_at(local_time)
        section_change = (self._last_section_index >= 0
                          and section_index != self._last_section_index)
        self._last_section_index = section_index

        bar = beat_index // 4
        # Respiro musical: en cada grupo de compases, el último no lanza
        # patrones nuevos. Los que ya están vivos terminan con calma.
        recovery = (tier >= 2 and RECOVERY_EVERY_BARS > 0
                    and bar % RECOVERY_EVERY_BARS == RECOVERY_BAR)
        phrase = bar // 16
        phrase_event = False
        if downbeat and phrase != self._last_phrase:
            phrase_event = True
            self._last_phrase = phrase

        self.state = MusicState(
            time=song_time,
            duration=duration,
            bpm=self.analysis.bpm,
            energy=energy,
            intensity=intensity,
            beat=beat,
            downbeat=downbeat,
            halfbeat=halfbeat,
            beat_index=beat_index,
            bar=bar,
            beat_phase=beat_phase,
            tier=tier,
            section=section,
            bass=bass,
            mid=mid,
            high=high,
            accent=accent,
            accent_strength=accent_strength,
            section_index=section_index,
            section_change=section_change,
            phrase=phrase,
            phrase_event=phrase_event,
            recovery=recovery,
        )
        return self.state

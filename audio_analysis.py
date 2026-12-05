"""Análisis musical sin librosa.

La idea del juego es que los ataques sigan a la música, así que necesitamos
saber dónde están los golpes (beats), qué tan enérgica es la canción y cuándo
hay un cambio brusco (onsets). Todo eso se calcula aquí con numpy:

  1. Se decodifica el MP3 con pygame.mixer.Sound + pygame.sndarray.
  2. Se calcula la energía (RMS) y el flujo espectral (STFT) por ventana.
  3. Los picos de flujo espectral son los "onsets" (golpes/acentos).
  4. La autocorrelación de ese tren de onsets da el tempo (BPM).
  5. Se busca la fase que mejor alinea la rejilla de beats con los onsets.

El resultado se guarda en un archivo .npz junto a la música para no volver a
analizar 157 segundos de audio cada vez que se inicia el juego. En el
ejecutable la caché va a la carpeta de datos del usuario, porque los recursos
del paquete pueden ser de solo lectura.

Si falta el archivo de música (o numpy), se genera una pista sintética para
que el juego siga siendo jugable.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

import numpy as np
import pygame
import pygame.sndarray

from config import CACHE_DIR, DEFAULT_MUSIC

TARGET_SR = 22050   # suficiente para análisis rítmico y mitad de memoria
FRAME_SIZE = 1024   # ~46 ms por ventana
HOP_SIZE = 512      # ~23 ms entre ventanas
CACHE_VERSION = "9"  # sube al cambiar tempo, beats, bandas, onsets o secciones

# Etiquetas de las secciones detectadas (el índice es el valor guardado).
SECTION_NAMES = ("INTRO", "CRECIENDO", "CLÍMAX", "CALMA", "OUTRO")


@dataclass
class MusicAnalysis:
    """Datos precalculados de una canción."""

    duration: float
    bpm: float
    beat_times: np.ndarray
    onset_times: np.ndarray
    energy: np.ndarray
    intensity: np.ndarray
    frame_rate: float
    source: str = ""
    # (n_frames, 3): energía normalizada en graves / medios / agudos.
    bands: np.ndarray | None = None
    # Fuerza relativa (0..1) de cada onset, alineada con onset_times.
    onset_strength: np.ndarray | None = None
    # Estructura de la canción: inicio y etiqueta de cada sección.
    section_times: np.ndarray | None = None
    section_labels: np.ndarray | None = None

    def sample(self, t: float) -> tuple[float, float]:
        """Devuelve (energía, intensidad) en el segundo *t*."""
        if len(self.energy) == 0:
            return 0.5, 0.5
        i = int(t * self.frame_rate)
        if i < 0 or i >= len(self.energy):
            return 0.0, 0.0
        return float(self.energy[i]), float(self.intensity[i])

    def sample_bands(self, t: float) -> tuple[float, float, float]:
        """Devuelve (graves, medios, agudos) en el segundo *t*.

        Los análisis guardados antes de las bandas devuelven valores neutros
        para que el jefe siga eligiendo patrones con el tier de siempre.
        """
        if self.bands is None or len(self.bands) == 0:
            return 0.5, 0.5, 0.5
        i = int(t * self.frame_rate)
        if i < 0 or i >= len(self.bands):
            return 0.0, 0.0, 0.0
        row = self.bands[i]
        return float(row[0]), float(row[1]), float(row[2])

    def section_at(self, t: float) -> tuple[int, str]:
        """Devuelve (índice, etiqueta) de la sección que suena en *t*."""
        if self.section_times is None or len(self.section_times) == 0:
            return 0, SECTION_NAMES[0]
        i = int(np.searchsorted(self.section_times, t, side="right")) - 1
        i = max(0, min(i, len(self.section_times) - 1))
        if self.section_labels is None or i >= len(self.section_labels):
            return i, SECTION_NAMES[0]
        label = int(self.section_labels[i])
        if 0 <= label < len(SECTION_NAMES):
            return i, SECTION_NAMES[label]
        return i, SECTION_NAMES[0]


# ---------------------------------------------------------------------------
# Carga y preprocesamiento
# ---------------------------------------------------------------------------
def _load_mono(path: str) -> tuple[np.ndarray, float] | None:
    """Carga el audio como mono float32 a TARGET_SR Hz."""
    if not os.path.isfile(path):
        return None
    try:
        sound = pygame.mixer.Sound(path)
        samples = pygame.sndarray.array(sound)
    except Exception as exc:  # codec no soportado, archivo corrupto, etc.
        print(f"[audio] No se pudo decodificar {path}: {exc}")
        return None

    if samples.ndim == 2:
        mono = samples.mean(axis=1, dtype=np.float32)
    else:
        mono = samples.astype(np.float32)
    mono /= 32768.0

    length = max(sound.get_length(), 0.001)
    original_sr = samples.shape[0] / length
    if abs(original_sr - TARGET_SR) > 1:
        target_len = max(1, int(round(len(mono) * TARGET_SR / original_sr)))
        indices = np.linspace(0, len(mono) - 1, target_len).astype(np.int64)
        mono = mono[indices]

    return np.ascontiguousarray(mono), TARGET_SR


def _normalize(x: np.ndarray, lo: int = 5, hi: int = 96) -> np.ndarray:
    """Normaliza con percentiles para ignorar picos aislados."""
    a, b = np.percentile(x, (lo, hi))
    return np.clip((x - a) / max(b - a, 1e-8), 0.0, 1.0).astype(np.float32)


def _moving_average(x: np.ndarray, size: int) -> np.ndarray:
    size = max(1, int(size))
    kernel = np.ones(size, dtype=np.float32) / size
    return np.convolve(x, kernel, mode="same").astype(np.float32)


# ---------------------------------------------------------------------------
# Análisis principal
# ---------------------------------------------------------------------------
def _normalize_bpm(bpm: float) -> float:
    """Lleva el tempo detectado a un rango jugable corrigiendo octavas.

    La autocorrelación puede devolver un submúltiplo (43 BPM para 172) o un
    múltiplo (300 para 150). Se corrige hasta caer en ~100-185 BPM.
    """
    if bpm <= 0.0:
        return bpm
    while bpm < 100.0 and bpm * 2.0 <= 185.0:
        bpm *= 2.0
    if bpm > 185.0 and bpm / 2.0 >= 70.0:
        bpm /= 2.0
    return bpm


def _detect_sections(intensity: np.ndarray, frame_rate: float, bpm: float,
                     duration: float) -> tuple[np.ndarray, np.ndarray]:
    """Estructura aproximada de la canción en bloques de 8 compases.

    No pretende ser un análisis formal: agrupa la energía media en bloques y
    etiqueta cada uno como intro, creciendo, clímax, calma u outro. El jefe
    usa estos cambios para colocar eventos grandes (setpieces) en los sitios
    donde la canción realmente cambia, en vez de cada beat.
    """
    if duration <= 0.0 or len(intensity) == 0:
        return (np.zeros(1, dtype=np.float32),
                np.zeros(1, dtype=np.int8))

    bar_seconds = 4.0 * 60.0 / max(bpm, 1.0)
    block = min(18.0, max(6.0, bar_seconds * 8.0))
    starts = np.arange(0.0, duration, block, dtype=np.float32)
    if len(starts) == 0:
        starts = np.zeros(1, dtype=np.float32)

    means = np.empty(len(starts), dtype=np.float32)
    for i, start in enumerate(starts):
        a = min(len(intensity), max(0, int(start * frame_rate)))
        b = min(len(intensity), max(a + 1, int((start + block) * frame_rate)))
        means[i] = float(intensity[a:b].mean()) if a < len(intensity) else 0.0

    # Suavizado entre bloques: evita que un solo compás ruidoso cambie la
    # sección y produzca un setpiece en medio de una frase tranquila.
    smooth = _moving_average(means, 3) if len(means) >= 3 else means
    lo, hi = np.percentile(smooth, (20, 80))
    norm = np.clip((smooth - lo) / max(float(hi - lo), 1e-6), 0.0, 1.0)

    labels = np.empty(len(starts), dtype=np.int8)
    for i, start in enumerate(starts):
        if i == 0 or start < duration * 0.08:
            labels[i] = 0                      # INTRO
        elif i == len(starts) - 1 or duration - start < duration * 0.10:
            labels[i] = 4                      # OUTRO
        elif norm[i] >= 0.70:
            labels[i] = 2                      # CLÍMAX
        elif norm[i] <= 0.30:
            labels[i] = 3                      # CALMA
        else:
            labels[i] = 1                      # CRECIENDO

    # Solo guardamos los puntos donde cambia la etiqueta.
    times = [float(starts[0])]
    values = [int(labels[0])]
    for i in range(1, len(labels)):
        if labels[i] != labels[i - 1]:
            times.append(float(starts[i]))
            values.append(int(labels[i]))
    return np.array(times, dtype=np.float32), np.array(values, dtype=np.int8)


def analyze(path: str = DEFAULT_MUSIC) -> MusicAnalysis:
    data = _load_mono(path)
    if data is None:
        return synthetic_analysis()

    mono, sr = data
    frame_rate = sr / HOP_SIZE
    duration = len(mono) / sr
    padded = np.pad(mono, (0, FRAME_SIZE))
    windows = np.lib.stride_tricks.sliding_window_view(padded, FRAME_SIZE)[::HOP_SIZE]

    # Energía por ventana (RMS).
    rms = np.sqrt(np.mean(windows * windows, axis=1) + 1e-10)
    energy = _normalize(rms)
    del rms

    # Flujo espectral: cuánta energía aparece en frecuencias nuevas.
    windowed = windows * np.hanning(FRAME_SIZE).astype(np.float32)
    spectrum = np.abs(np.fft.rfft(windowed, n=FRAME_SIZE, axis=1))
    del windows, windowed

    # Bandas espectrales: los graves marcan el "peso" (anillos, muros), los
    # agudos la "chispa" (espirales, lluvia). Se calculan aquí, antes de
    # descartar el espectro usado para el flujo.
    bin_hz = sr / FRAME_SIZE

    def band_energy(lo: float, hi: float) -> np.ndarray:
        start = max(1, int(lo / bin_hz))
        stop = min(spectrum.shape[1], int(hi / bin_hz) + 1)
        return spectrum[:, start:stop].sum(axis=1)

    smooth = max(1, int(frame_rate * 0.18))
    raw_bands = np.stack((
        _moving_average(_normalize(band_energy(30, 250)), smooth),
        _moving_average(_normalize(band_energy(250, 2000)), smooth),
        _moving_average(_normalize(band_energy(2000, 9000)), smooth),
    ), axis=1).astype(np.float32)
    # Cada banda se compara consigo misma: los graves tienen menos energía
    # media que los agudos, y sin esto la etiqueta "dominante" siempre sería
    # la misma. Media 0.5 y desviación común para las tres.
    means = raw_bands.mean(axis=0)
    stds = raw_bands.std(axis=0) + 1e-6
    bands = np.clip(0.5 + (raw_bands - means) / stds * 0.16, 0.0, 1.0).astype(np.float32)

    delta = spectrum[1:] - spectrum[:-1]
    flux = np.concatenate((np.zeros(1, dtype=np.float32), np.sum(np.maximum(delta, 0), axis=1)))
    del spectrum, delta
    flux = _normalize(flux)

    # Intensidad: suavizado lento de la energía + densidad de onsets.
    # Se usa el rango (percentil) de ese valor, no su valor absoluto: así
    # cualquier canción reparte sus momentos tranquilos y sus clímax entre
    # los cuatro tiers en vez de saturar el último durante medio tema.
    smooth_energy = _moving_average(energy, frame_rate * 1.6)
    onset_density = _moving_average(flux, frame_rate * 2.5)
    combined = 0.78 * smooth_energy + 0.22 * onset_density
    rank = np.argsort(np.argsort(combined)) / max(1, len(combined) - 1)
    energy_rank = _normalize(smooth_energy, lo=5, hi=95)
    intensity = _moving_average(0.72 * rank + 0.28 * energy_rank,
                               frame_rate * 0.35).astype(np.float32)

    # Onsets: máximos locales por encima de la media local.
    local_mean = _moving_average(flux, frame_rate * 0.8)
    min_gap = max(1, int(0.11 * frame_rate))
    onset_frames: list[int] = []
    for i in range(1, len(flux) - 1):
        if (flux[i] > flux[i - 1] and flux[i] >= flux[i + 1]
                and flux[i] > local_mean[i] * 1.45 + 0.06
                and flux[i] > 0.18):
            if not onset_frames or i - onset_frames[-1] >= min_gap:
                onset_frames.append(i)
    onset_times = np.array(onset_frames, dtype=np.float32) / frame_rate
    if onset_frames:
        # Fuerza del golpe relativa a la energía local: los golpes fuertes
        # destacan sobre el acompañamiento sin depender del volumen global.
        frames = np.asarray(onset_frames, dtype=np.int64)
        peaks = flux[frames]
        baseline = local_mean[frames] + 0.05
        ratio = peaks / baseline
        onset_strength = _normalize(ratio, lo=10, hi=95)
    else:
        onset_strength = np.zeros(0, dtype=np.float32)

    # Tempo: autocorrelación del flujo espectral, limitada a 70..180 BPM.
    env = flux - float(flux.mean())
    min_lag = max(2, int(60 / 180 * frame_rate))
    max_lag = min(len(env) - 2, int(60 / 70 * frame_rate))
    lags = np.arange(min_lag, max_lag + 1)
    scores = np.array([np.dot(env[:-lag], env[lag:]) for lag in lags])
    best_lag = float(lags[int(np.argmax(scores))])
    bpm = 60.0 * frame_rate / best_lag

    # Corregir octavas: la autocorrelación puede elegir un submúltiplo del
    # pulso real (p. ej. 43 BPM para una canción de 172). Subimos/bajamos
    # octavas hasta caer en un rango cómodo para el juego.
    bpm = _normalize_bpm(bpm)

    # Fase: alinear el primer beat con los onsets más fuertes.
    period = 60.0 / bpm * frame_rate
    candidates = np.linspace(0, period, 160, endpoint=False)
    best_score, best_phase = -1.0, 0.0
    for phase in candidates:
        idx = np.arange(int(phase), len(flux), period).astype(np.int64)
        # El redondeo de np.arange puede colar el índice final justo en len(flux).
        idx = idx[idx < len(flux)]
        if idx.size == 0:
            continue
        score = float(flux[idx].sum())
        if score > best_score:
            best_score, best_phase = score, float(phase)

    beat_times = np.arange(best_phase / frame_rate, duration,
                           60.0 / bpm, dtype=np.float32)

    # Ajuste fino: si un beat cae a menos de 40 ms de un onset real, lo
    # pegamos al golpe. La rejilla sigue siendo regular en esencia, pero deja
    # de arrastrar el desfase que se acumula en canciones largas.
    if len(beat_times) and len(onset_times):
        pos = np.searchsorted(onset_times, beat_times)
        lo = np.clip(pos - 1, 0, len(onset_times) - 1)
        hi = np.clip(pos, 0, len(onset_times) - 1)
        d_lo = np.abs(beat_times - onset_times[lo])
        d_hi = np.abs(beat_times - onset_times[hi])
        nearest = np.where(d_lo <= d_hi, onset_times[lo], onset_times[hi])
        dist = np.minimum(d_lo, d_hi)
        snapped = np.where(dist <= 0.040, nearest, beat_times)
        keep = np.concatenate(([True], np.diff(snapped) > 0.030))
        beat_times = snapped[keep].astype(np.float32)

    section_times, section_labels = _detect_sections(intensity, frame_rate,
                                                     bpm, duration)
    print(f"[audio] {os.path.basename(path)}: {duration:.1f}s, {bpm:.1f} BPM, "
          f"{len(beat_times)} beats, {len(onset_times)} onsets, "
          f"{len(section_times)} secciones")

    return MusicAnalysis(
        duration=duration,
        bpm=bpm,
        beat_times=beat_times,
        onset_times=onset_times,
        energy=energy,
        intensity=intensity,
        frame_rate=frame_rate,
        source=os.path.basename(path),
        bands=bands,
        onset_strength=onset_strength,
        section_times=section_times,
        section_labels=section_labels,
    )


# ---------------------------------------------------------------------------
# Fallback y caché
# ---------------------------------------------------------------------------
def synthetic_analysis(duration: float = 157.0, bpm: float = 128.0) -> MusicAnalysis:
    """Pista sintética para jugar aunque no haya archivo de música."""
    frame_rate = TARGET_SR / HOP_SIZE
    n = int(duration * frame_rate)
    t = np.arange(n, dtype=np.float32) / frame_rate
    beat_period = 60.0 / bpm
    kick = np.exp(-((t % beat_period) * 9.0)) ** 2
    swell = 0.5 + 0.5 * np.sin(t * 2 * np.pi / 24.0)
    energy = _normalize(0.35 + 0.5 * swell + 0.35 * kick)
    intensity = np.clip(energy * 0.85 + 0.1, 0, 1).astype(np.float32)
    beat_times = np.arange(0, duration, beat_period, dtype=np.float32)
    bass = np.clip(0.35 + 0.5 * kick, 0, 1)
    mid = np.clip(0.35 + 0.35 * swell, 0, 1)
    high = np.clip(0.30 + 0.4 * (1 - swell) + 0.2 * kick, 0, 1)
    bands = np.stack((bass, mid, high), axis=1).astype(np.float32)
    print(f"[audio] Usando pista sintética ({bpm:.0f} BPM)")
    onset_strength = np.full(len(beat_times), 0.65, dtype=np.float32)
    section_times = np.array([0.0, duration * 0.35, duration * 0.70,
                              duration * 0.90], dtype=np.float32)
    section_labels = np.array([0, 2, 3, 4], dtype=np.int8)
    return MusicAnalysis(duration, bpm, beat_times, beat_times, energy,
                         intensity, frame_rate, "sintética", bands,
                         onset_strength, section_times, section_labels)


def _cache_path(path: str) -> str:
    """Una caché por canción: varias canciones pueden compartir carpeta."""
    if CACHE_DIR:
        folder = CACHE_DIR
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            pass
        # En el ejecutable la ruta del paquete puede cambiar al mover la
        # carpeta; el nombre del archivo basta para distinguir las canciones.
        identity = os.path.basename(os.path.abspath(path))
    else:
        folder = os.path.dirname(os.path.abspath(path))
        identity = os.path.abspath(path)
    digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:10]
    return os.path.join(folder, f".helltunes_analysis_{digest}.npz")


def _cache_key(path: str) -> str:
    try:
        st = os.stat(path)
        stamp = f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        stamp = "missing"
    identity = (os.path.basename(os.path.abspath(path))
                if CACHE_DIR else os.path.abspath(path))
    return f"{CACHE_VERSION}|{identity}|{stamp}"


def get_analysis(path: str = DEFAULT_MUSIC) -> MusicAnalysis:
    """Lee la caché si es válida; si no, analiza la canción."""
    cache = _cache_path(path)
    key = _cache_key(path)
    if os.path.isfile(cache):
        try:
            with np.load(cache, allow_pickle=False) as data:
                if str(data["key"]) == key:
                    result = MusicAnalysis(
                        duration=float(data["duration"]),
                        bpm=float(data["bpm"]),
                        beat_times=data["beat_times"],
                        onset_times=data["onset_times"],
                        energy=data["energy"],
                        intensity=data["intensity"],
                        frame_rate=float(data["frame_rate"]),
                        source=str(data["source"]),
                        bands=data["bands"] if "bands" in data else None,
                        onset_strength=(data["onset_strength"]
                                        if "onset_strength" in data else None),
                        section_times=(data["section_times"]
                                       if "section_times" in data else None),
                        section_labels=(data["section_labels"]
                                        if "section_labels" in data else None),
                    )
                    print(f"[audio] Análisis leído de caché: {result.bpm:.1f} BPM")
                    return result
        except Exception as exc:
            print(f"[audio] Caché descartada: {exc}")

    result = analyze(path)
    if result.source == "sintética":
        # Nunca guardamos el fallback: un fallo temporal de decoding no debe
        # dejar la canción real "analizada" como pista sintética.
        return result
    try:
        np.savez_compressed(
            cache,
            key=np.array(key),
            duration=np.array(result.duration),
            bpm=np.array(result.bpm),
            beat_times=result.beat_times,
            onset_times=result.onset_times,
            energy=result.energy,
            intensity=result.intensity,
            bands=np.zeros((0, 3), dtype=np.float32) if result.bands is None else result.bands,
            onset_strength=(np.zeros(0, dtype=np.float32)
                            if result.onset_strength is None else result.onset_strength),
            section_times=(np.zeros(0, dtype=np.float32)
                           if result.section_times is None else result.section_times),
            section_labels=(np.zeros(0, dtype=np.int8)
                            if result.section_labels is None else result.section_labels),
            frame_rate=np.array(result.frame_rate),
            source=np.array(result.source),
        )
    except Exception as exc:
        print(f"[audio] No se pudo guardar la caché: {exc}")
    return result

"""Descubrimiento de canciones y apertura de su carpeta."""

from __future__ import annotations

import os
import subprocess
import sys

from config import AUDIO_EXTENSIONS, SONGS_DIR


def song_title(path: str) -> str:
    """Nombre visible de una canción, sin extensión."""
    return os.path.splitext(os.path.basename(path))[0]


def discover_songs(folder: str = SONGS_DIR) -> list[str]:
    """Devuelve las canciones soportadas de la carpeta, ordenadas por título."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    songs = [
        os.path.join(folder, name)
        for name in names
        if not name.startswith(".")
        and os.path.splitext(name)[1].lower() in AUDIO_EXTENSIONS
    ]
    songs.sort(key=lambda path: song_title(path).casefold())
    return songs


def open_songs_folder(folder: str = SONGS_DIR) -> bool:
    """Abre la carpeta de canciones en el explorador del sistema."""
    folder = os.path.abspath(folder)
    try:
        os.makedirs(folder, exist_ok=True)
        if os.name == "nt":
            os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
        return True
    except Exception as exc:
        print(f"[canciones] No se pudo abrir la carpeta: {exc}")
        return False

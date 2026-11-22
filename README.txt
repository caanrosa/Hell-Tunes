HELL TUNES — bullet hell sincronizado con la música
===================================================

INSTALACIÓN Y EJECUCIÓN
-----------------------
    pip install -r requirements.txt
    python Main.py

No se necesita librosa: el análisis musical se hace con pygame + numpy.
Si no hay archivo de música, el juego genera una pista sintética para poder
seguir jugando.


CONTROLES
---------
    Flechas o WASD .......... mover
    Z o ESPACIO ............. disparar (mantener pulsado)
    SHIFT ................... concentrar: va más despacio y muestra el hitbox
    X o CTRL IZQUIERDO ...... bomba: limpia balas y daña al jefe
    P o ESC ................. pausa
    M ....................... silenciar
    F ....................... pantalla completa
    F3 ...................... información de depuración
    IZQUIERDA/DERECHA ....... elegir dificultad en el menú
    R o ENTER ............... reiniciar al terminar

CÓMO FUNCIONA LA SINCRONIZACIÓN
-------------------------------
1. audio_analysis.py decodifica el MP3 con pygame.sndarray, calcula energía
   (RMS), flujo espectral (STFT con numpy), onsets y el BPM por
   autocorrelación. Busca además la fase que alinea los beats con los onsets.
   El resultado se guarda en assets/.helltunes_analysis.npz (se reutiliza
   mientras la canción no cambie).

2. conductor.py sigue la reproducción real (pygame.mixer.music.get_pos(),
   con reloj de respaldo) y entrega en cada frame: beat, downbeat, energía,
   intensidad 0..1, sección de la canción y un "tier" de 0 a 3.

3. patterns.py elige los ataques según ese tier. En las partes tranquilas
   hay un patrón por compás (anillos lentos, abanicos, olas); al crecer la
   intensidad aparecen espirales, flores y cruces; en el clímax entran
   barreras con hueco, lluvia acelerada, cometas que persiguen y anillos
   dobles. Los cambios de tier también producen destellos y un anillo extra,
   como si el jefe "cayera" con el drop de la canción.

4. Enemy.py cambia de fase con la vida (3 fases, cada una limpia la pantalla
   y dispara un estallido) pero la *forma* del ataque la decide la música.

MECÁNICA DE JUEGO
-----------------
- Hitbox de 4.5 px aunque la nave sea de 30 px: rozar balas suma "graze",
  puntos y sube el nivel de disparo.
- Tres niveles de disparo, disparo con seguimiento suave al jefe, vidas,
  invulnerabilidad tras el golpe y bomba con enfriamiento.
- Puntuación con combo, bonos de fase, bonos de graze y bonus final; la
  mejor puntuación se guarda en assets/.helltunes_best.txt.
- Colisiones circulares y movimiento en coma flotante con delta-time, con lo
  que el juego se siente igual a 60 que a 144 FPS.
- Fondo (rejilla, estrellas, pulso) y cámara (sacudida, destellos) reactivos
  a la energía y a los beats.
- Menú, pausa, game over y pantalla de victoria.

ESTRUCTURA
----------
    Main.py            bucle, estados, colisiones y dibujo
    config.py          constantes y presets de dificultad
    audio_analysis.py  extracción de BPM/beats/energía (con caché)
    conductor.py       estado musical por frame
    patterns.py        patrones de ataque
    Enemy.py           jefe, fases y disparos
    Player.py          nave, graze, vidas y bomba
    Bullet.py          balas vectoriales con sprites cacheados
    Particles.py       partículas y efectos
    SoundManager.py    sonidos tolerantes a fallos, music play/pause
    ui.py              HUD y menús
    test_smoke.py      prueba sin ventana (python test_smoke.py)

PRUEBAS
-------
    python test_smoke.py

Simula 30 segundos de partida con un reloj musical controlado, verifica que
aparezcan patrones, que el jefe reciba daño, los cambios de fase, la
victoria, el game over y que no haya excepciones. Usa controladores dummy de
SDL, así que funciona sin pantalla ni tarjeta de sonido.

IDEAS FUTURAS
-------------
- Selección de canción propia desde el menú (audio_analysis ya acepta
  cualquier ruta; falta el selector de archivos).
- Editor de niveles y guardado de mapas de beats por canción.
- Más jefes con patrones temáticos y powers-ups.
- Exportación con PyInstaller.

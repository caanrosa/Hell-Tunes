HELL TUNES — bullet hell sincronizado con la música
===================================================

INSTALACIÓN Y EJECUCIÓN
-----------------------
    pip install -r requirements.txt
    python Main.py

No se necesita librosa: el análisis musical se hace con pygame + numpy.
Si no hay archivo de música, el juego genera una pista sintética para poder
seguir jugando.


VERSIÓN EJECUTABLE (WINDOWS)
----------------------------
Para jugar sin instalar Python:

    pip install -r requirements-build.txt
    powershell -ExecutionPolicy Bypass -File .\build_windows.ps1

El script compila, pasa la prueba de humo, empaqueta con PyInstaller y deja:

    dist\HellTunes\HellTunes.exe        juego listo para ejecutar
    dist\HellTunes-Windows.zip          carpeta comprimida para compartir

Dentro del ZIP va `COMO_JUGAR.txt` con los controles y el aviso de SmartScreen.
En el ejecutable las canciones, sonidos e imagen viajan dentro del paquete
(`_internal`), mientras que los ajustes, récords y cachés se guardan en
`%APPDATA%\HellTunes` (o en la carpeta indicada por `HELLTUNES_DATA_DIR`).
Así el juego funciona aunque la carpeta del ejecutable sea de solo lectura.
La compilación usa `--onedir` (no `--onefile`): arranca más rápido y permite
ver los recursos.


CONTROLES
---------
    Flechas o WASD .......... mover
    Z o ESPACIO ............. disparar (mantener pulsado)
    SHIFT ................... concentrar: va más despacio y muestra el hitbox
    X o CTRL IZQUIERDO ...... bomba: limpia balas (no daña al jefe)
    P o ESC ................. pausa / reanudar
    M ....................... silenciar / reactivar
    F11 ..................... pantalla completa / ventana
    O ....................... opciones (volúmen, FPS y pantalla)
    Q ....................... volver al menú desde la pausa
    ESC ..................... salir del juego desde el menú
    TAB ..................... depuración + scrubber (F o F3 también valen)
    P (en el título) ........ abrir el modo práctica
    C ....................... teledirigido ON/OFF (solo en FÁCIL)
    IZQUIERDA/DERECHA ....... elegir dificultad en el título
    ENTER / ESPACIO / Z ..... abrir la lista de niveles en el título
    R o ENTER ............... reiniciar al terminar

    En la lista de niveles:
    IZQUIERDA/DERECHA ....... cambiar de canción (nivel)
    ARRIBA/ABAJO ............ cambiar de dificultad
    ENTER / ESPACIO / Z ..... jugar el nivel seleccionado
    P ....................... abrir el modo práctica
    R ....................... releer la carpeta de canciones
    ESC ..................... volver al título
    Botón ABRIR CARPETA ..... abre assets/songs en el explorador

    Con TAB activo (durante la partida), teclas numéricas —sin modificadores—:
    1 / 2 ................... saltar 1 beat hacia atrás / adelante
    3 / 4 ................... saltar 5 segundos hacia atrás / adelante
    , / . ................... alias de 1 / 2 (un beat)
    L o 0 ................... reanudar la reproducción desde ese punto
    Mantén 1/2/3/4 ......... el salto se repite solo mientras la tecla siga pulsada

    MODO PRÁCTICA
    -------------
    Se abre con P desde el título, la lista de niveles o la pausa. Permite
    elegir la fase del jefe y el minuto de la canción para practicar un
    fragmento concreto, sin puntuación ni récords.

    En el panel de práctica: ↑/↓ elige la fila, ←/→ ajusta (fase 1-3, minuto
    en pasos de 10 s, invulnerabilidad ON/OFF) y ENTER/ESC empieza o vuelve.
    Mantén ←/→ en la fila MINUTO para desplazar el tiempo sin pulsar cada vez.

    Ya dentro de la práctica (partida o pausa):
    1 / 2 / 3 ............... saltar a la fase 1, 2 o 3 del jefe
    , / . ................... retroceder / avanzar 10 s (mantén para repetir)
    I ....................... invulnerabilidad ON/OFF
    P ....................... reabrir el panel de práctica
    La práctica nunca suma puntos ni escribe en el archivo de récords; el HUD
    y la pantalla de resultados lo indican con la etiqueta PRÁCTICA.

OPCIONES
--------
Dentro de O (disponible en el menú, en pausa y en plena partida):

    MÚSICA .................. volumen 0..100 % en pasos del 5 %
    EFECTOS ................. volumen de sonidos del jefe/jugador
    FPS ..................... 30, 60, 120 o 144
    PANTALLA ................ completa a resolución nativa o ventana 4:3
    SINCRONÍA ............... offset de audio de -150 a +150 ms (pasos de 10)

↑/↓ elige la fila, ←/→ ajusta y ENTER/ESC vuelve. Los ajustes se guardan en
assets/.helltunes_settings.json y se conservan entre partidas. En pantalla
completa el juego dibuja siempre en 1200x900 y se escala con barras negras
para no deformar la imagen.
Si el dispositivo reproduce el sonido con latencia, sube SINCRONÍA en pasos
de 10 ms hasta que los ataques vuelvan a caer sobre el golpe que oyes; un
valor positivo retrasa los eventos del juego respecto al archivo.

CÓMO FUNCIONA LA SINCRONIZACIÓN
-------------------------------
1. audio_analysis.py decodifica el MP3 con pygame.sndarray, calcula energía
   (RMS), flujo espectral (STFT con numpy), onsets y el BPM por
   autocorrelación. La autocorrelación puede devolver una octava equivocada
   (43 BPM para una canción de 172), así que el tempo se normaliza a
   ~100-185 BPM y después se busca la fase que mejor alinea los beats con
   los onsets. Si un beat cae a menos de 40 ms de un golpe real, se pega a él
   para que el desfase no se acumule en canciones largas. También se guarda
   la fuerza relativa de cada onset (para distinguir golpes débiles y fuertes)
   y una estructura aproximada en bloques de 8 compases (intro, creciendo,
   clímax, calma y outro). El resultado se
   guarda en una caché .npz por canción dentro de assets/songs/ (se reutiliza
   mientras la canción no cambie).

2. conductor.py sigue la reproducción real (pygame.mixer.music.get_pos(),
   con reloj de respaldo) y entrega en cada frame: beat, downbeat, energía,
   intensidad 0..1, sección real de la canción, cambio de sección, frase de
   16 compases y un "tier" de 0 a 3. El tier usa histéresis: sube en cuanto
   se cruza el umbral, pero para bajar hay que caer un margen por debajo,
   así no parpadea entre dos catálogos en los límites. Además, en cada grupo
   de 8 compases el último es una ventana de respiro en tier 2/3: no se
   lanzan patrones nuevos y los que están vivos terminan con calma. También
   avisa con ``accent`` cuando la reproducción cruza un onset real (con un
   pequeño cooldown para no saturar) y entrega la fuerza de ese golpe en
   ``accent_strength``. El offset de SINCRONÍA se aplica aquí: desplaza los
   eventos sin tocar el archivo de música ni la caché.

   Además se calculan tres bandas espectrales (graves 30-250 Hz, medios
   250-2000 Hz y agudos 2000-9000 Hz), equilibradas entre sí, que llegan al
   estado musical como bass/mid/high. La caché se versiona: al cambiar el
   análisis se descarta automáticamente la anterior.

3. patterns.py elige los ataques según ese tier y ese "color" musical: los
   graves favorecen anillos, barreras, cruces y cortinas; los agudos
   favorecen espirales, abanicos, lluvias y látigos. El catálogo tiene 20
   patrones repartidos en cuatro tiers. Un historial de los últimos patrones
   evita repetir el anterior (y penaliza los dos anteriores), y cada patrón
   tiene una variante espejo/giro para que no se vea dos veces igual.
   Además, cada canción tiene una "firma" estable: dos patrones del tier
   actual reciben más peso, así que cada tema desarrolla motivos
   reconocibles sin necesidad de niveles escritos a mano.
   El jefe tiene un presupuesto de patrones vivos por dificultad (2/3/3):
   si está lleno, espera al siguiente beat con hueco en vez de encadenar
   otro ataque. Eso evita el muro de 5-6 patrones solapados sin quitar los
   picos: en los clímax se ven 2-3 a la vez, no una cadena continua.
   Además, cada patrón tiene un rol táctico (radial, apuntado, lluvia,
   espiral, muro o perseguidor) con su propio tope de patrones vivos: un
   muro, un apuntado, un perseguidor, dos radiales, dos lluvias y dos
   espirales. Muro + perseguidor nunca coinciden, y muro + apuntado, muro +
   lluvia y perseguidor + apuntado se penalizan. Si en un beat no queda
   ninguna combinación legible, el jefe espera.
   Los patrones de mayor riesgo están retocados: la barrera separa sus muros
   1.25 s y ensancha el hueco; la cortina usa menos escalones verticales; y
   los perseguidores giran más despacio (0.85 y 0.7 rad/s) y viven 5.5 y
   4.5 s en vez de 7 y 6, así que siguen presionando sin orbitar sin fin.
   Además, cuando la intensidad supera el 28 %, cada acento por onset
   responde según su fuerza: los débiles y los medios solo pulsan
   visualmente (anillo/partículas, sin balas); solo los fuertes avisan con un
   anillo y disparan poco después un abanico más grande. Entre acentos hay
   0.45 s de cooldown para que los onsets muy seguidos no encadenen
   micro-ráfagas. En los cambios de sección y
   cada 16 compases aparece un setpiece telegrafiado (muro con hueco, barrido
   amplio o anillo roto) elegido de forma estable por canción/sección, para
   que cada tema tenga momentos grandes y reconocibles.
   En las partes tranquilas hay un patrón por compás (anillos lentos,
   abanicos, olas, anillo roto); al crecer la intensidad aparecen espirales,
   flores, cruces, molinetes y lluvia lateral; en el clímax entran barreras,
   cortinas, perseguidores, estrellas, tormentas y lluvia cruzada. Los
   cambios de tier también producen destellos y un anillo extra, como si el
   jefe "cayera" con el drop de la canción.

4. Enemy.py cambia de fase con la vida (3 fases, cada una limpia la pantalla
   y dispara un estallido) pero la *forma* del ataque la decide la música.
   Los patrones circulares (anillos, espirales, cruces, flores, molinetes,
   estrellas y tormentas) nacen en el centro del sprite; los abanicos, olas y
   barridos salen de su borde inferior; las cortinas y muros entran desde el
   borde superior de la pantalla; la lluvia lateral y cruzada entra desde los
   bordes de la pantalla.
   Al recibir daño el sprite parpadea en blanco recortado a su silueta, y el
   destello del cambio de fase usa la misma silueta: nunca se pinta el
   rectángulo completo de la hitbox. El jefe se mueve en pasos de compás
   (elige destino en cada downbeat y se desliza hasta él) y su balanceo
   vertical sigue la fase del beat, en vez de una senoide libre.
   La vida del jefe es 1000 en FÁCIL, 700 en NORMAL y 900 en DIFÍCIL: el
   ajuste compensa que sin teledirigido se impacta menos y mantiene la pelea
   en una duración razonable.
   La dificultad también limita el catálogo y los perseguidores:
   FÁCIL usa como máximo tier 1 (sin muros de tier 2/3 ni homing enemigo),
   NORMAL llega a tier 2 (sin tormenta, lluvia cruzada, látigo ni cometas) y
   DIFÍCIL conserva todo el catálogo. Además, las balas perseguidoras tienen
   un tope simultáneo por dificultad (0 / 10 / 22): al alcanzarlo, la bala
   sale recta en vez de acumularse. El presupuesto de patrones vivos es
   2 en FÁCIL y 3 en NORMAL/DIFÍCIL; NORMAL y DIFÍCIL tienen además la
   ventana de respiro cada 8 compases. El tier real de la música se sigue
   mostrando en la depuración (con el presupuesto y el aviso RESPIRO); el
   jefe solo usa hasta su techo.

MECÁNICA DE JUEGO
-----------------
- Hitbox de 4.5 px aunque la nave sea de 30 px: rozar balas suma "graze",
  puntos y sube el nivel de disparo cada 20 roces.
- Tres niveles de disparo, vidas e invulnerabilidad tras el golpe.
- El disparo teledirigido es una ayuda exclusiva de FÁCIL (C lo alterna);
  en NORMAL y DIFÍCIL hay que apuntar con la nave para derrotar al jefe.
- La bomba despeja las balas y aturde brevemente al jugador, pero no quita
  vida al jefe: es una herramienta de supervivencia, no de daño.
- Puntuación con combo, bonos de fase, bonos de graze y bonus final; el
  récord se guarda por canción en assets/.helltunes_best.json.
- La lista de niveles es un carrusel de las canciones de assets/songs/
  (MP3, OGG, WAV o FLAC). No hay mapas manuales: cada canción genera su nivel
  al analizarse, y puedes añadir temas nuevos dejándolos en esa carpeta.
- Pantalla de resultados con tiempo, daño al jefe, DPS promedio, fases, roces,
  golpes recibidos, combo máximo y récord.
- Colisiones circulares y movimiento en coma flotante con delta-time, con lo
  que el juego se siente igual a 60 que a 144 FPS.
- Fondo (rejilla, estrellas, pulso) y cámara (sacudida, destellos) reactivos
  a la energía y a los beats.
- Menú, pausa, game over y pantalla de victoria.

ESTRUCTURA
----------
    Main.py            bucle, estados, colisiones y dibujo
    config.py          constantes y presets de dificultad
    audio_analysis.py  extracción de BPM/beats/energía/bandas (con caché)
    conductor.py       estado musical por frame + scrubber de depuración
    patterns.py        patrones de ataque
    Enemy.py           jefe, fases y disparos
    Player.py          nave, graze, vidas y bomba
    Bullet.py          balas vectoriales con sprites cacheados
    Particles.py       partículas y efectos
    SoundManager.py    sonidos tolerantes a fallos, music play/pause
    songs.py           descubre canciones y abre la carpeta de música
    ui.py              HUD y menús
    test_smoke.py      prueba sin ventana (python test_smoke.py)
    balance_report.py  métricas de presión de los ataques (sin ventana)
    dodge_bot.py       bot heurístico de esquiva (informe de alcanzabilidad)
    reachability_report.py  alcanzabilidad con jugador automático (sin ventana)
    balance_baseline.json   línea base de 30 s para detectar regresiones
    HellTunes.spec     receta de PyInstaller (recursos sin cachés ni ajustes)
    build_windows.ps1  compila, prueba y crea el ZIP para Windows
    requirements-build.txt  dependencias extra para empaquetar
    COMO_JUGAR.txt     guía breve para quien recibe el ZIP

    assets/songs/      una canción = un nivel (MP3, OGG, WAV o FLAC)

PRUEBAS
-------
    python test_smoke.py

Simula 30 segundos de partida con un reloj musical controlado, verifica que
aparezcan patrones, que el jefe reciba daño, los cambios de fase, la
victoria, el game over, las bandas espectrales, las secciones y la fuerza de
los onsets, los setpieces telegrafiados, la variedad/anti-repetición de
patrones, el recorte del sprite en los destellos, las opciones (volumen,
FPS, sincronía, mute, menú, pantalla), el scrubber con su overlay, el modo
práctica (entrada desde título y pausa, salto de fase/minuto, toggle de
invulnerabilidad y supresión de puntuación/récords), el techo de tier por
dificultad, el tope de perseguidores, la histéresis de tier, el presupuesto
de patrones, la ventana de respiro, la matriz de roles, los ajustes de
barrera/cortina/perseguidores y el comportamiento de los acentos
medios/fuertes. Al terminar restaura tus ajustes originales. Usa
controladores dummy de SDL, así que funciona sin pantalla ni tarjeta de
sonido.

    python balance_report.py --difficulty normal --song all --seconds 60

Informe de balance sin ventana: simula una o varias canciones con el jugador
quieto e invulnerable (el jefe es inmune para que la duración sea siempre la
misma) y mide patrones activos, balas en pantalla, perseguidores, darts,
rachas de presión, acentos, setpieces, presupuesto/respiro y candidatos
rechazados por la matriz de roles. Con --seconds 0 simula la canción
completa; --json guarda las métricas para comparar antes/después de un
cambio. No guarda récords ni modifica ajustes.

    python reachability_report.py --difficulty normal --song all --seconds 0
    python reachability_report.py --seeds 7,42,123 --song all --seconds 0 --summary
    python reachability_report.py --profile novato --difficulty all --song all --seconds 30 --summary
    python reachability_report.py --profile novato --difficulty all --song all --seconds 30 --no-bomb --summary
    python reachability_report.py --profile all --difficulty all --song all --seconds 30 --seeds 7,42 --summary
    python reachability_report.py --difficulty all --song all --seconds 30 --seeds 7,42 --write-baseline balance_baseline.json
    python reachability_report.py --difficulty all --song all --seconds 30 --seeds 7,42 --fail-on balance_baseline.json

Informe de alcanzabilidad (B2a): un bot heurístico juega con la velocidad real
de la dificultad y sin invulnerabilidad. Cada frame prueba 17 respuestas
(quedarse, 8 direcciones y las mismas con foco) y elige la que deja más margen
frente a las balas durante 0.4 s, penalizando los bordes. El jefe sigue siendo
inmune para simular la canción completa. Mide golpes y su contexto (patrones,
balas, perseguidores, tier, respiro), margen mínimo, segundos en casi-golpe y
en peligro, y cuántas salidas seguras veía el bot (`0` = sin salida local).
`--seconds 0` simula la canción entera; `--seed` fija los ataques aleatorios;
`--horizon` ajusta la previsión; `--no-shoot` mide solo la esquiva; `--json`
guarda las métricas. Es una cota inferior: si el bot sobrevive, existe al
menos una ruta; si recibe un golpe, el informe dice dónde y con qué patrones.
No guarda récords ni modifica ajustes.

Con `--profile novato|medio|experto` (o `all`) el bot imita limitaciones
humanas controladas: el experto es el bot original (sin retardo y con toda la
previsión); el medio reacciona en ~0.16 s, revisa cada 0.1 s, anticipa 0.28 s y
comete pequeños errores; el novato tarda ~0.3 s, revisa cada 0.22 s, anticipa
0.18 s, arrastra la dirección anterior y no usa foco. La velocidad, la hitbox y
las colisiones son siempre las reales de la dificultad. Así se puede comparar
la misma canción con un jugador nuevo, uno competente y el techo del bot, y ver
dónde aparece el primer golpe y cuánto margen queda. Los perfiles son una
aproximación para priorizar el balance, no una medida exacta de personas.

Con `--no-bomb` el bot no usa bombas; sirve para comparar la misma corrida con
y sin esa red de seguridad. El informe B3c añade cuántas bombas se usaron,
cuánto tiempo estuvo la bomba cargada, cuántos golpes ocurrieron teniendo una
bomba lista y si una muerte hipotética (al agotar las vidas reales de la
dificultad) habría sido con bomba disponible o sin ella. El experto y el medio
gastan la bomba cuando no ven ninguna salida segura; el novato solo cuando la
bala ya está a punto de tocar. Es una métrica de diseño: una muerte con bomba
disponible sugiere un problema de uso o de claridad, no necesariamente de
espacio.

Con `--seeds 7,42,123` repite la misma canción/dificultad con varias semillas y
muestra una mediana/peor caso (`--summary`). El informe también atribuye el
peligro a los patrones activos (cuánto tiempo estuvieron activos, cuánto
cerraron el espacio y con cuántos golpes se asociaron) para saber qué patrón
tocar antes de cambiar nada. Un mismo golpe cuenta para todos los patrones
activos en ese instante: el desglose sirve para comparar, no para culpar a uno
solo. `--write-baseline` guarda una línea base JSON y
`--fail-on` compara una corrida nueva contra esa línea: si empeoran golpes,
cierres, peligro, margen o balas, sale con error. La línea base incluida usa 30 s por
canción/dificultad para que el chequeo sea rápido; `--seconds 0` sigue
disponible para revisiones profundas, aunque tarda mucho más. Es un
guardarraíl de balance, no un cambio de gameplay. La línea base incluida es
del perfil experto: para comparar perfiles humanos, genera una línea aparte.

IDEAS FUTURAS
-------------
- Un segundo jefe con identidad propia (forma y patrones distintos).
- Editor de niveles y guardado de mapas de beats por canción.
- Más jefes con patrones temáticos y powers-ups.
- Exportación con PyInstaller.

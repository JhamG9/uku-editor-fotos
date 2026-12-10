<h1 align="center">Uku · contexto del proyecto</h1>

> Este documento es el plan y el diseño de Uku: por qué existe, qué se copia de Kanu, cómo funcionan el revelado,
> Mi estilo y ✦ Auto, qué falta y las decisiones pendientes. El resumen y cómo instalarlo están en el
> [README](../README.md).

<p align="center">
  <img src="img/uku-icono.png" alt="Logo de Uku, un oso de anteojos" width="160">
</p>

> **Estado:** recién empieza. Ya hay: la ventana Swift con el splash, el motor FastAPI (puerto 8766) y la interfaz
> React con la disposición de Lightroom. Sube fotos a la Mac (⇪ Subir, ⌘⇧I, o arrastrándolas), muestra la vista
> previa, el histograma y la tira de fotos de la tanda, exporta un JPEG a resolución completa (⌘⇧E) y libera
> espacio como Kanu. El resto de este documento es lo que se va a construir.
>
> **Revelar** ya funciona en vivo: los 9 paneles dibujan en la GPU (WebGL2) mientras mueves los controles, y la
> exportación usa las mismas fórmulas en Python a resolución completa. La prueba de paridad dice si las dos
> dan lo mismo: con una foto abierta en http://localhost:8766, en la consola del navegador, `await ukuParity()` o
> `await ukuParity({basic: {clarity: 50}})`. Hoy coinciden en el 99 % de los valores de color; el grano
> difiere en pocos niveles en algunos bordes.
>
> **Todo vive en la Mac, como en Kanu.** *Subir* copia las fotos (de la tarjeta o de cualquier carpeta) a
> `Fotos/<tanda>/` dentro de la carpeta de Uku (`~/Pictures/Uku` instalada; el repositorio en desarrollo), verifica
> cada copia con su huella (BLAKE2) y no sube dos veces la misma foto. Si vienen de una tarjeta, al terminar dice si
> ya se puede formatear (y avisa si la tarjeta tiene videos, que van a Kanu). Antes de subir comprueba que quepan
> dejando 15 GB libres (`UKU_MIN_FREE_GB`). *Liberar espacio* (en Biblioteca y en ⚙) borra la caché de vistas
> previas y miniaturas, menos la de la foto abierta; nunca toca las fotos, las recetas ni los exportados.
>
> **Sony A7 V (ILCE-7M5):** el rawpy de PyPI trae LibRaw 0.22.2, que todavía no la lee. LibRaw en GitHub sí.
> `tools/rawpy/compilar.sh` compila rawpy contra ese LibRaw (0.23) y lo instala en el motor: con eso Uku abre los
> ARW de 33 MP (vista previa en 0,8 s, exportación completa en 1,8 s). Hay que correrlo de nuevo si se borra
> `backend/.venv`, y el instalador `.dmg` tendrá que llevar este rawpy. macOS tampoco decodifica estos ARW todavía.
>
> La foto se ve **más oscura y plana** que en Lightroom: por ahora es el revelado neutro, sin la curva base que
> aplica Lightroom. Eso llega con el panel Básicos y ✦ Auto.

## Cómo correrlo

```bash
tools/app/build.sh            # compila la interfaz y arma Uku.app en la raíz del repo
open Uku.app                  # la primera vez crea backend/.venv e instala el motor (1–2 min)
```

Para trabajar en la interfaz con recarga en vivo, con el motor corriendo aparte:

```bash
cd backend && .venv/bin/python -m uku --no-browser   # motor en http://localhost:8766
cd apps/ui && npm run dev                            # interfaz en http://localhost:5173
```

Pruebas: `cd backend && .venv/bin/python -m pytest && .venv/bin/ruff check .`
Usan un DNG sintético que se genera en cada corrida, y además los RAW reales que haya en `pruebas-raw/`
(no van al repositorio; se saltan con el motivo si LibRaw no los lee).
El registro de la app está en `~/Library/Logs/Uku.log`.

Uku es una **app de escritorio para Mac**, hermana de [Kanu](https://github.com/JhamG9/kanu-video-editor). Kanu prepara videos y Uku prepara fotos.

- **Para quién:** para alguien que edita fotos RAW y quiere ahorrar tiempo.
- **Qué hace:** revela y corrige el color como Lightroom, limpia y retoca con pinceles como los de Photoshop,
  y aprende tu forma de editar a partir de fotos tuyas de antes y después.
- **Dónde corre:** todo en la Mac, sin nube ni suscripción, y tus fotos no salen de tu computadora.

El nombre viene del quechua *ukumari* o *ukuku*, que es el oso de anteojos. Los ukukus son los osos guardianes
del Qoyllur Rit'i. Kanu es el tucán y Uku es el oso: dos animales andinos, uno para cada app.

---

## 1. App de escritorio, como Kanu

Uku usa la misma base que Kanu, que ya funciona y ya se distribuye en `.dmg`.

### Cómo está hecho Kanu (v0.4.0)

| Capa | Tecnología | Dónde |
|---|---|---|
| Ventana de Mac | **Swift** + AppKit + **WKWebView** (unas 400 líneas): arranca el motor, muestra el splash y abre la interfaz | `tools/app/Kanu.swift` |
| Motor | **Python 3.13** + **FastAPI**/uvicorn en `localhost:8765` + **NumPy** | `backend/kanu/` |
| Video | **ffmpeg** (leer y exportar) y **Gyroflow** (estabilizar) | `backend/kanu/infra/` |
| Interfaz | **HTML, CSS y JavaScript** sin frameworks ni compilación (`app.js` de unas 2000 líneas) | `apps/legacy-ui/` |
| Instalador | `.dmg` que trae dentro Python (python-build-standalone), ffmpeg y el motor | `tools/app/empaquetar.sh` |

El motor está ordenado en capas:
- `api/`: rutas HTTP.
- `core/`: los algoritmos (`grade`, `style`, `spots`…).
- `services/`: la biblioteca, las tandas y la exportación.
- `infra/`: los programas externos.

### Qué se mantiene y qué cambia en Uku

**Se mantiene:**
- La ventana Swift con WKWebView y el mismo splash.
- El motor en Python con FastAPI, en otro puerto (por ejemplo **8766**).
- El empaquetado en `.dmg` con Python dentro.
- La organización en `api/`, `core/`, `services/` e `infra/`.

**Ventana de escritorio: Swift.** Uku es solo para Mac. La ventana en Swift usa el navegador que ya trae
macOS, es liviana y ya está probada en Kanu. Si en el futuro Uku se lleva a **Windows o Linux**, se usará
**Tauri**: también usa el navegador del sistema, y la interfaz en React y el motor en Python se quedan igual.

**Cambia, porque una foto RAW no es un video:**

1. **Los ajustes se ven en vivo, en la GPU.** En Kanu cada cambio va al motor y vuelve como imagen. Con un RAW
   de 24 a 61 MP eso se siente lento al arrastrar un control. En Uku el motor revela el RAW **una vez** a una
   vista previa lineal (unos 2560 px, en float16) y la interfaz aplica exposición, curvas, HSL, máscaras, etc.
   con **shaders WebGL2** en la GPU, a 60 fps. Ese render en la GPU es lo que se muestra en pantalla, no lo que
   se exporta.
2. **Un solo "revelado de verdad".** La **exportación** y las **tandas** se hacen en el motor (NumPy) a
   resolución completa, y los shaders son una **copia** de esas mismas fórmulas. Una prueba automática
   compara los dos para que lo que ves sea lo que exportas.
3. **La interfaz se hace con React + TypeScript + Vite, con componentes.** Era el plan original de Kanu
   («Próximas fases: `apps/ui`»), que nunca se hizo; Kanu quedó con un `app.js` de unas 2000 líneas, y esa es
   su deuda técnica. Uku empieza bien desde el día uno:
   - Cada panel (Básicos, Curva, HSL…), cada pincel, cada máscara y cada control (slider, curva, rueda
     de color) es un **componente** reutilizable.
   - El **estado de la edición** (los ajustes de la foto, el historial y deshacer) vive en un solo lugar,
     un *store* (por ejemplo Zustand), y la receta `.uku.json` es ese mismo estado guardado.
   - El **lienzo WebGL2 va aparte de React**: React maneja los paneles, y el lienzo lee los ajustes del
     *store* y repinta solo él, sin redibujar la interfaz. Así arrastrar un control va a 60 fps.
   - Se mantiene el **estilo visual de Kanu**: oscuro, los mismos tipos de letra y espaciados, sin una
     librería de componentes pesada.
   - Vite compila a archivos estáticos que el motor sirve, igual que Kanu sirve `legacy-ui`.
   - Cuando Kanu migre su interfaz a lo mismo, los controles comunes (sliders, antes y después, tandas)
     se podrán compartir entre las dos apps.
4. **La IA corre aparte del motor.** Los modelos se cargan solo cuando se usan, en un proceso aparte, para que
   la app arranque rápido y una IA pesada no congele la interfaz.

### Librerías del motor

| Para qué | Librería |
|---|---|
| Leer RAW (Sony, Canon, Nikon, Fuji, DNG, DJI) | **rawpy** (LibRaw) |
| Cálculos de imagen | **NumPy** y **OpenCV** (clonar, *healing* y relleno clásico) |
| Lentes | **lensfunpy** (lensfun) |
| Metadatos y `.xmp` de Lightroom | **exiftool** (incluido en el `.dmg`, como ffmpeg en Kanu) |
| Exportar | **Pillow** (JPEG) y **tifffile** (TIFF de 16 bits) |
| Denoise IA, máscaras y Quitar | **onnxruntime** con CoreML (RawNIND, BiRefNet, SAM 2, LaMa) |
| Pincel IA · Generar | **mflux** (MLX) con Qwen-Image-Edit, en su propio entorno, descargado al primer uso |
| Pruebas | **pytest** y **ruff**, como en Kanu |

### Estructura de carpetas

```
Uku/
├── README.md
├── backend/
│   ├── pyproject.toml
│   ├── uku/
│   │   ├── api/          rutas HTTP (FastAPI)
│   │   ├── core/         revelado: raw, develop (las fórmulas), auto, style, spots, heal, masks
│   │   ├── ai/           denoise (RawNIND), remove (LaMa), generate (mflux), masks (BiRefNet, SAM 2)
│   │   ├── services/     biblioteca, tandas, exportación, recetas (.uku.json), historial
│   │   └── infra/        exiftool, descarga de modelos, onnxruntime
│   └── tests/            incluye la prueba de que los shaders den lo mismo que el motor
├── apps/ui/              React + TypeScript + Vite
│   └── src/
│       ├── components/   controles reutilizables: slider, curva, rueda de color, histograma, tira de fotos
│       ├── modules/      Biblioteca y Revelar (las dos pantallas)
│       ├── panels/       básicos, curva, hsl, gradación, detalle, ópticas, geometría, efectos, calibración
│       ├── tools/        recortar, pincel corrector, pincel IA, máscaras
│       ├── store/        estado de la edición, historial y deshacer (= la receta .uku.json)
│       ├── api/          llamadas al motor (tipos compartidos con FastAPI)
│       └── gl/           lienzo y shaders WebGL2 del revelado en vivo (fuera de React)
├── tools/app/            Uku.swift, build.sh, empaquetar.sh (a partir de los de Kanu)
└── docs/img/             ícono, splash e imágenes del README
```

### Código que viene de Kanu

Se **copia** (no se comparte como librería por ahora) y se adapta a fotos:
- `core/grade.py`: las fórmulas de color y HSL.
- `core/style.py`: Mi estilo.
- `core/spots.py`: las manchas del sensor.
- `tools/app/`: la ventana, el splash y el empaquetado.

Si con el tiempo las dos apps comparten mucho, se puede sacar un paquete común.

**Datos:** en `~/Pictures/Uku` cuando está instalada; en la carpeta del repositorio en desarrollo, igual que Kanu.

## 2. La interfaz: Lightroom con los pinceles de Photoshop

La disposición de **Revelar** sigue la del Lightroom de escritorio nuevo (el de la nube), que es más limpia que
la de Classic: la foto ocupa casi todo, un solo panel a la derecha y una barra de herramientas vertical. La
cabecera es la de Kanu. Los pinceles son los de Photoshop. La apariencia es propia: sin logos, íconos ni
nombres de Adobe.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  Uku   Biblioteca  Revelar                         Subir   Exportar…   ⚙   │
├───────────────────────────────────────────────────────┬──────────────┬─────┤
│                                                       │ Histograma   │ ≡   │ Editar
│                                                       │ Color | ByN ✦│ ⌗   │ Geometría
│                       FOTO                            │ Perfil       │ ◷   │ Historial
│     (clic: 1:1 · arrastrar o 2 dedos: moverse)        │ ▾ Luz      👁 │     │
│                                                       │ ▾ Color    👁 │     │
│                                                       │ › Efectos  👁 │     │
│                                                       │ › Detalle…   │     │
├───────────────────────────────────────────────────────┤              │     │
│ Después|Dividido|Antes ↶ ↷ Copiar Pegar Serie Encajar %▾│              │     │
│ Tira de fotos                                          │              │     │
└───────────────────────────────────────────────────────┴──────────────┴─────┘
```

### Módulos

**Biblioteca** es donde se suben las fotos, se ven las tandas y el espacio. Más adelante: la cuadrícula con
estrellas, banderas y filtros, y procesar una tanda entera con Auto o con Mi estilo.

**Revelar** tiene a la derecha la barra de herramientas y el panel de la herramienta elegida:

- **Editar** (`E`): arriba Color o Blanco y negro, ✦ Auto y el perfil. Debajo, los grupos plegables. Cada
  grupo tiene el **ojo**, que lo apaga solo para comparar (no cambia la receta), y ↺ para restablecerlo.

| Grupo | Controles |
|---|---|
| **Luz** | Exposición, Contraste, Altas luces, Sombras, Blancos, Negros · **Curva** por puntos (RGB y por canal) y paramétrica |
| **Color** | Temperatura, Tinte, Intensidad, Saturación · **Mezcla de colores** (8 colores) · **Gradación de color** (ruedas de sombras, medios, altas luces y global) |
| **Efectos** | Textura, Claridad, Borrar neblina · Viñeta ◀ (punto medio, redondez, desvanecer) · Granulado ◀ (tamaño, aspereza) |
| **Detalle** | Enfoque ◀ (radio, detalle, máscara) · Reducción de ruido · Ruido de color. Más adelante, **Denoise IA** (§4) |
| **Óptica** | Distorsión, viñeta del lente, aberración cromática |
| **Calibración** | Primarios rojo, verde y azul |

- **Recortar y geometría** (`R`): recorte con proporción, girar 90°, voltear, enderezar, perspectiva vertical
  y horizontal, y escala. Funciona como el de Lightroom: el recorte llena el visor y la foto de alrededor se ve
  oscura; al soltar una esquina el visor se acomoda; arrastrar dentro mueve la foto debajo; **arrastrar por fuera
  endereza** (con una cuadrícula fina y el ángulo). El recorte **nunca se sale de la foto**: al enderezar o
  corregir la perspectiva se achica lo justo para no dejar esquinas negras, y si vuelves a 0 recupera su tamaño.
  El panel es como el de Lightroom: **Aspecto** con candado (fija la proporción de ahora) y el botón para pasar
  de horizontal a vertical; **Enderezar** con **AUTO** (busca el horizonte o una línea larga; si no hay una clara,
  lo dice y no toca nada); **Superposición de recorte** (tercios, cuadrícula, áurea, diagonales o ninguna);
  **Rotar y voltear**; y arriba, enderezar automático y restablecer recorte, giro y volteo.
- **Historial** (`H`): cada paso, para volver a cualquiera.
- Más adelante, en la misma barra: **Pincel corrector** y **Pincel IA** (§3), **Máscaras** (sujeto, cielo,
  fondo y persona con IA, pincel, degradados y rango) y **Ojos rojos**.

Abajo de la foto: antes y después, deshacer y rehacer, copiar y pegar ajustes, restablecer, y el zoom.

**El visor**, como el de Lightroom: **Encajar** (la foto entera), **Rellenar** (llena el visor), **1:1** (un
píxel del RAW por píxel de la pantalla) y del 12,5 % al 1600 %. Clic en la foto: de Encajar al último zoom justo
en ese punto, y de vuelta. Arrastrar o deslizar con dos dedos mueve la foto; pellizcar o `⌘` + rueda acerca donde
está el puntero. Cuando la foto no cabe, abajo a la derecha aparece el **navegador** (la foto chiquita con un
recuadro en lo que ves; clic o arrastrar para ir a otra parte). Mantener apretado acerca mientras aprietas y al
soltar vuelve. `Tab` esconde los paneles de los lados, `⇧Tab` deja solo la foto, `/` la tira de fotos y `F` es
pantalla completa. `I` muestra la información de la foto y `J` marca en rojo lo quemado y en azul lo negro.

La **tira de fotos** de abajo agrupa las fotos por **día de la toma** (por la fecha de la cámara), como Kanu
con los videos: cada día es una cabecera («16 ago · 2026 · 42 fotos») que se expande o se contrae con un clic.
El día de la foto abierta se abre solo (si no lo cerraste) y Uku recuerda cuáles abriste o cerraste.

Por qué se ve nítido: la vista previa sale del RAW revelado entero (no a media resolución, que junta 4 píxeles
en uno) y achicado con Lanczos; el lienzo es del tamaño del visor en píxeles de pantalla; alejado, la foto
revelada se achica con mipmaps y, de cerca, cada píxel de pantalla se revela directo. Desde ~55 % de zoom, Uku pide
al motor solo el pedazo que estás viendo a **resolución completa** (con sus guías calculadas con los radios de la
foto entera), así que a 1:1 ves los píxeles reales, igual que al exportar.
Los deslizadores son como los de Lightroom: el valor se puede escribir, doble clic vuelve al valor por defecto,
el tramo cambiado se ve en claro y la flecha ◀ despliega los controles de más.

### Atajos (los mismos de Lightroom donde se pueda)

| Tecla | Acción |
|---|---|
| `G` / `D` | Biblioteca / Revelar |
| `\` | Antes / después |
| `Y` | Vista dividida |
| `E` / `R` / `H` | Editar / Geometría / Historial |
| `Z`, `espacio` o clic en la foto | Encajar / 1:1 (o el último zoom) |
| Mantener apretado en la foto | Acercar mientras se aprieta (y moverse); al soltar vuelve a Encajar |
| `I` | Información sobre la foto: nombre, fecha, tamaño, cámara, lente y exposición |
| `J` | Marcar lo quemado (rojo) y lo negro (azul) |
| `/` | Mostrar u ocultar la tira de fotos |
| `⌘+` / `⌘−` / `⌘0` | Acercar / alejar / Encajar |
| `Tab` / `⇧Tab` / `F` | Sin paneles a los lados / solo la foto / pantalla completa |
| `⌘[` / `⌘]` | Girar 90° a la izquierda / derecha |
| `Q` | Pincel corrector (`[` `]` tamaño, `⌥ clic` origen al clonar, `Supr` borra) |
| `[` / `]` | Tamaño del pincel |
| `⌘Z` / `⌘⇧Z` | Deshacer / rehacer (historial completo) |
| `⌘⇧R` | Restablecer todo |
| `⇧A` | ✦ Auto |
| `1`–`5` | Estrellas |
| `P` / `X` | Marcar / Rechazar |
| `⌘⇧C` / `⌘⇧V` | Copiar y pegar ajustes entre fotos |

### Edición no destructiva

El RAW **nunca se toca**. Los ajustes, los trazos de pincel y las máscaras se guardan como receta en un archivo
junto a la foto (por ejemplo `DSC0001.uku.json`). El **historial** permite volver a cualquier paso.
Las zonas generadas con IA se guardan como capas aparte, en PNG con su máscara.

## 3. Los dos pinceles

Son dos herramientas separadas, a propósito: una **limpia** con los píxeles de la propia foto
y la otra **inventa** contenido nuevo.

### ◉ Pincel corrector (normal, sin IA generativa)

Equivale al **Pincel corrector puntual** y al **Tampón de clonar** de Photoshop, y a **Eliminar manchas**
de Lightroom.

- **Modo corregir:** pintas sobre la mancha y Uku busca una zona parecida de la misma foto, la copia
  y la funde con los bordes (mezcla de Poisson o *healing*).
- **Modo clonar:** `⌥ clic` elige el origen y pintas para copiarlo tal cual.
- **Origen automático o manual:** la zona de donde se copia se ve marcada y se puede arrastrar.
- **Visualizar manchas:** una vista en alto contraste para encontrar el polvo del sensor, como en Lightroom.
- **Polvo automático:** detecta las manchas del sensor y las marca. Se reutiliza lo que ya hace Kanu.
- **Rellenar según el contenido** (sin IA): para zonas medianas usa un algoritmo clásico (PatchMatch),
  como el relleno de Photoshop antes de la IA.

Es rápido, no inventa nada y sirve para el 90 % de la limpieza.

### ✦ Pincel IA (generativo)

Equivale a **Quitar**, **Relleno generativo** y **Expansión generativa** de Photoshop.

- Pintas la zona y eliges entre dos modos:
  - **Quitar**, sin texto: borra el objeto (un cable, una persona, un letrero) y reconstruye el fondo.
  - **Generar**, con texto: escribes qué quieres ("cielo despejado", "una roca") y lo crea.
- Muestra **3 variantes** para elegir, como Photoshop, y se pueden pedir más.
- **Expandir el lienzo:** agranda la foto e inventa los bordes.
- El resultado queda como **capa** con máscara: se puede apagar, borrar o retocar con el pincel normal.
- La foto queda **marcada** como "con partes generadas" (ver §6).

## 4. IA en local: qué modelos usar

Todo corre en Apple Silicon. Los modelos **no vienen dentro de la app**: se descargan la primera vez
que se usa la función, porque pesan de cientos de MB a varios GB.

| Función | Modelo candidato | Notas |
|---|---|---|
| Máscara de sujeto o fondo | BiRefNet | Rápido y de buena calidad en los bordes |
| Máscara con un clic | SAM 2 | Clic sobre un objeto para seleccionarlo |
| Máscara de cielo | Un modelo de segmentación de cielo | Por elegir |
| Pincel IA · Quitar | **LaMa** | Segundos, estable, sin texto |
| Pincel IA · Generar y Expandir | **Qwen-Image-Edit** con [mflux](https://github.com/filipstrand/mflux) (MLX) | Ya instalado: `mflux-generate-qwen-edit`. Tarda de decenas de segundos a minutos |
| Denoise IA | **RawNIND (UtNet2)**, elegido. Detalles en «Denoise IA» más abajo | Trabaja **sobre el RAW**, como el Denoise de Lightroom y DeepPRIME de DxO. Licencia **GPL-3.0** |
| Súper resolución | SeedVR2 (`mflux-upscale-seedvr2`) o Real-ESRGAN | Para duplicar la resolución |

### Denoise IA: RawNIND (UtNet2)

**Elegido:** RawNIND UtNet2, de Brummer y De Vleeschouwer (2025).

- Trabaja **directamente sobre el RAW**, antes de convertirlo en imagen, que es donde el denoise rinde más.
- Es el denoise IA por defecto de darktable desde la 5.6.
- Viene en ONNX (`darktable-org/darktable-ai`, `models/rawdenoise-nind`) y corre bien en la Mac.
- Tiene **dos variantes**, y se elige sola según el sensor:
  - **Bayer:** quita el ruido y además hace el demosaico.
  - **RGB lineal (Rec.2020):** para sensores que no son Bayer, como el X-Trans de Fuji.
- Ya hay apps que lo usan en Mac, como RapidRAW, en una versión adaptada a Apple Silicon.

**¿Hay una versión mejor en 2026?** A diciembre de 2026 **no hay una versión nueva oficial** de RawNIND.
El código de origen está en `trougnouf/rawnind_jddc`. Las novedades de 2026 vienen de otros proyectos.
Vale la pena compararlos con RawNIND en las mismas fotos:

| Candidato 2026 | Qué es | Estado |
|---|---|---|
| **Okeinla** (`AyedaOk/okeinla`) | RawNIND + NAFNet: quita el ruido y hace el demosaico en el RAW Bayer | Versión 1.1 (nov. 2026) en Hugging Face (`AyedaOk/okeinla`): ONNX de 117 MB (`onnx/model_bayer.onnx`) y paquete para darktable. GPL-3.0. **No publica comparaciones con UtNet2**: es de una sola persona, con 6 estrellas en GitHub. Solo Bayer, sin variante para Fuji X-Trans. Hay que medirlo |
| **Ansel AI raw denoise** (jul. 2026) | Un modelo por cámara (Bayer y X-Trans) de 7 a 36 MB. Trabaja antes del demosaico | GPL. Aprovecha que conoce el ruido de cada cámara |
| **rawdenoise-lab denoiser_1.1** (nov. 2026) | Denoise experimental sobre Bayer, en ONNX y PyTorch | Proyecto de una persona; la licencia de los pesos no está clara |
| **Learned Nonlocal Feature Matching** (arXiv 2604.17453) | Investigación de RAW a RAW con buenos resultados en el benchmark DND | Hay código; no está confirmado que haya pesos |

No hay comparaciones independientes entre estos modelos: cada proyecto reporta sus propios números.
**Plan:**
1. Integrar RawNIND UtNet2.
2. Armar una prueba con fotos de ISO alto (3200 a 12800) de la cámara del autor y del dron.
3. Comparar UtNet2, Okeinla y el Denoise de Lightroom en las mismas fotos.

Se cambia de modelo solo si otro gana a simple vista.
**Cuidado:** algunos pesos se entrenaron con datos no comerciales (por ejemplo LRID, CC BY-NC 4.0) y no sirven.

**Licencias.** Uku será MIT, como Kanu, así que solo se integran modelos que permitan uso comercial.
Qwen-Image-Edit, LaMa, SAM 2 y BiRefNet lo permiten. **FLUX.1 Fill [dev] y FLUX Kontext [dev] no**:
sirven para probar, pero no para distribuir. Hay que verificar la licencia de cada modelo antes de integrarlo.

## 5. Edición automática y "Mi estilo" con RAW

### ✦ Auto

Un botón, igual que el Auto de Lightroom, que corrige exposición, balance de blancos, contraste, luces,
sombras, blancos, negros, intensidad y saturación. Analiza el **histograma del RAW lineal**
(sin la curva de la cámara), así que tiene más información que si partiera de un JPEG.
Funciona foto por foto o en tanda. La exposición lleva los medios tonos a su sitio, pero sin quemar el cielo:
si lo más claro (el 3 %) pasaría de lo que Altas luces todavía recoge, sube solo la mitad y el primer plano lo
levantan las sombras y tu curva.

### Mi estilo: aprender cómo editas tú

Es como "Mi estilo de color" de Kanu (`Kanu/backend/kanu/core/style.py`), pero aprovechando que el RAW
trae mucha más información. Tú cargas ejemplos de **antes y después** y Uku aprende a editar como tú.

**Así funciona hoy (opción B, la de Lightroom en la nube).** En Biblioteca, sección *Mi estilo*:

1. **Subir RAW y JPG…** (o una carpeta con los dos). El final va con su RAW por el nombre:
   `DSC01231-Edit_moyas_bogota.jpg` va con `DSC01231.ARW`. Del RAW no se guarda una copia: solo su revelado
   plano a 1280 px (`Estilo/originales/*.npy`), y el JPG se copia tal cual a `Estilo/finales/`.
2. **✦ Aprender mi estilo** (unos 1–2 min para 485 pares: usa todos los núcleos). Para cada par:
   - Parte de una base automática: ✦ Auto (que pone exposición, contraste, luces, sombras, blancos y negros).
     El balance de blancos solo corrige cuando la cámara se equivocó feo (un RAW todo magenta); una escena
     verde o naranja no se toca.
   - Aprende **tu curva de tonos** (7 puntos, de los percentiles de luminancia), **neblina y claridad** (midiendo
     el contraste local en una rejilla) y **tu color**: temperatura,
     tinte, intensidad, saturación, gradación de sombras y altas luces, y saturación de los 8 colores.
   - Compara tonos y colores, no píxeles (como Kanu): da igual que hayas recortado, enderezado o retocado.
   - El optimizador es Levenberg–Marquardt, por turnos: curva, luego color, y otra vez.
3. **✦ Auto** (en Revelar o en cada tanda) abre una ventana que pregunta **qué corregir**: solo esta foto, la
   carpeta de la foto o una de tus tandas, y qué arreglar además del color: **quitar el ruido** (según el ISO
   y cuánto se aclara) y **enderezar** (si encuentra el horizonte o una línea larga y clara; recorta lo justo
   para no dejar esquinas vacías y nunca pisa tu recorte). `⇧A` corrige directo la foto abierta.
   Cada foto lleva una **etiqueta**, como en Kanu: **AUTO** (azul) si está tal cual la dejó ✦ Auto, **MANUAL**
   (violeta) si la moviste tú después, y sin etiqueta si no la has tocado. Se ven en la tira de fotos, en la
   cabecera de cada día y en cada tanda. ✦ Auto en tanda **no toca las MANUAL** (salvo que lo marques) y
   vuelve a calcular las AUTO. Para cada foto:
   - Busca tus 5 pares más parecidos en tipo de escena.
   - Exposición, tonos y balance de blancos van como *diferencia frente a la base automática*, porque dependen
     de cada foto.
   - El resto del color va tal cual, porque es tu gusto.
   - Con pocos ejemplos o una escena muy distinta, se queda más cerca de la base.
   - El historial dice «✦ Mi estilo».

Prueba con 39 pares reales (Las Moyas y Guaviare), prediciendo fotos que no vio: se ve en
`docs/img/mi-estilo-prueba.jpg`. Lo que todavía no aprende:
- Las **máscaras locales**, como un cielo oscurecido o un sujeto iluminado.
- La **claridad**: a baja resolución no se mide bien.
- **Neblina**: la aprende, pero todavía flojo.

Con 10 a 30 pares de escenas distintas ya se nota; con más, mejor.

**Lo que ya hace Kanu (y se reutiliza):**
1. Para cada par, busca qué valores de los controles (exposición, contraste… y HSL) convierten el original
   en tu versión, comparando tonos y colores sin necesitar los píxeles alineados.
2. Guarda también los **rasgos de la escena** (brillo, contraste, color dominante).
3. Con una foto nueva **predice cómo se vería tu final**: su base más lo que tú cambias en tus fotos más
   parecidas (y lo que en general cambias según la escena). Después busca los deslizadores que llevan la foto
   a eso. Así no promedia deslizadores (dos ediciones con números distintos pueden verse igual, y su promedio
   no se parece a ninguna). Con pocos ejemplos se acerca más al Auto.
4. Aprende también el **tono y la luminancia de cada color**, no solo su saturación (por ejemplo, si corres
   los amarillos hacia verde y los verdes hacia verde azulado).
5. **Aprende de lo que corriges en Uku.** Si después de ✦ Auto mueves algo a mano (o editas una foto desde
   cero), cuando dejas de tocarla unos 20 segundos esa foto se vuelve un ejemplo más (`uku-<nombre>` en la
   lista de Mi estilo), como si hubieras subido su JPG final. Si vuelves a ✦ Auto, deja de serlo.

**Pasar a la serie.** Las fotos de la misma carpeta tomadas seguidas (menos de 2 minutos entre una y otra,
por la hora de la cámara) son una serie. Lo que corregiste a mano después de ✦ Auto (temperatura +8, altas
luces −20…) se **suma** a las otras fotos de la serie con el botón «Pasar a la serie» de la barra de abajo,
encima de su propio ✦ Auto (las que no habías editado reciben primero su ✦ Auto). El recorte y los giros no
se pasan. Cada foto queda con un paso «Corrección de DSC…» en su historial.

Medido con 120 de tus fotos que el estilo no vio (ni las de su misma ráfaga), la distancia a tus finales
bajó de 0,274 a 0,224 con estos cambios (sin estilo: 0,446).

**Lo que cambia con RAW (y lo hace mejor que con video).** Hay tres formas de darle tus ejemplos,
de mejor a peor:

| Qué cargas | Cómo aprende | Ventaja |
|---|---|---|
| **A. RAW + su `.xmp` de Lightroom** | Lee directamente los valores que usaste: `crs:Exposure2012`, `crs:Contrast2012`, `crs:Highlights2012`, `crs:Shadows2012`, `crs:Whites2012`, `crs:Blacks2012`, `crs:Temperature`, `crs:Tint`, `crs:Vibrance`, `crs:Saturation`, HSL, curvas, gradación de color, etc. | No adivina: son **tus números exactos**. Sirve para cientos de fotos de golpe |
| **B. RAW + el JPEG exportado** | Revela el RAW con el motor de Uku y busca los controles que llevan al JPEG. Compara tonos y colores, así que sirve aunque la recortes o retoques | Funciona aunque no tengas los `.xmp` |
| **C. Solo los JPEG finales** | Aprende el "aspecto" que se repite: punto negro, contraste, saturación y temperatura | Para cuando ya no existe el RAW. Es lo que hace Kanu con "solo finales" |

Detalles importantes:

- **De dónde sacar los `.xmp`.** Lightroom los escribe si activas *Escribir automáticamente los cambios en XMP*
  o con `⌘S` sobre las fotos. Los DNG los llevan **dentro**. También se puede leer el **catálogo `.lrcat`**,
  que es SQLite (tabla `Adobe_imageDevelopSettings`), para importar todas tus ediciones sin exportar nada.
  Esto está por verificar.
- **Lightroom en la nube (web o la app de Lightroom, no Classic).** Es lo que usa el autor. Ahí las ediciones
  viven en la nube de Adobe y **no hay `.xmp` en la Mac**. Por eso el camino principal es el **B**:
  bajar el **RAW original** y el **JPEG exportado** con el mismo nombre.
  Para la opción A se puede probar *Exportar → Original + ajustes* (o exportar como DNG con los ajustes adentro)
  y ver si incluye los valores; está **por verificar** en Lightroom web.
- **El RAW siempre es el original.** Lightroom nunca modifica el RAW: las ediciones son una receta aparte.
  No existe un "RAW modificado".
- **Los números de Adobe no son los de Uku.** "+30 de sombras" en Lightroom no da exactamente lo mismo
  en el motor de Uku. Por eso se combinan A y B: el `.xmp` dice **qué movías** y el JPEG dice
  **cómo quedó**, y con eso se calibra la equivalencia.
- **Más allá de los controles.** Con suficientes pares (unos 50 o más) se puede entrenar un modelo pequeño
  que aprenda una **LUT 3D adaptada a cada foto**. Sirve para lo que los controles globales no capturan,
  como el rosa selectivo de las salinas de Manaure que ya se vio en Kanu.
  Referencias para investigar: *MIT-Adobe FiveK* (5000 RAW editados por 5 expertos),
  *Image-Adaptive 3D LUT* y *HDRNet*.
- **Por tipo de escena.** Igual que en Kanu, más pares de escenas distintas (noche, bosque, atardecer,
  dron) hacen que se parezca más.
- **Aprende mientras editas.** Las fotos que ajustas a mano en Uku y apruebas también cuentan como pares,
  como en Kanu.
- **Borrar mi estilo** deja Uku limpio, sin tocar tus fotos.

## 6. Revelado RAW (el motor)

Esto está por definir en el chat dedicado al proyecto.

- **Lectura:** LibRaw con `rawpy`, para Sony (ARW), Canon (CR2 y CR3), Nikon (NEF), Fuji (RAF), DNG,
  DJI y celulares (ProRAW).
- **Flujo:** RAW → demosaico → **lineal en gamut amplio** (ProPhoto o Rec.2020 lineal, en float) →
  balance de blancos → ajustes → curva → salida sRGB o Display P3.
- **Perfiles de color:** las matrices de la cámara que trae el DNG o LibRaw. Más adelante, perfiles DCP.
- **Altas luces con margen (como Lightroom):** LibRaw multiplica rojo y azul por el balance (hasta ×2,4) y, en
  su modo normal, recorta después: un cielo que el sensor sí guardó salía blanco plano o rosado. Uku lo lee en
  modo `Blend` (sin recortar) y vuelve al brillo de siempre en float, así que lo más claro puede pasar de 1.
  Las Sony con RAW comprimido llenan el verde antes del nivel de blanco que declaran (~35 100 de 39 002), y
  LibRaw no se entera: donde el verde está alto y el rojo y el azul igual o más (la firma de un cielo quemado,
  nunca de una hoja), el píxel se lleva a un gris con el brillo de su canal mayor (`raw.rebuild_highlights`).
  Y bajar **Altas luces** también recoge lo que pasa de blanco, con una rodilla suave (motor y shader iguales).
- **Lentes:** con `lensfun`.
- **Velocidad:** una vista previa rápida (RAW a media resolución, en caché) para mover los controles en vivo,
  y el render completo al exportar. Los ajustes en vivo van en WebGL2 (ver §1).
- **Exportar:** JPEG o TIFF de 16 bits, conservando EXIF y GPS, con preajustes de tamaño.
  Las fotos con partes hechas por **IA generativa** se marcan, porque varios bancos de stock exigen
  declararlo o las rechazan.

## 7. Primeros pasos

- [x] Esqueleto como Kanu: ventana Swift, motor FastAPI e interfaz web con splash e ícono.
- [x] Abrir un RAW, mostrar la vista previa y el histograma, y exportar un JPEG con el EXIF y el GPS del RAW
  (fecha y zona horaria, cámara, lente, exposición, ubicación; con `exifread`) y el perfil sRGB incrustado.
- [x] Los 9 paneles de Revelar funcionando en vivo en la GPU (Básicos, Curva de tonos, Mezcla de colores,
  Gradación de color, Detalle, Ópticas, Geometría, Efectos y Calibración), con antes y después (`\`, `Y`),
  historial y deshacer (`⌘Z`, `⌘⇧Z`), copiar y pegar ajustes (`⌘⇧C`, `⌘⇧V`), restablecer por panel o todo, y
  la receta `.uku.json` junto a la foto (se guarda sola). Falta: cuentagotas del balance de blancos,
  perfiles de cámara DCP y miniaturas con los ajustes.
- [x] Recortar y girar (`R`): recorte con proporción (libre, original, 1:1, 4:5, 3:2, 16:9…), girar 90°
  (`⌘[`, `⌘]`), voltear, enderezar. Es parte del revelado (no destructivo): el motor y el shader dan lo mismo y
  la exportación sale recortada. Enter o `E` cierra la herramienta.
- [x] ✦ Auto sobre el RAW lineal (`⇧A`): exposición, altas luces, sombras, blancos y negros. Es una primera
  versión por reglas; la buena llega con Mi estilo.
- [x] Mi estilo con RAW + JPG final (opción B): subir pares, aprender, ✦ Auto con tu estilo y a toda una tanda.
- [ ] Mi estilo, opción A: leer los `.xmp` de Lightroom (tus números exactos).
- [x] Pincel corrector (`Q`), como el Pincel corrector puntual de Photoshop: **Corregir** busca solo de dónde
  copiar y empata el tono con el borde (membrana pull-push en log, como Poisson); **Clonar** copia desde donde
  hiciste `⌥ clic`. Tamaño (`[` `]`), desvanecer y opacidad; el origen se arrastra; `Supr` borra. Trabaja sobre el
  lineal antes del revelado (`core/retouch.py`) y la interfaz recibe solo el pedazo corregido (`/api/retouch`).
  Falta: Visualizar manchas y que *Antes* muestre la foto sin corregir.
- [x] Pincel IA, **Quitar** (`Q` → ✦ Quitar IA): LaMa (Big LaMa, Apache-2.0) con PyTorch en la GPU de la Mac (Metal).
  Mira el trazo y otro tanto alrededor, trabaja a 512 px (a más resolución deja manchas lisas), y al agrandarlo
  se le devuelve el grano de la foto. El relleno se guarda por trazo en `.cache/ia` y la vista previa y la
  exportación usan el mismo. La primera vez el panel instala PyTorch y baja el modelo (206 MB, con su SHA-256)
  a `Modelos/`. Unos 1,5 s por trazo (2 s más la primera vez, al cargar el modelo).
- [ ] Pincel IA, **Generar** con texto (Qwen-Image-Edit) y Expandir el lienzo.
- [ ] El instalador `.dmg` tiene que llevar PyTorch o saber instalarlo en su Python.
- [ ] Biblioteca con cuadrícula, estrellas y tandas. Ya hay: subir tandas y verlas; faltan estrellas, banderas y filtros.

## Logo y splash

Las dos imágenes son grabados en tinta sobre verde oliva (`#8F9566`), generados con Gemini el 2026-11-20.

| Ícono | Arte del splash |
|---|---|
| <img src="img/uku-icono.png" alt="Ícono de Uku" width="200"> | <img src="img/uku-splash.png" alt="Arte del splash: el oso en el páramo" width="200"> |
| `docs/img/uku-icono.png`: 1024 px, con esquinas redondeadas (R=228) como el tucán de Kanu | `docs/img/uku-splash.png`: 1040×1404, el oso sobre una roca en el páramo, con frailejones y nevados |

- **Ícono de la app:** `docs/img/Uku.icns`, hecho con la cuadrícula de macOS (arte de 824 px en un lienzo de
  1024, igual que `Kanu.icns`), para que se vea del mismo tamaño que Kanu en el Dock.
- **Splash: ya está hecho y no se rediseña.** El código está en la función `splashHTML()` de
  [`tools/app/Uku.swift`](../tools/app/Uku.swift). Así se ve:

  <img src="img/uku-splash-final.png" alt="Splash de Uku: panel negro con el nombre a la izquierda y el oso a la derecha" width="660">

  - Ventana sin bordes de **880×540**, con sombra, que dura **3 s** y luego se desvanece. Es el mismo diseño
    que el splash de Kanu.
  - **Izquierda** (47 %, fondo `#0b0c0e`): «**Uku**» en 64 px, en negrita y verde oliva claro `#b8c088`;
    debajo, «**Editor de Fotos RAW**» en blanco; abajo, «Ilustración: oso de anteojos, el ukuku de los Andes.»,
    el copyright con la licencia y la versión, el estado «Abriendo…» que pasa a «Listo», y
    «Hecho con Python, NumPy, LibRaw y WebKit. Tú sales a fotografiar. Uku se encarga del revelado.»
  - **Derecha:** `uku-splash.png` recortada para llenar el espacio (`object-fit: cover`, centrada al 35 %),
    con un zoom suave de entrada (de 1.07 a 1) y una barra de carga blanca de 3 px abajo.
  - Si al final Uku queda en **GPL-3.0** (ver Licencia), hay que cambiar «licencia MIT» en el texto del splash.
- **Originales:** en `Kanu/tools/icono/uku/` están los JPG de Gemini (`uku_gemini_original.jpg`,
  `splash_gemini_original.jpg`), `uku_icono_mac.png` y `splash_provisional.png`.
- **Descartados:** los osos dibujados con código (`Kanu/tools/icono/oso.py`). No volver a ese camino.

## Licencia

MIT, igual que Kanu (por confirmar).

**Decisión pendiente por el denoise.** RawNIND (y Okeinla y Ansel) son **GPL-3.0**. Hay dos caminos:
1. **Uku entero bajo GPL-3.0**, como darktable. Es lo más simple y lo más limpio.
2. **Uku MIT** y el modelo como **descarga aparte** que el usuario baja en el primer uso, sin incluirlo en el `.dmg`.
   Esto es más discutible legalmente.

Hay que decidirlo antes de publicar la primera versión.

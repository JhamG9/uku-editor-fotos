<h1 align="center">Uku - Editor de Fotos RAW</h1>

<p align="center">
  <img src="docs/img/uku-icono.png" alt="Logo de Uku, un oso de anteojos" width="160">
</p>

<p align="center">
  <b>Tú haces la foto. Uku la revela.</b><br>
  Todavía no hay instalador: por ahora se usa <a href="#desde-el-código">desde el código</a>.
</p>

<p align="center">
  <img src="docs/img/uku-splash-final.png" alt="Uku: editor de fotos RAW. El oso de anteojos en el páramo." width="800">
</p>

Uku es un editor de fotos RAW para Mac, hecho para preparar fotos para bancos de stock sin depender de
Lightroom. Es hermano de [Kanu](https://github.com/JhamG9/kanu-video-editor): Kanu prepara videos y Uku
prepara fotos. Todo corre en tu Mac, sin nube ni suscripción, y tus fotos no salen de tu computadora.

- **Revela el RAW como Lightroom**: los 9 paneles (Básicos, Curva, Mezcla de colores, Gradación, Detalle,
  Ópticas, Geometría, Efectos y Calibración) se dibujan en vivo en la GPU mientras mueves los controles.
- **Aprende tu estilo** a partir de tus fotos editadas (el RAW y el JPG final) y también de lo que editas en
  Uku, y lo aplica a cada foto nueva.
- **✦ Auto a una foto o a una tanda entera**: corrige el color con tu estilo, quita el ruido según el ISO y
  endereza el horizonte. Cada foto queda marcada **AUTO** o **MANUAL**, como en Kanu, y las que moviste a mano
  no se tocan.
- **Pasar a la serie**: lo que corriges en una foto se suma a las tomadas seguidas en el mismo lugar.
- **Pincel corrector como el de Photoshop**: pintas sobre una mancha, el polvo o un cable y Uku la tapa con
  píxeles de la misma foto, empatando el tono; o clonas desde donde hiciste `⌥ clic`.
- **Quitar con IA**: pintas sobre una persona, un letrero, un logo o un cable y la IA (LaMa, en tu Mac)
  reconstruye lo que hay detrás.
- **Recorta y endereza como Lightroom**: el recorte nunca se sale de la foto, se endereza arrastrando por fuera
  y hay AUTO para el horizonte.
- **Visor con el detalle real del RAW**: 100 % píxel a píxel, navegador, antes y después, y los atajos de Lightroom.
- **Sube las fotos de la tarjeta** a tandas, verifica cada copia y te dice cuándo puedes formatear.
- **Exporta un JPEG** a resolución completa, con los datos de la cámara (fecha, cámara, lente, exposición, GPS).

La edición nunca toca el RAW: cada foto guarda su receta en un `.uku.json` al lado, con todo su historial.
El plan del proyecto, cómo funciona por dentro y lo que falta están en [docs/CONTEXTO.md](docs/CONTEXTO.md).

## La interfaz

**Revelar.** Al centro el visor, abajo la tira de fotos agrupada por día con sus etiquetas AUTO y MANUAL, y a
la derecha los paneles: Editar, Recortar y girar, e Historial.

**✦ Auto.** Pregunta qué corregir (esta foto, su carpeta o una tanda) y qué arreglar además del color: el ruido
y el horizonte.

**Recortar y girar.** Aspecto con candado, cambiar de horizontal a vertical, Enderezar con AUTO, guías
(tercios, cuadrícula, áurea, diagonales) y rotar o voltear.

**Subir.** Arrastra las fotos o una carpeta, elígelas en el Finder o sube la tarjeta conectada con un clic.

**Mi estilo.** Le das pares de antes y después (o simplemente editas en Uku) y aprende cómo editas tú.

## Instalar

Necesitas un Mac con Apple Silicon (M1 o más nuevo).

Todavía no hay instalador `.dmg`: Uku se arma desde el código (ver abajo). Tus fotos, recetas y exportados se
guardan en la carpeta de Uku (`~/Pictures/Uku` cuando esté instalada; en desarrollo, la propia carpeta del
repositorio, sin ir a GitHub). Si algo falla al arrancar, el detalle queda en `~/Library/Logs/Uku.log`.

### Desde el código

Requisitos: [Homebrew](https://brew.sh), Python 3.11 o más nuevo, Node.js 20 o más nuevo y las Command Line
Tools de Xcode.

```bash
brew install python node
```

```bash
git clone https://github.com/JhamG9/uku-editor-fotos.git Uku
```

```bash
cd Uku && tools/app/build.sh
```

```bash
open Uku.app
```

`build.sh` compila la interfaz y arma **Uku.app** en la raíz del repositorio. La primera vez que la abres crea
el entorno de Python e instala el motor (uno o dos minutos); las siguientes abre directo.

**Sony A7 V (ILCE-7M5):** el `rawpy` de PyPI todavía no lee sus ARW. `tools/rawpy/compilar.sh` compila rawpy
contra el LibRaw más nuevo de GitHub y lo instala en el motor. Hay que correrlo otra vez si se borra
`backend/.venv`.

## Cómo está hecho

Uku.app es una ventana nativa (Swift + WebKit) que arranca un motor local en Python (FastAPI) y muestra el
editor en `http://localhost:8766`. El editor está hecho en React + TypeScript (Vite). El revelado se dibuja en
vivo con WebGL2, y el motor usa las mismas fórmulas en Python (NumPy + LibRaw) para exportar a resolución
completa: una prueba de paridad comprueba que los dos dan lo mismo.

```
Uku.app/              la app para abrir (se arma con tools/app/build.sh, no va al repositorio)
backend/              motor en Python (FastAPI)
  uku/config.py       rutas de datos (UKU_DATA) y límites
  uku/core/           lo puro: leer el RAW, las fórmulas del revelado, ajustes, Mi estilo, enderezar y ruido, EXIF
  uku/services/       fotos y vistas previas, recetas (.uku.json), subir tandas, series, exportar, espacio en disco
  uku/api/            FastAPI: la app y las rutas por tema
  tests/              pytest (usan un DNG sintético y una carpeta de datos temporal)
apps/ui/              interfaz: React + TypeScript + Vite
  src/modules/        Biblioteca y Revelar
  src/panels/         los paneles de la derecha (Editar, Recortar y girar, Historial)
  src/components/     visor, recorte, tira de fotos, histograma, ventanas de ✦ Auto, Subir y Acerca de
  src/gl/             shaders WebGL2 del revelado en vivo y la geometría del recorte
  src/store/          estado (Zustand): la edición, el historial, la biblioteca y Mi estilo
  src/api/            llamadas al motor
tools/app/            código de Uku.app (Swift) y build.sh
tools/rawpy/          compilar rawpy con el LibRaw más nuevo
docs/                 CONTEXTO.md (el plan y el diseño) e imágenes
```

## Desarrollo

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m uku --no-browser     # http://localhost:8766  (API en /docs)
.venv/bin/python -m pytest -q            # pruebas
.venv/bin/ruff check uku tests           # linter
```

Interfaz:

```bash
cd apps/ui
npm run dev          # http://localhost:5173 con recarga al guardar (el motor debe estar en el 8766)
npm run build        # compila a apps/ui/dist, que es lo que sirve el motor
```

Las pruebas usan un RAW sintético generado en cada corrida, y además los RAW reales que pongas en `pruebas-raw/`
(no van al repositorio). Para comparar la GPU con el motor, con una foto abierta en el navegador:
`await ukuParity()` en la consola.

Si cambias `tools/app/Uku.swift`, vuelve a correr `tools/app/build.sh`.

## Contribuir

Las mejoras son bienvenidas. Haz un fork, crea una rama y abre un pull request; el dueño del repositorio lo
revisa y lo aprueba. Los detalles están en [CONTRIBUTING.md](CONTRIBUTING.md).

## Licencia

Por decidir antes de la primera versión: MIT como Kanu, o GPL-3.0 si Uku incluye el denoise con IA (RawNIND es
GPL-3.0). Mientras tanto, el código se puede leer pero todavía no tiene una licencia de uso. Ver
[docs/CONTEXTO.md](docs/CONTEXTO.md#licencia).

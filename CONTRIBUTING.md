# Cómo contribuir a Uku

¡Gracias por querer mejorar Uku! Toda mejora entra al proyecto con un pull request (PR),
y el dueño del repositorio lo revisa y lo aprueba antes de unirlo a `main`.

## Pasos

1. Haz un **fork** del repositorio y clónalo en tu Mac.
2. Crea una rama para tu cambio: `git checkout -b mi-mejora`.
3. Prepara el entorno (ver «Desarrollo» en el [README](README.md)) y haz tus cambios.
4. Antes de enviar, comprueba que todo pasa:
   ```bash
   cd backend
   .venv/bin/python -m pytest -q
   .venv/bin/ruff check uku tests
   ```
   ```bash
   cd apps/ui
   npm run build
   ```
5. Sube tu rama y abre un **pull request** contra `main` explicando:
   - qué cambia y por qué;
   - cómo lo probaste (si toca la imagen, una captura de antes y después ayuda mucho).

## Reglas

- Un PR por mejora. Los PR pequeños se revisan antes.
- Nunca subas fotos RAW, recetas `.uku.json`, tu estilo aprendido ni datos personales; el `.gitignore` ya los excluye.
- Si cambias una fórmula del revelado, cámbiala en el motor (`backend/uku/core/develop.py`) y en el shader
  (`apps/ui/src/gl/`) y comprueba que den lo mismo (`await ukuParity()`).
- Si cambias `tools/app/Uku.swift`, vuelve a armar la app con `tools/app/build.sh`.
- Para ideas grandes o errores, abre primero un **issue** y lo conversamos.

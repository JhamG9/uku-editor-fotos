import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { useLibrary } from "./store/library";
import { usePhotos } from "./store/photos";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

// La ventana de Mac atiende el arrastre (el navegador no da la ruta de un archivo soltado) y llama a esto:
// ukuDrag mientras hay un archivo encima, ukuDrop al soltar (o al usar «Abrir con» en el Finder): si las fotos
// ya están en Uku se abren; si no, se ofrece subirlas, como en Kanu.
declare global {
  interface Window {
    ukuOpen: (path: string) => void;
    ukuDrop: (paths: string[]) => void;
    ukuDrag: (on: boolean) => void;
    ukuApp?: boolean;               // true dentro de Uku.app
  }
}
window.ukuOpen = (path) => void usePhotos.getState().open(path);
window.ukuDrop = (paths) => void useLibrary.getState().prepare(paths);
window.ukuDrag = (on) => usePhotos.getState().setDragging(on);

// Fuera de la app (npm run dev en un navegador) soltar un archivo no puede abrirlo: se avisa en vez de
// dejar que el navegador navegue al archivo.
const hasFiles = (e: DragEvent) => !!e.dataTransfer?.types.includes("Files");
window.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
window.addEventListener("drop", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  if (!window.ukuApp) usePhotos.setState({ error: "Arrastrar fotos funciona en la app Uku. En el navegador usa «⇪ Subir»." });
});

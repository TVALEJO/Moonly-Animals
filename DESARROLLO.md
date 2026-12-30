# DESARROLLO.md — Moonly Animals

Macro libre (MIT) para Party Animals: crea partidas privadas contra bots, las juega y repite. Windows, macOS y Linux. Dueño: **TVALEJO**.

## Estilo de trabajo

- Siempre en **español**, corto y solo lo importante.
- Planifica antes de construir: di qué vas a hacer en pocas líneas y luego hazlo.

## GitHub es la PC principal

- Todo vive en este repo. Nada se queda solo en una PC: al terminar, todo está subido y las copias locales de trabajo se borran.
- Se puede trabajar desde cualquier PC con la misma cuenta.

## Flujo obligatorio

1. Rama descriptiva (`feat/...`, `fix/...`, `docs/...`, `chore/...`) y Pull Request. Nunca directo a `main` en cambios de código.
2. Commits atómicos con Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`).
3. Si hace falta CI o pruebas nuevas, se crean en `.github/workflows/`.
4. Al terminar una versión: sube `VERSION` dentro de `moonly_animals.py` (semver), fusiona, crea el tag `vX.Y.Z` y la Release con las notas en español.
   El workflow **Compilar y publicar** (`.github/workflows/release.yml`) se dispara con el tag y sube solo el `.exe`, el `.dmg` y el `.tar.gz` de Linux.

## Cómo está hecho

- **Todo el programa es un solo archivo**: `moonly_animals.py` (Python 3.9+). Debe seguir así y funcionar en Windows, macOS y Linux.
- Se ejecuta con `python3 moonly_animals.py`; la primera vez instala solo lo que le falta en un entorno aislado. Opciones útiles: `--consola`, `--iniciar`, `--solo-macro`, `--sin-abrir`, `--calibrar NOMBRE`, `--listar`.
- Reconoce los botones del juego por imagen (OpenCV + mss). Si el juego cambia un botón, se recalibra con `--calibrar`.
- La ventana (sección 12) usa Tk. El fondo es la clase `Cielo`: lo quieto se pinta una vez por tamaño y solo se mueve la franja de arriba. Los 64 fotogramas del zorro de peluche (personaje propio, no es de Party Animals) van dentro del archivo en `ZORRO_WEBP`. Placas, azulejos e iconos son imágenes con borde suave (`Laminas`).
- En Mac, Party Animals se abre a través de GameHub y necesita permisos de Grabación de pantalla y Accesibilidad.
- Los datos del usuario (historial, registro, imágenes calibradas) se quedan en su equipo o en su nube (OneDrive, Google Drive, iCloud Drive o Dropbox). Nunca los subas al repo (`moonly_animals_datos/` está en `.gitignore`).

## Restricciones

- **Nunca** entra en partidas online ni en «Partida rápida»: solo salas privadas contra bots.
- El juego solo acepta ratón y teclado reales con su ventana delante. Con «Compartir el ordenador», la macro se aparta cuando el usuario toca algo y sigue tras 15 s sin uso.
- Sin relación con Recreate Games ni con Party Animals: no uses su marca como si fuera nuestra.
- Nunca escribas ni pidas contraseñas, claves o tokens: el dueño los pone él mismo. Nunca subas secretos al repo.

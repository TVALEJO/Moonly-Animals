<p align="center"><img src="iconos/moonly-animals.png" width="120" alt="Logo de Moonly"></p>

<h1 align="center">Moonly Animals</h1>

Macro automática y gratuita para **Party Animals**. Crea sola una partida personalizada **privada contra bots**, la juega y vuelve a empezar, para que vayas sumando experiencia sin estar delante.

Funciona en **Windows**, **macOS** y **Linux**, con una ventana propia: un zorro de peluche con guantes de boxeo que duerme tirado mientras la macro está parada, espera en guardia en las pausas y corre hacia la luna cuando juega. Su sitio en el horizonte es la XP que llevas hoy. Es software libre (licencia MIT): puedes usarlo, copiarlo, modificarlo y compartirlo.

> Moonly Animals no tiene relación con Recreate Games ni con Party Animals. Es un proyecto de la comunidad. Úsalo bajo tu responsabilidad.

| Inicio | Datos | Ajustes |
|---|---|---|
| <img src="docs/inicio.png" width="260"> | <img src="docs/estadisticas.png" width="260"> | <img src="docs/ajustes.png" width="260"> |

## Descargar

Ve a **[Releases](../../releases/latest)** y descarga el archivo de tu sistema:

| Sistema | Archivo |
|---|---|
| Windows 10/11 | `MoonlyAnimals-Windows.exe` |
| macOS (Apple Silicon: M1, M2, M3…) | `MoonlyAnimals-macOS.dmg` |
| Linux | `MoonlyAnimals-Linux.tar.gz` |

¿Tienes un Mac con Intel o prefieres no usar ejecutables? Usa directamente el código: mira [Usar el código](#usar-el-código).

### Primera vez en Windows

Windows puede avisar con «Windows protegió su PC» porque el programa no está firmado. Pulsa **Más información → Ejecutar de todas formas**.

### Primera vez en macOS

1. Abre el `.dmg` y arrastra **Moonly Animals** a **Aplicaciones**.
2. La primera vez, haz **clic derecho → Abrir** (la app no está firmada por Apple). Si macOS no te deja, ve a **Configuración del Sistema → Privacidad y seguridad** y pulsa **Abrir igualmente**.
3. Dale permiso en **Privacidad y seguridad** a:
   - **Grabación de pantalla** (para ver los botones del juego).
   - **Accesibilidad** (para pulsar teclas y hacer clic).
4. En Mac, Party Animals se abre a través de **GameHub**.

## Qué hace

1. Abre Steam → Party Animals (en Mac, a través de GameHub).
2. Crea una partida personalizada: **Último en pie → Modo clásico → Valle Caimán**, la pone en **privado** y añade un bot IA difícil en tu equipo y uno fácil en el rival.
3. Pulsa **EMPEZAR** y, durante la partida, se mueve (A / D) para no quedarse quieto.
4. Al terminar, lee la experiencia ganada, vuelve al lobby y empieza otra. Puede **pararse sola** al llegar al máximo diario de experiencia.
5. Cierra sola los avisos del juego (anuncios, notas del parche, contraseña de la sala).

### Compartir el ordenador

Party Animals solo acepta el ratón y el teclado **reales** y solo con su ventana delante (lo probamos enviándole clics y teclas en segundo plano: los ignora). Por eso la macro no puede tener un ratón y un teclado propios.

Lo que hace en su lugar, con **«Compartir el ordenador»** activado (en Ajustes, viene encendido):

- Si mueves el ratón o tocas el teclado, la macro **suelta las teclas y se aparta**.
- Cuando llevas 15 segundos sin tocar nada, **sigue sola** donde lo dejó.
- Después de cada clic, el puntero **vuelve a donde lo tenías**.

¿Quieres jugar o trabajar a la vez de verdad? Ejecuta la macro en otro ordenador o en una máquina virtual.

**Nunca** entra en partidas online ni en «Partida rápida»: solo juega en salas privadas contra bots.

## Atajos

| Acción | Windows / Linux | Mac |
|---|---|---|
| Pausar / reanudar | `F8` | `fn + F8` |
| Detener | `F10` | `fn + F10` |

También puedes usar el botón **Iniciar / Detener** de la ventana.

## Usar el código

Todo el programa es un único archivo: [`moonly_animals.py`](moonly_animals.py). Necesitas Python 3.9 o superior.

```bash
python3 moonly_animals.py
```

La primera vez instala solo lo que le falta (librerías de Python en un entorno aislado y, en Linux, herramientas del sistema). Opciones útiles:

| Opción | Qué hace |
|---|---|
| `--consola` | Sin ventana, todo en la terminal |
| `--iniciar` | Abre la ventana y empieza directamente |
| `--solo-macro` | Solo A/D + EMPEZAR (ya estás en el lobby o jugando) |
| `--sin-abrir` | No abre Steam ni el juego (ya están abiertos) |
| `--calibrar NOMBRE` | Vuelve a capturar una imagen del juego (ej. `--calibrar aplicar`) |
| `--listar` | Muestra las imágenes que usa la macro |

Si el juego cambia algún botón y la macro deja de reconocerlo, usa `--calibrar` con el nombre que muestra `--listar`.

## Dónde guarda tus datos

Tu historial de experiencia, el registro y las imágenes calibradas se quedan **en tu ordenador**:

- Código (`moonly_animals.py`): en la carpeta `moonly_animals_datos/`, junto al archivo.
- Windows (`.exe`): `%APPDATA%\Moonly Animals`
- macOS (`.app`): `~/Library/Application Support/Moonly Animals`
- Linux (ejecutable): `~/.local/share/moonly-animals`

### Guardar en la nube (opcional)

Activa **«Guardar en la nube»** en la ventana y tu historial y tus imágenes calibradas pasan a una carpeta **Moonly Animals** dentro de tu nube:

- **OneDrive**, **Google Drive**, **iCloud Drive** o **Dropbox**: la app las detecta solas si tienes instalada su aplicación de escritorio.
- ¿Usas otra nube o no la detecta? Te deja elegir la carpeta a mano.
- Si juegas en varios ordenadores con la misma nube, el historial se une sin duplicar partidas.
- Al desactivarlo, los datos vuelven a tu ordenador.

No hace falta crear claves ni dar permisos a la app: la sincronización la hace la aplicación de tu nube.

## Compilar tú mismo

Cada vez que se publica una etiqueta `v*`, GitHub Actions compila el `.exe`, el `.dmg` y la versión de Linux y los sube a Releases ([`.github/workflows/release.yml`](.github/workflows/release.yml)). Para hacerlo en tu equipo:

```bash
pip install pyinstaller numpy opencv-python-headless mss
pyinstaller --onefile --windowed --name MoonlyAnimals moonly_animals.py
```

## Contribuir

Las mejoras son bienvenidas: abre un *issue* o un *pull request*. Una norma: el programa debe seguir siendo **un solo archivo** y funcionar en Windows, macOS y Linux.

## Licencia

[MIT](LICENSE): uso libre, también comercial, manteniendo el aviso de copyright.

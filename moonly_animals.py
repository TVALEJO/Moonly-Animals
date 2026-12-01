#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MOONLY ANIMALS — MACRO AUTOMÁTICA PARA PARTY ANIMALS (Windows · Linux · macOS)
=============================================================================

Un solo archivo. Al ejecutarlo:
  1. Comprueba e instala lo necesario (librerías de Python, Steam, GameHub
     en Mac, herramientas del sistema en Linux, permisos).
  2. Abre Steam → Party Animals (en Mac, a través de GameHub).
  3. Crea una partida personalizada: Último en pie → Modo clásico →
     mapa Valle Caimán → la privatiza → bot IA difícil en tu equipo (ROJO)
     y bot IA fácil en el equipo AZUL.
  4. Pulsa EMPEZAR y, durante la partida, alterna A (3 s) / D (3 s).
     Cuando vuelve el lobby, pulsa EMPEZAR otra vez. Y así indefinidamente.

Atajos (funcionan en cualquier momento):
  F8  → pausar / reanudar         (en Mac: fn + F8)
  F10 → detener y cerrar          (en Mac: fn + F10)

Uso:
  Windows : doble click en el archivo (necesita Python 3.9+ instalado).
  Mac     : en Terminal →  python3 moonly_animals.py
  Linux   : en terminal →  python3 moonly_animals.py
  Se abre una ventana con INICIAR / DETENER. Desde ella puedes crear un acceso
  directo en el escritorio para no volver a usar la terminal.

Opciones:  --consola         sin ventana, todo en la terminal
           --solo-macro      (consola) solo A/D + EMPEZAR (ya estás en el lobby o jugando)
           --sin-abrir       no abre Steam/juego (ya está abierto)
           --calibrar NOMBRE vuelve a capturar una imagen (ej. --calibrar aplicar)
           --listar          muestra las imágenes que usa la macro

Los datos (entorno de Python, imágenes calibradas, registro) se guardan en la
carpeta «moonly_animals_datos» junto a este archivo. Opcional: el interruptor
«Guardar en la nube» pasa el historial y las imágenes calibradas a OneDrive,
Google Drive, iCloud Drive o Dropbox (carpeta «Moonly Animals»).

Código libre (MIT): https://github.com/TVALEJO/Moonly-Animals
"""
from __future__ import annotations

# =============================================================================
# 0. CONFIGURACIÓN — puedes cambiar estos valores
# =============================================================================
CONFIG = {
    "steam_appid": 1260320,            # Party Animals en Steam
    "segundos_por_tecla": 3.0,         # A durante 3 s, luego D durante 3 s
    "intervalo_chequeo": 0.3,          # cada cuánto se mira la pantalla (s)
    "reintento_empezar": 15.0,         # si EMPEZAR sigue visible, reintenta a los N s
    "retraso_inicio": 3.0,             # margen para volver al juego (modo --solo-macro)
    "umbral": 0.80,                    # 0-1: parecido mínimo para reconocer una imagen
    "segundos_para_seguir": 15.0,      # «Compartir el ordenador»: sigue tras N s sin que lo uses
    "monitor": 1,                      # 1 = monitor principal
    "mac_gamehub_app": "/Applications/GameHub.app",
}

import os
import sys

VERSION_MINIMA = (3, 9)
if sys.version_info < VERSION_MINIMA:
    print("Necesitas Python 3.9 o superior. Tienes", sys.version.split()[0])
    sys.exit(1)

import base64
import contextlib
import glob
import json
import logging
import math
import platform
import re
import shutil
import queue
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

SISTEMA = {"win32": "windows", "darwin": "mac"}.get(sys.platform,
          "linux" if sys.platform.startswith("linux") else "otro")
# Versión compilada (.exe / .app con PyInstaller): las librerías ya van dentro y
# los datos se guardan en la carpeta de datos del usuario, no junto al programa.
CONGELADO = bool(getattr(sys, "frozen", False))
ARCHIVO = Path(sys.executable if CONGELADO else __file__).resolve()


def _carpeta_datos() -> Path:
    if not CONGELADO:
        return ARCHIVO.parent / "moonly_animals_datos"
    if SISTEMA == "windows":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "Moonly Animals"
    if SISTEMA == "mac":
        return Path.home() / "Library/Application Support/Moonly Animals"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "moonly-animals"


DATOS = _carpeta_datos()
VENV = DATOS / "venv"
AJUSTES = DATOS / "ajustes.json"   # siempre local: dice dónde están los demás datos
NOMBRE_CARPETA_NUBE = "Moonly Animals"


def nubes_detectadas() -> List[Tuple[str, Path]]:
    """Carpetas de iCloud Drive, OneDrive, Google Drive y Dropbox que la app de cada
    nube sincroniza en este equipo. Guardar ahí = copia en la nube sin claves ni APIs."""
    casa = Path.home()
    candidatas: List[Tuple[str, Path]] = []
    if SISTEMA == "mac":
        candidatas.append(("iCloud Drive", casa / "Library/Mobile Documents/com~apple~CloudDocs"))
        nube = casa / "Library/CloudStorage"
        for carpeta in sorted(nube.iterdir()) if nube.is_dir() else []:
            nombre = carpeta.name
            if nombre.startswith("OneDrive"):
                candidatas.append(("OneDrive", carpeta))
            elif nombre.startswith("GoogleDrive"):
                unidad = next((carpeta / n for n in ("Mi unidad", "My Drive") if (carpeta / n).is_dir()), carpeta)
                candidatas.append(("Google Drive", unidad))
            elif nombre.startswith("Dropbox"):
                candidatas.append(("Dropbox", carpeta))
    elif SISTEMA == "windows":
        for variable in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            if os.environ.get(variable):
                candidatas.append(("OneDrive", Path(os.environ[variable])))
        candidatas += [("OneDrive", casa / "OneDrive"), ("iCloud Drive", casa / "iCloudDrive"),
                       ("Dropbox", casa / "Dropbox")]
        for letra in "GHIJKLMNOPQRSTUVWXYZ":
            for unidad in ("Mi unidad", "My Drive"):
                candidatas.append(("Google Drive", Path(f"{letra}:/{unidad}")))
    candidatas += [("Dropbox", casa / "Dropbox"), ("OneDrive", casa / "OneDrive"),
                   ("Google Drive", casa / "Google Drive"), ("Google Drive", casa / "GoogleDrive")]
    vistas, resultado = set(), []
    for nombre, ruta in candidatas:
        with contextlib.suppress(OSError):
            if ruta.is_dir() and ruta.resolve() not in vistas:
                vistas.add(ruta.resolve())
                resultado.append((nombre, ruta))
    return resultado


def _nube_configurada() -> Optional[Path]:
    """Carpeta «Moonly Animals» de la nube elegida, o None si se guarda solo en local."""
    with contextlib.suppress(OSError, ValueError):
        ruta = json.loads(AJUSTES.read_text("utf-8")).get("nube")
        if ruta and Path(ruta).parent.is_dir():  # la nube sigue instalada y accesible
            return Path(ruta)
    return None


COMPARTIDOS = _nube_configurada() or DATOS   # historial + imágenes calibradas
PLANTILLAS_USUARIO = COMPARTIDOS / "plantillas"
DIAGNOSTICO = DATOS / "diagnostico"
REGISTRO = DATOS / "macro.log"

# Librerías de Python que se instalan solas en un entorno aislado
LIBRERIAS = {
    "comun": ["numpy>=1.24", "opencv-python-headless>=4.8", "mss>=9.0"],
    "linux": ["evdev>=1.6"],
    "mac": ["pyobjc-framework-Quartz>=9.0", "pyobjc-framework-ScreenCaptureKit>=10.0",
            "pyobjc-framework-Vision>=10.0"],
}
MODULOS = {"comun": ["numpy", "cv2", "mss"], "linux": ["evdev"],
           "mac": ["Quartz", "ScreenCaptureKit", "Vision"]}


# =============================================================================
# 1. UTILIDADES BÁSICAS (solo librería estándar)
# =============================================================================
# Señal global de parada (botón DETENER o F10) y oyente de mensajes (la ventana)
DETENER = threading.Event()
_OYENTE: Optional[Callable[[str], None]] = None
_ESTADO: Optional[Callable[[str, str], None]] = None


def decir(msg: str) -> None:
    print(msg, flush=True)  # con pythonw (sin consola) print no hace nada
    try:
        logging.getLogger("macro").info(msg)
    except Exception:
        pass
    if _OYENTE:
        _OYENTE(msg)


def estado(fase: str, detalle: str = "") -> None:
    """Informa a la ventana de la fase actual (preparando, sala, jugando…)."""
    if _ESTADO:
        _ESTADO(fase, detalle)


def ejecutar(cmd: List[str], **kw) -> subprocess.CompletedProcess:
    """Ejecuta un comando mostrando qué se hace; lanza error si falla."""
    decir("  $ " + " ".join(cmd))
    if SISTEMA == "windows" and sys.stdout is None:
        kw.setdefault("creationflags", 0x08000000)  # CREATE_NO_WINDOW: sin ventanas negras
    return subprocess.run(cmd, check=True, **kw)


def sudo() -> List[str]:
    """En terminal usa sudo; desde la ventana (sin terminal) usa pkexec,
    que pide la contraseña con un diálogo gráfico."""
    if sys.stdin is not None and sys.stdin.isatty():
        return ["sudo"]
    if existe("pkexec"):
        return ["pkexec"]
    raise ErrorPreparacion("Necesito permisos de administrador: ejecuta una vez desde la terminal "
                           "con  python3 moonly_animals.py --consola")


def existe(programa: str) -> bool:
    return shutil.which(programa) is not None


def configurar_registro() -> None:
    DATOS.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(REGISTRO), level=logging.INFO, encoding="utf-8",
        format="%(asctime)s %(levelname)s %(message)s",
    )


class ErrorPreparacion(Exception):
    """Algo necesario no se pudo instalar automáticamente."""


# =============================================================================
# 2. ARRANQUE: ENTORNO DE PYTHON AISLADO + LIBRERÍAS
# =============================================================================
def _python_del_venv() -> Path:
    return VENV / ("Scripts/python.exe" if SISTEMA == "windows" else "bin/python")


def _dentro_del_venv() -> bool:
    try:
        return Path(sys.prefix).resolve() == VENV.resolve()
    except OSError:
        return False


def _faltan_modulos() -> List[str]:
    import importlib.util
    nombres = MODULOS["comun"] + MODULOS.get(SISTEMA, [])
    return [m for m in nombres if importlib.util.find_spec(m) is None]


def _instalar_python_venv_linux() -> None:
    """En Debian/Ubuntu el módulo venv viene aparte."""
    gestor = gestor_paquetes_linux()
    if gestor == "apt":
        v = f"{sys.version_info.major}.{sys.version_info.minor}"
        instalar_paquetes_linux([f"python{v}-venv", "python3-venv"])


# macOS trae su propio Python con Tk 8.5 (de 2012): en macOS moderno dibuja la
# ventana casi vacía. Para la app se usa un Python con Tk 8.6+.
PYTHON_MAC_URL = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-macos11.pkg"
PYTHON_MAC_RUTA = "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12"


def _info_python(python: str) -> Tuple[bool, float]:
    """(¿versión ≥ 3.9?, versión de Tk o 0 si no tiene) de otro intérprete."""
    codigo = ("import sys\ntry:\n    import tkinter; tk = tkinter.TkVersion\n"
              "except Exception:\n    tk = 0\nprint(sys.version_info[:2] >= (3, 9), tk)")
    try:
        r = subprocess.run([str(python), "-c", codigo], capture_output=True, text=True, timeout=60)
        version_ok, tk = r.stdout.split()
        return version_ok == "True", float(tk)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False, 0.0


def _python_base_mac() -> str:
    """Busca un Python con Tk 8.6+; si no hay ninguno, instala el oficial."""
    def menor(ruta: str) -> int:
        m = re.search(r"Versions/3\.(\d+)/", ruta)
        return int(m.group(1)) if m else 0
    oficiales = sorted(glob.glob("/Library/Frameworks/Python.framework/Versions/3.*/bin/python3"),
                       key=menor, reverse=True)
    for candidato in [sys.executable, *oficiales, "/opt/homebrew/bin/python3", "/usr/local/bin/python3"]:
        if Path(candidato).exists():
            version_ok, tk = _info_python(candidato)
            if version_ok and tk >= 8.6:
                return candidato

    decir("\nEl Python de macOS trae una versión de ventanas (Tk) muy antigua que no dibuja bien la app.")
    decir("Instalo el Python oficial de python.org (unos 45 MB). macOS te pedirá tu contraseña.")
    # Carpeta temporal del sistema: Descargas/Escritorio/Documentos están protegidas
    # por macOS y el instalador (como administrador) no podría leer el paquete.
    paquete = Path(tempfile.gettempdir()) / "python-oficial-party-macro.pkg"
    ejecutar(["curl", "-L", "--fail", "--retry", "3", "-o", str(paquete), PYTHON_MAC_URL])

    def instalado() -> bool:
        version_ok, tk = _info_python(PYTHON_MAC_RUTA)
        return version_ok and tk >= 8.6

    try:
        orden = f'do shell script "installer -pkg \\"{paquete}\\" -target /" with administrator privileges'
        decir("  $ osascript (instalador de macOS con tu contraseña)")
        r = subprocess.run(["osascript", "-e", orden], capture_output=True, text=True)
        if r.returncode != 0:
            detalle = (r.stderr or r.stdout).strip()
            logging.getLogger("macro").warning("Instalación automática de Python falló: %s", detalle)
            if "-128" in detalle:  # el usuario pulsó Cancelar
                raise ErrorPreparacion("Cancelaste la contraseña. Vuelve a ejecutar la macro cuando quieras.")
            decir(f"La instalación automática no funcionó ({detalle or 'sin detalle'}).")
            decir("Abro el instalador normal de Python: pulsa Continuar → Instalar. Te espero aquí.")
            subprocess.run(["open", str(paquete)], check=False)
            limite = time.monotonic() + 20 * 60
            while not instalado():
                if time.monotonic() > limite:
                    raise ErrorPreparacion("No terminó la instalación de Python. Vuelve a ejecutar la macro.")
                time.sleep(5)
    finally:
        if instalado():
            paquete.unlink(missing_ok=True)
    if not instalado():
        raise ErrorPreparacion("Python se instaló pero no lo encuentro. Reinicia el Mac y reintenta.")
    decir("Python oficial instalado ✔")
    return PYTHON_MAC_RUTA


def preparar_python() -> None:
    """Crea el entorno aislado, instala librerías y se re-ejecuta dentro.
    Así no se ensucia el Python del sistema (y funciona aunque el sistema
    bloquee pip, como Arch o Debian 12+)."""
    if CONGELADO:  # el .exe / .app ya trae todas las librerías
        return
    if _dentro_del_venv():
        faltan = _faltan_modulos()
        if faltan:
            decir(f"Reparando librerías que faltan: {', '.join(faltan)}")
            _pip_instalar()
        return

    python_venv = _python_del_venv()
    base = sys.executable
    if SISTEMA == "mac" and "--consola" not in sys.argv:
        if python_venv.exists() and _info_python(str(python_venv))[1] < 8.6:
            decir("El entorno actual usa el Python antiguo de macOS: lo rehago con uno moderno.")
            shutil.rmtree(VENV, ignore_errors=True)
        if not python_venv.exists():
            base = _python_base_mac()
    if not python_venv.exists():
        decir("Primera vez: creando entorno de Python (solo ocurre una vez)…")
        DATOS.mkdir(parents=True, exist_ok=True)
        opciones = ["--system-site-packages"] if SISTEMA == "linux" else []
        try:
            ejecutar([base, "-m", "venv", *opciones, str(VENV)])
        except subprocess.CalledProcessError:
            if SISTEMA != "linux":
                raise
            _instalar_python_venv_linux()
            shutil.rmtree(VENV, ignore_errors=True)
            ejecutar([base, "-m", "venv", *opciones, str(VENV)])
        _pip_instalar(python_venv)

    # Re-ejecutar este mismo archivo con el Python del entorno
    if SISTEMA != "windows":
        # Este proceso se convierte en el del entorno: así no queda un segundo
        # «Python» abierto esperando (en Mac salía otro icono en el Dock).
        sys.stdout.flush()
        os.execv(str(python_venv), [str(python_venv), str(ARCHIVO), *sys.argv[1:]])
    resultado = subprocess.run([str(python_venv), str(ARCHIVO), *sys.argv[1:]])
    sys.exit(resultado.returncode)


def _pip_instalar(python: Optional[Path] = None) -> None:
    python = python or Path(sys.executable)
    paquetes = LIBRERIAS["comun"] + LIBRERIAS.get(SISTEMA, [])
    decir("Instalando librerías de Python: " + ", ".join(paquetes))
    ejecutar([str(python), "-m", "pip", "install", "--upgrade", "pip", "-q"])
    try:
        ejecutar([str(python), "-m", "pip", "install", "-q", *paquetes])
    except subprocess.CalledProcessError:
        if SISTEMA != "linux":
            raise
        # evdev necesita compilarse en algunas distros: usar el paquete del sistema
        decir("pip no pudo instalar evdev; uso el paquete de la distribución.")
        instalar_paquetes_linux(["python-evdev", "python3-evdev"])
        ejecutar([str(python), "-m", "pip", "install", "-q", *LIBRERIAS["comun"]])


# =============================================================================
# 3. DEPENDENCIAS DEL SISTEMA (Steam, GameHub, herramientas, permisos)
# =============================================================================
STEAM_URL_JUEGO = "steam://rungameid/{appid}"
STEAM_URL_INSTALAR = "steam://install/{appid}"


def manifiesto_juego_en(raiz_steam: Path, appid: int,
                        traducir_ruta: Callable[[str], Optional[Path]] = Path) -> bool:
    """¿Está instalado el juego? Busca appmanifest_<id>.acf en todas las
    bibliotecas de Steam listadas en libraryfolders.vdf."""
    bibliotecas = [raiz_steam]
    vdf = raiz_steam / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        texto = vdf.read_text(encoding="utf-8", errors="ignore")
        for ruta in re.findall(r'"path"\s+"([^"]+)"', texto):
            convertida = traducir_ruta(ruta.replace("\\\\", "\\"))
            if convertida:
                bibliotecas.append(convertida)
    return any((b / "steamapps" / f"appmanifest_{appid}.acf").exists() for b in bibliotecas)


def esperar_instalacion_juego(comprobar: Callable[[], bool], abrir_instalador: Callable[[], None]) -> None:
    if comprobar():
        return
    decir("\nParty Animals no está instalado. Abro el instalador de Steam:")
    decir("  → Inicia sesión si te lo pide y pulsa INSTALAR. La macro espera sola.")
    abrir_instalador()
    estado("Instalando Party Animals", "Termina la instalación en Steam")
    inicio = time.monotonic()
    ultimo_aviso = -1
    while not comprobar():
        minutos = int((time.monotonic() - inicio) // 60)
        if minutos != ultimo_aviso:
            decir(f"  Esperando a que termine la instalación… ({minutos} min)")
            ultimo_aviso = minutos
        if DETENER.wait(15):
            raise ErrorPreparacion("Cancelado mientras se instalaba el juego.")
    decir("Party Animals instalado ✔")


# ---------------------------------- WINDOWS ----------------------------------
def steam_windows() -> Optional[Path]:
    import winreg
    for raiz, clave in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
        try:
            with winreg.OpenKey(raiz, clave) as k:
                for nombre in ("SteamPath", "InstallPath"):
                    try:
                        ruta = Path(winreg.QueryValueEx(k, nombre)[0])
                        if (ruta / "steam.exe").exists():
                            return ruta
                    except OSError:
                        pass
        except OSError:
            pass
    return None


def preparar_windows() -> None:
    if steam_windows() is None:
        decir("Steam no está instalado. Instalando con winget…")
        if not existe("winget"):
            raise ErrorPreparacion("No tengo winget para instalar Steam. "
                                   "Instálalo desde https://store.steampowered.com/about/")
        ejecutar(["winget", "install", "-e", "--id", "Valve.Steam",
                  "--accept-package-agreements", "--accept-source-agreements"])
        for _ in range(60):
            if steam_windows():
                break
            time.sleep(2)
        if steam_windows() is None:
            raise ErrorPreparacion("Steam se instaló pero no lo encuentro. Ábrelo una vez y reintenta.")
    decir("Steam ✔")
    appid = CONFIG["steam_appid"]
    esperar_instalacion_juego(
        lambda: manifiesto_juego_en(steam_windows(), appid),
        lambda: os.startfile(STEAM_URL_INSTALAR.format(appid=appid)),  # type: ignore[attr-defined]
    )


def abrir_juego_windows() -> None:
    os.startfile(STEAM_URL_JUEGO.format(appid=CONFIG["steam_appid"]))  # type: ignore[attr-defined]


# ----------------------------------- LINUX -----------------------------------
def gestor_paquetes_linux() -> Optional[str]:
    for g in ("pacman", "apt", "dnf", "zypper"):
        if existe(g if g != "apt" else "apt-get"):
            return g
    return None


def instalar_paquetes_linux(candidatos: List[str]) -> None:
    """Instala el primer paquete de la lista que exista en la distro."""
    gestor = gestor_paquetes_linux()
    comandos = {
        "pacman": sudo() + ["pacman", "-S", "--needed", "--noconfirm"],
        "apt": sudo() + ["apt-get", "install", "-y"],
        "dnf": sudo() + ["dnf", "install", "-y"],
        "zypper": sudo() + ["zypper", "--non-interactive", "install"],
    }
    if gestor is None:
        raise ErrorPreparacion(f"No reconozco tu gestor de paquetes. Instala a mano: {candidatos[0]}")
    if gestor == "apt":
        subprocess.run(sudo() + ["apt-get", "update", "-qq"], check=False)
    for paquete in candidatos:
        if subprocess.run(comandos[gestor] + [paquete]).returncode == 0:
            return
    raise ErrorPreparacion(f"No pude instalar ninguno de: {', '.join(candidatos)}")


def sesion_linux() -> str:
    """'hyprland' | 'sway' | 'wayland' | 'x11'"""
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland"
    if os.environ.get("SWAYSOCK"):
        return "sway"
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    return "x11"


def raices_steam_linux() -> List[Path]:
    casa = Path.home()
    return [p for p in (casa / ".local/share/Steam", casa / ".steam/steam",
                        casa / ".var/app/com.valvesoftware.Steam/.local/share/Steam") if p.exists()]


def comando_steam_linux() -> Optional[List[str]]:
    if existe("steam"):
        return ["steam"]
    if existe("flatpak") and subprocess.run(
            ["flatpak", "info", "com.valvesoftware.Steam"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        return ["flatpak", "run", "com.valvesoftware.Steam"]
    return None


def _uinput_accesible() -> bool:
    eventos = list(Path("/dev/input").glob("event*"))
    return (os.access("/dev/uinput", os.W_OK)
            and bool(eventos) and all(os.access(e, os.R_OK) for e in eventos[:3]))


def preparar_linux() -> None:
    sesion = sesion_linux()
    decir(f"Sesión gráfica: {sesion}")
    if sesion == "wayland":
        raise ErrorPreparacion(
            "Tu escritorio Wayland (GNOME/KDE) no permite a otros programas capturar la "
            "pantalla ni mover el mouse. Cierra sesión y entra en la sesión «X11» / «Xorg», "
            "o usa Hyprland/Sway.")

    herramientas = {"x11": [("xdotool", ["xdotool"])],
                    "hyprland": [("grim", ["grim"])],
                    "sway": [("grim", ["grim"])]}[sesion]
    for programa, paquetes in herramientas:
        if not existe(programa):
            decir(f"Falta {programa}: instalando…")
            instalar_paquetes_linux(paquetes)
    decir("Herramientas de pantalla ✔")

    # Teclado/mouse virtual y atajos F8/F10 necesitan acceso a /dev/uinput y /dev/input
    if not _uinput_accesible():
        decir("Doy permiso para simular teclado/mouse (te pedirá tu contraseña)…")
        regla = 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"'
        script = (f"printf '%s' '{regla.strip()}' > /etc/udev/rules.d/80-moonly-animals.rules"
                  f" && modprobe uinput && udevadm control --reload-rules && udevadm trigger"
                  f" && usermod -aG input {os.environ.get('USER', '')}")
        ejecutar(sudo() + ["sh", "-c", script])  # una sola petición de contraseña
        raise ErrorPreparacion("Permisos listos ✔. CIERRA SESIÓN y vuelve a entrar; "
                               "después inicia otra vez la macro.")
    decir("Permisos de teclado/mouse ✔")

    if comando_steam_linux() is None:
        decir("Steam no está instalado. Instalando…")
        try:
            if gestor_paquetes_linux() == "pacman":
                instalar_paquetes_linux(["steam"])
            else:
                raise ErrorPreparacion("usar flatpak")
        except (ErrorPreparacion, subprocess.CalledProcessError):
            if not existe("flatpak"):
                instalar_paquetes_linux(["flatpak"])
            ejecutar(["flatpak", "remote-add", "--user", "--if-not-exists", "flathub",
                      "https://dl.flathub.org/repo/flathub.flatpakrepo"])
            ejecutar(["flatpak", "install", "--user", "-y", "flathub", "com.valvesoftware.Steam"])
        if comando_steam_linux() is None:
            raise ErrorPreparacion("No pude instalar Steam automáticamente.")
    decir("Steam ✔")

    appid = CONFIG["steam_appid"]
    esperar_instalacion_juego(
        lambda: any(manifiesto_juego_en(r, appid) for r in raices_steam_linux()),
        lambda: _abrir_url_steam_linux(STEAM_URL_INSTALAR.format(appid=appid)),
    )


def _abrir_url_steam_linux(url: str) -> None:
    cmd = comando_steam_linux() or ["xdg-open"]
    subprocess.Popen(cmd + [url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def abrir_juego_linux() -> None:
    _abrir_url_steam_linux(STEAM_URL_JUEGO.format(appid=CONFIG["steam_appid"]))


# ------------------------------------ MAC ------------------------------------
# El juego se abre con GameHub, que trae su propio Wine y su propio Steam.
GAMEHUB_DATOS = Path.home() / "Library/Application Support/com.gamemac.www"
GAMEHUB_URL_JUEGO = "gamehub://launch/steam/{appid}"


def juego_en_gamehub(appid: int) -> Optional[bool]:
    """True/False si se puede saber; None si GameHub guarda los juegos en un
    sitio que no conozco (entonces no se bloquea: se intenta abrir igual)."""
    sitios: List[Path] = []
    registro = GAMEHUB_DATOS / "steam-client" / "steam-library-registry.v1.json"
    if registro.exists():
        texto = registro.read_text(encoding="utf-8", errors="ignore")
        sitios += [Path(r) for r in re.findall(r'"(/[^"]+)"', texto)]
    sitios += (GAMEHUB_DATOS / "wine-engine" / "containers").glob(
        "*/*/drive_c/Program Files (x86)/Steam")
    manifiesto = f"appmanifest_{appid}.acf"
    if any((d / "steamapps" / manifiesto).exists() or (d / manifiesto).exists() for d in sitios):
        return True
    # Si no, lo último que GameHub anotó en su registro al comprobar el juego
    log = Path.home() / "Library/Logs/com.gamemac.www/gamehub.log"
    if log.exists():
        with log.open("rb") as f:
            f.seek(max(0, log.stat().st_size - 4_000_000))
            texto = f.read().decode("utf-8", errors="ignore")
        estados = re.findall(rf"steam_install_probe_finished app_id={appid} .*?state=(\w+)", texto)
        if estados:
            return estados[-1] == "installed"
    return None


def preparar_mac() -> None:
    if not Path(CONFIG["mac_gamehub_app"]).exists():
        raise ErrorPreparacion("No encuentro GameHub en Aplicaciones. Instálalo, ábrelo una vez, "
                               "inicia sesión en Steam desde GameHub y vuelve a ejecutar la macro.")
    decir("GameHub ✔")
    instalado = juego_en_gamehub(CONFIG["steam_appid"])
    if instalado:
        decir("Party Animals en GameHub ✔")
    elif instalado is False:
        decir("  ⚠ Party Animals no está instalado en GameHub: pulsa INSTALAR en la ficha que se abre.")
    else:
        decir("  (no sé si Party Animals está instalado en GameHub; si no lo está, instálalo desde allí)")
    permisos_mac()


def _ax_confiable() -> bool:
    """AXIsProcessTrusted directamente de ApplicationServices (sin pyobjc)."""
    import ctypes
    ax = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
    ax.AXIsProcessTrusted.restype = ctypes.c_bool
    return bool(ax.AXIsProcessTrusted())


# Si pyobjc no trae la función de comprobación, antes se daba el permiso por bueno.
_PREFLIGHT_ALTERNATIVO = {"CGPreflightPostEventAccess": _ax_confiable}


def permisos_mac() -> None:
    """Captura de pantalla, control de teclado/mouse y lectura de teclas.
    macOS solo deja concederlos a mano: los pedimos y abrimos el panel."""
    import Quartz
    faltan = []
    comprobaciones = [
        ("Grabación de pantalla", "CGPreflightScreenCaptureAccess", "CGRequestScreenCaptureAccess",
         "Privacy_ScreenCapture"),
        ("Accesibilidad (controlar teclado y mouse)", "CGPreflightPostEventAccess",
         "CGRequestPostEventAccess", "Privacy_Accessibility"),
        ("Monitorización de entrada (atajos F8/F10)", "CGPreflightListenEventAccess",
         "CGRequestListenEventAccess", "Privacy_ListenEvent"),
    ]
    for nombre, comprobar, pedir, panel in comprobaciones:
        f_comprobar = getattr(Quartz, comprobar, None) or _PREFLIGHT_ALTERNATIVO.get(comprobar)
        if f_comprobar is None:
            decir(f"  (no puedo comprobar «{nombre}» con esta versión de macOS/pyobjc)")
            continue
        if f_comprobar():
            continue
        getattr(Quartz, pedir, lambda: None)()
        subprocess.run(["open", f"x-apple.systempreferences:com.apple.preference.security?{panel}"])
        faltan.append(nombre)
    if faltan:
        raise ErrorPreparacion(
            "macOS necesita que actives estos permisos para la app desde la que abres la macro "
            "(Terminal, VS Code o «Moonly Animals») "
            "(Ajustes del Sistema → Privacidad y seguridad):\n   - " + "\n   - ".join(faltan) +
            "\nActívalos, CIERRA Terminal por completo y vuelve a ejecutar la macro.")
    decir("Permisos de macOS ✔")


def abrir_juego_mac() -> None:
    subprocess.run(["open", GAMEHUB_URL_JUEGO.format(appid=CONFIG["steam_appid"])], check=False)


PREPARAR = {"windows": preparar_windows, "linux": preparar_linux, "mac": preparar_mac}
ABRIR_JUEGO = {"windows": abrir_juego_windows, "linux": abrir_juego_linux, "mac": abrir_juego_mac}


# =============================================================================
# 4. A PARTIR DE AQUÍ SE USAN numpy / OpenCV (ya instalados por el arranque)
# =============================================================================
def cargar_librerias():
    global np, cv2
    import numpy as np  # noqa: F811
    import cv2  # noqa: F811
    return np, cv2


np = None  # se rellenan en cargar_librerias()
cv2 = None


# ------------------------------- PLANTILLAS ----------------------------------
# Imágenes de referencia recortadas de capturas del juego en español,
# guardadas a escala de una pantalla de 1920 px de ancho.
ANCHO_REFERENCIA = 1920

PLANTILLAS_INCLUIDAS = {
    "partida_person": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
        "avri/wczcjxKzS5oEgAAAABJRU5ErkJggg=="
    )},
    "crear_sala": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
        "RK5CYII="
    )},
    "ultimo_en_pie": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
        "EhQ8w0SHbvGiJFqP2IzyBLBDhbGqSYoEflXzVwUZExogEF+luC2O0jTtdFstmOKiKE9Oz8ajUZrEML39djzopHEcYqGS5UUbpxQu"
        "j9M2NgCigSvJ5pN8NikWc3YY1p0Q6U973ZoMPFv0Skd1FXfanf5af21nfbrAjbfXF7dXl2mrs717EEZ4ooAYv/z0H2bTEeSLdYVp"
        "58HT52GcZll+cXlxc/6mynPCAQGcxINH9frr9588293dK8ry+uLs7N2b85PvjKXdmK4f7j94/+DBw7X1rXa7A9iAcWL/JqPh5cXZ"
        "N198Nh5eARlsT6WLPJwKsXYrP07a6/f2P3j1YRhGdA0J0QVRdjNvbq6++O2vy7La2Tt8+uwFbPloNDo5fvuHL35X5Atc2V9bP3r0"
        "3uH9B7g6W8xHQ6z7zO19s6nWHkZR1Bus33/4pJW2IRDEGpA5cJvl8+lkPLy+vrk+o0CK3VYUp4PNrSTtBEGAWU1H19eXl1mWATCe"
        "J3d3DtfW1lrtVJFDwZxLxzBJxarpbHpxeXJ89ho76Fe6gCg9ioyCtcFgb2dve3MTbufq6vr8/PzNu3dllr335H57Z3trZzuMIkFc"
        "EmDPoejAf7s3wKbGSQtCyxfz8TAw+HwxZ4pEu+AROFv99W3WJe3YHcGCjag2UHQMeX56fHb8tr+28eDJ0zhOKIIoiul0+uabL4tb"
        "UqyDR89e/PRP251ukednZ6ef/v0vL86PIRiKbnisdnewf//Rhz//04ePnpRl8e6711+2fjubT+fjW5hlzHBje//lTz9+7/3nm9v3"
        "Op2OT4LTRZaNRsOzk2PfD7758rPhzWWRLe5Y38ob6Pra5s6zV3/yyZ/9RRxZNDTraVjY9dXl8OYGy3n54c9+/tEn0OXRcPiHr74c"
        "D4dvX38D7YT3/fFPP3r+8iWs2Hw+Oz1+9/lnv7m8OF7ye0lcj8ABIezsHjz74Eedbg/vEXdCXJD7YjHDaFeX52++DTDzfJFBOMDN"
        "4f1H3V4fMMWUgLC60oCmznOYsgf3Hx0dHg4GA9/3EJeR5pg7qzcc3n71j5+PxogWc18TaYApN9i2g/29j376s6PDA3ii45OTL778"
        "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"
    )},
    "modo_clasico": {"click": (0.5, -2.8), "color": False, "png": (
        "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"
    )},
    "ninguno": {"click": (0.5, 0.5), "color": False, "png": (
        "iVBORw0KGgoAAAANSUhEUgAAAFYAAAAlCAIAAABXgonPAAAOYUlEQVRo3o1aaW/cxhmek9xdaVe3D9mOjTgHGqBFA7Q/oJ/6p1sg"
        "n9JPLYq2SFvkchJbkW1J1rnLa2b6vDPkcMiVnDIrh0vO8Z7Pe8zy6uoFY84YU1X1cnltjeXcCc6FlPlspnTOhcY3XM7hFWcM7/Fh"
        "Dn/4Bw/wP8e6G8fGF+9uXBzmn9Ia3YvwHH+uexUvZy3ty/061lkhZL8uZ35DooY+gSDuwsrO4q01pmnKwtSrpmmspa2UVtPpNMsy"
        "KSVoUhiJd3VdV2WJGYIzqZTWmconKsv8ftxhZlM5TyD3lxdEeOCp6W9ZepeKgHdveD+o/Yd7ttntV+CMtWzhH+vCWJdu5bqFaWSn"
        "CNIc/jSYskrLumjqCgKBbKqq9EInKSjI2IuggrSIf50rnUEEUmMmbzdv5Rw34YzzlAs2YH/dEFzPo4sycOw9l7eLsPNoXiSJsbU3"
        "7VsyjmhrWEhKQf9BHFzUrDC2AbNVJYKQFL7UQTbgX6gs3wD/JD2St2kVH3XfEQ8D8wbR2nd85+nupNORGN6usczDRO7pTX0kPHeR"
        "i9b44vq96sOwbqKLsuu2tiyYpwOrUmY5uTNsAEKAWTc1pitcZVmCf9pV8GwyzfOZXwIcmkh9IMu5gVf7MTwZ0JLYewcfYUH6MCq5"
        "Zd61i/LezVMHiljTzuWdJnAvWttzAWt4sngUH/fsEMN8OndMVOWNN/+6LLkC/8AY8hgNgAD/1vNmvSoYxkWUSq06ShrDgDFS8pEO"
        "u+880JZYQbQdBlOLfhupj8x3z0Ebj/IiklwvRGydwnCiAJ4s4hJrovHg0zYl3AGkV1WlPJMMoAARBGn55RznI56jMfPk1YD04X6p"
        "vaSq6103MZy7+HfDKc4T6zo/Sknhd4AxY0PkwQxAA/DO1YiDiBGWfEN4wICRBKV6K0hVxntU54yvIXcq7/dj3MhT3uMm3VreSFyC"
        "tK04+K00pAsGN/GfMWJ7CNAymC6CImYIAcFwQkAyfNuHPd4KoUXm1DBaRExxMpriyEzc0P9TGHcjyhLc6W17hC9xw+hB63LucCFO"
        "dEM/JXDEhzdIdhpyBOhfiNZOIZuIRunq4XXwmhEEdvphnUQG5ucdfqAu51KZugTzejik3GsIigP5BzliKRuCQhRWJCys0APn0Ewc"
        "qNJaw68QDxXmg21Ei3Znl27sEuLCe5Goq83i3K2uP3C/MVhEy0rxkidbDT0ujal8ZF8p56mgoaxEfCNvCNshS5D4n/LhUMasc+SQ"
        "deOKyhYl0lK2s4DJsLK2K/rKFzPMYo1xy4JMY5qLTNFWp5cGW0wyPsmxLsNX7IBXGKDJ7RiCcl27ZWmxONZRkuHtbCKxbFk5xCct"
        "2WJDYUBVQ80s13yWi7J2IKM2bj6TmeaI4zcF5bu5FpNM4AlWvrwxoBZjQADMfD4VeUY03IVLQY7KJ8UABtmpIpUYLypzfFafnNfY"
        "Y2MqwfDpZfPqpMqU+PQJsggB/l8cVxj65CDbmUts/91RCdL2t/XDPQ0p/Pi6qhoGag73s+1NaSzDlPNr8/pdsywMRAD2djbls4cS"
        "D08vGghicyo3p+r0wmAv7HiwpTD3cmmOT+vrlXn2MN9bKAx7dVJfF+ZgS9/bVkqKxrCXb6uzK4NXoCfP+OODbH+hNqZC8FG86IIx"
        "5UlWkVmLNM4PzOlqab49qr76qdiains7QFF+dNp8+e9imvGHexkmHJ3Uf/r7NQb/8XeL+Ya4uDF/+2a1qt3zB1YKfrCt/vuyPLk0"
        "+1sK4tjeFFDUD6+rb46qF2+q4PwbOT/clQ/29NuL5j8/lW/Om8Nd/eR+/uJ19fWr4qZ0v/94erCj310ZLPXjSQ2/htqh7Z/egrDq"
        "8w8thAgNvXlXf/nV8rrwVuB5Obkwv/pg8vR+Ns0HyNWBPfdVlvOpkQnpjBiiYIRuB9VdrOzPpzV8IfUo2KGxSaXigc6vY89vzNFZ"
        "vb+tbBfUwsvvfi6/flUdv0M+yp4eIBMhO9+dy2lOMSoMpaoGCCWYD1JpJkFUfX9cQaBAbcf64qyoHCR7ubI+WaLoZoz94W09m4jN"
        "iXh8T/dlqC8lMZ1GehhSKZZ0MNeS4pG3LW8gheN3RithvQFJH0LGOMT7Z5dL+/NZ89GhpcKsKxBhxq9Om7NrA/9//jD/5HHOKStj"
        "UGO6hqR6po3+0WIjXp4vzdlVA0MwJsKdg7/ABaCPrZmAm2xMxD++L+rGAi9uCjsOLr0sAhYwdkudmkSrWMa+uWg2pyIghQxQnAYr"
        "N0iTVpUFTQCRoiYjCktBBLCOVUWEPn+QHe7pELGVTOMOyreYkiXm2H0DLp5cNJAawDLuCBCF0HGDlR/vqe25hNdUjYMUgN+3pmGs"
        "q17VMFyE6jgyw1nfvXDnNxbuCgXymDCPkkXnUq2VtXlxXNwUyELb12Ae6oLoc8V3F7Ig3KTnSiAoiE7ZtIKNVJBRtOKOYnp93kw1"
        "N3345AhVy5K+QzQIVfhsb8jTS1rHuvWMlqfpjKK0uwuwSYa3HudJOj++rb2v8lGGH2t8+JftRFBU/KuXdVqx1DUqMjdRbDHj04n4"
        "818v31HB5uYT8YfP53XTJua2TZxckL9qE9lY/BHQnMfyOVTFzlVe0kJyqSA1oagbQLAi+Kj67pn3+rKi1Zq7JfHuElUGPezNJQwM"
        "0NJ1cgbGE70dVBsv0vvb+tNHOU9LXL+LozoM2QRlBwjaeLis3LslGHDhbaCmbYt4ngMuuK44/+2H0+1NNSY2tlhca8cBpwErBJx9"
        "Fjv4hEuk1ct6lWNDn4BzmO6jPY3wzm/z0OAVzgeJhjIjNp+JBztqM/eg3l1a0UhoC0iB6IjEARkB8iWEMWPolSA7YqvSBRgrGzLP"
        "kNvAWIw3/d25OljIxVQkbFG/DxRyjxRwvatlc1MQN1pSVnZ3a8qn8Ox96S1v2xKeyYe7emtD6gBdbfMyBS3n+3o+TPqUbmtD7C8o"
        "g+yA1SFEIZnD/XXhXp7UsClAd0eiA8qAW/jl1cohyTm9QqrnHUHRPnjukcNh/3vbElaZshJyQdwBcZF0IXm7LskjkS9MqAE4yPf6"
        "st0rWDmXcDwMkC6JvNAmcrvDPYU9js4a0TqqGyOsD2nGB+c8kx/c1y/P6vAShOzM9ZMDjbwYydJf/r2cTyTiBUwAHgE43JiAYoG5"
        "yEG++OdNmDVByJyECEwrBJPcp+zQvXhTR2eBHB/syJdnzfE5fcJcpIzIu5HUjuoYj342eDnFozsbtx34xGYnkAa56vm1PTozvrak"
        "DqOUg5rS+fgU7pDqP97Xs4xfWwtDJYVk/KPD3IuuOrky15TJwljk0wO1NVcL62DGCBnfHrdSW8zEk/3s3hbSEQ7/qhqPagj+G7qh"
        "PKWBMrCsFA6Z1YePJq/PzdvLZlW1lH9yqJ/d01ubclg481Dmx4uswFI30UJ/6+kBYsyjfQ1MprInA8zyJ/eokllMkc9xuDE88zfP"
        "Jlh7dxP1Jt+cyF8/nWC5w301m4qJ5khRy8ruLtR8Rs6KRNAdZkCK06sG2oBiURHAsHNf5xzua7CEWgP5L62GVzuUWSNTwMPnD7P7"
        "pZ1v0NZ7TH58SCXA/V0N/kEJMqLPPpi8vahvSqrpteYYjwRB9MGODwv20GvmyiONof6RWBcBgxU93vd0M3JvsrddKJZy8ikkIvli"
        "Q2JjjNzZhN1ROfiZFwGcHOLDlI8Pc0gY4gspIG5Q1RBYFiqIAEvB1H3wJ4vACgARaBKrYTDWwS6gFiJQIq+NXcwUlsVmSP4f7jEo"
        "eULlIGnrgwd6d4HygdIBLxR6Ne7l9+c3LvTh+Hf/+mKxtZjOZlpnbC3nXQ/+twbOUScn7VgmB02hDLUpLHV51C0lP0vDfmyThi5F"
        "F6eSfnmMaHzYa49trAHSW9ugOCpWq6vLSwqwdV2pirom/hhNsqT5m/abUlaH7aTQceTJd572mtMpwzZOG5zj6UPIi9teSNp34eMU"
        "N2nDWM75ejgbEjpsmCBqGVOjiK/rkHcwyKNpamMan5iOioRhBcTX2nVufb+YhLyvpQvFWtvqjaerB6Pjt/RvRnl+HJ4kjmztCKNv"
        "/0ZJweshgboum6YCylC4ARI0NQyj/kW6/++LrzvL+xu+CcWD/V3qFcl0fse84eJuLcYFCVjSeo0/4+O9P13Ft6qqCUmdXec/4Cdf"
        "08xtSNFz27XVXUpNp7FRP3TEAL+FAx4PMt1Qwyye98Xe9+jgIB63WM8+BFDBCPxBM50pKqkqY/AII3JALQUG5Y/SR+dCg69DxfYg"
        "51vGfSkWDrxGImtvulQnOVzgfTrSH7e5AQC1U/oed1KGcDbGnOTAjiDQkKfDB8qyWK6MsQR9SguNJE5RB7Gqyovzi7q8MU0ZcGHU"
        "FOn5v93yeXua3Skk4Gsnr3ZS161PAY6Hmrkrwgf4PQLz20zGDbTN2a3H9IBASgubuixW19dXsAFKirTK86nSOiefoAPmqiyr5c1y"
        "YpzOrPSnK35VkRxUtxDP7zzbHh2i8PTYLzXOBJ4cT8Kmi0Zy54nTCHzTKDg4vYz+73+m4U/Qy3K1KuuqoRN3pTIkYlmmwg8qAJEY"
        "hDixWhXeZ4zSmaJKPXTwQu+Ed24n2LA1H+157dkgWK2f/HQQNQQw9wtHcret06b98dytSwEp8WXEfwP+iwKfClrJcvoNBfHvz5FE"
        "lmUBKggUywZ4gQn5xEwo7UICLl3bY/ZNNxJK+iOC9PyTj+jrin/etaO6+66X63pFdcAfBo2CoQvNq7BBMquzzeQY1kaJupD2og43"
        "DVQL/gnyjaPjUwiApKDpIMOrOpgXtU+K5RJ+gk+xqopprvxFlgJ7kcpzaIASHgNNm2eHfJvHWjH+qsax4WlTtPlWUnyY2bnew3hy"
        "hNX9SmD8Jf1pB9Wtvsbxv4Jqwb8JnNQU/5ZLsm76sUmmp7g2Nol/4oj/Dwvmz2zF1AeZAAAAAElFTkSuQmCC"
    )},
    "mapa_caiman": {"click": (0.5, 0.5), "color": True, "png": (
        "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"
    )},
    "crear_confirmar": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
        "/wO0d9zW0p5GHQAAAABJRU5ErkJggg=="
    )},
    "empezar": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
    )},
    "lobby_modo": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
    )},
    "candado_privado": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
    )},
    "equipo_rojo": {"click": (0.905, 0.42), "color": True, "png": (
        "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"
        "EiQl6X4KdMCStfn0LAOj5MATMwelVhzrezhBJcwTU/ZkxhGjd2qO4XsK25yn03Xd65f11bWKJT9FPoWcDuv22W3vJTz14XD0pM+S"
        "oxUO+yj5581D5fFR61NYR2OzsY4GlMuMxfjUUpXmM1pmO//WjbGLzVqN4XzqHt6p40HbmKltqvWitmZNDYm/ylrBxDCbgbgIII0i"
        "WauS5INcMRFF2zomcwacZqNk+CD1lEkmJNO9Wa83USYgkxqKd3solh1Vx000MpTVNCPpNMzcJsglGCgIUEaJNhOEdoDM48gkH3ku"
        "GgApxW36+zt8NcfdvrPhqz1fXn59Ws2xbXfvtrvXrxfnfdOp0+9+3R267iefNJeXDgc996/+4i+PX33ZdHsbxh7/9m+6717rm2fN"
        "1dXgTo8vTt9+DbuH5bxxt7t7OH5+Nm/e4ouPmotL0/fHu7vt51/g3euF9ZTbindXJ1RbqJkX9CdeEKhK2hubGBBMHfLsqepcdqam"
        "PunCxQPW44KpDjFvoHCQCcPErBs6UT0z0sefhml51x4VwCxOKI3rzKi+6169rF+8r3xxu3I57wpg3NzaQRs3NxeOHNFU221zPJ4G"
        "50gCZ6Uk/8I1inW/HNhVW0fj8tKGJq6/EtcWjlKjrMewYrstM/m9RGlvjyhrNYaTXQf9/u0bc9pXaGyQqxezer2A3/6bfw1dp3JC"
        "SFCTNGv/ElNrgi4qGDKQxyszOQ0KpkzBwAOK/gKBCXhqjVcxCC4EKdsIMXyR1cshNxETkTOCZff5pB9NjMySSZw0xDQy6S3MXetC"
        "dE3VtYabdSBwJ8OmVM5LqTuegFEo9SSUqtp9D7sznq35f7h7drOarxY9NC9f3cPpcLFq16uZC0kM7LE+DnDuB0cA2t6vF8161dow"
        "2JUhGDwPeOzV4dip/mwXgDUZs7bOSWuDYIOdh0PvMv99b92Vm6u1PV0cPi1KBoliEx/TPmMupQ8wJGt0plDQXvlmBt48VelCxIQa"
        "KYkkNxf5RQ6lS3YcgFR3E8wR1mVB1E0XjSMKZJqO1UQ1zuwB3i1N9tyKLUjDpezpv1jN/+iP5x//pL15rtuFfYnbIsO6jgYS1/F4"
        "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"
        "rkJggg=="
    )},
    "equipo_azul": {"click": (0.903, 0.47), "color": True, "png": (
        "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"
        "EhmxTIj/B71YyfV9XWRpAAAAAElFTkSuQmCC"
    )},
    "ia_dificil": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
    )},
    "ia_facil": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
    )},
    # Recortada de una captura real (Mac, 1496 pt) del anuncio «CONTRASEÑA»
    "aplicar": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
        "3dAm7Epu/h9zZjNL1sr4dwAAAABJRU5ErkJggg=="
    )},
    # Pantallas tras la partida (¡SUBES DE NIVEL!, recompensas): botón «CONTINUAR»
    "continuar": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
    )},
    # Elección de personaje: «TODO LISTO» (se confirma con la barra espaciadora)
    "todo_listo": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
        "RU5ErkJggg=="
    )},
    "vale": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
        "P6iRVo5vXzBrAAAAAElFTkSuQmCC"
    )},
    "recompensas": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
    )},
    "contrasena_actual": {"click": (0.936, 0.5), "color": False, "png": (
        "iVBORw0KGgoAAAANSUhEUgAAAWcAAAA4CAIAAACuda5MAAAgAElEQVR42o29Z5tkx3EmmpHH"
        "lK/unh4DDECKDuReSXvvf9P/3A+7z64MJVIQuCCAmWlX/riMG+kj85waEKCgme6qYzIjw7zx"
        "RgQc//WfBAgp6B9AYf9B9H/y/wAA/Zj+v/29+YP9DNgv+D9C+JnIr4H0L10H/efNx/1fAdLP"
        "Ir+1+bT5EQoQ1/7R10fzoOEF7N/M9e3v4wUhPqD+W3xkZPfA7JnYU6Z/01ezf1V0G/0UCBgv"
        "bJ/HPY1bMmG/kv5K/1ApffGiuP6mfh3Ct/2y4/WVjKudvtzEXcLim8fjX7dvbVdJ/0TaP7Ol"
        "47KC/pfuB07A8vv6byUPRn9Vym2KuW+UHHpJKcFcIS4ahGuzF6IrICop+fLyvQX7FubxcCyT"
        "oxVznw+rzQXErzyMVxIgFWkno35JnMyqIEj+u/5z7tb8SOjfesmZWEy2LNnDZIcSxn8FyI8/"
        "30fzfFD6E+XOnd4cdAeJfRrdlmM8oHyjAdI3nj7SIn1tc9kolDiSHvdB89Rgz0nYG/NphFTW"
        "lNlVcPKUrl98QORHnWuJcC1l7gLh91MnLFUZ7PmD6MLUAcX8MVKBDpotk/9sFyF8I9FjZj3s"
        "6cm/C/aSUYLDh+kPkp0NFOEMxWX0hye8JnhxwtE5AQhKAuyNzE3pzyp+3j82jlYgETD9Xel0"
        "KySGjW8E8rukWg8xWYlEZYRNwMTgBZ1o7usXjC2P+VUqzhhFOl4vHCwMmw78rNltAuVWLVzd"
        "ydtIAOKqmm+oaN1SCbU6JZpAuGbHZdwC/S/azfUrhtzkmJU0i2l2S44X1PwmLiN40eQ7HYQG"
        "3aHKj+jIWbn6d4wnAcIesR10txHJXbNThPz4jg92csJhrFxF6iRd+weu/zCTTfMyEF5AWNMQ"
        "lFtmBLiVsPIHMHGz9ACElwK+Bv4mcEW7udUzC2wsJ4p0YeNF000PshHkKL+yFy8YX9BtGYxe"
        "CKe8Hn+0tL8G7oGcgouSBVzQ0odJBEHKsVyE98CgOSYMljVUbt9gQu3wj4nE94kiCuyj8RrI"
        "L8EMDAiMP+DLi5iuEabvkq9kKpr5zyaMvYBpaXGiCMYUgAwWuQS20SDc7oYFgHwxuYUMkop8"
        "Mcay7kIMCAqM+YEQdg28ceHHCLjmm9RLTm35i4YIBdLHhqjz3JMDTKyjN8JM0cL47ASbw6K1"
        "5DHRGg/rPGAwHBhDksTExlOE1/STP35gz1ImGF472Q8BX/ZJXy9uMHrjhoJto1fbMBGOQQiP"
        "BDdoIUbDKOhJwCKyGG1SWswzRyPNJVMlDjZ8Psi6rl6FVQRucSCIV/QponOZ+ykYDrZRKOit"
        "umD2IWpnYzz82uQeBNrYZOLxRCYDo6gSRwdcTAYUGGMZa8bsr2T0z6Zcgeig+c1SPoaG8KIl"
        "pA6ScBGB1e6JybMOCnsRuP7gXHvhlGSIkaLFVAVz1RAVW6qAzTGD9NsuuIBE1rmhs/sIqduZ"
        "RKHI0ZBkd9DKbm650oDHRnn0URfkMBcReIyQwiuQR7/paqaaIn/y8G0Q12LXTNY8SOR3mF0f"
        "uc30ZtydNIybjuEv7qgnkmJlU4nEdU/lAzmmFXYxxotB9SulgYwsaPOrilEFiMyYC0zRK3/B"
        "oIyCi56qB/AHerySyOA9SNYN00iLSRB4S2y/bN9LY4k4Up52xUYAlntCFvFxeQjrhJkIhbcA"
        "r6Z1CK8kjFAwF5H5c0RRoV6cICNZGKxxjakwGoOaw2hGp+LPcLSmffnPIR1i7OwlpgMCLAM4"
        "gh6nz2wEKiB9K4hLm6k6xLHyc7oofS/vh0WBw6sopdPVEzhWBDIBmSrBkdnEDIpGFJMQbYIg"
        "XlnfgAQFaBZSDI0BgcIceBU0RYarAUT0NjVTcC2Uy7we/ldzBTkZ0XLPxTpok14nPW1ulrgk"
        "q+RHqamAK/cNkcvY4ASsD4PG4uYMWXbAKDlpPqnMC4MXUfRHOCI1cD0QBhGBT6sfIWpVkcMr"
        "yB8YwzPZHae/ahSZFBMGUc5MBUZgnS2UfQAvsVIZEZnA1aMnCd5zxmshSHCtf14/TIi9+2II"
        "fLPQ3b5sGuVPmGOvDjIPAvgbjb8HSRw+vixMoiWJ0xgxF2RRS/pywVEHYBZ1dKcpMDhxs+F6"
        "suP6+n4e5cEsX4Y5iorM6eOqDSZBhFEICVP2BPwxwPT1kxwZAIxSA3g9BQCZpeIYTfo8P7tQ"
        "eWZkSmgS0CeoM2Cb60JUSLJz6TL+TSvpHOoEM2AASpKWykwIcLycBb/AJSpIXdBsUUpdHDY6"
        "D8BwVObtsp+lEg4if0iAz2kLnFIwAdUChuFc0TqYQ/YYJB2vB0iTT/HZD8ejnwUtft8QJ6w9"
        "Tj46jHJHqbeBk+IIn1EE4cX/FpwWpxINNjrF5JQC4nTkD1ega2SSjX+TjYCpTCReExMcJdqm"
        "zjNmydGxWGOK2049EvwtAovXMtMTeNMVUGJCGQVTBjjhaEzs+3QOAa+dMIiAN9ebfrt16Dw2"
        "3HmyAMe/40JchmuCMQIJqowxfyay5AaHx66fXuMZKaZzMH0sNMEt8NwlZy6EswrAvS+ExHOE"
        "K9ohAh6Yh/RwXa8gpn/EFL0EFiWHn6WrEfNeNsiKytsG/JDjWiwiE2muPpfOPICPFo8jx9Py"
        "5Fc3kXL2eJASNFII0GeFMdEs+Bm6B+PNgE/p8bQ/ZMaK4SWTDlcqNkn0pKFS/2zgzoqH9NjO"
        "ggfNIfI7robKkivYNFfF5QF4DisqXwhZ9JgDigp3gqWSgBSTfiImHIWEpsAlJw3tGVPBB+xs"
        "65PMEHt+ZNmZEJYic5m91mBYcva4gQYjEkKPhVpY6IcRaeV8FuT+eBZYKhRZhp1ztAASSYrg"
        "BTBzDREki1nxeMbsFmJyrAVk4p5AG4jAg9fcM8WRK8I3dSz3GUDlwRecOCGcFyIlZvhoRN1G"
        "gQyiDz4TIDDoLOGvyW0Xps8W4GH7+pAibXgN2M40NVNtyNRQwOTtxgZGoTVUE6AjYq6AGGGE"
        "L7XDFz2qA/5gROUCPn0gIkUNs3AsRXN9AAXxHiFQT2UyZgZ8HkpyyoCDJPI4GmF00Nim5DYP"
        "RpmHGBABJ7kBC+I8ZQYjEh+w2PD4SiGwnKM34Z7bk6Xkk3Q7lB5sDJEzS/8ytiV/SYiKI+TZ"
        "Eo8jgLE45fVnAFuWfmfpupy7MgrZIj/BwcqJykXOYU3OZ5Jqxfzdkjfkfm3ihmbA8lSeYioq"
        "jsA7ICZATApQ5q+PyDEFHKN/kR4y5VKOAxAc2XgPoIspDCjJmXCDn+rbz3FbmPrjsWlEB/wG"
        "RvUPcAXEYSRNsOKeHqE8Pc8S6WxZ4EqOb5xsGgWhyE2gvaJkSTHnwzEvAK/o2Wth1GdiFgS4"
        "DocD8N+zHHOmejLvOByYoCJTwF4lzy+nGBCJp4I8k5NlGZM0MgvhcUJRXIlj8DNBsicaJgnU"
        "GP0iZpgejLBDb13hb8MEWI4uArUxPnS0NvxbIMnPRKcc3vj81xM//OduhGMwL2IiubuXM7Jd"
        "EDGGTpnTYaGQMZA5Bajnd0cUn//Mz2JPOiBXCd8/yePh5x7j2qpe8Z7UyFe/mt8ZwTcqlQhk"
        "ICYGOMa+yJQoTiP9tObkGmRuZuYOOP9tKptk9JfUai3xLg3Lk9wjmbELkDmGOImvlSKl1mVU"
        "4uRKbmcwo6iCgMi1wARGggxquZ41xEDVze1k6qjHADs1xxM6CZjTlawLJCofRrUGmIFbkKS1"
        "RGqyxt4BjCMXKTHzMP1N8Xokn+g7buRHPMgskSzS/AWOnbvcRxBqfBgTPMvgXmMGJUwI6t8C"
        "5sEoAzo6BmOmiY/ZYRoCDqv/M+n+6LQDfl5JiQkCbnCqU4eFWa6cYZpkH5HzZT8Ps/JTn2Xi"
        "x7sZP4kp1dXcahhI6Qxa79B/B+HjL03cKCpZFHJErs1cFdI53HhjCemB4WGALQIJxpd5+AIi"
        "yMJQewiPnS8tE9UYJI2sdgJ05eQCnjiM1OJ0QWGE/gLCNSZ4tJmKpwZQTZQMQB5mcyQiSTG4"
        "0DrJ0snR6UqhClaAkIYXY16quEZFn3RJsuqp9MBEfxEndF/YRYwUoJT3MUobp2kCBI7IpN4E"
        "xvwb4GRUz9glNhxAEdPwIZkiefCPLCkOeZgGPPvu6VLhHYHxncaLmebFMQudMspDTprg6DlO"
        "q/g86PNvlAB2kPEtEwSQWT5mUrXXNIihH9q2v1y6tulVNwzKiDitoixlAUVVzmbVfF6UpZSF"
        "5Ny5dGcTCLLEmJ/BSJnFhJTgHApkmRlMVX7CFh/zcIWXDzmpWBmwH1KqzIPJTghAag/hSiCP"
        "QXXhtUyrO6syhgqYU6rSYrnwK8WkEFklaOA6cqFRGQnvWpSUQp7AwG3Hy7XYYuZnZngK4jj9"
        "MRFXMyWSVTqiLWiz5gWVlyAZ0/vjQFIkvLWAxkZ7Bd4PSFw2sAzEjB3sol3ECUptRGjzmxps"
        "1Stf5uhCQAMxOa4KE8ZWotFGUQB6qnTY8qQM3NdiMVOaZAFlEvFNlJON61yBu5mIXFlwiNSe"
        "cMWfWUqgH/S9aqyyOF36plO99jdwQCYrgwmaxKWQh6qsSHcsZ/NFXdcwWgpb0Yqh4q7kDPSI"
        "ADtPIyZwUDBBFsBrX6dgvBHUE6MPJlgxXTFOakQIJdV2V/3PlOCIaTUUxmgJIEM6PF6eUjYw"
        "yYaJvJ4iQtmIk6SHQEmG8DAxGIbEuYAc6RMZWGgPEXhciQs6y/Lm7QVwmnSLOTyeMrK1JJay"
        "OfftuSP5m69rskk6t6lU3w3k0I7S+TCpQUIp6lTaGMYZKPSiCWwhMYkok+WLOaDECc7QMogh"
        "NeRhetYHYKo/AMvKjcppp6MMwMQJxczCsTqUEQlgjJfxai+eYc3c8PRZSWVA0w7HQ3M+nvsz"
        "6YsWlLLCK4MO1bcedIUEqZIe+7brTpfm2DTr+XIzn81Kcj18oasrsLULbaoBDa6B8DNF7iHl"
        "mdbIQSx3G/vPWTpDOOSVvzXnrjLZ/blipHEknfaA4ET8vE5qijzO75mlD8bhAKRsUkZzTtuF"
        "pKEvL46C67UiGaDAfyiZm5V4j4CQ5xpgBD3wIAsmQfhQljr0eHy47D4czy8Nuayb14vVqwW5"
        "sufd5bJv6a/Lm1lRFunCIXfmr6AtkD6S03co0tKu4KZMgQ7RQbzSaAVGoUFaBYOpNs0ZXynz"
        "nXEyEEaRMPMrx5Gv8o/Ciu1H7jNOsVFwTA64QmvOFYe94aAExSPH/eW0O/WXhlQIeR6ysIsm"
        "bfWqv6LZBSWNTiCbgP15OPYdaZDFerHe1FVdgYf5/IO7e5XBCtP/SW/iMW22IpyPNcHqiX1l"
        "ONKIgdwCsXQUQnUSggwuDDA7nLhxadVhQv1KWz+wphT8iuM9TdZ3AtUfJWBVum1jYsjYLmbd"
        "dxh+nCIOIKYTfpO52xTYSdW0wJTXnNGcRWzbASLNaicXp7+RGSHDc9q33/+fT7sfjuTNUpDy"
        "9N3u7hfboi72H46Xl8vb399Vc/JmS1IuAQ291viHpVRVOH8jVNLWK2QygJEqkRb4OQdGTq5k"
        "lq7OSx9DNnSCA4o5uBjTKDiVFkUxyr5znz3Vf+7iCHlWBtJcPveRkwLLBIjhgX8srTJHW2Hb"
        "DIf9+bQ7q0tbgpKVP2wm4rQl00nJsilPQa1ZoBjU0HftQWOm9Ln1pqiqIoDNPHYqk2jL44JW"
        "H9GXx8jzVdsPkyQBV1IcFlGynkuYOKExloPIEo1FjeN6qgxWyWgUadSDrAzdUWIYaQfFBBUA"
        "BWabB6OsxyS7JEAq1pwquOK5pMwFkRCrE3gl82M5OIcZwewKpzABa9i3EviG5IZikMPj+fDj"
        "sTt0s21dlPL0eP7Uvsiq6I4d9oM2WEWogkffVEpYpZPl+0x+EdNaNZ7MzdL6zgdmOjrrrsDo"
        "iU5QP59kBe552b2IWVBM6tNShBtCE6OEqYkJScOZNhwjFAGqFB5xSNQ0w0QwFqExfH1UFsib"
        "P+C180jfbXVgcj4/HcXQlYUh9hUgYyUAcB3oPDbpf1GA7ayjEIe23T2LgsKUcoEehbALQntK"
        "nkkZ23C5UnyGhwJ8hpWgdw7GpeQR/7S+4ahMACC2b8hPcmiKly4QKwfipdR5OVaaNI2tsXxd"
        "FESHM3s/e0PryEkvoAYIFAkD1+S8TVsqwdEKU0qoL6sMMhVQD/vkvjEMU6JR0cfMgNVTSiE/"
        "Tt6WRPRWShkjIAxGkueeYsWfUpEG6qhIBuYMNddRN5t/6bfLTbX9Yim+lNt3S4pQ9h9Puw/n"
        "7jIs72ebt4vb92SASv2QIlZnm9f3J0VpZWF9VkhqyR2b23oWBsOPThkqnpmLRyuStyWOKSvm"
        "KhgzG8wS675hGtM1rQJZY4wA6yp0HXcwsnss6BujiqwIQz9FYbBG2zABI6Mh5e/myfLMtCTa"
        "M2LSjEQhJhJB2c9TNar/Oyg8H5vT0552vTCbglph6JWAuFLAvXmG/oAjCJD2N3ZgaJr980mC"
        "XG1qgUz+zDuWGWmUh2eMsCkyOHC6LQomJCv8GQYUXKn1yZTFBGtFcHY3Ttmx/FIABahBA8t0"
        "xaLEklSxhYLMRwpy5hRejl3XDPbYlzNJrnhRFCbLHbOt5AHSChZVoft6erdp0K6dPspknLU3"
        "pSwFQgeM0tURKg6y2gSFhQC7bhg65YEykCWUdPFSckcvGMBh0MCVVtcSyhrKUr8Ud3Do6/Qk"
        "9BamJwXpwaKopOaSa59TM32GXvUXxWqaXXaD7mgIP7DYzG6/3pbzYvt6KUu5fjPfvDlfDl0x"
        "K1avZvPtTMuWcnGiNO2d9Ou3yvpuhXl42+wvzyyyVpcA5kn0i5veUJWkt1ZDpvTp+bW2IA8I"
        "laLnK/W70CsPJqeIIR/sU7hONZA3ZHZBf4buAmZf6MCbfdTrQz+kPxUG8EuBYC0SLb2Lsk9F"
        "q1e4gm+jwvpmaE4drS39iiSElhdgfDp4R89RMUR6BFzPSt//JmtGYRfQIQsZ2J5WHtIjHXeX"
        "w/ORnp5kGwInwoivcSmkjlS0KMiopgyBwzhE5vchLaS5HNgdT8dC1hoZ9SGQa+0lSmTE76Qd"
        "roc6J7HlqSYreUCODK5NPPC0qQBbhqzKgN0uwgaQ7wdOQmKs8Qdo69ceu8u+oy2nX1RzOVuU"
        "s1VV1oW9WnfpDk+X/adzs2+HQZ+G2bpavZqvb+fVvPAvpY7PLX1m6IbFdrZ5vahq8v+gOw+7"
        "h3N76ukTq9t6fTenr7dNd9617XmwfnvCozNag66/2NSnl2b/eGnpqYzxgkKWs2K+qhfberYs"
        "jVnDYGrogoeHS3PuhdFKy1v9DGUdeziSeNA7np6b076jA0NfJ8U3W1azVVnPyUrSa/b7h8vx"
        "qTUehxEjYb0mSW+0fjWnZ9x/0s/TtwOJy/p+sVjX9Jz0w93H0+nx0h17+uFsXYfE7Xnf7M3r"
        "25O2vJltXy9cqiXmp1JygRT0rcMn/S7uW7f19n5R1KWIzTv0i7eXjhRWc+x0+qYo6kU5X9Ou"
        "Sfrr+aUhD8h6edbNRl/YTV9f3dKbFy8fTs2ppx8ut7SbC1IT9FfaaLomaRa9xTdzuqZriSmB"
        "zIZ5l86oJLG4mW3ulyQk1jOiNdl/OD39cCAtT7tD4nH3fkNbllbWw7RdhISTf51V/LmC4Kn2"
        "dE7Uu04dd+fmdJmV0nLsyRAA6byyqEm1SdLIZJxagb2IHhBdgUwjKexSaw+dmtUUVM3xEKiN"
        "Yjd0ZC8O9WYz0+qRgWnlBIkknDqZ9bXAKW4lRm+bef/xZ8zZ4/Eb5InxnDjIWshFwGeC7AyY"
        "tsECni3Tmk4pOm8f/vRy+HjuL9o0k0EuZvDm1zf3v7ypavLI8NN3u49/frm8tNrCW+1PUrWt"
        "7r5av/3N7XxT0YKSjfr45+en7/ZkV2e39bs/vHr15WaxKQ+P5x/++aE5kokfbt+v5D/cr25m"
        "x8fLh39/Pj1cZAWJSjaxDRmAV7+8+fq/v/7h3x53PxwVmVxHN9bqvpyXqzeLL//warWtwfXP"
        "0jbj4b92P/7xyRJnyHdY3c+Gb+7uf7E1iknLPR2Jn/796eXHEykyl3khXVHJm/frd9/czVfV"
        "7uP5x397Oj02sjDnIPbbhc27Zb24p9P33f/8MFz0sTnT4vy/+qAWhaSl++v/+lRU+tbv/+H1"
        "u9/f0Q/pjuQcPH63//FfHqx1wUEs7+bDNzf3v9iQm8AqgBKQgvTyw3f7n/7t0fZGoyWhE6h+"
        "p+6/3prz75o00uGkV374y6459DYQg1Levl/f/3JL2vbx25fT80W7FbH1iPN/Sa1/9fevb75c"
        "f/+/P3Wnnv66fbegx16/WpIe+fAfT5eXhi4138zf//39fF2q3vA3FD5+v//hXx71W5lIk7RG"
        "9xtF70KeBT0YCc/Dd7vdj2R/BhKPm7eLm3cr0o/01jBFC2Ylgrzql3slvBwOXKIMxDh7MkYx"
        "eBUMbVajGRl9qb2qAq0TA2Uxv5vfvFluVvVMXo6n3acn0b4o1dhYkUSNdnd9/2ax2fZde9wd"
        "TsfL0FxgOMnhoh1nUQxDf9ofZ7OS/iddQ3pT8wqQ4n44SRlKKR2YhoqAU/UIEyCwYpRLhY5G"
        "lIKLkNZEcaIEjNOiiGKqvUGs2qR77B+av/7zA8l9e9CHwZl9evO6IHNd3i/3z83jf+133x8x"
        "LbzoL/1w7utleT/b1nXRI56fLufnlqSKBPpTtdvcztevZiRzp6emPw+qHc7Lipya1XZOMQJJ"
        "9unpTE6+v6alSQ30cGS1KBCgzxw/nM4PFyjA58QNk/TQ9ee+rKD8/Ssy3RRV0QKTad1/PJ8f"
        "29KYccMRJrE+k0zrKQgFeSLNT396ohe57Fo0IYxleFgcgd50vry57NvTg14HY14009iWJ9Ib"
        "UUjSt4q+dPp4or2hhXr58bB6PX/3m1uh/anu8tyQ29W16rJrhq4vF6RCxJGe6sPp+NAUWvnq"
        "8696NVsX919vmFxl/RuQDu3hw+lE36qkOZ/gv7XVnzb9/sib+OGPT6SSaMFVN/haYb2E5EDR"
        "Y9CCXB4vZnmDvDrRolN93nWL24G0NsUUqu3p2JCfRb8nP+L0dGn3egUU/ajpwWlP4zR9uJwf"
        "GhPLaFGknZ0tD6++2tggiB7p9Ez+ow7H6BPtuUrtWBrqfC63PtGNkbOuUzb3Z0Jvk51S0PfD"
        "aX8Z+o6CVhFaJVL4VM1my3khKSTDqi5v3rxqj1VzeunPe/p1tXy1vnutndChLXTGZIOyJtWp"
        "+rPDQArrpffkyFS1YNUqUPrAMHJZsqS48phN4CcKmMisTGWfcYS0pxVBTDHZ4pxwpHlLdZbU"
        "z5oUxowmjJI1Nio+7y6f/vP56dsdSQAJH0mnQTKk5cmRVacQ99N/7vcfzkMzgKbXw9Dp/DZ9"
        "V3V4eu4+/eeOfI05CfRFi5HSyIggs7P/4Ui+LploeorhPGBP661/a1OSdBO6IBnJclYWlS1+"
        "HLRiGPTHunNP51CfslY/ki5SIddmU2uJP/dDQ5fHT3962bxeLm7mlo6+o8P5eKGvK+lAHTr8"
        "x4cLPW050wtwfGo+/MdLt29NoYEJ+83O9bTli9JE8josJ1WoLyIGSc+1rvS51aoMl3dkUGR/"
        "6lXvaI50XB++fXlFTnglLRZQkMYzYIQOfwyDaf/RPJXRMhZlJ6V5/HTRCkhrN8ymhFiccffp"
        "fHwy37L4CFIIrU4Pbd8jxSj0xfbSP/7l8PDt7vTY6i2j/5GCo61pB1LgtGtdc6E1ao89RSv6"
        "RjYPoJ1rvbzk9+kVpD92pvxicCNm9LLRnzs0AYjq215/3rrDEg6PDb2L3l9vdehdKCQkZUHq"
        "0qgzoWEvvbDIy62Ap/9gKpGYBhQZRpfZvit9cCY4XeHnLR3sptU88QJivsECq6qlMA+hl2U9"
        "I7+xvCNl0pADXFTLm9f1YibxgP1Bp2flzGCoUm/t4LweQ+9DCrc176sIDFcsR1ypZEwIT/Nn"
        "ebVIT0wz2oYyYnrSSxhDrakfkZT1xKap46L6CGoDJp39XC4j6VUWPVZ8/uvh059fNP5HUR45"
        "F69m1bJSxiSSrztf15d99/yXPcmH1qxSU/FXb2Zk6imWpr/Ri+x+OB2/XFEg4EpzpJv9QG7I"
        "0//db9+tjEJQjufrHU4KpG+/WpO7SH++7C46VAQ9GKnc0OGkNcftl2tdNVRq15deoZqVN1+v"
        "Z6vq+bv9y/cHepXT44UUwfZ9Tx8heSW91uxbWTpYkR6DlGB3aptTV+g4H4/PDbktJvQAusVs"
        "U9VzHbGTGlrczbT2kaAPjBIWUic/4uarlUYotEOuyBvXIcyB1kFa6JGOHJ3/lw/H22ojpctN"
        "GsQsIjSHD2eK/gx51ILwpFhFd+oux87gQbEoI5CR6W/kNF20tZdOjeh3URRVNcdWP3QlyRn5"
        "8MfH8xOpjIHeqF5V882ahIicg+2Xq809Sb9ov1qTNqR9pGWxuy9rmC1q+jrt2urN3Bk4DYRL"
        "M+4JLNrqXkF3d5HIKBmnT2dy06CQkbE7kNuiSBJmy4rMuNbFvVM/RakXOZ6aKwWIeUw9rr36"
        "GVBDjGgdkDEVlFJdR6dcIfAugdqtJx/kfNjBvKtLMhMdvU9ZbmerNQUmkrTIfCaGAypSGQ3t"
        "WtNdLidJRi/2XnRDz2jZ235BfksZnr+cJBqhSmqaApULk57YWacCEaqAe2OL/NAETCh9PlkQ"
        "4osQfgTaJSvuiHQvxDjHKWFyZZqbeX1d0+9/Ik+4JZ+WfrC4n7/95mb7xarXiRK1up3T/ZpD"
        "p5kIZCpJyIti8Wr21f/3mvTIT//6bGcptSfSIBQbY8zwu9kQ6uWvp5f3R5JzqyVdKaFxETf3"
        "8+IfXjW/ou+23/2Pn/pdR/pIkpf4i+3NF0s6q5qpTWtUSEsjoCNEnsXN+xXZT3LLC+12aMvW"
        "XgYx015Ps2vJBynqUuP2RaH9hU6nIU77ZrGtdd7k3Ft1QlZ5ua7e/be7u6/WWhqODematXnZ"
        "QZtZp/FJldz9Yr28mauetCWpCa1VWd7LpP1CgIcAACAASURBVIHa4dO3Ozq0yOJtW6KidJyF"
        "l50JpmaFLnySJu9j6mfP+5auXM0k8GIPYyPIdDcvLfkCBmUEqErUZHUN5lNMt9jU9LSn58v+"
        "p6NJ4mK9Kl7/ZvP617fmjkOt8V0dj9frmvbx8PHy/f/8aN5rqNbl3a9vtq8XpE3mNzNSuwFv"
        "QBPoDwNyfkiEacmJGIZmT2Em2eRCGzyjqbUxUILCOorvSHHoILIfHM25lOW8irngqXEaAGMz"
        "mVckI+J4FglvfZLSyZExBhxBTlex9oNGmQJW5fr80jEcun1HhqvQOXRyF0/0qbJYl8u53qVh"
        "j/2ePCqdPWyG/e5yaaWnHyjnCZhUH6ml3rhl0vsBJe//H5wKGVLWrAhHAkypvawrvE7ulN7N"
        "wLxSGnihZyhGg9FUNLr7YKIaba095QknWJhWx+YN3SxvmoLb9tz7Kma4+3r16pfbmkzEUh+d"
        "otKRfHPWQYtdq2pW3Hy5JLEj16Nclv2xs3VtOu4YBojpJzMJCaA7Ds/fH+t1abwMW25sXQdy"
        "KyQdgHpVz45kPotmr608mc3Vq/n27cpAjEBCDy7+swkU/QCF5VA5Pq4oS53rOJ9a0gsG8ybD"
        "Wy5fL04fz+1Ju99k6tUXVqGis91GEMuqmJOgA9SLQmeCpdFrJg9nHU16x9NTg2b8wmJVkok2"
        "UAhjxBb6/O9/PD9uD+eD9rwYp57subjo1IYyzq2sl+Xyzfz0qdFALFJgSLHQQLcWA/LUGd2/"
        "00EQ2m2jpSOn4Pip7S46aqLzSR+gLTtraMYglP2wvFu/+eZuvqwt9GN0lo6xl+sabvSSU5Cl"
        "Oh260yuTst68WZakW0s4Y5ytpjHm0paEBxa5uVRw8s27WNNUrcr16/n5uTl+ONMSkwYkV8j6"
        "TWYXDCkFJLl4wZv+XC1G4KRMFdJ7NiBOWOJY65hxsn0uxmBAJuuvhO3VDq53oUsj6hgQnh9P"
        "qKr1dmYIh2dzv0Hv8nCkmJVWtGmG3fN593yU1bKeVWDS5iAd6dw5Zio2+DARip+aEpvAhSeG"
        "pN+TcsWLV+YrccXB2mempV/peETW2dPxNVmJcsEYell8yHmf093Lzd0u5EeYpIl2Kedyebeg"
        "k4y08dqP11l91fR904dxBKQ65puKji5FCvWy6A6tsEG/UBiLrdntKH758ailx+69U4BuWh9o"
        "34JCROWpRibRXUuywFXtS7ylVcXaQdh9OJFzdHi86LgGNQxCYctsURp8pBs0biKKWbEhF/3t"
        "stVqiNSZBmjpaM3WVTmTWnoo+pQ6Rnj4dnc5tLNNvX29pHDJrhgFNdgrMEaeVIYaXsr6ICu5"
        "fbt4/cvtUhvPlGlKATEFYn/Z07EpSpng0APS9ZXRZbIq1u+WFDv0pDI+aHfm/HwZ2oEjoHbH"
        "yGki1aDfhZRkXdK3br5YdceXg0FGyMUg8z4YYMIiC6TZKbZa3S6ScaHmUiZGKOqZLXXQqRgw"
        "7pLONlqkQ/E8Gx0YZcK3SI2ytA4roxSG0APTySiqavNmvn2/oUc94Fnr5eeGrIu14LQEgy9B"
        "M8SzrD1KdJBDQzDGowXeiQuvttpPa21FPubSFSkYBaoVmQZwQIHhfmvYzLAKjaMo1I7WjVTq"
        "6aWj3Vtu5mZMz4XCVnMVzRUYyPU7Nt2xqejYDo1sW5RDNtYDMOgMp7DK9ARfDbDGRZRp714Y"
        "YcgJLwVcm8EcNFU4nhJmm8QE1wazBErWeCa5S+Re6niM3ODBWAntCK+K2VJb+K5TPBDTeHi4"
        "caEFkbSsblXiGAchJAHfaMQ3dTCcIQooxMnwDV3hd4BzvRaJnRKATcFL9J4mX3Vq99fj/gdy"
        "AHrLE9NgxG1NZpN+ct5dyHSDRadA77Q2IprvhKcHfT6r2Xx1t1i+WV2edQKFXlxf7dOF3Pvj"
        "u9Prv9vevl0ZZpSyNpzuSu5Ps6O4S5HWo6jy9ou1sNwHXxMcchaX58YGJsKRQY13p3TWhp7E"
        "G29SScqUrmjRPT5cKJpwX2HMLnrsEzlHHYK7l34Xpf04rYaOD9ql0v5IMxhjJ8q51uBVJenc"
        "ZiWqrO9pcv4ka9I/Bg3A5XSU9okLsHgNrQk5FFpUhKu21yEPLXBB7pYGmOjulmkbe5NCFHIU"
        "2WSjpDopbeYQBTjUp+BUzWbWiYrP0/Vzx12bEdpPrSpEgYLcaqUTpn4XAVtAw9e6dM25WN0s"
        "NawlBgOV2wIZ0bVdc7pQDFJp4okSwYEACNPltI9n0K8A6MYcCi/fneqnBlLmzC4/5Ci4YhML"
        "wAdoj0qGfDvW0EAVxyNxPu8BQkqDEZzpzIobEJL5ms4dMMlCjCxWcMYnjJgG8IBaIRW5z8rk"
        "5CxmX3iVD3JMk3Uwh9XOKjYU0ICc8p6nL47RkcGgGuOWa+JpLeeb+tWvt8u7ubYGvT6EdCbJ"
        "66b/nj6emkOry9gNMfSy71udL6DYZ/nF/3P/+O1Om02KD+jgdYpsyOnxTJpxvq4pMuetjKp5"
        "QcE53VdWUC8rXV2irE6RtjGREwvlR/bxERvkDNGTaIXVy0Jnjk4PZ3JwmmOrPThF76I6Q6IN"
        "s6eszNECHp/o4VCnqOhbn870tPpbpdZozb7vGiWLpPIvTqZC3yQ96Vtoh067hD0OfOqk4MTA"
        "dNasqdYrfYt5hcenS9/op0KdR2/bBlsNDGtiKLl15JBiOjDSi0rsxT0lllk9ITLrC3nvBZwc"
        "fZ2MArW4GfM9hIF6deRlEnime43E2G7QrIJuvlPV1WIuGDAXx/TIqqwX1QwGjS3ZA5i0yA7D"
        "gHn5YZl0Wxd4dQQP5JgwmzmASXMe3vsAWZuOZFSn08xx8hHvpZKXY4GI4wUnWs6Ne+rZm5K/"
        "aoB6fRzag0EW08pig3uhbwIjbJre0mzVEBvJ6nUvZUfOaT8YmhYpdCDPWXMoG+WGa3nH0Y7b"
        "suyM2MFHb7hhYQ4K43gG4EMT0dZvDFgvS4rk73+1nS1rg3Wpk84I6gQ8/fny0sJeByymIIVO"
        "LDakFhpF33r72+367Xz/4fz0l8Pp49mSDoYzHg2zU+dQffiokzjvF5s3S1t6sH2zJCVCkY5S"
        "rlEqfbdclNWi1P7IYH0p3zDDMNfVoIkPmu9A6mYYmpem1bRa6zajyS53Q9eHtJPdc60pHjW5"
        "ViupXjUvrdBYhrAsddKQtKSzdV1pXFavqk4SHVqbzBZsqTxMbvvbIXgQzvXjxOQkmy9JV/Wn"
        "bJcJaZm4wvsamnFDzpHOHwGpie5oqD0m80JbpjPl7YC+wteVVkpIGYdjsUy4bWnb+hhLS1A4"
        "5bbzCkbg81JFLNEnQ17V5XJZnw6NBitMfkgbtzDniCR3vr55+8VyWajmk944NwDCktlhsV5X"
        "i7vD7nJ6ehiasyaGqjhL095eUjBpcC8b9NEXS9aST8D17hZu6FuCzWBWNi6SoRtOVyhWJpVM"
        "PMVRISmrIRKsbzGwQadBX6cqDJmFh6C0Z0uKUi1DUYf0ZE8up9VsXhoHzYamIDWIEBrv60iB"
        "RKc99RR+26etZiVtjCOheQ+/rIubr9f0mf1Pp/7UWxDYMDaxVyJvXgngozMIYs1sofIubyFc"
        "QaB2MutZKXU1CpLX0J3sffVn+6G3FNLQ/KHV5TP9fFHNl3U1Kxbran2/ePpu/9O/Ppnr6fTK"
        "4eFy824V584Aru+Xr36xNWgFavhQG39h4VIwyYLFu+Xdr25/+peH5tAZ8NKqQjd4taM449TT"
        "62iwAHVxh/HpwywBTVQlx2G2KE2sbQ8ZaYWhpwPZ9TYm12CqAxjMJEH6FgXYq7JYFBpT1cMB"
        "xeXQHp/Py+08dOs3qk2G4+Msq/U6LAPEjUCXtkubnW+qY95C76+NSbVPVQrt49CSNqo/azzV"
        "ChCFJ9HMa8dStud+aBWwJo2+tgVMxRDaO497ecTZC5mDFJOHiFMUL8HzK6zZvnW2TC2Ay9lR"
        "0F1VNUkBOpaEp9fTPsqqXtyvXr3Vab7+4Mv93BNJN3mhq6r56vZOQ13Pj0NztHiH9wc0AFXN"
        "Z7P5XJdu+akcEjGhRMKoQCRCUBgLKrJQjamJWNoXy9VjKxuPaiVrFRPkUbUCb2YTPaXg5iBO"
        "NAzjPD36w3wzI3fDeg103h6/2z98t281s5H8Djp9dFoKnVGzNZeg4YDn748f/2u/+/HYnzoz"
        "QQSqZVnOrfBpjpbwZVuzVX3/m9vVq4WOBcB4GX7+AeYD2TCAHahEMtPJxDzuQ1olaWGnKHT/"
        "4dh3uoaFpPxyNEkHW5BZSIomZre1tNrQLDudKzqNw6AOz+fzTrPFN2/n6zcL5/5JScfg8tKh"
        "ElkHCFP2QlakiDKA1hnRx6CoJDkjr361reaWc+1aXFsU5nLozekyOkJKWqX53UzWhY346IMN"
        "vcF5iF0GJZh36XypnkZAqlVV386gkui6HWuslN56vp7hYNDQoqDo7MMfn+gdaUFo10hb+faW"
        "nAQELmcwhMJWKAp30CTduqGd3X/UtLELmno2DenpEkRanOFyIkWGoRqF3mV2Uxc1+HcxZY2X"
        "3pV3gckx93h8bB7/enj4y+75p8P52AKkIyjyyYKJaxwHfcbKfd9zFG2ZH7ACDFZBGtvvuw/r"
        "8pz5isyj5aSwWECU1Wx5s5lRKIoXHM7W6b5c2v3ufDw0RmVrmUZ1ropuvV3NN2uoaoTg0psa"
        "BxL1xbaaLUDK8Mxl2orqc102MR9lm42QjTytbGLzVAnbFeDHM1AxijYbJg7ws0NMefWvPmBb"
        "UgyFRX5Pn5qP//FMjqjUlUhq82axfbtcbOpyUfVtqxGEVkOS7Xlodo2DQxTOb6uZrkPxwQfG"
        "8Zm3b1fNc/P8f/cciisK32QQRERGo2JF1p3Ve2o6+ITZTdUcB33+2/7w8fT0/cFEKHjetc5h"
        "GbBak6ra0GF7+NNu/8PRYoq6Ku/Ykcr78d8fdBp1o0mAp4eL4KOAeLW2+c/+pzMYTwpNCen6"
        "9WJ5O4vNDMyfqrl889vbgyZltbGcxNC9XXLUUKfmK/n6tzcUWXz68+7l+6OhouFl1zbnfsPG"
        "tpJDdN439iDSt8gnuv/tTb2qH/78svvhZA3L+UWv/Oqurlel0iEDtMfh4ds9uV20m7RrFDTd"
        "vd/UvqQQAwblCj0wdH4oallvyuFFY5yk2Z8pantuG43sumfSNc21zr5f3LvoYKdclve/3tIx"
        "efyv/fP3Bzsr7HKwhYgO0qWnIo1JC2jK57Re3n6xfPe726KQKaIxgcdm7RcBYp6UERcnisMn"
        "59zZbgBFvaxnJ9WeBPmh0nOrtYWpqhn5BXuhWp3MU9i0/f75dDk3ZVUu14vVmowGmZ+L1ASw"
        "eVlX5EUr1ZiWou6okVaaLTdFRU9wDge8ZFIFAGmLMuRRGeSBBACXftZrIAz1EeMpiCCu9dcD"
        "Hv6xflSQNtdL2gxw0CTpZ2X+TNZm826xejs/fTC1HkocPlxILnVQ1w3Nrzb1siRZ3Gjel/FR"
        "yWc+D+QR6xe3xVeFPk6L7Uy59KvtXOI8obKWpHc275aHn07G3SAZQk0K8KZAurYZkTCnFKYd"
        "98CmjMjR3X61OT9djp/O9Awk5R/+tNu8XpHo6/Npi756Rfrry7+/J6XQvLT7DycNXwnZ7NvT"
        "M4W1+PGPzyQqFG5AqQ27PdXkwuj85V3t6RhuhSm2Oj81umBKk3kFKaN339xKp7WlGz9Gr7+d"
        "rV8vD5/OdIZ14xZlgMxOnV4u9ojSU9EyvvvDHelfimV2H852oego6gRTnLkOpDUuRilYVJic"
        "tS//8Ip0TXdoSTHpsFzKy7Omja1fz+9+sXz+7ji0GmwmZfqTfrVC1+/czmRV3L8n61p4Va3z"
        "ofEUoUuKl7Ni+35F/o6J7yiO6ymksskOy8qbbeqaDEZjNaB28+hgVfPii9/frW5nJBL0LjpX"
        "TX7Tru3O3XxVYxBRZSgeuiwATNSDFO7BXJp4LRaVM4QTk3xqPp7Sk5GAU5YQxtUaEOYrCN9p"
        "WEEpZvPlcN6T6YgmtihJo5A9oQNf6CyZuFz6w/5yPpxV06rS+uBqtaLQQw6KDkDX64SsLmrT"
        "1VL6UfSaFBSfkzaB1vcUsdaRzb3OphizHQcx7p2UxOculETL1Yh9ABGELxgLY50/3xbUdKNw"
        "xBDdIoQTtyAWy4VBfBDGlEM2gIPWZftWM7uEr6RUvSLp0TkICkGeGzKh5Uy++eZ2cVMqE5rr"
        "Cww+TKaAfylXr+akWcwSJ1R61MAoLl/Nb75YBcRCO8a2ssNmq4wwy6p0NenCNxoFi5i6BKSV"
        "RPri69/crF4vB6Ohjp+aw2NDEUd7bI2LMtDqkkwvVhWpmNmqrBaFta50VnVxN8VdF/JTNNzQ"
        "7LtO09vMGvQDPf/dV1vD3cQQp9DJp2+19N1jr/976vU7Ora195aV/sHN++Xyfm7aBRk7QxEN"
        "ieCuC91t6QCTW0Rx72xdVUupCRuApMvIq/fgAsXYqm/60651SUqhqSsUiZDRI3ejXJRWs9K3"
        "mmM739RvfnVbzSu346j55q1m8dKrtefni21RZ30/KR2N0Wyw64WvlKLwk95aM81Cd22zp0qR"
        "LhvIjdrc6TL5rhkuh0Y52qi2BKQdtJ+iOTuVzeS2FAOee8MEFH44psEyBlvYQlqjN9SVhNg1"
        "GioeJZZPlmKfQfSNgqzKcMiCypqWe6DGEXWFxiZmtQ5SWBN806l8OL4cm6bvezyf+93L+fxy"
        "LFQ/o6CQ5LU5H56Op1PTax9EHSnMOhy7tvUcbfLRaGfrYr4gdUrhuym/sU40lJi80ufnyvBm"
        "2zkkGdsZKRG4GQrz+r84iyfp7ApsYogP6txnVEDLvWNjvEQJ7IvX+uuJ2aJ8/XcbUhYv3x90"
        "VdXFdXMvZuXiZm5o3XJ9t/jiH+7LeUHhCUXj1sGjk7B6u3jzu+32zRJcuYTUgMLjmQ4keXOF"
        "5hfhfFmR1nh6vTs/d0WBc1PNYVP3Rn3qXNZsW8IHaPa9rHS1la1GtUFOUem0AjkX5C2TT377"
        "1YZMnEZYz12pAcHB6k16bBLNalPNbmZ2Xuv6zWJxU58+XmRJjqgmlW7eLl797pYCk/NzMxiu"
        "hMbMKrn9ekOOwOqGTrUgt+j4RGrICLhClp6CakEHviKbSU47aRCdUNAKQmvAm7fL/ReL46cj"
        "nRNagfnW1Lyh6i8dGepKY/Bkr/SFVve6F/Gnn446hVlIX6gamDWGINAMA31rpbED7fPTu7ye"
        "L2/rjx9Ourje9M4pyoLixy//8dXDd4e9aUeoya2DLiaqV4vl3dysARqDKmlNTIzWzm9K8i+c"
        "wBmfaHO/+Oq/v3n8/rD78URujsZ5lY5xNl8sX329XtzMnNJG6FvU1PhlOb+pdfcIJZZ3s+Vd"
        "ffhwsr29B/IH62r9xerw4dyfWtPPyZH3KCIjFVNWlpoQkc6JNqgQGs9k4z4hbeia4HQJYdKV"
        "OkFoGm5QkKaqtyUpg6PwgKnpH9x2XTs05zN5E6Q1ji+n9bzQ9X7SBP8Kh7Z5+km9PJ1Mjyny"
        "PtwboE25I+nQxXx9a+sCOUBTxggcMZvU7vrpQzKKFyMew3iEyOCNcVvPSHfh7Tl8hhrz6Vuh"
        "tpZlIxASlZNU8qQFxfm0r9Xt/Is/SJLL02NDB552m4KIalnefbWer7V6rmp5/4st6Zf1/eKy"
        "73WtAeiglzzzu69Wta5hMV57CRTk66KPy0BSonvYGEeNhP79P96fdxp5vn23JO3M+Svksr75"
        "9U29qHUnznVBOqgoLWdXsxvJuSA/eWgUWVdd4bquX/1iTceDzi25EnQLWck35IDc1BRI15v6"
        "7v3KAH5Ih/PtN3dkq3VvnQpu3tFZWlDwQjEOhQaWK0G/IeVIIfcNPRX584B3X6+1UqBDyOE1"
        "oxFv3pNtJb0i3v/jq5aUVKu27xY6CkCs58X9L7eGVCbIKaBDS09OL7Xc1n2ryL+glTRejaJQ"
        "7t03d4tlafq96JelxQx+H5nut7+93dwtdDnJitZ/ZUgGSN96+zs6o7VGYku5uqdvkVdVvv7V"
        "DV18/3pGzpQd5FHokHBFC2Uytfqa5ax8+82r5e28PTbL2xn9gfdbJNeMPE1aYVpJTVfXW4Sk"
        "H1evF9s3C3qvwd7o77YUXpEGJMeEghoTDCL9hJ5W4z60+aUuBaC7f/H729ObBalLY+xtwyWt"
        "W0mJ2+Y9VyhFkI2KH4/4znMLmM8LStrNJGQ3rYrJF5itbslTaHafdJ9Cmzw3zPCWnMpu0G9a"
        "a9Vm0sk6QNMFipojD20nikppBmQBUoTBNZqEXy/Ws/ka+p12dTFMlxdw+Od/YoAkhoq30Hks"
        "xSMAY7NDlkBCzA9tUqSC2fhGCLyWdBK6mJo05XogA+8NPZ46E3o9TrbtB0uD0SHooEH4QlMw"
        "NDVQMBSWHLneeJtC99crTOUCn2/uLuJjNrCNBcFMxLOOWGEsPKa9cPX8K5OcK0wBvmExud/a"
        "1oGmbkVXc5hGvso1wjNly86BVZ5GHbp+Km39/LB2YVotgc7Jmkx3bwrbpYl6dILQY6CD4XFB"
        "GmwHIoS9ne+KCLYhqHUrTWbR5Tn0vdAMAfToo37rwrl+tuMc+naqPBlpOXWmJFqZMilHtWcD"
        "XC0RPyTctGugi/R1qZ5+bt0osNTCzYeg6MaOOv1kCvAKgywkZU2Wy6cfX7PLpCeS+7SebYls"
        "Urb2mV11icEubIM8uzhgfH5MMgMRsbcrkJMJ/MAg0xQyLfIc98fLcY0wPSuFM8ZNwUxSbyHK"
        "2/PxuP/wrebw6DC7QFlRiKnZG9qLMNLeNcZLsQwiaYr6Zkpn+pVxQDRCJEUnKSQpKN68Xd3c"
        "z2bkgT7TQkhgAOjxX/4p68scXk4hAoz7/Sf19ALH4ca4R/a0I5ByySHvEpj1WsVrjfN5som1"
        "Ex0PKwyJMe/EefcPeU2Mq2qXZi6YSjt3+gYknCEe9ztOisIkoYMitpafbl8mkkkZkGfwkRUM"
        "J2sFgifhIGyGq7CaSp8Dm5UleA+2MZmRpc7HvR4ZxXA0hyn1QyMLLu0Bh+wVOXiOE43uXc8i"
        "35A2KVkAx2XNRhMljbCAvT9MzeuGON4I0c0KyrrcTxESYiWVyKfP5Z1kUoLtRINia3kk5DO6"
        "lbJdIwUbBppO+jFZdKg2w1Cd97vL/lPfXdyyiyKEotrF0KR4NmIPLcdZhj68aIdjF5obtnn1"
        "1WJRYvc4aJgUGYkey/AmKWHeMM+Al5vETtC8XcA4UQRJd5ys1Vd4OLiiWRihLEqn5B/xJB77"
        "0lKM9sB1h81Hb8QiY2SVN7wxrOOLSqcCgiz6aUlxlg4rgAhoMj9NiJjNpvW+2USjfBb+CT6L"
        "kbtjCBO1CkH9IcRObID5qA4+yDv2r2QtGiNKi6PmEGlLunT4SDJTLmuplbVRcmNB0JXvYGhI"
        "HcPV0cxkn1yweSsJXuNnc38FTlq1kV7AZEzzZNMcNhgpuHFpk3p25jNdOd3IlmsV5ILHPWKI"
        "hLWYxIRRWTn/FWDoHeHGVJLHdS7KYrG50R87PPbtUXgdYUalCF8anm2NUROAQdB1Em5xu757"
        "W89qzQ1T5HoIlVbilvz1wiyviabgCSQB42bi42aqAdEFAZhV+UHWgzdf73SkfDKFgBcX8y7k"
        "rpBFfKbBQRz4NyU8scm1B6iC/pro18aqEoFPMwaRjfMIrReS1oSfb9qe5uoQBB8QCWzAlXMv"
        "MKZikA1qTpQ6RmMY+bQYq4oxwkh8tibgtJpjo4zz0qw40DOUMTMacTIFxgu/gbxlHNSMjDfI"
        "O0pMFImO83JZL0u2VtmIVr5Txgyzw8zB/gDoImeKT7AxIOuVianHIQDZ1IvJYiteWgWhzi3w"
        "2EVa1IUQyr9IHTdioDBktVjfFkV1OT53l53oW0ssZ3VjDIyEOEZYIxdQlPWiXt3NN/ezeQ14"
        "1twwxPHLliJQGmPTP2StQfNWhay6FHMPD9JWq75oy6Zg2dRkLongl5LrCY4m4Aj7ZN3/xAh7"
        "FqGZyJgVgunkqkSDIbN9PuU+OZgvG+eDECccJOYdONfNjsaWPzMOcgLNhcxapmAE01vhMMTy"
        "KExRaMEaFUAaLOUjO5Ng5XN6bqI3FbjAE1BMj9ERI7vC+syw1AOmfRoywUhh+wlSokiG5jGS"
        "YDo7EjGZwvmzGn1ytFXua0/yIOFzw0hHrYRjhzwAPrZ2mtxoZEOJoZEoqnJTrG+Kan45zrrT"
        "TvWdbuJm6sgBWd6Dz2GRpe7rMFvOlrez1U1ZVUKdcDjqnuYIAqa0Bm+3BWNKWnRNIUdFWVkI"
        "CDH2TCBpT2J7cDt3FEOoknRAyibQKIE8LwvpJB3gE0NDd1NOch+NqEDBCbms5fy1kRNT5tSq"
        "APBtNTDh7aQbHU8n5LjMuICaZdqm/T3m60EYdA7pRPIU+wAQCSiSoMUTggjIii95OMnHik+N"
        "pMv0Noa6PPR9G1kTWQayRJcT0ilBIoO2RlWkvGMlsLpS1/OKBaOstw0I1nhhYrxmirKnnR/S"
        "PGEEKtkFuL+JXD/7CB1TLybdQWA20lLVdAGyuzn45KLjDSazzG0jHZM3JY9DFOV6vlwUVdVU"
        "i05XNx6G/qKGMDtH+WoxA/RqzozhOy7W9XxR6GqdI6iT0CRRjFW0bDNKthDpqMsrrRBTEQ+z"
        "Xq7NecfQCRYTzA/jaGmYskBhcBdgWh8z2XVVZVledizB8ak8tcaIi+Rz8VQ8UMKi+lwEuX/h"
        "N1WaFVOhi7KUGWCBocPc1CpeHYLtoxjMB2UjP+0QFpydpVEwjYl3ETuRsCx66BaTjKQQGZiF"
        "aYSawEApgGUn+pk6MZlAScojL5Ha5NKCSTNaK8sSpmB1cUXCJmx+fKMMp+NwDYticNzOk4el"
        "6a9AxNrTZD8zKE3wOHLKveKJP6YN4/wj2zLaNRD2uhG5uhWRSwYQDSoOrRRHUahKNya/GYZt"
        "d9k0p5euvdiRc1aCDCdR536qxXK+2pRVbc5ph90FSF+ojqHxirsAuoSHsVP50O7gC3BHA6/L"
        "ushKtVjxPXBvesKb86P6uO2FJP8E31bsggAACWdJREFUmfuHfFQSsNIgBJF3UkORzLUVo7mq"
        "wMF2PirdjC/DmAaMU7DQd1VxfTRHMX8CHGcjRfMuRLn0Y9RrWU1w2pBgHBOJCG1A3gklwnAp"
        "6ONbHfibxVFEyacTKjQm8Moo+stABYUefgUYnc/EjI2643F3b2KUrz2BEq6at6ylA1vevNRy"
        "hKRO5O/dlmZ3iwB52vEaRPLUcIWWEXt7uTtIVm9rOhOl8qricHVGKRUudxHcaDr2FFzIGuSs"
        "LGdytawXtckuywCEmT3R+VSXr6bPk6ZQF1QthGopkYS3YclKho/4NQlm2a+Q8sF7xGBT4cuc"
        "aquI2PB3FpcDQ0nhc1yXMMKXafGIqrCpyIpnbbzxB9bIAK7048grZQMJb/yC9qiHYWgAkYmQ"
        "VeZFKBEwTSULFkzlDxZKgmGsWnECOgupX+YkBjjWrj0gn1mR3BJ5H5IklSLYdFVkeRdIhgaO"
        "0qhT6SoB023ufIU/JgIwOabPz3kKw1xHmAIkxiBgqCgmxgAHT1NkOX0WkyKfkhfa+2RbFXJQ"
        "UTWgH5Q86YYwxzG4IHyMOZ8yFLIOrnVbXtvtKJDI409A1g7VTfjVxY6auEG6oJGmM48oa1Pw"
        "IVlqZzAtDTulUU+jNbBH4VOYyGoZ2YhtPQ8l5QyIETCOIhmh6IERcBUNALllYEFdKuup3XBO"
        "CMBUngwy5447FwEu4uPUg/cbshU8PhQTDeGS2HUKWMHxD0epGUwRFuYuAWb2JwPnx4ACAB+y"
        "gQndeGLQA88jcnDLTYzGMUDvMmQIIWWb1keMyymRLSNMBA7ONuRjh2P7LV5blKN/kCwmn5mc"
        "RVt2TRWnWgAftj3Cnj4XWGMeZSfUqdRnnCiaip+OtWWfG0iA7C4sdZimXa7NW3KgR+JnQmpC"
        "MJSAxQL6AGEbgmiD2JA/rDTjyw7mAYyFn7qTuY5KVOccbcsMSdz92A0pvHEZe15kIFPMUbrj"
        "jRjJF2Cbn+NoMRGmHW90U++V778gIREszHIisRuE+TNELAtEFPpsSd1IZClYN6S8dZDr7axC"
        "QhQ5/IlueAxOhKCxzAgSKyf4u/unYjA6AB8sriZj80mbnPrAPLvlO8GZvEzs6wGRecFwCeSp"
        "I8AsaxJQ4cgUw5C6l1n4liSd+NCKsepnwOkYTcvikeCkS06Bc4obE0x25HVlKObnQz9I0yuQ"
        "2gDIlIUfC50IAACmoB3TX5j2BOZtgyQwSBY5c0TCqD4jM5+x46ngzbpVNp7ZaRjf0xuZUdWc"
        "3FaIjgGh0jfu09xYGZswJ8OGhNcjyA8qiFKI6MkmnAxbWueVG8Mt3cIVUlwh1STOucXCQu5G"
        "SpjkwYAfrx2giBBa+YQlhw9w3CKQvlEUnJAbugel7ULxM3lAwXujcua/j0ciw9S2TArdh3x2"
        "isHj3icyddnACCBexbAEqWkeP0ripDWFXmbkVUTJVN2z4y1RxBaMoWFdYv14gOZ/LL3jbU6Z"
        "zNmx3sV2gFXQMiOi3iStI1ND5q0BYJSmhCQbl+IpKUcHIaNppM7dyMkRCiZQlGQWmM10OHaT"
        "qSAVEcwKIhG76kNid+OJAxFK2lyXuVFJSiqQEx1kYjJKsAaqLPGUzioUkvtIiUkUrosIBG8A"
        "kqwYxgFFXrAZ+sV95tKl63imjW8DR/JQcNrPaM+yoCZKRkoxnkzXhbbFkdjuE2eISbdRDpWL"
        "KWQxbzWG6NtBwySC61tFp9kNnlOOZBsmlPaC7nGTcNZPqMwlyeoJyehpwPNQY4kBkVLvEPgS"
        "gufMgBgRNznvM47WRk6VASaUEfdKyeBjyx3cFmScLZGz+HHyVATVABC0TfaujPoC2XYkiDIL"
        "VWAMkQrfVT4npiPmCTsUkzA/JOyYrP++4Loi+9ok7zwhYiJPxDoCJPDUF/AGPRN011GkE8hR"
        "OE4jZt6q6VEuGF6CLNcTKWSYMnhYc2SXlpdBoDncE5phZDFLGu3bswGjECMLB3nbC+Ss59GH"
        "Ifi9mPDzxiHrRDbENrgw/5NXPNZkVH24te4c2aNrJhrXEiYD8kTHJ0+PvLoBRvyFnMWbwG1i"
        "gv39M0yg8XHmvRRF7OgRiR62nTdeSQfGUVS+xQOgmJ5C6BS5EqaxbYKc6KGqwwSokh7XGGuy"
        "oeqC3Vyk0phFJYqHflfg1s93cRmn0qbA+LjjmCWCtR+uFF6/SxAxk0KSCuX0B/h6i2QIyjDo"
        "sj0etvBaQ8h0X8w2TdKeI97PBxxiTmmFFKuJFGJM2fjSL05aOjKaMZedlhDGp5V8E5Z/1NAn"
        "FG7wlXKXcsMspji6Yw7iKO8oUhoYingQgHcwT+/rOv2hYmy8FEzNavAAIFmN0BoPBFzr1xzx"
        "4ZAUwEl0MO1d5l+B0QQ5AsrI4fkbQUSIMfdccv0LU0OpYKSPpukHeZ0AYuZUwhgIHWVDGXvS"
        "zlvBEeUvykPWQmEEkUxkwUYzja4rZMCMfTtWTTBqSccK5DJdi+PWl6y5E+fj5B/wDfOZyRnr"
        "CgbZACTVDzDVOs/0YPatJzISJuttyWaXxQp4VvUmSsiU+oRU5Rly4CsLobQD0kEqGY8zQ8gD"
        "BhBBTcYZA5EMYZQZVzKtZ82y/cpHy7FELyUFOP8ifEMXsEs9/Yx+WBSJZrFJ3HEKGQA5Mx7y"
        "zvagEnJsUrmTjFfPMrOpr58WRMLUSvqiL6a/+LIEOMAT+WWWf8VcS7P5AXY1FV4z4MDmjNib"
        "6sYOZqS20u0IuL7AUEhqgYyR8xjTxql36GrepOSRKnAXDTgTJaGQIk+1euULoaaWFylH4gEm"
        "Gkqm7R1CpgyFVxW8aQMv6wFfASrCTIiIjKblsG69FQObdMW1GXOdlHflrgQwQcpiBTHOFgXw"
        "Qvlhp2nHGojmLeG2IYQmSD5qK0VeG8aZv7znHaaBYsY+EoyAn5ipFHtHRuLmdVOx4sPfPWyG"
        "TBqXYuSM5MnO+MoBcw0JWkybmmDGtDGtvIGPsWDBc8jsJrlYrr3ymlSW6Q6Gdwqcw0CEYckX"
        "wEwhwlTYAsB468CDoHC2lPKmO7ZgxSQ5FnFQXtkDI9JhwrvyGUrwrntsiWJ/pU84BM6uTbjJ"
        "WEUKk4nGoHssfC1D+U7GdWWDkUWSuMfJOcz5MKWkFxEmnjUCL25ivTli/StyugqkmioWYYmc"
        "FYP+ErEXd5yiJUzHUuFyGsr15LTPYHQlhAABmC8EIsXiruCpmM6YxjAillFPEolgnRnY2Cdg"
        "M0f07/9/UWjgD5PRhakAAAAASUVORK5CYII="
    )},
    "notas_parche": {"click": (0.924, 0.476), "color": False, "png": (
        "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"
    )},
    "cerrar_anuncio": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
    )},
    "gamehub_jugar": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
        "YII="
    )},
    # Solo para el SEGURO: nunca se pulsa (PARTIDA RÁPIDA es online)
    "partida_rapida": {"click": (0.5, 0.5), "color": False, "png": (
        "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"
        "LJHHw5hJ747qFDqEmK3VkEagui79gLtcWWZAla23JWYwAFeh2yzNnVa7giLnpp20L6n+v/OUh+M4jWND6MQFaBJ3DUG+Ri35j9+X"
        "6Xjz8mZz+3qzPPnDA6etqELTRjqsy2GpZeV5X8aDWezWdxzO09PdZrsTG9tLmR/re93+kkilr2UcLw9fT3/8xsPd9vZ6K5G689wY"
        "cDdvUp4sqKLewNN8/vR2uPtovjUJvkcKj5FGaF1eaKlTT3dXu+WDnJceUNSSr35NfKktm9tmCllnev5++fZvKpf0unk3nHkZ0peL"
        "UJNbWezbsmbu6QlHXfq4u1xQaf982X86vvvb0rEuF0QSTqvOgcXBUUbm+sy5O4NhSJnEMOJ0oOpMMV8u83C6Wr5jIfnMpTL5Ky7s"
        "6zIY3yk1R3YHsplsnGc7NTvHR8+O72wdCWoH7GETwuy9QpkBUSLQMibMdaM+BbUjlXi+SDJFvRkwrXOUkRfc+axH3UuQ/QHONezz"
        "WTQ+CRq32AFASikmtHQpGp3ynNLaG3w9rwOrLhQdCbJcfD3TsM349IQ2yvSDZSvgH+TDO3jKcHgQhQgqRaaqTj6MNSWFIWUUZNuX"
        "ZbC0s6iEtfA5NHBMDHcQOleSuqLm6jfF3ngWhHMIr3hYyrY8oeD1N9QrgzjfarqIIs9o6UdpaGWv3Q1CxBsH2eeen2WX2vRlc9OB"
        "LM9bZeEt5bhKuJNb+YlP2eNSXjfXD7kuo+nFh3z12iYVEo3g4f6yfydt1uWnpQLSy9synqVVOe65xm3MzdFe5tbT8PX3+biXHrAz"
        "Z1yjYrrxnIbxaV9NlX+WOn0Qz6/N9c9pd61PnLAAz8O396f3v5XhfhlHLw/7q81u++oNXx7Hp1w9/l4b39qnC8LM2CaO1JZxORWe"
        "Hy7f/xg+vx3vPvB0qLHJIs+o2N9OqCfLaD/Xc6utCIL0weX0PD9JPJu6KjXzCNkjaR2Uv8pH3yRjoKin4nQppyfpQ+3sY0uwyLl7"
        "2LawiwRqm965pEsRRr8UhtrRwXIrHi8zLEug1thUWGyg9E6ndWpxRT10AMXM4DdidZi7eCtfj8BYR/BUEDOvvJBtjiPuTK65c/3E"
        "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"
        "AElFTkSuQmCC"
    )},
}

DESCRIPCIONES = {
    "partida_person": "Menú principal: «PARTIDA PERSON.»",
    "crear_sala": "Lista de salas: botón «CREAR» de arriba",
    "ultimo_en_pie": "Elegir modo: «ÚLTIMO EN PIE»",
    "modo_clasico": "Elegir reglas: «Modo Clásico»",
    "ninguno": "Lista de mapas: botón «NINGUNO»",
    "mapa_caiman": "Lista de mapas: mapa Valle Caimán (el del cocodrilo)",
    "crear_confirmar": "Lista de mapas: botón «CREAR» de abajo",
    "empezar": "Lobby: botón «EMPEZAR»",
    "lobby_modo": "Lobby: texto «Último en pie Clás. - Valle Caimán»",
    "candado_privado": "Lobby: candado en estado PRIVADO (a la derecha, naranja)",
    "aplicar": "Anuncio del código de la sala: botón «Aplicar»",
    "equipo_rojo": "Lobby: barra ROJO (con su botón de añadir bot)",
    "equipo_azul": "Lobby: barra AZUL (con su botón de añadir bot)",
    "ia_dificil": "Menú del bot: «IA difícil»",
    "ia_facil": "Menú del bot: «IA fácil»",
    "continuar": "Tras la partida (¡SUBES DE NIVEL!…): botón «CONTINUAR»",
    "vale": "Aviso «Se te ha expulsado por inactividad»: botón «VALE»",
    "recompensas": "Tras la partida: título «RECOMPENSAS DE PARTIDA» (para leer la XP)",
    "contrasena_actual": "Ventana «CONTRASEÑA ACTUAL» (sala ya privada): se cierra con la X",
    "notas_parche": "Ventana «NOTAS DEL PARCHE» al abrir el juego: se cierra con la X",
    "cerrar_anuncio": "Anuncio del juego (p. ej. «NUEVO ATUENDO»): botón «CERRAR»",
    "gamehub_jugar": "GameHub al abrir el juego («Error de sincronización»): «Jugar de todos modos»",
    "todo_listo": "Elección de personaje: botón «TODO LISTO»",
    "partida_rapida": "SEGURO (nunca se pulsa): menú principal «PARTIDA RÁPIDA»",
    "busqueda_online": "SEGURO (opcional): pantalla de búsqueda de partida online",
}


@dataclass
class Plantilla:
    nombre: str
    imagen: "np.ndarray"          # BGR
    click: Tuple[float, float]    # punto de click relativo (0-1) dentro de la imagen
    color: bool                   # comparar en color (barras de equipos, mapas)

    @property
    def gris(self) -> "np.ndarray":
        return cv2.cvtColor(self.imagen, cv2.COLOR_BGR2GRAY)


class Biblioteca:
    """Las imágenes calibradas por el usuario reemplazan a las incluidas."""

    def __init__(self) -> None:
        self._cache: Dict[str, Plantilla] = {}

    def existe(self, nombre: str) -> bool:
        return nombre in PLANTILLAS_INCLUIDAS or (PLANTILLAS_USUARIO / f"{nombre}.png").exists()

    def obtener(self, nombre: str) -> Plantilla:
        if nombre in self._cache:
            return self._cache[nombre]
        png_usuario = PLANTILLAS_USUARIO / f"{nombre}.png"
        if png_usuario.exists():
            imagen = cv2.imread(str(png_usuario), cv2.IMREAD_COLOR)
            meta = json.loads((PLANTILLAS_USUARIO / f"{nombre}.json").read_text("utf-8"))
        elif nombre in PLANTILLAS_INCLUIDAS:
            meta = PLANTILLAS_INCLUIDAS[nombre]
            datos = np.frombuffer(base64.b64decode(meta["png"]), np.uint8)
            imagen = cv2.imdecode(datos, cv2.IMREAD_COLOR)
        else:
            raise KeyError(nombre)
        p = Plantilla(nombre, imagen, tuple(meta.get("click", (0.5, 0.5))), bool(meta.get("color")))
        self._cache[nombre] = p
        return p

    def guardar(self, nombre: str, imagen_bgr: "np.ndarray", click: Tuple[float, float],
                color: bool, escala_pantalla: float) -> None:
        """Guarda normalizada a la escala de referencia (1920 px)."""
        PLANTILLAS_USUARIO.mkdir(parents=True, exist_ok=True)
        f = 1.0 / escala_pantalla
        normal = cv2.resize(imagen_bgr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(PLANTILLAS_USUARIO / f"{nombre}.png"), normal)
        (PLANTILLAS_USUARIO / f"{nombre}.json").write_text(
            json.dumps({"click": list(click), "color": color}), "utf-8")
        self._cache.pop(nombre, None)


# ------------------------------- DETECCIÓN -----------------------------------
@dataclass(frozen=True)
class Captura:
    imagen: "np.ndarray"   # BGR, en píxeles reales
    escala_coords: float   # píxeles de captura por unidad de coordenada del sistema
    origen_x: float        # coordenada del sistema de la esquina superior izquierda
    origen_y: float

    def a_coordenadas(self, px: float, py: float) -> Tuple[int, int]:
        return (round(px / self.escala_coords + self.origen_x),
                round(py / self.escala_coords + self.origen_y))


@dataclass(frozen=True)
class Coincidencia:
    x: float
    y: float
    ancho: float
    alto: float
    similitud: float

    def punto(self, fx: float, fy: float) -> Tuple[float, float]:
        return self.x + self.ancho * fx, self.y + self.alto * fy


# Imágenes que se parecen a otra en otro estado necesitan un umbral más estricto
# (el candado abierto se parece un 84 % al cerrado).
UMBRAL_POR_PLANTILLA = {"candado_privado": 0.92,
                        # ventanas emergentes: reales 0,97-1,00; lo más parecido visto 0,76
                        "contrasena_actual": 0.9, "notas_parche": 0.9, "cerrar_anuncio": 0.9}


class Detector:
    """Busca plantillas en la pantalla. La escala de la interfaz se calcula a
    partir de la resolución y, una vez encontrada, se reutiliza para todo."""

    ANCHO_TRABAJO = 1280  # se analiza la pantalla reducida a este ancho (rapidez)
    MARGEN = 0.05         # ventaja mínima sobre otra posición para hacer click

    def __init__(self, umbral: float) -> None:
        self.umbral = umbral
        self.escala_buena: Optional[float] = None

    def _escalas(self, ancho: int, alto: int) -> List[float]:
        base = [ancho / ANCHO_REFERENCIA, alto / 1080]
        candidatas = []
        if self.escala_buena:
            candidatas.append(self.escala_buena)
        for b in base:
            candidatas += [b, b * 0.93, b * 1.07]
        candidatas += [0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.25, 1.4, 1.6, 1.8, 2.0]
        vistas, unicas = set(), []
        for c in candidatas:
            clave = round(c, 2)
            if clave not in vistas:
                vistas.add(clave)
                unicas.append(c)
        return unicas

    def buscar(self, plantilla: Plantilla, captura: Captura,
               umbral: Optional[float] = None, rapido: bool = False) -> Optional[Coincidencia]:
        """rapido=True: con una escala ya conocida, solo prueba esa y sus vecinas
        (para mirar varias pantallas por segundo durante la partida)."""
        if umbral is None:
            umbral = UMBRAL_POR_PLANTILLA.get(plantilla.nombre, self.umbral)
        pantalla = captura.imagen
        alto_p, ancho_p = pantalla.shape[:2]
        reduccion = min(1.0, self.ANCHO_TRABAJO / ancho_p)
        trabajo = cv2.resize(pantalla, None, fx=reduccion, fy=reduccion, interpolation=cv2.INTER_AREA)
        tpl = plantilla.imagen
        if not plantilla.color:
            trabajo = cv2.cvtColor(trabajo, cv2.COLOR_BGR2GRAY)
            tpl = plantilla.gris

        # Se evalúan TODAS las escalas y gana la de mayor similitud (antes ganaba
        # la primera que superaba el umbral: «PARTIDA RÁPIDA» se parece un 79-82 %
        # a «PARTIDA PERSON.»). Con una escala ya conocida se prueban primero ella
        # y sus vecinas; solo si no alcanzan el umbral se recorre la lista entera.
        todas = self._escalas(ancho_p, alto_p)
        grupos = [todas]
        if self.escala_buena:
            b = self.escala_buena
            grupos = [[b, b * 0.97, b * 1.03]] + ([] if rapido else [todas])
        for escalas in grupos:
            res = [m for m in (self._comparar(trabajo, tpl, e, reduccion) for e in escalas) if m]
            if not res:
                continue
            mejor = max(res, key=lambda m: m[0])
            similitud, escala, (x, y), (w, h), rival = mejor
            if similitud < umbral:
                continue
            # Otra posición casi igual de parecida (en esa escala o en otra): no se adivina.
            for s, _e, (ox, oy), _t, _r in res:
                if abs(ox - x) > w / 2 or abs(oy - y) > h / 2:
                    rival = max(rival, s)
            if rival >= umbral and similitud - rival < self.MARGEN:
                logging.getLogger("macro").warning(
                    "«%s» ambiguo: %.3f frente a %.3f en otra posición; no hago click",
                    plantilla.nombre, similitud, rival)
                return None
            self.escala_buena = escala
            return Coincidencia(x / reduccion, y / reduccion, w / reduccion, h / reduccion,
                                float(similitud))
        return None

    @staticmethod
    def _comparar(trabajo, tpl, escala: float, reduccion: float):
        """(similitud, escala, (x, y), (w, h), similitud de la 2ª mejor posición) o None."""
        f = escala * reduccion
        t = cv2.resize(tpl, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        h, w = t.shape[:2]
        if h < 10 or w < 10 or h > trabajo.shape[0] or w > trabajo.shape[1]:
            return None
        r = cv2.matchTemplate(trabajo, t, cv2.TM_CCOEFF_NORMED)
        _, similitud, _, (x, y) = cv2.minMaxLoc(r)
        cv2.rectangle(r, (x - w // 2, y - h // 2), (x + w // 2, y + h // 2), -1.0, -1)
        segunda = cv2.minMaxLoc(r)[1]
        return float(similitud), escala, (x, y), (w, h), float(segunda)


# =============================================================================
# 5. TECLADO, MOUSE, PANTALLA Y ATAJOS POR SISTEMA
# =============================================================================
TECLAS = ("A", "D", "ESPACIO")
ATAJOS = ("PAUSA", "SALIR")  # F8, F10


class PlataformaBase:
    """mss (captura) debe usarse en el hilo que lo creó: se guarda uno por hilo."""
    _monitor_indice = 1

    def _mss(self):
        import mss
        local = self.__dict__.setdefault("_hilos", threading.local())
        if not hasattr(local, "sct"):
            local.sct = mss.mss()
        return local.sct

    def _monitor(self) -> dict:
        monitores = self._mss().monitors
        return monitores[min(self._monitor_indice, len(monitores) - 1)]

    def _capturar_mss(self) -> Tuple["np.ndarray", dict]:
        mon = self._monitor()
        img = np.asarray(self._mss().grab(mon))[:, :, :3]
        return np.ascontiguousarray(img), mon

    def presionar(self, tecla: str) -> None: raise NotImplementedError
    def soltar(self, tecla: str) -> None: raise NotImplementedError
    def click(self, x: int, y: int) -> None: raise NotImplementedError
    def capturar(self) -> Captura: raise NotImplementedError

    # --- «Compartir el ordenador» ---------------------------------------------
    # El sistema no distingue las teclas/clics de la macro de los tuyos (probado en
    # macOS: un evento sintético también reinicia el contador de inactividad). Por
    # eso la macro apunta cuándo envía ella algo: cualquier otra entrada es tuya.
    _propio = -1e9      # time.monotonic() del último evento enviado por la macro
    _ultima_real = -1e9

    def _marcar_propio(self) -> None:
        self._propio = time.monotonic()

    def _segundos_sin_entrada(self) -> Optional[float]:
        """Segundos desde la última entrada (de quien sea). None = no se puede saber."""
        return None

    def ultima_actividad_real(self) -> Optional[float]:
        """time.monotonic() de la última vez que TÚ tocaste el ratón o el teclado."""
        inactivo = self._segundos_sin_entrada()
        if inactivo is None:
            return None
        ultima = time.monotonic() - inactivo
        if ultima > self._propio + 0.3:  # no la provocó la macro
            self._ultima_real = max(self._ultima_real, ultima)
        return self._ultima_real

    def atender_lanzador(self, bib: "Biblioteca") -> bool:
        """Avisos del lanzador antes de que se abra el juego (solo GameHub en Mac)."""
        return False
    def atajo(self, nombre: str) -> bool: raise NotImplementedError

    def pulsar(self, tecla: str) -> None:
        """Presionar y soltar (un toque)."""
        self.presionar(tecla)
        time.sleep(0.08)
        self.soltar(tecla)

    def juego_delante(self) -> bool:
        """¿Recibe el juego el teclado? (solo se comprueba en Mac)"""
        return True

    def enfocar_juego(self) -> bool:
        """Trae el juego al frente si no lo está. Devuelve si quedó delante."""
        return True

    def juego_abierto(self) -> bool:
        """¿Sigue abierto el juego? (solo se comprueba en Mac)"""
        return True

    def sonido(self, veces: int = 1) -> None:
        for _ in range(veces):
            print("\a", end="", flush=True)
            time.sleep(0.15)


# ---------------------------------- WINDOWS ----------------------------------
class PlataformaWindows(PlataformaBase):
    SCAN = {"A": 0x1E, "D": 0x20, "ESPACIO": 0x39}  # scancodes: los juegos ignoran teclas virtuales
    VK_ATAJO = {"PAUSA": 0x77, "SALIR": 0x79}

    def __init__(self, monitor: int) -> None:
        import ctypes
        from ctypes import wintypes
        import winsound
        self._ct, self._winsound = ctypes, winsound
        self._u32 = ctypes.windll.user32
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # coordenadas reales con escala 125 %, 150 %…
        except (AttributeError, OSError):
            self._u32.SetProcessDPIAware()

        ULONG_PTR = ctypes.c_size_t

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

        class _U(ctypes.Union):
            _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", _U)]

        self._INPUT, self._KI, self._MI = INPUT, KEYBDINPUT, MOUSEINPUT
        self._monitor_indice = monitor

    def _segundos_sin_entrada(self) -> Optional[float]:
        class LASTINPUTINFO(self._ct.Structure):
            _fields_ = [("cbSize", self._ct.c_uint), ("dwTime", self._ct.c_uint)]
        info = LASTINPUTINFO(self._ct.sizeof(LASTINPUTINFO), 0)
        if not self._u32.GetLastInputInfo(self._ct.byref(info)):
            return None
        ahora = self._ct.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((ahora - info.dwTime) & 0xFFFFFFFF) / 1000.0

    def _enviar(self, entrada) -> None:
        self._marcar_propio()
        if self._u32.SendInput(1, self._ct.byref(entrada), self._ct.sizeof(entrada)) != 1:
            raise RuntimeError("Windows bloqueó la entrada simulada. Ejecuta la macro como administrador.")

    def _tecla(self, tecla: str, arriba: bool) -> None:
        e = self._INPUT(type=1)
        e.u.ki = self._KI(0, self.SCAN[tecla], 0x0008 | (0x0002 if arriba else 0), 0, 0)
        self._enviar(e)

    def presionar(self, tecla: str) -> None: self._tecla(tecla, False)
    def soltar(self, tecla: str) -> None: self._tecla(tecla, True)

    def click(self, x: int, y: int) -> None:
        from ctypes import wintypes
        antes = wintypes.POINT()
        guardado = bool(self._u32.GetCursorPos(self._ct.byref(antes)))
        self._marcar_propio()
        self._u32.SetCursorPos(x, y)
        time.sleep(0.06)
        for flag in (0x0002, 0x0004):  # botón izquierdo abajo / arriba
            e = self._INPUT(type=0)
            e.u.mi = self._MI(0, 0, 0, flag, 0, 0)
            self._enviar(e)
            time.sleep(0.04)
        if guardado:  # el puntero vuelve a donde lo dejaste
            time.sleep(0.15)
            self._marcar_propio()
            self._u32.SetCursorPos(antes.x, antes.y)

    def capturar(self) -> Captura:
        img, mon = self._capturar_mss()
        return Captura(img, 1.0, mon["left"], mon["top"])

    def atajo(self, nombre: str) -> bool:
        return bool(self._u32.GetAsyncKeyState(self.VK_ATAJO[nombre]) & 0x8000)

    def sonido(self, veces: int = 1) -> None:
        for _ in range(veces):
            self._winsound.Beep(1000, 120)
            time.sleep(0.05)


# ------------------------------------ MAC ------------------------------------
class PlataformaMac(PlataformaBase):
    TECLA = {"A": 0, "D": 2, "ESPACIO": 49}  # códigos virtuales de macOS
    ATAJO = {"PAUSA": 100, "SALIR": 109}  # F8, F10

    @staticmethod
    def _es_juego(nombre: Optional[str]) -> bool:
        return "partyanimals" in (nombre or "").lower().replace(" ", "")

    def _es_ventana_juego(self, v: dict) -> bool:
        # CrossOver: dueño «PartyAnimals.exe». GameHub: dueño «wine», ventana «Party Animals»
        # (el nombre de la ventana solo se ve con el permiso de Grabación de pantalla).
        # Solo de Wine: una carpeta abierta en el Finder también puede llamarse «Party Animals».
        dueno = v.get("kCGWindowOwnerName") or ""
        return self._es_juego(dueno) or (dueno.lower().startswith("wine")
                                         and self._es_juego(v.get("kCGWindowName")))

    def __init__(self, monitor: int) -> None:
        import Quartz
        self.Q = Quartz
        self._monitor_indice = monitor
        self._fuente = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
        self._pantalla_sck = None

    def _tecla(self, tecla: str, abajo: bool) -> None:
        ev = self.Q.CGEventCreateKeyboardEvent(self._fuente, self.TECLA[tecla], abajo)
        self._marcar_propio()
        self.Q.CGEventPost(self.Q.kCGHIDEventTap, ev)

    def _segundos_sin_entrada(self) -> Optional[float]:
        return float(self.Q.CGEventSourceSecondsSinceLastEventType(
            self.Q.kCGEventSourceStateHIDSystemState, self.Q.kCGAnyInputEventType))

    def presionar(self, tecla: str) -> None: self._tecla(tecla, True)
    def soltar(self, tecla: str) -> None: self._tecla(tecla, False)

    def click(self, x: int, y: int) -> None:
        Q = self.Q
        antes = Q.CGEventGetLocation(Q.CGEventCreate(None))
        self._marcar_propio()
        mover = Q.CGEventCreateMouseEvent(self._fuente, Q.kCGEventMouseMoved, (x, y), Q.kCGMouseButtonLeft)
        Q.CGEventPost(Q.kCGHIDEventTap, mover)
        time.sleep(0.12)  # que el juego registre el cursor encima antes de pulsar
        for tipo in (Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp):
            ev = Q.CGEventCreateMouseEvent(self._fuente, tipo, (x, y), Q.kCGMouseButtonLeft)
            Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventClickState, 1)
            self._marcar_propio()
            Q.CGEventPost(Q.kCGHIDEventTap, ev)
            time.sleep(0.08)
        # El puntero vuelve a donde lo dejaste (sin generar un evento de movimiento)
        time.sleep(0.15)
        self._marcar_propio()
        Q.CGWarpMouseCursorPosition(antes)
        Q.CGAssociateMouseAndMouseCursorPosition(True)

    def juego_delante(self) -> bool:
        """¿Se ve la ventana del juego por delante de las demás apps? Dato en vivo
        de Quartz (NSWorkspace se queda desactualizado en un hilo sin bucle de
        eventos). En pantalla completa Wine pone el juego en una capa > 0 (26)."""
        Q = self.Q
        sesion = Q.CGSessionCopyCurrentDictionary() or {}
        if sesion.get("CGSSessionScreenIsLocked"):
            return False
        ventanas = Q.CGWindowListCopyWindowInfo(
            Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, Q.kCGNullWindowID) or []
        for v in ventanas:  # de delante hacia atrás
            caja = v.get("kCGWindowBounds") or {}
            if caja.get("Width", 0) < 200 or caja.get("Height", 0) < 200 or not v.get("kCGWindowAlpha", 1):
                continue
            if self._es_ventana_juego(v):
                return True
            if v.get("kCGWindowLayer", 1) == 0:
                return False  # otra app normal tapa el juego
        return False

    def juego_abierto(self) -> bool:
        return self._pid_juego() is not None

    def _pid_juego(self) -> Optional[int]:
        ventanas = self.Q.CGWindowListCopyWindowInfo(self.Q.kCGWindowListOptionAll, self.Q.kCGNullWindowID) or []
        return next((int(v["kCGWindowOwnerPID"]) for v in ventanas if self._es_ventana_juego(v)), None)

    def _ventanas_juego(self) -> List[int]:
        """Números de las ventanas grandes del juego que están en pantalla."""
        Q = self.Q
        ventanas = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly, Q.kCGNullWindowID) or []
        return sorted(int(v["kCGWindowNumber"]) for v in ventanas if self._es_ventana_juego(v)
                      and (v.get("kCGWindowBounds") or {}).get("Width", 0) >= 200)

    def enfocar_juego(self) -> bool:
        if self.juego_delante():
            return True
        from AppKit import NSRunningApplication
        pid = self._pid_juego()
        app = pid and NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if not app:
            return False
        # Probado: macOS ignora activateWithOptions_ desde un proceso en segundo
        # plano; System Events sí lo trae (usa el permiso de Accesibilidad).
        app.activateWithOptions_(0)
        orden = ('tell application "System Events" to set frontmost of '
                 f'(first process whose unix id is {pid}) to true')
        for intento in range(2):
            for _ in range(15):
                time.sleep(0.1)
                if self.juego_delante():
                    time.sleep(0.5)  # el juego tarda un momento en aceptar clicks
                    return True
            if intento == 0:
                subprocess.run(["osascript", "-e", orden], capture_output=True, timeout=10)
        return False

    def capturar(self) -> Captura:
        """Solo se ve la ventana del juego: el resto de la pantalla sale en negro. Así
        nunca se analiza ni se guarda nada de otras apps (Safari, Discord…), aunque
        estén por encima o esté abierto Mission Control."""
        mon = self._monitor()
        try:
            img = self._capturar_sck(mon)
        except Exception:  # noqa: BLE001 — macOS antiguo o fallo puntual: método clásico
            self._pantalla_sck = None
            img, mon = self._capturar_mss()
            if not self.juego_delante():  # la vía clásica ve toda la pantalla: solo con el juego delante
                img = np.zeros_like(img)
        escala = img.shape[1] / mon["width"]  # Retina: 2 píxeles por punto
        return Captura(img, escala, mon["left"], mon["top"])

    @staticmethod
    def _esperar_sck(llamar) -> tuple:
        listo, res = threading.Event(), []

        def fin(*r) -> None:  # debe devolver None: si no, pyobjc cierra el programa
            res.extend(r)
            listo.set()
        llamar(fin)
        if not listo.wait(5):
            raise TimeoutError("ScreenCaptureKit no responde")
        return tuple(res)

    def atender_lanzador(self, bib: "Biblioteca") -> bool:
        """Con el juego aún cerrado, GameHub a veces avisa «Error de sincronización» (no
        pudo comprobar la nube) y espera a que pulses «Jugar de todos modos»: se pulsa."""
        if self.juego_abierto() or not bib.existe("gamehub_jugar"):
            return False
        Q = self.Q
        ventanas = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly, Q.kCGNullWindowID) or []
        gamehub = sorted(int(v["kCGWindowNumber"]) for v in ventanas
                         if (v.get("kCGWindowOwnerName") or "").lower() == "gamehub"
                         and (v.get("kCGWindowBounds") or {}).get("Width", 0) >= 200)
        if not gamehub:
            return False
        mon = self._monitor()
        img = self._capturar_sck(mon, gamehub)
        captura = Captura(img, img.shape[1] / mon["width"], mon["left"], mon["top"])
        plantilla = bib.obtener("gamehub_jugar")
        c = Detector(0.85).buscar(plantilla, captura)
        if not c:
            return False
        decir("  GameHub: «Error de sincronización» → Jugar de todos modos")
        subprocess.run(["osascript", "-e", 'tell application "GameHub" to activate'],
                       capture_output=True, timeout=10)
        time.sleep(0.8)
        self.click(*captura.a_coordenadas(*c.punto(*plantilla.click)))
        return True

    def _capturar_sck(self, mon: dict, solo: Optional[List[int]] = None) -> "np.ndarray":
        """Captura con ScreenCaptureKit. La vía clásica (CGWindowListCreateImage, la de
        mss) hace que macOS 15+ saque una y otra vez el aviso «Python quiere acceder
        directamente a tu pantalla»; esta no."""
        import ScreenCaptureKit as S
        Q = self.Q
        juego = solo if solo is not None else self._ventanas_juego()
        if self._pantalla_sck is None or self._pantalla_sck[3] != juego:
            contenido, error = self._esperar_sck(lambda fin: S.SCShareableContent.
                getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(False, True, fin))
            if contenido is None:
                raise RuntimeError(error)
            pantallas = list(contenido.displays())
            pantalla = next((d for d in pantallas if (d.frame().origin.x, d.frame().origin.y)
                             == (mon["left"], mon["top"])), pantallas[0])
            # Filtro que INCLUYE solo las ventanas del juego (sin juego: imagen negra)
            ventanas = [v for v in contenido.windows() if int(v.windowID()) in juego]
            filtro = S.SCContentFilter.alloc().initWithDisplay_includingWindows_(pantalla, ventanas)
            # Se captura a resolución nativa y se reduce a puntos con INTER_AREA: así sale
            # igual que la imagen de mss (pedirla ya en puntos difumina distinto los bordes).
            modo = Q.CGDisplayCopyDisplayMode(pantalla.displayID())
            ajustes = S.SCStreamConfiguration.alloc().init()
            ajustes.setWidth_(Q.CGDisplayModeGetPixelWidth(modo) if modo else pantalla.width())
            ajustes.setHeight_(Q.CGDisplayModeGetPixelHeight(modo) if modo else pantalla.height())
            ajustes.setShowsCursor_(False)
            self._pantalla_sck = (filtro, ajustes, (pantalla.width(), pantalla.height()), juego)
        filtro, ajustes, tamano, _ = self._pantalla_sck
        imagen, error = self._esperar_sck(lambda fin: S.SCScreenshotManager.
            captureImageWithFilter_configuration_completionHandler_(filtro, ajustes, fin))
        if imagen is None:
            raise RuntimeError(error)
        ancho, alto = Q.CGImageGetWidth(imagen), Q.CGImageGetHeight(imagen)
        fila = Q.CGImageGetBytesPerRow(imagen)
        datos = Q.CGDataProviderCopyData(Q.CGImageGetDataProvider(imagen))
        img = np.frombuffer(datos, np.uint8)[:alto * fila].reshape(alto, fila // 4, 4)[:, :ancho, :3]
        if (ancho, alto) != tamano:
            return cv2.resize(img, tamano, interpolation=cv2.INTER_AREA)
        return np.ascontiguousarray(img)

    def atajo(self, nombre: str) -> bool:
        return bool(self.Q.CGEventSourceKeyState(self.Q.kCGEventSourceStateHIDSystemState,
                                                 self.ATAJO[nombre]))

    def sonido(self, veces: int = 1) -> None:
        for _ in range(veces):
            subprocess.run(["afplay", "/System/Library/Sounds/Tink.aiff"], check=False)


# ----------------------------------- LINUX -----------------------------------
class PlataformaLinux(PlataformaBase):
    """Teclado y botones: dispositivo virtual uinput (funciona en X11 y Wayland).
    Mover el mouse: xdotool (X11), hyprctl (Hyprland) o swaymsg (Sway).
    Captura: mss (X11) o grim (Hyprland/Sway)."""

    def __init__(self, monitor: int) -> None:
        import evdev
        from evdev import ecodes as e
        self.ev, self.e = evdev, e
        self.sesion = sesion_linux()
        self.TECLA = {"A": e.KEY_A, "D": e.KEY_D, "ESPACIO": e.KEY_SPACE}
        self.ATAJO = {"PAUSA": e.KEY_F8, "SALIR": e.KEY_F10}
        self._teclado = evdev.UInput({e.EV_KEY: [e.KEY_A, e.KEY_D, e.KEY_SPACE]}, name="moonly-animals-kbd")
        self._raton = evdev.UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT], e.EV_REL: [e.REL_X, e.REL_Y]},
                                   name="moonly-animals-mouse")
        self._teclados_reales = [
            d for d in (evdev.InputDevice(p) for p in evdev.list_devices())
            if "moonly-animals" not in d.name
            and e.KEY_F8 in d.capabilities().get(e.EV_KEY, [])
        ]
        self._monitor_indice = monitor
        time.sleep(0.5)  # el sistema tarda un momento en reconocer los dispositivos virtuales

    def _emitir(self, dispositivo, codigo: int, valor: int) -> None:
        self._marcar_propio()
        dispositivo.write(self.e.EV_KEY, codigo, valor)
        dispositivo.syn()

    def _segundos_sin_entrada(self) -> Optional[float]:
        """Aquí sí se distingue: solo se leen teclados y ratones físicos."""
        if not hasattr(self, "_reales"):
            self._reales = []
            for ruta in self.ev.list_devices():
                with contextlib.suppress(OSError):
                    d = self.ev.InputDevice(ruta)
                    caps = d.capabilities()
                    if "moonly-animals" not in d.name and (self.e.EV_REL in caps or self.e.EV_KEY in caps):
                        self._reales.append(d)
            self._ultima_fisica = -1e9
        for d in self._reales:
            with contextlib.suppress(OSError, BlockingIOError):
                while d.read_one() is not None:
                    self._ultima_fisica = time.monotonic()
        return time.monotonic() - self._ultima_fisica

    def ultima_actividad_real(self) -> Optional[float]:
        inactivo = self._segundos_sin_entrada()
        return None if inactivo is None else time.monotonic() - inactivo

    def presionar(self, tecla: str) -> None: self._emitir(self._teclado, self.TECLA[tecla], 1)
    def soltar(self, tecla: str) -> None: self._emitir(self._teclado, self.TECLA[tecla], 0)

    def click(self, x: int, y: int) -> None:
        if self.sesion == "x11":
            subprocess.run(["xdotool", "mousemove", str(x), str(y)], check=True)
        elif self.sesion == "hyprland":
            subprocess.run(["hyprctl", "dispatch", "movecursor", str(x), str(y)],
                           check=True, stdout=subprocess.DEVNULL)
        else:
            subprocess.run(["swaymsg", "seat", "-", "cursor", "set", str(x), str(y)],
                           check=True, stdout=subprocess.DEVNULL)
        time.sleep(0.06)
        self._emitir(self._raton, self.e.BTN_LEFT, 1)
        time.sleep(0.04)
        self._emitir(self._raton, self.e.BTN_LEFT, 0)

    def _geometria_wayland(self) -> Tuple[float, float, float]:
        if self.sesion == "hyprland":
            mons = json.loads(subprocess.run(["hyprctl", "monitors", "-j"], capture_output=True,
                                             check=True).stdout)
            return (min(m["x"] for m in mons), min(m["y"] for m in mons),
                    max(float(m["scale"]) for m in mons))
        outs = [o for o in json.loads(subprocess.run(["swaymsg", "-t", "get_outputs"],
                capture_output=True, check=True).stdout) if o.get("active")]
        return (min(o["rect"]["x"] for o in outs), min(o["rect"]["y"] for o in outs),
                max(float(o.get("scale", 1)) for o in outs))

    def capturar(self) -> Captura:
        if self.sesion == "x11":
            img, mon = self._capturar_mss()
            return Captura(img, 1.0, mon["left"], mon["top"])
        datos = subprocess.run(["grim", "-t", "ppm", "-"], capture_output=True, check=True).stdout
        img = cv2.imdecode(np.frombuffer(datos, np.uint8), cv2.IMREAD_COLOR)
        ox, oy, escala = self._geometria_wayland()
        return Captura(img, escala, ox, oy)

    def atajo(self, nombre: str) -> bool:
        codigo = self.ATAJO[nombre]
        for d in self._teclados_reales:
            try:
                if codigo in d.active_keys():
                    return True
            except OSError:
                pass
        return False

    def sonido(self, veces: int = 1) -> None:
        if existe("notify-send"):
            subprocess.run(["notify-send", "-a", "Moonly Animals", "Moonly Animals",
                            "Pausada" if veces == 2 else "Activa"], check=False)
        super().sonido(veces)


def crear_plataforma() -> PlataformaBase:
    clase = {"windows": PlataformaWindows, "mac": PlataformaMac, "linux": PlataformaLinux}[SISTEMA]
    return clase(CONFIG["monitor"])


# =============================================================================
# 6. CONTROL: ATAJOS F8 / F10 Y ESPERAS INTERRUMPIBLES
# =============================================================================
class Detenido(Exception):
    """El usuario pulsó F10."""


class Control:
    def __init__(self, plataforma: PlataformaBase, reloj: Callable[[], float] = time.monotonic,
                 dormir: Callable[[float], None] = time.sleep) -> None:
        self.p = plataforma
        self.reloj, self._dormir = reloj, dormir
        self.pausado = False
        self._f8_antes = False
        self._alternar_pausa = threading.Event()  # el botón PAUSAR de la ventana
        self.al_pausar: List[Callable[[], None]] = []
        self.al_reanudar: List[Callable[[], None]] = []
        # «Compartir el ordenador»: lo que toques en los primeros segundos (pulsar
        # INICIAR, por ejemplo) no cuenta como «lo estás usando».
        self.compartir = bool(leer_ajustes().get("compartir", True))
        self._gracia = time.monotonic() + 4

    def pedir_pausa(self) -> None:
        """Seguro desde cualquier hilo: la pausa se aplica en el hilo de la macro."""
        self._alternar_pausa.set()

    def _leer_atajos(self) -> None:
        if DETENER.is_set() or self.p.atajo("SALIR"):
            DETENER.set()
            raise Detenido()
        f8 = self.p.atajo("PAUSA")
        boton = self._alternar_pausa.is_set()
        if (f8 and not self._f8_antes) or boton:  # un toque = un cambio
            self._alternar_pausa.clear()
            self.pausado = not self.pausado
            if self.pausado:
                for f in self.al_pausar:
                    f()
                decir("II  Pausada (F8 para seguir, F10 para salir)")
                estado("Pausada", "F8 o PAUSAR para seguir")
                self.p.sonido(2)
            else:
                decir("▶  Reanudada")
                estado("Reanudada", "")
                self.p.sonido(1)
                for f in self.al_reanudar:
                    f()
        if f8 and not self._f8_antes:
            self._gracia = time.monotonic() + 2  # pulsar F8 no es «usar el ordenador»
        self._f8_antes = f8

    def _usando_ordenador(self) -> bool:
        if not self.compartir:
            return False
        ultima = self.p.ultima_actividad_real()
        return ultima is not None and ultima > self._gracia and time.monotonic() - ultima < 0.8

    def _ceder(self) -> None:
        """Estás usando el ratón o el teclado: la macro suelta todo y espera."""
        espera = CONFIG["segundos_para_seguir"]
        for f in self.al_pausar:
            f()
        decir(f"⏸ Estás usando el ordenador: sigo cuando lo dejes {espera:.0f} s")
        estado("Esperando", f"Estás usando el ordenador. Sigo cuando no toques el ratón ni el "
                            f"teclado durante {espera:.0f} s")
        while True:
            self._leer_atajos()
            if not self.pausado:
                ultima = self.p.ultima_actividad_real() or -1e9
                if time.monotonic() - ultima >= espera:
                    break
            self._dormir(0.2)
        self._gracia = time.monotonic() + 1
        decir("▶  Sigo: ya no estás usando el ordenador")
        estado("Reanudada", "")
        for f in self.al_reanudar:
            f()

    def revisar(self) -> None:
        """Llamar a menudo. Lanza Detenido con F10, se queda quieto en pausa y se
        aparta mientras usas el ordenador («Compartir el ordenador»)."""
        self._leer_atajos()
        while self.pausado:
            self._dormir(0.05)
            self._leer_atajos()
        if self._usando_ordenador():
            self._ceder()

    def esperar(self, segundos: float) -> None:
        fin = self.reloj() + segundos
        while True:
            self.revisar()
            restante = fin - self.reloj()
            if restante <= 0:
                return
            self._dormir(min(0.03, restante))


# =============================================================================
# 7. CALIBRACIÓN: CAPTURAR UNA IMAGEN SELECCIONÁNDOLA CON EL MOUSE (tkinter)
# =============================================================================
Seleccion = Optional[Tuple["np.ndarray", Tuple[float, float]]]
# En la app, la macro corre en otro hilo y la ventana de selección debe abrirse
# en el hilo principal: la app registra aquí cómo pedírsela.
_SELECTOR_UI: Optional[Callable[[Captura, str], Seleccion]] = None


def seleccionar_tk(raiz, captura: Captura, titulo: str) -> Seleccion:
    """Ventana con la captura: arrastra un recuadro sobre el botón y, si
    quieres, haz click dentro para marcar dónde pulsar. Hilo principal."""
    import tkinter as tk
    img = captura.imagen
    alto, ancho = img.shape[:2]
    f = min(1.0, raiz.winfo_screenwidth() * 0.85 / ancho, raiz.winfo_screenheight() * 0.72 / alto)
    pequena = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    descriptor, ruta = tempfile.mkstemp(suffix=".ppm")  # PPM: lo lee cualquier versión de Tk
    os.close(descriptor)
    cv2.imwrite(ruta, pequena)
    foto = tk.PhotoImage(file=ruta)
    os.remove(ruta)

    resultado: Dict[str, object] = {}
    caja: List[float] = []                # x0, y0, x1, y1 en la imagen reducida
    punto: List[float] = []               # x, y en la imagen reducida
    arrastre: Dict[str, float] = {}

    win = tk.Toplevel(raiz)
    win.title("Selecciona: " + titulo)
    win.configure(bg="#2B2420")
    win.attributes("-topmost", True)
    tk.Label(win, text=f"Selecciona: {titulo}", bg="#2B2420", fg="#FFD98A",
             font=(FUENTE, 14, "bold")).pack(pady=(10, 2))
    tk.Label(win, text="1) Arrastra un recuadro sobre el botón   ·   2) (Opcional) click dentro "
                       "para marcar dónde pulsar   ·   3) Guardar", bg="#2B2420", fg="#F4E9DA",
             font=(FUENTE, 11)).pack(pady=(0, 8))
    lienzo = tk.Canvas(win, width=pequena.shape[1], height=pequena.shape[0],
                       highlightthickness=0, cursor="crosshair")
    lienzo.pack(padx=10)
    lienzo.create_image(0, 0, image=foto, anchor="nw")
    lienzo.foto = foto  # evitar que el recolector borre la imagen

    def redibujar() -> None:
        lienzo.delete("marca")
        if caja:
            lienzo.create_rectangle(*caja, outline="#39FF14", width=3, tags="marca")
            px, py = punto if punto else ((caja[0] + caja[2]) / 2, (caja[1] + caja[3]) / 2)
            lienzo.create_line(px - 12, py, px + 12, py, fill="#FF3B30", width=3, tags="marca")
            lienzo.create_line(px, py - 12, px, py + 12, fill="#FF3B30", width=3, tags="marca")
            boton_guardar.configure(state="normal")

    def al_presionar(e) -> None:
        arrastre.update(x=e.x, y=e.y)

    def al_mover(e) -> None:
        lienzo.delete("arrastre")
        lienzo.create_rectangle(arrastre["x"], arrastre["y"], e.x, e.y, outline="#39FF14",
                                dash=(4, 3), width=2, tags="arrastre")

    def al_soltar(e) -> None:
        lienzo.delete("arrastre")
        x0, y0 = arrastre.get("x", e.x), arrastre.get("y", e.y)
        if abs(e.x - x0) > 6 and abs(e.y - y0) > 6:      # fue un recuadro
            caja[:] = [min(x0, e.x), min(y0, e.y), max(x0, e.x), max(y0, e.y)]
            punto.clear()
        elif caja and caja[0] <= e.x <= caja[2] and caja[1] <= e.y <= caja[3]:
            punto[:] = [e.x, e.y]                         # fue un click dentro
        redibujar()

    def guardar(_=None) -> None:
        if not caja:
            return
        x0, y0, x1, y1 = (round(v / f) for v in caja)
        recorte = img[y0:y1, x0:x1].copy()
        if punto:
            rel = ((punto[0] - caja[0]) / (caja[2] - caja[0]), (punto[1] - caja[1]) / (caja[3] - caja[1]))
        else:
            rel = (0.5, 0.5)
        resultado["r"] = (recorte, rel)
        win.destroy()

    lienzo.bind("<ButtonPress-1>", al_presionar)
    lienzo.bind("<B1-Motion>", al_mover)
    lienzo.bind("<ButtonRelease-1>", al_soltar)
    botones = tk.Frame(win, bg="#2B2420")
    botones.pack(pady=10)
    boton_guardar = tk.Button(botones, text="Guardar  (Enter)", command=guardar, state="disabled",
                              font=(FUENTE, 12, "bold"), padx=14, pady=4)
    boton_guardar.pack(side="left", padx=6)
    tk.Button(botones, text="Cancelar  (Esc)", command=win.destroy, font=(FUENTE, 12),
              padx=14, pady=4).pack(side="left", padx=6)
    win.bind("<Return>", guardar)
    win.bind("<Escape>", lambda _e: win.destroy())
    win.lift()
    win.focus_force()
    win.grab_set()
    raiz.wait_window(win)
    return resultado.get("r")  # type: ignore[return-value]


def _seleccionar(captura: Captura, titulo: str) -> Seleccion:
    if _SELECTOR_UI is not None:            # app con ventana (desde el hilo de la macro)
        return _SELECTOR_UI(captura, titulo)
    import tkinter as tk                    # modo consola: ventana temporal
    raiz = tk.Tk()
    raiz.withdraw()
    try:
        return seleccionar_tk(raiz, captura, titulo)
    finally:
        raiz.destroy()


def calibrar(nombre: str, plataforma: PlataformaBase, biblioteca: Biblioteca,
             cuenta_atras: int = 5, captura: Optional[Captura] = None) -> bool:
    descripcion = DESCRIPCIONES.get(nombre, nombre)
    decir(f"Calibrar «{nombre}»: {descripcion}")
    if captura is None:
        if cuenta_atras:
            decir("Pon esa pantalla del juego visible. Capturo en:")
            for i in range(cuenta_atras, 0, -1):
                print(f"  {i}…", flush=True)
                time.sleep(1)
        captura = plataforma.capturar()
    resultado = _seleccionar(captura, descripcion)
    if resultado is None:
        decir("Calibración cancelada.")
        return False
    recorte, punto = resultado
    escala = captura.imagen.shape[1] / ANCHO_REFERENCIA
    color = bool(PLANTILLAS_INCLUIDAS.get(nombre, {}).get("color", False))
    biblioteca.guardar(nombre, recorte, punto, color, escala)
    decir(f"Imagen «{nombre}» guardada ✔")
    return True


# =============================================================================
# 8. FLUJO DE MENÚS: DEL MENÚ PRINCIPAL AL LOBBY CONFIGURADO
# =============================================================================
@dataclass
class Paso:
    nombre: str
    plantilla: str
    accion: str = "click"                         # "click" o "esperar"
    timeout: float = 20.0
    espera_despues: float = 1.2
    opcional: bool = False
    click: Optional[Tuple[float, float]] = None   # punto relativo a la plantilla (puede salir de ella)
    confirmar_con: Optional[str] = None           # imagen que debe aparecer tras el click
    timeout_confirmar: float = 10.0
    grupo: Optional[str] = None
    en_lobby: bool = False                        # primer paso que ya ocurre dentro del lobby
    omitir_si_ves: Optional[str] = None           # si esta imagen ya está en pantalla, no hace falta


# Offset del candado respecto al botón EMPEZAR (el candado cambia de aspecto,
# EMPEZAR no): medido en tus capturas.
CANDADO_DESDE_EMPEZAR = (-0.52, 0.57)

FLUJO: List[Paso] = [
    Paso("Menú principal → PARTIDA PERSON.", "partida_person", timeout=420, espera_despues=2.5,
         confirmar_con="crear_sala", timeout_confirmar=30),
    Paso("Crear sala", "crear_sala", timeout=30, espera_despues=2),
    Paso("Modo ÚLTIMO EN PIE", "ultimo_en_pie", espera_despues=1.5),
    Paso("Reglas: Modo Clásico", "modo_clasico", espera_despues=1.5),
    Paso("Desmarcar mapas (NINGUNO)", "ninguno", opcional=True, timeout=8, espera_despues=1),
    Paso("Mapa Valle Caimán", "mapa_caiman", espera_despues=1),
    Paso("CREAR la sala", "crear_confirmar", confirmar_con="empezar", timeout_confirmar=90,
         espera_despues=2),

    # --- dentro del lobby ---
    Paso("Privatizar: pulsar candado", "empezar", click=CANDADO_DESDE_EMPEZAR, grupo="privada",
         en_lobby=True, espera_despues=1.5),
    Paso("Privatizar: Aplicar código", "aplicar", grupo="privada", timeout=10, espera_despues=1.5),
    # Probado en real: tras «Aplicar» la sala ya queda privada; pulsar el candado
    # otra vez abre «CONTRASEÑA ACTUAL». Solo se pulsa si aún no se ve privada.
    Paso("Privatizar: candado otra vez", "empezar", click=CANDADO_DESDE_EMPEZAR, grupo="privada",
         confirmar_con="candado_privado", espera_despues=1.5, omitir_si_ves="candado_privado"),

    Paso("Añadir bot al equipo ROJO", "equipo_rojo", espera_despues=1.5),
    Paso("Abrir el bot ROJO", "equipo_rojo", click=(0.358, 3.74), espera_despues=1),
    Paso("Bot ROJO → IA difícil", "ia_dificil", timeout=8, espera_despues=1.2),
    Paso("Añadir bot al equipo AZUL", "equipo_azul", espera_despues=1.5),
    Paso("Abrir el bot AZUL", "equipo_azul", click=(0.494, 1.92), espera_despues=1),
    Paso("Bot AZUL → IA fácil", "ia_facil", timeout=8, espera_despues=1.2),
]

GRUPOS = {"privada": {"omitir_si_ves": "candado_privado"}}

# Ventanas que el juego abre por encima y tapan los botones (desde el parche 1.17.5):
# se cierran solas en cuanto estorban. (nombre de la imagen, texto para el registro)
EMERGENTES = (("contrasena_actual", "Ventana «Contraseña actual» → la cierro (la sala ya es privada)"),
              ("notas_parche", "Notas del parche → las cierro"),
              ("cerrar_anuncio", "Anuncio del juego → CERRAR"))


class PasoFallido(Exception):
    pass


class PeligroOnline(PasoFallido):
    """La macro iba a entrar (o entró) en una partida online: se detiene."""


# SEGURO: la macro nunca debe entrar en partidas online. «partida_rapida» se
# busca antes de cada click; «busqueda_online» (la pantalla de buscar partida)
# solo si la has calibrado tú (--calibrar busqueda_online).
UMBRAL_SEGURO = 0.90


def comprobar_seguro(det: "Detector", bib: "Biblioteca", captura: Captura,
                     punto_px: Optional[Tuple[float, float]] = None) -> None:
    if bib.existe("busqueda_online") and det.buscar(bib.obtener("busqueda_online"), captura, UMBRAL_SEGURO):
        raise PeligroOnline("Detecté la pantalla de BÚSQUEDA DE PARTIDA ONLINE. Me detengo: "
                            "cancélala en el juego (Esc).")
    if punto_px is None:
        return
    rapida = det.buscar(bib.obtener("partida_rapida"), captura, UMBRAL_SEGURO)
    if rapida is None:
        return
    px, py = punto_px
    if rapida.x <= px <= rapida.x + rapida.ancho and rapida.y <= py <= rapida.y + rapida.alto:
        raise PeligroOnline("SEGURO: iba a pulsar «PARTIDA RÁPIDA» (online). No lo he pulsado y "
                            "me detengo. Avísame o recalibra «partida_person».")


class EjecutorFlujo:
    def __init__(self, plataforma: PlataformaBase, control: Control, biblioteca: Biblioteca,
                 detector: Detector, intervalo: float = 0.4) -> None:
        self.p, self.control, self.bib, self.det = plataforma, control, biblioteca, detector
        self.intervalo = intervalo
        self._grupos_omitidos: Dict[str, bool] = {}
        self.ultimo_emergente: Optional[str] = None

    # -- utilidades --
    def ver(self, nombre: str, umbral: Optional[float] = None) -> Optional[Tuple[Coincidencia, Captura]]:
        captura = self.p.capturar()
        comprobar_seguro(self.det, self.bib, captura)
        c = self.det.buscar(self.bib.obtener(nombre), captura, umbral)
        return (c, captura) if c else None

    def esperar_imagen(self, nombre: str, timeout: float) -> Optional[Tuple[Coincidencia, Captura]]:
        fin = self.control.reloj() + timeout
        inicio = ultimo_repaso = self.control.reloj()
        avisado = False
        while True:
            self.control.revisar()
            self.p.enfocar_juego()  # en Mac la captura solo ve el juego si está delante
            captura = self.p.capturar()
            comprobar_seguro(self.det, self.bib, captura)
            c = self.det.buscar(self.bib.obtener(nombre), captura)
            if c:
                return c, captura
            if self.control.reloj() >= fin:
                return None
            # Lo buscado no está: ¿lo tapa una ventana del juego? (cada ~2 s)
            if self.control.reloj() - ultimo_repaso >= 2:
                ultimo_repaso = self.control.reloj()
                if self.p.atender_lanzador(self.bib) or self.cerrar_emergentes(captura):
                    continue
                if (not avisado and SISTEMA == "mac" and self.control.reloj() - inicio > 90
                        and not self.p.juego_abierto()):
                    avisado = True
                    decir("  ⚠ GameHub aún no ha abierto el juego. Mira GameHub: puede que pida "
                          "volver a iniciar sesión en Steam («La sesión ha caducado»).")
                    estado("Esperando al juego", "Revisa GameHub: puede pedir iniciar sesión")
            self.control.esperar(self.intervalo)

    def cerrar_emergentes(self, captura: Optional[Captura] = None) -> Optional[str]:
        """Cierra una ventana emergente del juego si hay alguna. Devuelve cuál."""
        captura = captura or self.p.capturar()
        for nombre, aviso in EMERGENTES:
            if not self.bib.existe(nombre):
                continue
            c = self.det.buscar(self.bib.obtener(nombre), captura)
            if c:
                decir("  " + aviso)
                self._click_en(self.bib.obtener(nombre), c, captura, None)
                self.control.esperar(1.2)
                self.ultimo_emergente = nombre
                return nombre
        return None

    def _click_en(self, plantilla: Plantilla, c: Coincidencia, captura: Captura,
                  punto: Optional[Tuple[float, float]]) -> None:
        fx, fy = punto or plantilla.click
        punto_px = c.punto(fx, fy)
        comprobar_seguro(self.det, self.bib, captura, punto_px)
        if not self.p.enfocar_juego():
            raise PasoFallido("No consigo poner la ventana del juego delante para hacer click.")
        x, y = captura.a_coordenadas(*punto_px)
        self.p.click(x, y)

    def _guardar_diagnostico(self, paso: Paso) -> Path:
        DIAGNOSTICO.mkdir(parents=True, exist_ok=True)
        ruta = DIAGNOSTICO / f"fallo_{paso.plantilla}_{int(time.time())}.png"
        cv2.imwrite(str(ruta), self.p.capturar().imagen)
        return ruta

    # -- ejecución --
    def ejecutar(self, pasos: List[Paso], desde_lobby: bool = False) -> None:
        if desde_lobby:
            pasos = pasos[next(i for i, p in enumerate(pasos) if p.en_lobby):]
        for paso in pasos:
            self.control.revisar()
            self._ejecutar_paso(paso)

    def _grupo_omitido(self, paso: Paso) -> bool:
        if not paso.grupo or paso.grupo not in GRUPOS:
            return False
        if paso.grupo not in self._grupos_omitidos:
            regla = GRUPOS[paso.grupo]
            self._grupos_omitidos[paso.grupo] = self.ver(regla["omitir_si_ves"]) is not None
            if self._grupos_omitidos[paso.grupo]:
                decir(f"  (ya está hecho: «{paso.grupo}», lo salto)")
        return self._grupos_omitidos[paso.grupo]

    def _asegurar_plantilla(self, paso: Paso) -> bool:
        """Si falta la imagen, se calibra en vivo: ya estamos en esa pantalla."""
        if self.bib.existe(paso.plantilla):
            return True
        decir(f"\n⚠  No tengo la imagen «{paso.plantilla}». Te la pido ahora (calibración en vivo).")
        self.control.esperar(2)
        return calibrar(paso.plantilla, self.p, self.bib, cuenta_atras=0)

    def _ejecutar_paso(self, paso: Paso) -> None:
        if self._grupo_omitido(paso):
            return
        if paso.omitir_si_ves and self.ver(paso.omitir_si_ves):
            decir(f"• {paso.nombre}: no hace falta (ya se ve «{paso.omitir_si_ves}»)")
            return
        decir(f"• {paso.nombre}")
        estado("Preparando la sala", paso.nombre)
        if not self._asegurar_plantilla(paso):
            raise PasoFallido(f"Falta la imagen «{paso.plantilla}».")
        plantilla = self.bib.obtener(paso.plantilla)

        for intento in range(3):
            self.ultimo_emergente = None
            r = self.esperar_imagen(paso.plantilla, paso.timeout if intento == 0 else 5)
            if r is None:
                if paso.opcional:
                    decir("  (no aparece; es opcional, sigo)")
                    return
                ruta = self._guardar_diagnostico(paso)
                raise PasoFallido(f"No encontré «{DESCRIPCIONES.get(paso.plantilla, paso.plantilla)}» "
                                  f"en {paso.timeout:.0f} s. Captura guardada en {ruta}. "
                                  f"Si el botón se ve distinto: --calibrar {paso.plantilla}")
            if paso.accion == "esperar":
                return
            coincidencia, captura = r
            self._click_en(plantilla, coincidencia, captura, paso.click)
            self.control.esperar(paso.espera_despues)
            if not paso.confirmar_con:
                return
            if self.esperar_imagen(paso.confirmar_con, paso.timeout_confirmar):
                return
            if paso.grupo == "privada" and self.ultimo_emergente == "contrasena_actual":
                return  # el candado abrió «Contraseña actual»: la sala ya tiene código
            decir("  (no cambió la pantalla, reintento)")
        ruta = self._guardar_diagnostico(paso)
        raise PasoFallido(f"El paso «{paso.nombre}» no tuvo efecto tras 3 intentos. Captura: {ruta}")


def leer_texto(imagen: "np.ndarray") -> List[Tuple[str, float]]:
    """OCR nativo de macOS (Vision): devuelve (texto, y relativa 0-1 de arriba abajo).
    En Windows/Linux no hay OCR integrado: lista vacía (la XP queda sin leer)."""
    if SISTEMA != "mac":
        return []
    try:
        import Vision
        import Quartz
        from Foundation import NSData
    except ImportError:
        return []
    ok, png = cv2.imencode(".png", imagen)
    if not ok:
        return []
    datos = NSData.dataWithBytes_length_(png.tobytes(), len(png))
    fuente = Quartz.CGImageSourceCreateWithData(datos, None)
    cg = Quartz.CGImageSourceCreateImageAtIndex(fuente, 0, None)
    peticion = Vision.VNRecognizeTextRequest.alloc().init()
    peticion.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    peticion.setRecognitionLanguages_(["es-ES", "en-US"])
    peticion.setUsesLanguageCorrection_(False)
    manejador = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg, None)
    manejador.performRequests_error_([peticion], None)
    lineas = []
    for r in peticion.results() or []:
        caja = r.boundingBox()
        lineas.append((r.topCandidates_(1)[0].string(), 1 - caja.origin.y - caja.size.height / 2))
    return lineas


def leer_xp_recompensas(captura: Captura) -> Optional[int]:
    """Pantalla «RECOMPENSAS DE PARTIDA»: la XP es el número de la fila «Nivel animal»
    (p. ej. «+1.146»; el OCR a veces lee el «+» como «÷» o «$»). Con el máximo diario alcanzado vale 0. None si no se pudo leer."""
    alto, ancho = captura.imagen.shape[:2]
    panel = captura.imagen[int(alto * 0.25):int(alto * 0.75), int(ancho * 0.55):]
    lineas = leer_texto(panel)
    texto = " ".join(t for t, _ in lineas).lower()
    fila = next((y for t, y in lineas if re.search(r"nivel\s*an", t.lower())), None)
    if fila is not None:
        numeros = [(abs(y - fila), m.group(1)) for t, y in lineas
                   for m in [re.search(r"[+÷±$]\s*(\d[\d.,]*)", t)] if m and abs(y - fila) < 0.06]
        if numeros:
            return int(re.sub(r"[.,]", "", min(numeros)[1]) or 0)
    if "límite" in texto or "limite" in texto:
        return 0
    return None


# =============================================================================
# 9a. HISTORIAL PERMANENTE (partidas y XP de siempre, no solo de esta sesión)
# =============================================================================
HISTORIAL = COMPARTIDOS / "historial.json"


def _importar_del_registro() -> List[Dict[str, object]]:
    """Primera vez: recupera las partidas que ya constan en macro.log. Solo se sabe
    cuándo empezaron (la XP no se leía), así que llevan xp=None."""
    partidas: List[Dict[str, object]] = []
    if not REGISTRO.exists():
        return partidas
    anterior = None
    patron = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}).*Partida #\d+ en curso")
    with REGISTRO.open(encoding="utf-8", errors="ignore") as f:
        for linea in f:
            m = patron.match(linea)
            if not m:
                continue
            inicio = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
            # Una partida dura minutos: dos «inicios» seguidos en < 60 s eran un falso aviso
            if anterior is None or inicio - anterior >= 60:
                partidas.append({"inicio": int(inicio), "fin": None, "xp": None})
            anterior = inicio
    return partidas


class Historial:
    """Guarda cada partida en historial.json: inicio, fin y XP ganada (None si no se
    pudo leer). Se escribe de forma atómica para no corromperlo si se corta la luz."""

    TOPE_CEROS = 2   # partidas seguidas con 0 XP para dar por alcanzado el máximo diario

    def __init__(self, ruta: Optional[Path] = None) -> None:
        ruta = self.ruta = ruta or HISTORIAL
        self._candado = threading.Lock()
        self.partidas: List[Dict[str, object]] = []
        try:
            datos = json.loads(ruta.read_text("utf-8"))
            self.partidas = datos.get("partidas", [])
            if datos.get("version", 1) < 2:
                # Hasta la v2 la XP se leía en el primer instante, cuando el juego aún
                # muestra «+0» antes de contar: esos ceros no son fiables → sin leer
                for p in self.partidas:
                    if p.get("xp") == 0:
                        p["xp"] = None
                self.guardar()
        except FileNotFoundError:
            self.partidas = _importar_del_registro()
            self.guardar()
        except (OSError, ValueError):
            # Archivo dañado: se aparta (no se borra) y se empieza de nuevo
            with contextlib.suppress(OSError):
                ruta.replace(ruta.with_suffix(f".danado-{int(time.time())}.json"))

    def guardar(self) -> None:
        with self._candado:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            temporal = self.ruta.with_suffix(".tmp")
            temporal.write_text(json.dumps({"version": 2, "partidas": self.partidas}, indent=1), "utf-8")
            temporal.replace(self.ruta)

    def mudar(self, destino: Path) -> None:
        """Pasa el historial a otra carpeta (nube ↔ local) uniendo las partidas que ya
        hubiera allí: así varios equipos comparten un mismo historial sin duplicados."""
        with contextlib.suppress(OSError, ValueError):
            otras = json.loads(destino.read_text("utf-8")).get("partidas", [])
            with self._candado:
                conocidas = {p["inicio"] for p in self.partidas}
                self.partidas += [p for p in otras if p.get("inicio") not in conocidas]
                self.partidas.sort(key=lambda p: p["inicio"])
        self.ruta = destino
        self.guardar()

    def anotar(self, inicio: float, fin: float, xp: Optional[int]) -> None:
        with self._candado:
            self.partidas.append({"inicio": int(inicio), "fin": int(fin), "xp": xp})
        self.guardar()

    @staticmethod
    def _dia(segundos: float) -> str:
        return time.strftime("%Y-%m-%d", time.localtime(segundos))

    def dias(self) -> Dict[str, Dict[str, object]]:
        """Resumen por día: partidas, XP, si se llegó al máximo y cuánto se tardó."""
        resumen: Dict[str, Dict[str, object]] = {}
        for p in sorted(self.partidas, key=lambda p: p["inicio"]):
            d = resumen.setdefault(self._dia(p["inicio"]), {
                "partidas": 0, "xp": 0, "xp_leida": 0, "primera": p["inicio"],
                "ceros": 0, "tope_en": None, "partidas_tope": None})
            d["partidas"] += 1
            if p["xp"] is None:
                continue
            d["xp_leida"] += 1
            d["xp"] += p["xp"]
            if d["tope_en"] is not None:
                continue
            if p["xp"] == 0 and d["xp"] > 0:
                d["ceros"] += 1
                if d["ceros"] >= self.TOPE_CEROS:
                    # El máximo llegó con la última partida que dio XP
                    con_xp = [q for q in self.partidas if self._dia(q["inicio"]) == self._dia(p["inicio"])
                              and q["xp"] and q["fin"]]
                    ultima = max(con_xp, key=lambda q: q["fin"])
                    d["tope_en"] = ultima["fin"] - d["primera"]
                    d["partidas_tope"] = sum(1 for q in con_xp)
            else:
                d["ceros"] = 0
        return resumen

    def tope_hoy(self) -> bool:
        return self.dias().get(self._dia(time.time()), {}).get("tope_en") is not None

    def maximo_diario(self) -> Optional[int]:
        """La XP de los días en que se llegó al tope (el valor más alto visto)."""
        topes = [d["xp"] for d in self.dias().values() if d["tope_en"] is not None]
        return max(topes) if topes else None


# =============================================================================
# 9b. BUCLE DE PARTIDA: A/D + EMPEZAR
# =============================================================================
@dataclass
class BuclePartida:
    p: PlataformaBase
    control: Control
    detector: Detector
    empezar: Plantilla
    segundos_por_tecla: float = 3.0
    intervalo_chequeo: float = 0.3
    reintento: float = 15.0

    tecla_actual: Optional[str] = None
    siguiente: str = "A"
    cambio_en: float = 0.0
    en_lobby: bool = False
    ultimo_click: float = 0.0
    partidas: int = 0
    biblioteca: Optional[Biblioteca] = None
    ultimo_enfoque: float = -1e9
    juego_cerrado_desde: Optional[float] = None
    recuperar: Optional[Callable[[str], None]] = None  # volver a crear la sala si se sale de ella
    historial: Optional[Historial] = None
    parar_en_tope: bool = False       # parar al llegar al máximo diario de XP
    inicio_partida: Optional[float] = None
    xp_partida: Optional[int] = None  # XP leída en la pantalla de fin de partida
    lecturas_xp: int = 0              # lecturas hechas en esa pantalla (el número va subiendo)
    MAX_LECTURAS_XP = 8
    ultima_lectura_xp: float = 0.0
    terminado: Optional[str] = None   # motivo para salir del bucle sin error
    fuera_seguido: int = 0            # chequeos seguidos viendo el menú o la lista de salas
    # Pantallas entre partidas (elección de personaje, ¡SUBES DE NIVEL!…)
    visto_seguido: int = 0            # EMPEZAR visto en chequeos seguidos (evita falsos «lobby»)
    ausente_seguido: int = 0          # EMPEZAR ausente en chequeos seguidos
    proxima_intermedia: float = 0.0
    espacio_en: Optional[float] = None  # cuándo se pulsó ESPACIO en esta elección de personaje
    sin_eleccion_desde: float = 0.0
    teclas_en_pausa_hasta: float = 0.0
    firma: Optional["np.ndarray"] = None
    quieta_desde: Optional[float] = None
    ultimo_atasco: float = -1e9

    def soltar_todo(self) -> None:
        if self.tecla_actual is not None:
            try:
                self.p.soltar(self.tecla_actual)
            finally:
                self.tecla_actual = None

    def _reanudar(self, retraso: float) -> None:
        self.cambio_en = self.control.reloj() + retraso

    def paso_teclas(self) -> None:
        ahora = self.control.reloj()
        if ahora < self.teclas_en_pausa_hasta:
            self.soltar_todo()
            return
        if ahora < self.cambio_en:
            return
        if not self.p.juego_delante():
            # Sin el juego delante, A/D se escribiría en otra app (pasó en una ventana de chat).
            self.soltar_todo()
            if ahora - self.ultimo_enfoque >= 5:
                self.ultimo_enfoque = ahora
                if not self.p.juego_abierto():
                    self.juego_cerrado_desde = self.juego_cerrado_desde or ahora
                    if ahora - self.juego_cerrado_desde >= 60:
                        raise PasoFallido("El juego se ha cerrado: paro la macro.")
                    return
                self.juego_cerrado_desde = None
                decir("  El juego no está delante: lo traigo al frente (A/D en espera)")
                self.p.enfocar_juego()
            return
        self.soltar_todo()
        self.p.presionar(self.siguiente)
        self.tecla_actual = self.siguiente
        self.siguiente = "D" if self.siguiente == "A" else "A"
        self.cambio_en = ahora + self.segundos_por_tecla

    def paso_pantalla(self) -> None:
        captura = self.p.capturar()
        if self.biblioteca:
            comprobar_seguro(self.detector, self.biblioteca, captura)
        c = self.detector.buscar(self.empezar, captura, rapido=True)
        ahora = self.control.reloj()
        if self.en_lobby:
            if c is None:
                # Solo cuenta como partida si EMPEZAR desaparece de forma estable
                # (antes un aviso encima del lobby sumaba partidas cada segundo).
                self.ausente_seguido += 1
                if self.ausente_seguido >= 4:
                    self.en_lobby, self.ausente_seguido = False, 0
                    self.partidas += 1
                    self.inicio_partida, self.xp_partida, self.lecturas_xp = time.time(), None, 0
                    decir(f"▶  Partida #{self.partidas} en curso → A/D")
                    estado("Jugando", f"Partida #{self.partidas}")
                    self.cambio_en = ahora
            else:
                self.ausente_seguido = 0
                if ahora - self.ultimo_click >= self.reintento:
                    decir("  EMPEZAR sigue visible, reintento el click")
                    self._click(c, captura)
            return
        if c is not None:
            self.visto_seguido += 1
            if self.visto_seguido >= 2:
                self.soltar_todo()
                if self._fin_de_partida():
                    return
                decir("Lobby detectado → EMPEZAR")
                estado("En el lobby", "Pulsando EMPEZAR")
                self._click(c, captura)
                self.en_lobby, self.visto_seguido, self.ausente_seguido = True, 0, 0
            return
        self.visto_seguido = 0
        if self.biblioteca and ahora >= self.proxima_intermedia:
            self.proxima_intermedia = ahora + 1.0
            self._pantallas_intermedias(captura, ahora)

    def _fin_de_partida(self) -> bool:
        """Anota la partida terminada. Devuelve True si hay que parar (máximo diario)."""
        if self.inicio_partida is None or self.historial is None:
            return False
        self.historial.anotar(self.inicio_partida, time.time(), self.xp_partida)
        self.inicio_partida = None
        if self.xp_partida is not None:
            decir(f"  Partida terminada: +{self.xp_partida} XP")
        if self.parar_en_tope and self.historial.tope_hoy():
            self.terminado = "Máximo diario de XP alcanzado: hasta mañana"
            decir("✔ " + self.terminado)
            return True
        return False

    def _pantallas_intermedias(self, captura: Captura, ahora: float) -> None:
        bib, det = self.biblioteca, self.detector
        # Fin de partida: «RECOMPENSAS DE PARTIDA» → leer la XP ganada. El juego enseña
        # primero «+0» y luego va contando hasta la cifra real, así que se lee varias
        # veces mientras la pantalla siga ahí y se queda la mayor.
        if (self.inicio_partida is not None and self.lecturas_xp < self.MAX_LECTURAS_XP
                and ahora - self.ultima_lectura_xp >= 0.8
                and bib.existe("recompensas") and det.buscar(bib.obtener("recompensas"), captura, rapido=True)):
            self.lecturas_xp += 1
            self.ultima_lectura_xp = ahora
            xp = leer_xp_recompensas(captura)
            if xp is not None and (self.xp_partida is None or xp > self.xp_partida):
                self.xp_partida = xp
                if xp:
                    decir(f"  Recompensas: +{_miles(xp)} XP")
                    estado("Jugando", f"Partida #{self.partidas}: +{_miles(xp)} XP")
            if SISTEMA == "mac" and self.lecturas_xp == 4 and not self.xp_partida:
                # Tras varias lecturas sigue sin XP: se guarda la pantalla como prueba
                DIAGNOSTICO.mkdir(parents=True, exist_ok=True)
                nombre = "recompensas_0xp" if self.xp_partida == 0 else "recompensas_sin_leer"
                cv2.imwrite(str(DIAGNOSTICO / f"{nombre}_{int(time.time())}.png"), captura.imagen)
        # Elección de personaje: se confirma con ESPACIO (no con A/D, que cambia el animal)
        if bib.existe("todo_listo") and det.buscar(bib.obtener("todo_listo"), captura, rapido=True):
            self.soltar_todo()
            self.teclas_en_pausa_hasta = ahora + 1.5
            self.sin_eleccion_desde = ahora
            # Un solo ESPACIO por pantalla (otro podría quitar el «listo»); se repite
            # solo si a los 12 s seguimos aquí sin cambios.
            if self.espacio_en is None or ahora - self.espacio_en >= 12:
                decir("  Elección de personaje → ESPACIO (TODO LISTO)")
                estado("Jugando", "Elección de personaje: TODO LISTO")
                self.p.enfocar_juego()
                self.p.pulsar("ESPACIO")
                self.espacio_en = ahora
            return
        if self.espacio_en is not None and ahora - self.sin_eleccion_desde > 5:
            self.espacio_en = None  # la próxima elección de personaje vuelve a pulsar
        # ¡SUBES DE NIVEL!, recompensas…: botón CONTINUAR. Expulsado por inactividad: VALE
        for nombre, aviso in (("continuar", "Pantalla con CONTINUAR → la cierro"),
                              ("vale", "Aviso de inactividad → VALE"), *EMERGENTES):
            if not bib.existe(nombre):
                continue
            plantilla = bib.obtener(nombre)
            c = det.buscar(plantilla, captura, rapido=True)
            if c:
                self.soltar_todo()
                self.teclas_en_pausa_hasta = ahora + 2.0
                decir("  " + aviso)
                self._click(c, captura, plantilla)
                return
        # Menú principal o lista de salas = ya no estamos en nuestra sala: crearla otra vez
        if self.recuperar:
            fuera = next((n for n in ("partida_person", "crear_sala") if bib.existe(n)
                          and det.buscar(bib.obtener(n), captura, rapido=True)), None)
            self.fuera_seguido = self.fuera_seguido + 1 if fuera else 0
            if fuera and self.fuera_seguido >= 3:
                self.soltar_todo()
                self.fuera_seguido = 0
                decir("  Estoy fuera de la sala → la vuelvo a crear")
                self.recuperar(fuera)
                self.en_lobby, self.visto_seguido, self.ausente_seguido = False, 0, 0
                return
        self._vigilar_atasco(captura, ahora)

    def _vigilar_atasco(self, captura: Captura, ahora: float) -> None:
        """Si la pantalla no cambia en 30 s y no hay botón conocido, guarda una
        captura para poder añadir esa pantalla después."""
        if not self.p.juego_delante():
            # Nunca guardar capturas de otras apps (pasó con un gestor de contraseñas)
            self.quieta_desde = None
            return
        firma = cv2.resize(cv2.cvtColor(captura.imagen, cv2.COLOR_BGR2GRAY), (48, 30),
                           interpolation=cv2.INTER_AREA).astype(np.int16)
        quieta = self.firma is not None and float(np.abs(firma - self.firma).mean()) < 2.0
        self.firma = firma
        if not quieta:
            self.quieta_desde = None
            return
        self.quieta_desde = self.quieta_desde or ahora
        if ahora - self.quieta_desde >= 30 and ahora - self.ultimo_atasco >= 120:
            self.ultimo_atasco = ahora
            DIAGNOSTICO.mkdir(parents=True, exist_ok=True)
            ruta = DIAGNOSTICO / f"pantalla_quieta_{int(time.time())}.png"
            cv2.imwrite(str(ruta), captura.imagen)
            decir(f"  ⚠ La pantalla lleva 30 s quieta y no reconozco ningún botón. Captura: {ruta}")

    def _click(self, c: Coincidencia, captura: Captura, plantilla: Optional[Plantilla] = None) -> None:
        plantilla = plantilla or self.empezar
        punto_px = c.punto(*plantilla.click)
        if self.biblioteca:
            comprobar_seguro(self.detector, self.biblioteca, captura, punto_px)
        self.p.enfocar_juego()
        self.p.click(*captura.a_coordenadas(*punto_px))
        self.ultimo_click = self.control.reloj()

    def ejecutar(self, retraso_inicial: float = 0.0) -> None:
        self.control.al_pausar.append(self.soltar_todo)
        self.control.al_reanudar.append(lambda: self._reanudar(CONFIG["retraso_inicio"]))
        self._reanudar(retraso_inicial)
        proximo = 0.0
        try:
            while self.terminado is None:
                self.control.revisar()
                ahora = self.control.reloj()
                if ahora >= proximo:
                    self.paso_pantalla()
                    proximo = ahora + self.intervalo_chequeo
                if not self.en_lobby:
                    self.paso_teclas()
                self.control.esperar(0.02)
        finally:
            self.soltar_todo()  # nunca dejar una tecla pegada


# =============================================================================
# 10. NÚCLEO COMPARTIDO (consola y ventana)
# =============================================================================
_PLATAFORMA: Optional[PlataformaBase] = None
_CANDADO_PLATAFORMA = threading.Lock()


def obtener_plataforma() -> PlataformaBase:
    global _PLATAFORMA
    with _CANDADO_PLATAFORMA:
        if _PLATAFORMA is None:
            _PLATAFORMA = crear_plataforma()
        return _PLATAFORMA


def detectar_punto_de_partida(ejecutor: EjecutorFlujo) -> str:
    """Dónde está el juego al pulsar INICIAR:
    'cerrado' | 'sala_lista' | 'lobby' | 'menu' | 'salas' | 'jugando'."""
    if not ejecutor.p.juego_abierto():
        return "cerrado"
    ejecutor.p.enfocar_juego()  # si la ventana de la macro tapa el juego, no se ve nada
    for _ in range(3):  # anuncios, notas del parche o «Contraseña actual» encima
        if not ejecutor.cerrar_emergentes():
            break
    if ejecutor.ver("empezar"):
        return "sala_lista" if ejecutor.ver("candado_privado") else "lobby"
    if ejecutor.ver("partida_person"):
        return "menu"
    if ejecutor.ver("crear_sala"):
        return "salas"
    # Solo en Mac se sabe si el juego está abierto; en el resto, pantalla
    # desconocida = abrirlo (como antes)
    return "jugando" if SISTEMA == "mac" else "cerrado"


def asegurar_permisos() -> None:
    if SISTEMA == "mac":
        permisos_mac()
    elif SISTEMA == "linux" and not _uinput_accesible():
        preparar_linux()


def correr_macro(automatico: bool, abrir_juego: bool = True,
                 al_crear_control: Optional[Callable[[Control], None]] = None,
                 historial: Optional[Historial] = None, parar_en_tope: bool = False) -> int:
    """Ejecuta la macro hasta F10 / DETENER (o el máximo diario de XP si se pide).
    Devuelve las partidas jugadas. Lanza ErrorPreparacion o PasoFallido si algo
    impide seguir."""
    DETENER.clear()
    if automatico:
        estado("Comprobando", "Steam, juego y permisos")
        decir("Comprobando lo necesario…")
        PREPARAR[SISTEMA]()
    else:
        asegurar_permisos()

    plataforma = obtener_plataforma()
    despierto = mantener_despierto()  # si el Mac se duerme, la macro se queda parada
    biblioteca = Biblioteca()
    control = Control(plataforma)
    if al_crear_control:
        al_crear_control(control)
    detector = Detector(CONFIG["umbral"])
    ejecutor = EjecutorFlujo(plataforma, control, biblioteca, detector)
    bucle = BuclePartida(plataforma, control, detector, biblioteca.obtener("empezar"),
                         CONFIG["segundos_por_tecla"], CONFIG["intervalo_chequeo"],
                         CONFIG["reintento_empezar"], biblioteca=biblioteca,
                         historial=historial or Historial(), parar_en_tope=parar_en_tope)
    try:
        if not automatico:
            decir(f"Solo macro: empieza en {CONFIG['retraso_inicio']:.0f} s. Vuelve al juego.")
            estado("Empezando", f"Vuelve al juego ({CONFIG['retraso_inicio']:.0f} s)")
            plataforma.sonido(1)
            bucle.ejecutar(retraso_inicial=CONFIG["retraso_inicio"])
        else:
            if plataforma.juego_abierto():
                plataforma.enfocar_juego()
                aviso = ejecutor.ver("vale")  # «Se te ha expulsado por inactividad» (p. ej. tras parar)
                if aviso:
                    decir("Cierro el aviso de inactividad (VALE).")
                    ejecutor._click_en(ejecutor.bib.obtener("vale"), *aviso, None)
                    control.esperar(3)
            punto = detectar_punto_de_partida(ejecutor)
            if punto == "sala_lista":
                # Sala privada = ya la configuró la macro (bots incluidos): no repetir
                decir("Ya estás en tu sala privada: empiezo a jugar.")
            elif punto == "lobby":
                decir("Ya estás en una sala: configuro privacidad y bots.")
                ejecutor.ejecutar(FLUJO, desde_lobby=True)
            elif punto == "salas":
                decir("Estás en la lista de salas: creo la mía.")
                ejecutor.ejecutar(FLUJO[1:])
            elif punto == "jugando":
                decir("El juego ya está en marcha: sigo desde donde está.")
            else:
                if punto == "cerrado" and abrir_juego:
                    decir("Abriendo Party Animals…")
                    estado("Abriendo el juego", "Party Animals")
                    ABRIR_JUEGO[SISTEMA]()
                decir("Esperando el menú principal…")
                estado("Esperando el juego", "Menú principal")
                ejecutor.ejecutar(FLUJO)
            if punto != "jugando":
                decir("✔ Sala lista. Empieza el bucle de partidas.")

            def recuperar(pantalla: str) -> None:
                """Fuera de la sala (expulsión, desconexión…): volver a crearla."""
                ejecutor._grupos_omitidos = {}
                estado("Recuperando", "Vuelvo a crear la sala")
                ejecutor.ejecutar(FLUJO if pantalla == "partida_person" else FLUJO[1:])
                decir("✔ Sala lista otra vez.")
            bucle.recuperar = recuperar
            bucle.ejecutar()
    finally:
        bucle.soltar_todo()
        despierto()
    return bucle.partidas


def mantener_despierto() -> Callable[[], None]:
    """Evita que el equipo se duerma o apague la pantalla mientras corre la macro.
    Devuelve la función que lo deshace."""
    if SISTEMA == "mac":
        proceso = subprocess.Popen(["caffeinate", "-dims", "-w", str(os.getpid())],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return proceso.terminate
    if SISTEMA == "windows":
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.SetThreadExecutionState(0x80000000 | 0x00000001 | 0x00000002)  # CONTINUOUS|SYSTEM|DISPLAY
        return lambda: k32.SetThreadExecutionState(0x80000000)
    return lambda: None


# =============================================================================
# 11. ACCESO DIRECTO EN EL ESCRITORIO
# =============================================================================
def _escritorio() -> Path:
    if SISTEMA == "linux" and existe("xdg-user-dir"):
        r = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return Path(r.stdout.strip())
    for nombre in ("Desktop", "Escritorio"):
        if (Path.home() / nombre).exists():
            return Path.home() / nombre
    return Path.home() / "Desktop"


def crear_acceso_directo() -> str:
    if CONGELADO:
        return _acceso_directo_compilado()
    python = _python_del_venv()
    if SISTEMA == "windows":
        pythonw = python.with_name("pythonw.exe")
        q = lambda t: str(t).replace("'", "''")  # comillas para PowerShell
        ps = ("$d=[Environment]::GetFolderPath('Desktop');"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Moonly Animals.lnk'));"
              f"$s.TargetPath='{q(pythonw)}';$s.Arguments='\"{q(ARCHIVO)}\"';"
              f"$s.WorkingDirectory='{q(ARCHIVO.parent)}';$s.IconLocation='{q(pythonw)},0';"
              "$s.Description='Moonly Animals';$s.Save()")
        ejecutar(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps])
        return "Acceso directo «Moonly Animals» creado en el escritorio."
    if SISTEMA == "mac":
        app = _escritorio() / "Moonly Animals.app"
        (app / "Contents/MacOS").mkdir(parents=True, exist_ok=True)
        lanzador = app / "Contents/MacOS/moonly-animals"
        # Se abre a través de Python.app: así macOS atribuye los permisos (pantalla,
        # teclado, carpeta Descargas) a «Python», que ya los tiene, y no a esta app
        # nueva. El arranque luego pasa al entorno en el mismo proceso (os.execv).
        python_app = Path(os.path.realpath(python)).parent.parent / "Resources/Python.app"
        if python_app.exists():
            orden = f'exec /usr/bin/open -n -a "{python_app}" --args "{ARCHIVO}"\n'
        else:
            # Un script como ejecutable hace que macOS abra la app con Rosetta (Intel)
            # y las librerías de Apple Silicon no cargarían: en esos Mac se fuerza arm64.
            orden = ('if [ "$(/usr/sbin/sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ]; then\n'
                     f'  exec /usr/bin/arch -arm64 "{python}" "{ARCHIVO}"\n'
                     f'fi\nexec "{python}" "{ARCHIVO}"\n')
        lanzador.write_text("#!/bin/bash\n" + orden, "utf-8")
        lanzador.chmod(0o755)
        (app / "Contents/Info.plist").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0"><dict>'
            "<key>CFBundleName</key><string>Moonly Animals</string>"
            "<key>CFBundleExecutable</key><string>moonly-animals</string>"
            "<key>CFBundleIdentifier</key><string>local.moonly-animals</string>"
            "<key>CFBundlePackageType</key><string>APPL</string>"
            "<key>CFBundleShortVersionString</key><string>1.0</string>"
            "<key>LSArchitecturePriority</key><array><string>arm64</string><string>x86_64</string></array>"
            "</dict></plist>\n", "utf-8")
        return "App «Moonly Animals» creada en el escritorio."
    entrada = ("[Desktop Entry]\nType=Application\nName=Moonly Animals\n"
               f'Exec="{python}" "{ARCHIVO}"\nIcon=input-gaming\nTerminal=false\n'
               "Categories=Game;Utility;\n")
    destinos = [Path.home() / ".local/share/applications/moonly-animals.desktop",
                _escritorio() / "moonly-animals.desktop"]
    for destino in destinos:
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(entrada, "utf-8")
        destino.chmod(0o755)
        if existe("gio"):
            subprocess.run(["gio", "set", str(destino), "metadata::trusted", "true"], check=False)
    return "Acceso directo creado en el escritorio y en el menú de aplicaciones."


def _acceso_directo_compilado() -> str:
    """Acceso directo cuando se usa el .exe / .app descargado de GitHub."""
    if SISTEMA == "mac":
        return "Moonly Animals ya es una app: arrástrala a Aplicaciones o al Dock."
    if SISTEMA == "windows":
        q = lambda t: str(t).replace("'", "''")
        ps = ("$d=[Environment]::GetFolderPath('Desktop');"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Moonly Animals.lnk'));"
              f"$s.TargetPath='{q(ARCHIVO)}';$s.WorkingDirectory='{q(ARCHIVO.parent)}';"
              f"$s.IconLocation='{q(ARCHIVO)},0';$s.Description='Moonly Animals';$s.Save()")
        ejecutar(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps])
        return "Acceso directo «Moonly Animals» creado en el escritorio."
    entrada = ("[Desktop Entry]\nType=Application\nName=Moonly Animals\n"
               f'Exec="{ARCHIVO}"\nIcon=input-gaming\nTerminal=false\nCategories=Game;Utility;\n')
    destino = Path.home() / ".local/share/applications/moonly-animals.desktop"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(entrada, "utf-8")
    destino.chmod(0o755)
    return "Acceso directo creado en el menú de aplicaciones."


def abrir_carpeta(ruta: Path) -> None:
    ruta.mkdir(parents=True, exist_ok=True)
    if SISTEMA == "windows":
        os.startfile(str(ruta))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if SISTEMA == "mac" else "xdg-open", str(ruta)])


# =============================================================================
# 12. LA APP (VENTANA)
# =============================================================================
LOGO_PNG = (  # logo morado de Moonly, 120×120 (ventana y barra lateral)
    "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"
    "0lqdZ5mGLNhdGB/N3QFa+c6Cw5sVqFaOWMeD9x/l67ft46xzh5Ek4ELO/j0Nbv/yKC/btoFyGQwB9YFq1XDocIt3/D/f4NN/uQNj"
    "DKVKQpoKraZn5coyv/pbZ/NHf3kBL3r5ACbNGB2bYHKijsuzWJ81If5fAqUkYK3DGk859Yh1OJfTarWYGG/g8gZbnib84nv7eN9H"
    "hjn3aRXyzMT8Q+BfPzvBkUOOEAIuD0X92aMh5cDxfyV3x04Y+6gLpZ9Mp0s6j4kcSLeAJDFTKQ6MUYNRf3dnCMtZA2/vMSJv0IJw"
    "ogQSU6Xh9nCwcUvXoshTXQ41u+lbURz9tadhTTESIviCeuo5sG+Mc85ZTk9/iUcfGWFwqMqe3ZOsWFlhzfoyD94/ihBwPlBKE5yH"
    "27cfY89jU6zbWGbV2hpJYslyj3PKptNrPOeq5Tztkj6GllsqVSXLcupTSrPhyFsOlwW88wWNKEQemAbKNWXVWsPWH+nhup9fxmve"
    "tIzzn17B2Gm1SlO4++t1PvkX42QZZEXd2oVAYkp4P8rD+36d3B+f964tZbL9iQtRE87ufwd96WkRIYyJkCTiqIbjH7x77M93JgBj"
    "je/cN1x57kEx6RrVTEUQVcey8iVYqeK1UZSftGNyZSmTcRfIjaeaD1Jv7aCvejYhtBASNASMtYyOT/Glf3uYl/3kBdx/3yF27zrG"
    "6tUD3Hf3OKs3lliztsKuxydIEouGQJpakkT48s37uOeuQ/zYS1bzkpdv5JwLliFGqE94Wi3lrHMGOGfLIN47xsZaPPpwnV2PNhkb"
    "yWg2olB6aoZlwynVWkpvX8qqdRVWrE5ZtTqlXDUFXTfyuFXBJoajh1t89AOjHD/uClzbxEBKHUF7OTD2d9RbjxQFnDCvC55rfd6c"
    "dB2JXKKa3chg+Xy8ttqRkhqTipAfGGh8577CpKsIcM36Q/9SSsov9jrlFbERtmzxlcPXcLR1d9e01xMHfM01d3Gh+cltLe6tXMC6"
    "5a8DSTAmicO91CKS4HPh8mdu5Owtq7nty49x9lnrUCO0Gp5mnvG9e4+Q5QZbzL4yRqhULIkNBOdYNlziWc9dzfN/fB1nbxmgVisX"
    "baGxxdRY6bAqNATERAw5Ul0EYwSXxVmWzkXgo1y11HoMYig2fYM1ht//zQP8499PUe2NjI/2JFtjLc41+PbOVzHVvD+a51mjnUXn"
    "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"
    "rkJggg=="
)


FUENTE = {"windows": "Segoe UI", "mac": "Avenir Next"}.get(SISTEMA, "DejaVu Sans")
FUENTE_MONO = {"windows": "Consolas", "mac": "Menlo"}.get(SISTEMA, "DejaVu Sans Mono")


def _mezclar(a: str, b: str, t: float) -> str:
    """Interpola dos colores hex. Tk no tiene transparencia: el «cristal» y los
    fundidos se imitan mezclando colores."""
    t = max(0.0, min(1.0, t))
    ra, ga, ba = (int(a[i:i + 2], 16) for i in (1, 3, 5))
    rb, gb, bb = (int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba + (bb - ba) * t))


def _ease_out(t: float) -> float:
    """Aproxima cubic-bezier(0.23, 1, 0.32, 1): arranca rápido y frena suave."""
    return 1 - (1 - max(0.0, min(1.0, t))) ** 4


def _redondeado(x0: float, y0: float, x1: float, y1: float, r: float) -> List[float]:
    """Puntos de un rectángulo de esquinas redondeadas (polígono con smooth=True)."""
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    return [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
            x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]


class FondoAnimado:
    """Fondo vivo pintado como imagen (numpy): manchas de luz violeta/azul que flotan
    despacio y una cuadrícula que se desliza en diagonal con movimiento subpíxel (sin
    saltos de 1 px) y se desvanece hacia los bordes. Las manchas se calculan a 1/4 de
    resolución y se amplían (son difusas); un ruido fijo de ±0,5 evita las bandas."""

    REDUCCION = 2  # sin OpenCV: se amplía repitiendo píxeles (OpenCV solo en el hilo de la macro)
    VELOCIDAD = 7.0  # px/s de la cuadrícula
    # (posición relativa, color RGB, intensidad, amplitud px, ciclos/s)
    MANCHAS = (((0.06, 0.04), (85, 24, 231), 0.70, (60, 90), 0.045),
               ((0.18, 0.96), (58, 20, 160), 0.60, (70, 80), 0.035),
               ((0.92, 0.88), (40, 14, 120), 0.40, (120, 90), 0.025))

    def __init__(self, C: Dict[str, str], celda: int) -> None:
        self.celda = celda
        hexa = lambda h: np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32)
        self.base, self.color_rejilla = hexa(C["fondo"]), hexa(C["rejilla"])
        self.W = self.H = 0

    def redimensionar(self, W: int, H: int) -> None:
        if (W, H) == (self.W, self.H):
            return
        self.W, self.H, c, k = W, H, self.celda, self.REDUCCION
        gy, gx = np.mgrid[0:H + c + 1, 0:W + c + 1]
        self.lineas = (((gx % c) == 0) | ((gy % c) == 0)).astype(np.float32)
        vy, vx = np.mgrid[0:H, 0:W].astype(np.float32)
        d = np.clip(np.hypot((vx - W / 2) / (W * 0.62), (vy - H / 2) / (H * 0.62)), 0, 1)
        self.vineta = ((1 - d ** 1.6) * 0.55).astype(np.float32)
        self.ruido = np.random.default_rng(7).uniform(-0.5, 0.5, (H, W, 1)).astype(np.float32)
        self.w, self.h = -(-W // k), -(-H // k)
        r = max(self.w, self.h) // 2 + 4
        yy, xx = np.mgrid[-r:r, -r:r].astype(np.float32)
        self.r, self.mancha = r, np.exp(-(xx ** 2 + yy ** 2) / (2 * (r / 2.3) ** 2))[..., None]

    def cuadro(self, t: float) -> bytes:
        """Imagen PPM (la entiende tk.PhotoImage) del fondo en el instante t."""
        W, H, c, k, r = self.W, self.H, self.celda, self.REDUCCION, self.r
        luz = np.zeros((self.h, self.w, 3), np.float32)
        for (fx, fy), color, fuerza, (ax, ay), ciclos in self.MANCHAS:
            fase = 2 * math.pi * ciclos * t
            cx = int((fx * W + ax * math.sin(fase)) / k)
            cy = int((fy * H + ay * math.cos(fase * 0.8)) / k)
            x0, y0 = cx - r, cy - r
            dx0, dy0, dx1, dy1 = max(0, x0), max(0, y0), min(self.w, x0 + 2 * r), min(self.h, y0 + 2 * r)
            if dx1 > dx0 and dy1 > dy0:
                trozo = self.mancha[dy0 - y0:dy1 - y0, dx0 - x0:dx1 - x0]
                luz[dy0:dy1, dx0:dx1] += trozo * (fuerza * (np.array(color, np.float32) - self.base))
        img = luz.repeat(k, axis=0).repeat(k, axis=1)[:H, :W] + self.base
        desp = (t * self.VELOCIDAD) % c
        o, f = int(desp), desp - int(desp)
        a = self.lineas[c - o:c - o + H, c - o:c - o + W]          # se mueve hacia abajo-derecha
        b = self.lineas[c - o - 1:c - o - 1 + H, c - o - 1:c - o - 1 + W] if o < c else a
        alfa = ((a * (1 - f) + b * f) * self.vineta)[..., None]
        img += alfa * (self.color_rejilla - img)
        img += self.ruido
        return b"P6 %d %d 255 " % (W, H) + np.clip(img, 0, 255).astype(np.uint8).tobytes()


def _movimiento_reducido() -> bool:
    """«Reducir movimiento» del sistema: el fondo se queda quieto."""
    try:
        if SISTEMA == "mac":
            r = subprocess.run(["defaults", "read", "com.apple.universalaccess", "reduceMotion"],
                               capture_output=True, text=True, timeout=3)
            return r.stdout.strip() == "1"
        if SISTEMA == "windows":
            import ctypes
            animaciones = ctypes.c_bool(True)
            ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(animaciones), 0)
            return not animaciones.value
    except Exception:  # noqa: BLE001 — si no se puede saber, se anima
        pass
    return False


class BotonLienzo:
    """Botón dibujado en un Canvas: esquinas redondeadas, halo, transición de color
    en hover (~130 ms, ease-out) y escala 0.97 al pulsar. En Mac los tk.Button
    ignoran el color de fondo; así además se ve igual en los tres sistemas."""

    ESTILOS = {  # relleno, hover, texto, borde — planos, morado del logo
        "primario": ("#5b21e6", "#6b35f0", "#ffffff", "#5b21e6"),
        "peligro": ("#dc2626", "#e83b3b", "#ffffff", "#dc2626"),
        "secundario": ("#18181b", "#222226", "#fafafa", "#2e2e33"),
        "fantasma": ("#121216", "#1b1b20", "#a1a1aa", "#26262b"),
        "apagado": ("#141417", "#141417", "#52525b", "#222226"),
    }
    ALIAS = {"verde": "primario", "rojo": "peligro", "naranja": "secundario"}
    PASOS = 8

    def __init__(self, lienzo, texto: str, comando: Callable[[], None], color: str,
                 fuente, fondo: str, radio: int = 14) -> None:
        self.lz, self.comando, self.color, self.fondo, self.radio = lienzo, comando, color, fondo, radio
        self.activo, self.dentro, self.pulsado = True, False, False
        self.caja = (0.0, 0.0, 0.0, 0.0)
        self.mezcla, self._anim = 0.0, None
        self.tag = f"boton{id(self)}"
        self.halo = lienzo.create_polygon(0, 0, 0, 0, smooth=True, splinesteps=12, tags=(self.tag, "ui"))
        self.base = lienzo.create_polygon(0, 0, 0, 0, smooth=True, splinesteps=12, width=1,
                                          tags=(self.tag, "ui"))
        self.brillo = lienzo.create_line(0, 0, 0, 0, tags=(self.tag, "ui"))
        self.texto = lienzo.create_text(0, 0, text=texto, font=fuente, tags=(self.tag, "ui"))
        for evento, accion in (("<Enter>", self._entrar), ("<Leave>", self._salir),
                               ("<ButtonPress-1>", self._presionar), ("<ButtonRelease-1>", self._soltar)):
            lienzo.tag_bind(self.tag, evento, accion)

    # API compatible con el botón anterior (Label): .color, .activo, configure(text=…)
    def configure(self, text: Optional[str] = None, **_ignorado) -> None:
        if text is not None:
            self.lz.itemconfigure(self.texto, text=text)

    def set_activo(self, activo: bool) -> None:
        self.activo = activo
        if not activo:
            self.mezcla = 0.0
        self._pintar()

    def colocar(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.caja = (x0, y0, x1, y1)
        r = self.radio
        self.lz.coords(self.halo, *_redondeado(x0 - 3, y0 - 3, x1 + 3, y1 + 3, r + 3))
        self.lz.coords(self.base, *_redondeado(x0, y0, x1, y1, r))
        self.lz.coords(self.brillo, x0 + r, y0 + 1.5, x1 - r, y0 + 1.5)
        self.lz.coords(self.texto, (x0 + x1) / 2, (y0 + y1) / 2)
        self._pintar()

    def _estilo(self) -> Tuple[str, str, str, str]:
        if not self.activo:
            return self.ESTILOS["apagado"]
        return self.ESTILOS[self.ALIAS.get(self.color, self.color)]

    def _pintar(self) -> None:
        relleno, hover, texto, borde = self._estilo()
        t = _ease_out(self.mezcla)
        color = _mezclar(relleno, hover, t)
        con_halo = False  # estilo plano
        halo = _mezclar(borde, self.fondo, 0.78 - 0.18 * t)
        # Sin halo se oculta (si no, taparía la cuadrícula del fondo con un marco opaco)
        self.lz.itemconfigure(self.halo, fill=halo, outline=halo, state="normal" if con_halo else "hidden")
        self.lz.itemconfigure(self.base, fill=color, outline=_mezclar(color, borde, 0.6))
        self.lz.itemconfigure(self.brillo, fill=color)
        self.lz.itemconfigure(self.texto, fill=texto)

    def _animar(self, objetivo: float) -> None:
        if self._anim:
            self.lz.after_cancel(self._anim)
            self._anim = None
        paso = 1.0 / self.PASOS

        def avanzar() -> None:
            if abs(self.mezcla - objetivo) <= paso:
                self.mezcla, self._anim = objetivo, None
            else:
                self.mezcla += paso if objetivo > self.mezcla else -paso
                self._anim = self.lz.after(16, avanzar)
            self._pintar()
        avanzar()

    def _entrar(self, _e=None) -> None:
        self.dentro = True
        if self.activo:
            self.lz.configure(cursor="hand2")
            self._animar(1.0)

    def _salir(self, _e=None) -> None:
        self.dentro = False
        self.lz.configure(cursor="")
        if self.pulsado:
            self.pulsado = False
            self.colocar(*self.caja)
        self._animar(0.0)

    def _presionar(self, _e=None) -> None:
        if not self.activo:
            return
        self.pulsado = True
        x0, y0, x1, y1 = self.caja
        self.lz.scale(self.tag, (x0 + x1) / 2, (y0 + y1) / 2, 0.97, 0.97)

    def _soltar(self, _e=None) -> None:
        if not self.pulsado:
            return
        self.pulsado = False
        self.colocar(*self.caja)
        if self.dentro and self.activo:
            self.comando()


class InterruptorLienzo:
    """Interruptor on/off estilo iOS: título + descripción a la izquierda y, a la derecha,
    una píldora perfecta (sin texto) con una bola blanca que se desliza (ease-out,
    ~150 ms). Encendido = violeta; apagado = gris oscuro con borde. Toda la fila es clicable."""

    ANCHO, ALTO = 46, 26

    def __init__(self, app: "App", variable, titulo: str, detalle: str,
                 al_cambiar: Optional[Callable[[], None]] = None, vista: str = "vista_inicio") -> None:
        self.app, self.lz, self.var, self.al_cambiar = app, app.lz, variable, al_cambiar
        self.tag = f"interruptor{id(self)}"
        self.pos = 1.0 if variable.get() else 0.0
        self.caja = (0.0, 0.0, 0.0, 0.0)
        self.dentro, self.habilitado, self._anim = False, True, None
        lz, C, etiquetas = self.lz, app.C, (self.tag, "ui", vista)
        self.zona = lz.create_polygon(0, 0, 0, 0, smooth=True, splinesteps=10, tags=etiquetas)
        self.titulo = lz.create_text(0, 0, text=titulo, anchor="nw", font=(FUENTE, 13, "bold"),
                                     fill=C["texto"], tags=etiquetas)
        self.detalle = lz.create_text(0, 0, text=detalle, anchor="nw", font=(FUENTE, 11),
                                      fill=C["tenue"], tags=etiquetas)
        # Píldora = 2 círculos + 1 rectángulo (un polígono «suavizado» sale octogonal).
        # Se dibuja dos veces: la de fuera hace de borde de 1 px.
        self.borde = [lz.create_oval(0, 0, 0, 0, width=0, tags=etiquetas),
                      lz.create_oval(0, 0, 0, 0, width=0, tags=etiquetas),
                      lz.create_rectangle(0, 0, 0, 0, width=0, tags=etiquetas)]
        self.pista = [lz.create_oval(0, 0, 0, 0, width=0, tags=etiquetas),
                      lz.create_oval(0, 0, 0, 0, width=0, tags=etiquetas),
                      lz.create_rectangle(0, 0, 0, 0, width=0, tags=etiquetas)]
        self.sombra = lz.create_oval(0, 0, 0, 0, width=0, tags=etiquetas)
        self.bola = lz.create_oval(0, 0, 0, 0, width=0, tags=etiquetas)
        lz.tag_bind(self.tag, "<Enter>", lambda _e: self._hover(True))
        lz.tag_bind(self.tag, "<Leave>", lambda _e: self._hover(False))
        lz.tag_bind(self.tag, "<ButtonRelease-1>", self._alternar)

    def configure(self, state: str = "normal", **_ignorado) -> None:
        self.habilitado = state != "disabled"
        self.pintar()

    def colocar(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.caja = (x0, y0, x1, y1)
        self.lz.coords(self.zona, *_redondeado(x0, y0, x1, y1, 8))
        self.lz.coords(self.titulo, x0 + 16, y0 + 14)
        self.lz.coords(self.detalle, x0 + 16, y0 + 36)
        self.lz.itemconfigure(self.detalle, width=max(80, x1 - x0 - self.ANCHO - 48))
        self.pintar()

    def _pildora(self, piezas, x0: float, y0: float, x1: float, y1: float, color: str) -> None:
        r = (y1 - y0) / 2
        izq, der, centro = piezas
        self.lz.coords(izq, x0, y0, x0 + 2 * r, y1)
        self.lz.coords(der, x1 - 2 * r, y0, x1, y1)
        self.lz.coords(centro, x0 + r, y0, x1 - r, y1)
        for pieza in piezas:
            self.lz.itemconfigure(pieza, fill=color, outline=color)

    def pintar(self) -> None:
        C = self.app.C
        x0, y0, x1, y1 = self.caja
        t = _ease_out(self.pos)
        activo = self.habilitado
        fondo = C["fila_hover"] if self.dentro and activo else C["tarjeta"]
        self.lz.itemconfigure(self.zona, fill=fondo, outline=fondo)
        px1 = x1 - 18
        px0, cy = px1 - self.ANCHO, (y0 + y1) / 2
        h = self.ALTO / 2
        apagado = _mezclar(fondo, "#ffffff", 0.10)
        relleno = _mezclar(apagado, C["violeta"], t) if activo else apagado
        borde = _mezclar(_mezclar(fondo, "#ffffff", 0.20), C["violeta"], t) if activo else apagado
        self._pildora(self.borde, px0 - 1, cy - h - 1, px1 + 1, cy + h + 1, borde)
        self._pildora(self.pista, px0, cy - h, px1, cy + h, relleno)
        r = h - 3
        bx = px0 + h + (self.ANCHO - 2 * h) * t
        self.lz.coords(self.sombra, bx - r - 0.5, cy - r + 1.5, bx + r + 0.5, cy + r + 2.5)
        self.lz.itemconfigure(self.sombra, fill=_mezclar(relleno, "#000000", 0.30))
        self.lz.coords(self.bola, bx - r, cy - r, bx + r, cy + r)
        self.lz.itemconfigure(self.bola, fill="#ffffff" if activo else C["tenue"])
        self.lz.itemconfigure(self.titulo, fill=C["texto"] if activo else C["tenue"])

    def _hover(self, dentro: bool) -> None:
        self.dentro = dentro
        self.lz.configure(cursor="hand2" if dentro and self.habilitado else "")
        self.pintar()

    def _alternar(self, _e=None) -> None:
        if not self.habilitado:
            return
        self.var.set(not self.var.get())
        if self.al_cambiar:
            self.al_cambiar()
        objetivo = 1.0 if self.var.get() else 0.0
        if self._anim:
            self.lz.after_cancel(self._anim)

        def avanzar() -> None:
            paso = 0.125
            if abs(self.pos - objetivo) <= paso:
                self.pos, self._anim = objetivo, None
            else:
                self.pos += paso if objetivo > self.pos else -paso
                self._anim = self.lz.after(16, avanzar)
            self.pintar()
        avanzar()


class NavLateral:
    """Menú de la barra lateral (como Moonly Stream): icono + nombre + cifra a la
    derecha; el elegido es una píldora rellena con borde fino."""

    ALTO = 42

    def __init__(self, app: "App", elementos: Tuple[Tuple[str, str], ...],
                 al_elegir: Callable[[int], None]) -> None:
        self.app, self.lz, self.al_elegir = app, app.lz, al_elegir
        self.elegida, self.encima = 0, None
        self.cajas: List[Tuple[float, float, float, float]] = []
        C, lz = app.C, app.lz
        self.filas = []
        for i, (icono, nombre) in enumerate(elementos):
            tag = f"nav{id(self)}_{i}"
            fondo = lz.create_polygon(0, 0, 0, 0, smooth=True, splinesteps=10, tags=("ui", "nav", tag))
            ico = lz.create_text(0, 0, text=icono, anchor="w", font=(FUENTE, 14), tags=("ui", "nav", tag))
            txt = lz.create_text(0, 0, text=nombre, anchor="w", font=(FUENTE, 13, "bold"), tags=("ui", "nav", tag))
            cifra = lz.create_text(0, 0, text="", anchor="e", font=(FUENTE, 12), tags=("ui", "nav", tag))
            lz.tag_bind(tag, "<ButtonRelease-1>", lambda _e, i=i: self.elegir(i))
            lz.tag_bind(tag, "<Enter>", lambda _e, i=i: self._hover(i))
            lz.tag_bind(tag, "<Leave>", lambda _e: self._hover(None))
            self.filas.append((fondo, ico, txt, cifra))

    def colocar(self, x0: float, y0: float, x1: float) -> None:
        self.cajas = []
        for i, (fondo, ico, txt, cifra) in enumerate(self.filas):
            y = y0 + i * (self.ALTO + 8)
            self.cajas.append((x0, y, x1, y + self.ALTO))
            self.lz.coords(fondo, *_redondeado(x0, y, x1, y + self.ALTO, 10))
            self.lz.coords(ico, x0 + 14, y + self.ALTO / 2)
            self.lz.coords(txt, x0 + 42, y + self.ALTO / 2)
            self.lz.coords(cifra, x1 - 14, y + self.ALTO / 2)
        self.pintar()

    def cifra(self, i: int, texto: str) -> None:
        self.lz.itemconfigure(self.filas[i][3], text=texto)

    def pintar(self) -> None:
        C = self.app.C
        for i, (fondo, ico, txt, cifra) in enumerate(self.filas):
            elegida, encima = i == self.elegida, i == self.encima
            relleno = C["nav_sel"] if elegida else C["nav_hover"] if encima else ""
            self.lz.itemconfigure(fondo, fill=relleno, outline=C["nav_borde"] if elegida else relleno)
            self.lz.itemconfigure(txt, fill="#ffffff" if elegida else C["rail_texto"])
            self.lz.itemconfigure(ico, fill="#ffffff" if elegida else C["rail_texto"])
            self.lz.itemconfigure(cifra, fill=C["rail_texto"] if elegida else C["rail_tenue"])

    def _hover(self, i: Optional[int]) -> None:
        self.encima = i
        self.lz.configure(cursor="hand2" if i is not None else "")
        self.pintar()

    def elegir(self, i: int) -> None:
        if i != self.elegida:
            self.elegida = i
            self.pintar()
            self.al_elegir(i)


def leer_ajustes() -> Dict[str, object]:
    ajustes: Dict[str, object] = {"minimizar": True, "parar_en_tope": True, "nube": None,
                                  "compartir": True}
    with contextlib.suppress(OSError, ValueError):
        ajustes.update(json.loads(AJUSTES.read_text("utf-8")))
    return ajustes


def guardar_ajustes(ajustes: Dict[str, object]) -> None:
    with contextlib.suppress(OSError):
        AJUSTES.parent.mkdir(parents=True, exist_ok=True)
        AJUSTES.write_text(json.dumps(ajustes, indent=1), "utf-8")


def _duracion(segundos: float) -> str:
    minutos = int(segundos // 60)
    return f"{minutos // 60} h {minutos % 60:02d} min" if minutos >= 60 else f"{minutos} min"


def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


class App:
    C = {  # tokens al estilo Moonly Stream (plano, neutros zinc) con el morado del logo
        "fondo": "#0d0620",        # fondo de la ventana (se ve en la barra lateral, animado)
        "panel": "#0b0b0e", "tarjeta": "#121216", "borde": "#26262b", "brillo": "#26262b",
        "sombra": "#000000", "texto": "#fafafa", "suave": "#a1a1aa", "tenue": "#71717a",
        "acento": "#9d7bff", "violeta": "#6b35f0", "logo": "#5518e7", "indigo": "#6366f1",
        "azul": "#3b82f6", "exito": "#22c55e", "aviso": "#f59e0b", "peligro": "#ef4444",
        "rejilla": "#160b33", "fila_hover": "#18181d", "apagado": "#1c1c21", "barra": "#27272a",
        "rail_borde": "#2c1a5c", "rail_texto": "#d9d0ff", "rail_tenue": "#8f82c4",
        "nav_sel": "#2a1670", "nav_borde": "#5a3fd0", "nav_hover": "#1d0f4d",
    }
    FASE_COLOR = {"Detenida": "tenue", "Jugando": "exito", "En el lobby": "exito", "Pausada": "aviso",
                  "Error": "peligro", "Terminado": "tenue"}
    FASES_QUIETAS = ("Detenida", "Terminado", "Error", "Pausada")
    CELDA = 40          # tamaño de la cuadrícula del fondo
    MARGEN = 12         # aire alrededor de la barra lateral y del panel
    RAIL = 212          # ancho de la barra lateral
    VERSION = "1.3.0"
    FPS_MS = 100        # 10 fps con la ventana delante (la cuadrícula va en subpíxeles: se ve fluida)
    FPS_FONDO_MS = 250  # 4 fps si la ventana está visible pero detrás de otra
    DIAS_GRAFICA = 14

    def __init__(self) -> None:
        global _OYENTE, _ESTADO, _SELECTOR_UI
        if SISTEMA == "windows":
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(2)  # ventana nítida en pantallas con escala
            except Exception:
                pass
        import tkinter as tk
        self.tk = tk
        self.raiz = tk.Tk()
        self.raiz.title("Moonly Animals")
        self.raiz.configure(bg=self.C["fondo"])
        self.raiz.geometry("800x640")
        self.raiz.minsize(720, 600)
        try:  # logo de Moonly como icono de la ventana y en la barra lateral
            self.logo = tk.PhotoImage(data=LOGO_PNG)
            self.logo_mini = self.logo.subsample(3)  # 40 px
            self.raiz.iconphoto(True, self.logo)
        except Exception:  # noqa: BLE001 — Tk antiguo sin PNG: sin logo, nada más
            self.logo = self.logo_mini = None
        self.cola: "queue.Queue[tuple]" = queue.Queue()
        self.hilo: Optional[threading.Thread] = None
        self.control: Optional[Control] = None
        self.inicio: Optional[float] = None
        self.partidas = 0
        self.historial = Historial()
        self.actividad: List[Tuple[str, str]] = []
        self.vista = 0
        self.quieto = _movimiento_reducido()
        self.desfase, self.tiempo = 0.0, 0.0
        self._reloj_fondo = time.monotonic()
        try:  # fondo en imagen (numpy/opencv); si faltara, queda la cuadrícula dibujada
            if np is None:
                cargar_librerias()
            self.fondo_vivo: Optional[FondoAnimado] = FondoAnimado(self.C, self.CELDA)
            self.foto_fondo = tk.PhotoImage(width=1, height=1)
        except Exception:  # noqa: BLE001
            self.fondo_vivo = None
        self.color_estado, self.latiendo = self.C["tenue"], False
        self._maquetar_pendiente = None

        _OYENTE = lambda m: self.cola.put(("log", m))
        _ESTADO = lambda fase, detalle: self.cola.put(("estado", fase, detalle))
        _SELECTOR_UI = self._seleccion_desde_hilo

        ajustes = leer_ajustes()
        self.minimizar = tk.BooleanVar(value=ajustes["minimizar"])
        self.parar_en_tope = tk.BooleanVar(value=ajustes["parar_en_tope"])
        self.nube = tk.BooleanVar(value=COMPARTIDOS != DATOS)
        self.compartir = tk.BooleanVar(value=ajustes["compartir"])
        self._construir()
        self._fijar_estado("Detenida", "Pulsa INICIAR: la macro sabe dónde está el juego y sigue sola")
        self.raiz.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.raiz.after(100, self._procesar_cola)
        self.raiz.after(1000, self._reloj)
        self.raiz.after(self.FPS_MS, self._animar_fondo)

    # ----------------------------- construcción -----------------------------
    def _activar(self, boton, activo: bool) -> None:
        boton.set_activo(activo)

    def _guardar_ajustes(self) -> None:
        guardar_ajustes({"minimizar": self.minimizar.get(), "parar_en_tope": self.parar_en_tope.get(),
                         "nube": str(COMPARTIDOS) if COMPARTIDOS != DATOS else None,
                         "compartir": self.compartir.get()})
        if self.control is not None:  # se aplica también con la macro en marcha
            self.control.compartir = self.compartir.get()

    def _texto_nube(self) -> str:
        if COMPARTIDOS == DATOS:
            nubes = nubes_detectadas()
            if nubes:
                return "Opcional: historial e imágenes en " + " / ".join(dict.fromkeys(n for n, _ in nubes))
            return "Opcional: elige la carpeta de tu nube (OneDrive, Drive, iCloud…)"
        nombre = next((n for n, r in nubes_detectadas() if r == COMPARTIDOS.parent), None)
        return f"Sincronizado en {nombre or COMPARTIDOS.parent.name} › {NOMBRE_CARPETA_NUBE}"

    def _elegir_nube(self) -> Optional[Path]:
        """Nube detectada (si hay una) o la que elija el usuario."""
        nubes = nubes_detectadas()
        if len(nubes) == 1:
            return nubes[0][1]
        from tkinter import filedialog
        inicial = str(nubes[0][1]) if nubes else str(Path.home())
        elegida = filedialog.askdirectory(
            parent=self.raiz, initialdir=inicial, mustexist=True,
            title="Elige la carpeta de tu nube (OneDrive, Google Drive, iCloud Drive, Dropbox…)")
        return Path(elegida) if elegida else None

    def _cambiar_nube(self) -> None:
        """Activa o desactiva la nube moviendo historial e imágenes calibradas."""
        global COMPARTIDOS, PLANTILLAS_USUARIO, HISTORIAL
        if self.nube.get():
            raiz_nube = self._elegir_nube()
            if raiz_nube is None:
                self.nube.set(False)
                self.sw_nube.pintar()
                return
            destino = raiz_nube / NOMBRE_CARPETA_NUBE
        else:
            destino = DATOS
        origen = COMPARTIDOS
        try:
            destino.mkdir(parents=True, exist_ok=True)
            if (origen / "plantillas").is_dir():
                (destino / "plantillas").mkdir(exist_ok=True)
                for archivo in (origen / "plantillas").iterdir():
                    if archivo.is_file() and not (destino / "plantillas" / archivo.name).exists():
                        shutil.copy2(archivo, destino / "plantillas" / archivo.name)
            self.historial.mudar(destino / "historial.json")
        except OSError as error:
            self.cola.put(("log", f"✖ No pude usar esa carpeta: {error}"))
            self.nube.set(origen != DATOS)
            self.sw_nube.pintar()
            return
        COMPARTIDOS, PLANTILLAS_USUARIO, HISTORIAL = (destino, destino / "plantillas",
                                                      destino / "historial.json")
        self._guardar_ajustes()
        self.lz.itemconfigure(self.sw_nube.detalle, text=self._texto_nube())
        self.cola.put(("log", "☁ Datos en la nube: " + str(destino) if destino != DATOS
                       else "Datos guardados solo en este equipo."))
        self._pedir_maquetado()

    def _construir(self) -> None:
        tk, C = self.tk, self.C
        self.lz = lz = tk.Canvas(self.raiz, bg=C["fondo"], highlightthickness=0, bd=0)
        lz.pack(fill="both", expand=True)

        # --- Barra lateral: logo, nombre, menú y versión ---
        self.rail = lz.create_polygon(0, 0, 0, 0, smooth=True, splinesteps=12, fill="",
                                      outline=C["rail_borde"], tags="ui")
        self.i_logo = lz.create_image(0, 0, image=self.logo_mini, anchor="nw", tags="ui") \
            if self.logo_mini else None
        self.t_titulo = lz.create_text(0, 0, text="Moonly Animals", anchor="w", fill="#ffffff",
                                       font=(FUENTE, 16, "bold"), tags="ui")
        self.t_seccion = lz.create_text(0, 0, text="M A C R O", anchor="w", fill=C["rail_tenue"],
                                        font=(FUENTE, 10, "bold"), tags="ui")
        self.nav = NavLateral(self, (("▶", "Inicio"), ("▥", "Estadísticas"), ("⚙", "Ajustes")),
                              self._cambiar_vista)
        tecla = "fn + F10" if SISTEMA == "mac" else "F10"
        self.chip = lz.create_polygon(0, 0, 0, 0, smooth=True, fill=C["nav_hover"], outline=C["rail_borde"],
                                      tags="ui")
        self.t_chip = lz.create_text(0, 0, text=tecla, anchor="w", fill=C["rail_texto"],
                                     font=(FUENTE_MONO, 10, "bold"), tags="ui")
        self.t_pie = lz.create_text(0, 0, text="detiene la macro", anchor="w", fill=C["rail_tenue"],
                                    font=(FUENTE, 11), tags="ui")
        self.t_version = lz.create_text(0, 0, text=f"v{self.VERSION}", anchor="w", fill=C["rail_tenue"],
                                        font=(FUENTE_MONO, 10), tags="ui")

        # --- Panel principal ---
        self.panel = lz.create_polygon(0, 0, 0, 0, smooth=True, splinesteps=12, fill=C["panel"],
                                       outline=C["borde"], tags="panel")
        # Franja de estado (arriba del panel, en todas las vistas)
        self.halo = lz.create_oval(0, 0, 0, 0, width=0, tags="ui")
        self.punto = lz.create_oval(0, 0, 0, 0, width=0, tags="ui")
        self.t_fase = lz.create_text(0, 0, anchor="nw", fill=C["texto"], font=(FUENTE, 16, "bold"), tags="ui")
        self.t_detalle = lz.create_text(0, 0, anchor="nw", fill=C["suave"], font=(FUENTE, 12), tags="ui")
        self.t_hoy = lz.create_text(0, 0, anchor="nw", fill=C["suave"], font=(FUENTE, 12), tags="ui")
        self.t_sesion = lz.create_text(0, 0, anchor="ne", fill=C["tenue"], font=(FUENTE_MONO, 11), tags="ui")
        self.barra_fondo = lz.create_polygon(0, 0, 0, 0, smooth=True, fill=C["barra"], outline="", tags="ui")
        self.barra = lz.create_polygon(0, 0, 0, 0, smooth=True, fill=C["violeta"], outline="", tags="ui")
        self.linea_estado = lz.create_line(0, 0, 0, 0, fill=C["borde"], tags="ui")
        self.t_vista = lz.create_text(0, 0, anchor="nw", fill=C["texto"], font=(FUENTE, 20, "bold"), tags="ui")

        # --- Inicio ---
        vi = ("ui", "vista_inicio")
        self.btn_iniciar = BotonLienzo(lz, "▶   INICIAR", self.alternar, "verde", (FUENTE, 17, "bold"),
                                       C["panel"], radio=10)
        lz.addtag_withtag("vista_inicio", self.btn_iniciar.tag)
        self.t_actividad = lz.create_text(0, 0, text="Actividad", anchor="nw", fill=C["texto"],
                                          font=(FUENTE, 13, "bold"), tags=vi)
        self.lineas_actividad = [
            (lz.create_oval(0, 0, 0, 0, width=0, tags=vi),
             lz.create_text(0, 0, anchor="w", fill=C["suave"], font=(FUENTE, 12), tags=vi))
            for _ in range(8)]

        # --- Ajustes ---
        va = "vista_ajustes"
        self.sw_tope = InterruptorLienzo(self, self.parar_en_tope, "Parar en el máximo diario",
                                         "Cuando la partida ya no da XP, se apaga sola",
                                         self._guardar_ajustes, va)
        self.sw_minimizar = InterruptorLienzo(self, self.minimizar, "Ocultar esta ventana al jugar",
                                              "Para no tapar el juego", self._guardar_ajustes, va)
        self.sw_compartir = InterruptorLienzo(
            self, self.compartir, "Compartir el ordenador",
            f"Si usas el ratón o el teclado se aparta; sigue tras {CONFIG['segundos_para_seguir']:.0f} s sin usarlos",
            self._guardar_ajustes, va)
        self.sw_nube = InterruptorLienzo(self, self.nube, "Guardar en la nube", self._texto_nube(),
                                         self._cambiar_nube, va)
        self.t_ajustes_info = lz.create_text(
            0, 0, anchor="nw", fill=C["tenue"], font=(FUENTE, 11), tags=("ui", va),
            text="El juego solo acepta el ratón y el teclado reales con su ventana delante, así que "
                 "la macro no puede usar otros propios: con «Compartir el ordenador» se aparta "
                 "mientras lo usas y deja el puntero donde lo tenías. La nube es opcional: historial "
                 "e imágenes en la carpeta «Moonly Animals» de tu OneDrive, Google Drive, iCloud o Dropbox.")

        # --- Estadísticas (se dibujan en _pintar_estadisticas) ---
        lz.bind("<Configure>", lambda _e: self._pedir_maquetado())

    VISTAS = ("Inicio", "Estadísticas", "Ajustes")

    def _cambiar_vista(self, i: int) -> None:
        self.vista = i
        self._pedir_maquetado()

    # ------------------------------ maquetado ------------------------------
    def _pedir_maquetado(self) -> None:
        if self._maquetar_pendiente:
            self.raiz.after_cancel(self._maquetar_pendiente)
        self._maquetar_pendiente = self.raiz.after(10, self._maquetar)

    def _tarjeta(self, x0: float, y0: float, x1: float, y1: float, tag: str = "tarjeta") -> None:
        """Superficie plana (Moonly Stream): relleno sólido y borde fino, 10 px de radio."""
        C, lz = self.C, self.lz
        lz.create_polygon(*_redondeado(x0, y0, x1, y1, 10), smooth=True, splinesteps=12,
                          fill=C["tarjeta"], outline=C["borde"], tags=("tarjeta", tag))

    def _maquetar(self) -> None:
        self._maquetar_pendiente = None
        lz, m = self.lz, self.MARGEN
        W, H = lz.winfo_width(), lz.winfo_height()
        if W < 50 or H < 50:
            return
        self._dibujar_fondo(W, H)
        lz.delete("tarjeta", "stats")

        # Barra lateral
        rx0, rx1 = m, m + self.RAIL
        lz.coords(self.rail, *_redondeado(rx0, m, rx1, H - m, 16))
        if self.i_logo is not None:
            lz.coords(self.i_logo, rx0 + 16, m + 18)
        lz.coords(self.t_titulo, rx0 + (66 if self.i_logo is not None else 18), m + 38)
        lz.coords(self.t_seccion, rx0 + 20, m + 96)
        self.nav.colocar(rx0 + 10, m + 114, rx1 - 10)
        total = len(self.historial.partidas)
        self.nav.cifra(1, _miles(total) if total else "")
        y_pie = H - m - 58
        lz.coords(self.t_chip, rx0 + 26, y_pie)
        b = lz.bbox(self.t_chip) or (0, 0, rx0 + 80, 0)
        lz.coords(self.chip, *_redondeado(rx0 + 16, y_pie - 12, b[2] + 10, y_pie + 12, 7))
        lz.coords(self.t_pie, b[2] + 18, y_pie)
        lz.coords(self.t_version, rx0 + 20, H - m - 24)

        # Panel principal
        px0, px1, py0, py1 = rx1 + m, W - m, m, H - m
        lz.coords(self.panel, *_redondeado(px0, py0, px1, py1, 16))
        x0, x1 = px0 + 24, px1 - 24
        y = self._maquetar_estado(px0, px1, x0, x1, py0)
        lz.coords(self.t_vista, x0, y + 22)
        lz.itemconfigure(self.t_vista, text=self.VISTAS[self.vista])
        y += 68
        lz.itemconfigure("vista_inicio", state="normal" if self.vista == 0 else "hidden")
        lz.itemconfigure("vista_ajustes", state="normal" if self.vista == 2 else "hidden")
        if self.vista == 0:
            self._maquetar_inicio(x0, x1, y, py1 - 20)
        elif self.vista == 1:
            self._pintar_estadisticas(x0, x1, y, py1 - 20)
        else:
            self._maquetar_ajustes(x0, x1, y, py1 - 20)
        # Orden de capas: fondo → panel → tarjetas → contenido
        lz.tag_raise("rejilla", "aurora")
        lz.tag_raise("panel", "rejilla")
        lz.tag_raise("tarjeta", "panel")
        lz.tag_raise("ui", "tarjeta")
        lz.tag_raise("stats", "tarjeta")
        lz.tag_raise(self.punto, self.halo)
        for fondo, *textos in self.nav.filas:
            for item in textos:
                lz.tag_raise(item, fondo)

    def _maquetar_estado(self, px0: float, px1: float, x0: float, x1: float, y: float) -> float:
        """Franja de arriba (como «Watching…» en Moonly Stream): estado, hoy y progreso."""
        lz = self.lz
        self.centro_punto = (x0 + 6, y + 34)
        lz.coords(self.punto, x0, y + 28, x0 + 12, y + 40)
        lz.coords(self.t_fase, x0 + 24, y + 21)
        lz.coords(self.t_sesion, x1, y + 25)
        lz.coords(self.t_detalle, x0, y + 52)
        lz.itemconfigure(self.t_detalle, width=x1 - x0)
        abajo = (lz.bbox(self.t_detalle) or (0, 0, 0, y + 70))[3]
        lz.coords(self.t_hoy, x0, abajo + 8)
        by = abajo + 36
        self.caja_barra = (x0, by, x1, by + 6)
        lz.coords(self.barra_fondo, *_redondeado(x0, by, x1, by + 6, 3))
        self._pintar_hoy()
        fin = by + 22 if (self.historial.maximo_diario() or self.historial.tope_hoy()) else abajo + 38
        lz.coords(self.linea_estado, px0 + 1, fin, px1 - 1, fin)
        return fin

    def _maquetar_inicio(self, x0: float, x1: float, y: float, fin: float) -> None:
        lz = self.lz
        self.btn_iniciar.colocar(x0, y, x1, y + 56)
        y += 56 + 18
        self._tarjeta(x0, y, x1, max(fin, y + 80))
        lz.coords(self.t_actividad, x0 + 18, y + 14)
        fila = y + 52
        for punto, texto in self.lineas_actividad:
            visible = fila < fin - 14
            lz.coords(punto, x0 + 20, fila - 3, x0 + 26, fila + 3)
            lz.coords(texto, x0 + 38, fila)
            lz.itemconfigure(texto, width=x1 - x0 - 58)
            for item in (punto, texto):
                lz.itemconfigure(item, state="normal" if visible else "hidden")
            fila += 28
        self._pintar_actividad()

    def _maquetar_ajustes(self, x0: float, x1: float, y: float, fin: float) -> None:
        lz = self.lz
        filas = (self.sw_tope, self.sw_compartir, self.sw_minimizar, self.sw_nube)
        alto = 74
        self._tarjeta(x0, y, x1, y + alto * len(filas) + 8)
        for i, sw in enumerate(filas):
            fy = y + 4 + i * alto
            sw.colocar(x0 + 4, fy, x1 - 4, fy + alto)
            if i:
                lz.create_line(x0 + 16, fy, x1 - 16, fy, fill=self.C["borde"], tags=("tarjeta",))
        y += alto * len(filas) + 8 + 16
        lz.coords(self.t_ajustes_info, x0 + 2, y)
        lz.itemconfigure(self.t_ajustes_info, width=x1 - x0 - 4)

    def _pintar_hoy(self) -> None:
        hoy = self.historial.dias().get(Historial._dia(time.time()), {})
        partidas, xp = hoy.get("partidas", 0), hoy.get("xp", 0)
        maximo = self.historial.maximo_diario()
        texto = f"Hoy: {partidas} partida{'s' if partidas != 1 else ''}"
        if hoy.get("xp_leida"):
            texto += f" · {_miles(xp)} XP"
        if hoy.get("tope_en") is not None:
            texto += " · máximo alcanzado"
        elif maximo:
            texto += f" de {_miles(maximo)}"
        self.lz.itemconfigure(self.t_hoy, text=texto)
        x0, y0, x1, y1 = getattr(self, "caja_barra", (0, 0, 0, 0))
        fraccion = 1.0 if hoy.get("tope_en") is not None else (min(1.0, xp / maximo) if maximo else 0.0)
        # La barra de progreso solo tiene sentido cuando ya se conoce el máximo diario
        con_barra = bool(maximo or hoy.get("tope_en") is not None)
        self.lz.itemconfigure(self.barra_fondo, state="normal" if con_barra else "hidden")
        if fraccion > 0.02:
            self.lz.coords(self.barra, *_redondeado(x0, y0, x0 + (x1 - x0) * fraccion, y1, 4))
            self.lz.itemconfigure(self.barra, state="normal" if con_barra else "hidden",
                                  fill=self.C["exito"] if fraccion >= 1 else self.C["violeta"])
        else:
            self.lz.itemconfigure(self.barra, state="hidden")

    def _pintar_actividad(self) -> None:
        C = self.C
        recientes = self.actividad[-len(self.lineas_actividad):][::-1]
        for i, (punto, texto) in enumerate(self.lineas_actividad):
            if i < len(recientes):
                msg, tipo = recientes[i]
                color = {"ok": C["exito"], "error": C["peligro"], "aviso": C["aviso"],
                         "partida": C["acento"]}.get(tipo, C["tenue"])
                self.lz.itemconfigure(texto, text=msg, fill=C["texto"] if i == 0 else C["suave"])
                self.lz.itemconfigure(punto, fill=color)
            else:
                self.lz.itemconfigure(texto, text="")
                self.lz.itemconfigure(punto, fill=C["tarjeta"])

    # ---------------------------- estadísticas ------------------------------
    def _pintar_estadisticas(self, x0: float, x1: float, y: float, H: float) -> None:
        C, lz, h = self.C, self.lz, self.historial
        dias = h.dias()
        total = len(h.partidas)
        xp_total = sum(p["xp"] or 0 for p in h.partidas)
        maximo = h.maximo_diario()
        t = ("stats",)

        # Tres cifras
        cifras = (("Partidas", _miles(total)), ("XP ganada", _miles(xp_total) if xp_total else "—"),
                  ("Máximo diario", _miles(maximo) if maximo else "—"))
        ancho = (x1 - x0 - 2 * 10) / 3
        for i, (nombre, valor) in enumerate(cifras):
            cx = x0 + i * (ancho + 10)
            self._tarjeta(cx, y, cx + ancho, y + 78, "stats")
            lz.create_text(cx + 16, y + 14, text=nombre.upper(), anchor="nw", fill=C["tenue"],
                           font=(FUENTE, 9, "bold"), tags=t)
            lz.create_text(cx + 16, y + 34, text=valor, anchor="nw", fill=C["texto"],
                           font=(FUENTE, 20, "bold"), tags=t)
        y += 78 + 16

        # Gráfica: XP por día (o partidas, si aún no hay XP leída)
        hoy = time.time()
        claves = [Historial._dia(hoy - 86400 * i) for i in range(self.DIAS_GRAFICA - 1, -1, -1)]
        con_xp = any(dias.get(k, {}).get("xp_leida") for k in claves)
        valores = [(dias.get(k, {}).get("xp", 0) if con_xp else dias.get(k, {}).get("partidas", 0)) for k in claves]
        alto_g = max(110, min(210, H - y - 70 - 16 - 70))  # H = borde inferior útil
        self._tarjeta(x0, y, x1, y + alto_g + 70, "stats")
        lz.create_text(x0 + 18, y + 14, text=("XP POR DÍA" if con_xp else "PARTIDAS POR DÍA") + f" · {self.DIAS_GRAFICA} DÍAS", anchor="nw",
                       fill=C["tenue"], font=(FUENTE, 10, "bold"), tags=t)
        if con_xp and maximo:
            # Leyenda de la línea discontinua, arriba a la derecha (no tapa las barras)
            lz.create_text(x1 - 18, y + 14, text="máximo diario", anchor="ne",
                           fill=C["exito"], font=(FUENTE, 10), tags=t)
            lz.create_line(x1 - 132, y + 21, x1 - 114, y + 21, fill=C["exito"], dash=(4, 3), tags=t)
        else:
            lz.create_text(x1 - 18, y + 14, text=f"últimos {self.DIAS_GRAFICA} días", anchor="ne",
                           fill=C["tenue"], font=(FUENTE, 10), tags=t)
        gx0, gx1, gy0, gy1 = x0 + 18, x1 - 18, y + 52, y + alto_g + 20
        tope = max(valores + ([maximo] if con_xp and maximo else []) + [1]) * 1.12  # aire arriba
        paso = (gx1 - gx0) / len(valores)
        for i, v in enumerate(valores):
            bx = gx0 + i * paso
            ancho_barra = max(4.0, paso * 0.62)
            bx0, bx1 = bx + (paso - ancho_barra) / 2, bx + (paso + ancho_barra) / 2
            alto = (gy1 - gy0) * v / tope
            es_hoy = i == len(valores) - 1
            lz.create_polygon(*_redondeado(bx0, gy0, bx1, gy1, 3), smooth=True,
                              fill=_mezclar(C["tarjeta"], C["barra"], 0.55), outline="", tags=t)
            if v:
                color = C["acento"] if es_hoy else C["violeta"]
                if con_xp and dias.get(claves[i], {}).get("tope_en") is not None:  # día con el máximo
                    color = C["exito"]
                lz.create_polygon(*_redondeado(bx0, gy1 - max(alto, 6), bx1, gy1, 3), smooth=True,
                                  fill=color, outline="", tags=t)
                if es_hoy:  # solo la cifra de hoy: las demás se leen con la línea del máximo
                    lz.create_text((bx0 + bx1) / 2, gy1 - max(alto, 6) - 9, tags=t, fill=C["suave"],
                                   font=(FUENTE, 8), text=(f"{v / 1000:.1f}k" if v >= 1000 else str(v)))
            dia = time.localtime(hoy - 86400 * (len(valores) - 1 - i))
            lz.create_text((bx0 + bx1) / 2, gy1 + 14, text=str(dia.tm_mday), tags=t,
                           fill=C["texto"] if es_hoy else C["tenue"], font=(FUENTE, 9, "bold" if es_hoy else ""))
        if con_xp and maximo:
            ly = gy1 - (gy1 - gy0) * maximo / tope
            lz.create_line(gx0, ly, gx1, ly, fill=C["exito"], dash=(4, 4), tags=t)
        y += alto_g + 70 + 16

        # Lo que tarda en llegar al máximo
        topes = [d for d in dias.values() if d["tope_en"] is not None]
        if topes:
            medio = sum(d["tope_en"] for d in topes) / len(topes)
            partidas = round(sum(d["partidas_tope"] for d in topes) / len(topes))
            linea1 = f"Llegas al máximo diario en {_duracion(medio)}"
            linea2 = f"unas {partidas} partidas · media de {len(topes)} día{'s' if len(topes) != 1 else ''}"
        elif con_xp:
            linea1 = "Aún no se ha llegado al máximo diario"
            linea2 = "Cuando las partidas dejen de dar XP verás aquí cuánto se tarda"
        else:
            linea1 = "La XP se cuenta desde ahora"
            linea2 = "Las partidas anteriores solo constan en el recuento"
        self._tarjeta(x0, y, x1, y + 70, "stats")
        lz.create_text(x0 + 18, y + 16, text=linea1, anchor="nw", fill=C["texto"],
                       font=(FUENTE, 13, "bold"), tags=t)
        lz.create_text(x0 + 18, y + 40, text=linea2, anchor="nw", fill=C["tenue"], font=(FUENTE, 11),
                       width=x1 - x0 - 36, tags=t)

    def _dibujar_fondo(self, W: int, H: int) -> None:
        """Auroras suaves (círculos concéntricos fundidos) y una cuadrícula que se
        desvanece hacia los bordes. Todo con colores mezclados: Tk no tiene alfa."""
        C, lz, n = self.C, self.lz, self.CELDA
        lz.delete("aurora", "rejilla")
        self.desfase = 0.0
        if self.fondo_vivo is not None:
            try:
                self.fondo_vivo.redimensionar(W, H)
                self.foto_fondo.configure(width=W, height=H)
                self._poner_fondo()
                lz.create_image(0, 0, image=self.foto_fondo, anchor="nw", tags=("aurora", "rejilla"))
                lz.tag_lower("aurora")
                return
            except Exception as e:  # noqa: BLE001
                logging.getLogger("macro").debug("Fondo animado desactivado: %s", e)
                self.fondo_vivo = None
        for cx, cy, radio, color in ((W * 0.05, -20, 340, "#3d17a8"), (W * 0.15, H + 30, 360, "#26106e")):
            pasos = 10
            for i in range(pasos):
                r = radio * (1 - i / pasos)
                tono = _mezclar(C["fondo"], color, (i + 1) / pasos * 0.55)
                lz.create_oval(cx - r, cy - r, cx + r, cy + r, fill=tono, outline="", tags="aurora")
        lz.tag_lower("aurora")
        cx, cy = W / 2, H / 2
        for x in range(-n, W + n, n):
            t = min(1.0, abs(x - cx) / (W * 0.62)) ** 1.6
            lz.create_line(x, -n, x, H + n, fill=_mezclar(C["rejilla"], C["fondo"], t), tags="rejilla")
        for yy in range(-n, H + n, n):
            t = min(1.0, abs(yy - cy) / (H * 0.62)) ** 1.6
            lz.create_line(-n, yy, W + n, yy, fill=_mezclar(C["rejilla"], C["fondo"], t), tags="rejilla")

    # ----------------------------- animación --------------------------------
    def _poner_fondo(self) -> None:
        # «put» y no configure(data=…): con configure Tk guarda cada cuadro y la memoria
        # crecía ~1 MB por cuadro hasta que el programa se cerraba solo.
        self.foto_fondo.tk.call(self.foto_fondo.name, "put", self.fondo_vivo.cuadro(self.tiempo),
                                "-format", "ppm")

    def _animar_fondo(self) -> None:
        """Un único temporizador: fondo vivo y latido del punto de estado. 10 fps con la
        ventana delante, 4 fps si está detrás y nada si está minimizada u oculta
        (jugando con «Ocultar esta ventana» la macro no gasta CPU en esto)."""
        try:
            espera = self._paso_fondo()
        except Exception:  # noqa: BLE001 — un fallo puntual no debe parar la animación
            logging.getLogger("macro").exception("Fallo en la animación del fondo")
            espera = 500
        self.raiz.after(espera, self._animar_fondo)

    def _paso_fondo(self) -> int:
        ahora = time.monotonic()
        visible = self.raiz.state() == "normal" and bool(self.raiz.winfo_viewable())
        try:
            delante = visible and self.raiz.focus_displayof() is not None
        except KeyError:  # Tk a veces da el foco a un widget interno que Python no conoce
            delante = visible
        self.tiempo += min(ahora - self._reloj_fondo, 0.5)
        self._reloj_fondo = ahora
        if visible and self.fondo_vivo is not None and self.fondo_vivo.W:
            if not self.quieto:
                try:
                    self._poner_fondo()
                except Exception as e:  # noqa: BLE001
                    logging.getLogger("macro").debug("Fondo animado desactivado: %s", e)
                    self.fondo_vivo = None
                    self._pedir_maquetado()
            self._latido()
        elif delante:
            if not self.quieto:
                paso = 1.0
                self.lz.move("rejilla", paso, paso)
                self.desfase += paso
                if self.desfase >= self.CELDA:
                    self.lz.move("rejilla", -self.CELDA, -self.CELDA)
                    self.desfase -= self.CELDA
            self._latido()
        return self.FPS_MS if delante else self.FPS_FONDO_MS if visible else 500

    def _latido(self) -> None:
        cx, cy = getattr(self, "centro_punto", (0, 0))
        if not self.latiendo or self.quieto:
            self.lz.coords(self.halo, cx - 6, cy - 6, cx + 6, cy + 6)
            self.lz.itemconfigure(self.halo, fill=_mezclar(self.color_estado, self.C["panel"], 0.7))
            return
        fase = (self.tiempo % 1.6) / 1.6
        r = 6 + 9 * _ease_out(fase)
        self.lz.coords(self.halo, cx - r, cy - r, cx + r, cy + r)
        self.lz.itemconfigure(self.halo, fill=_mezclar(self.color_estado, self.C["panel"], 0.45 + 0.55 * fase))

    # ------------------------------- estado ---------------------------------
    def _fijar_estado(self, fase: str, detalle: str = "") -> None:
        C = self.C
        self.color_estado = C[self.FASE_COLOR.get(fase, "acento")]
        self.latiendo = fase not in self.FASES_QUIETAS
        self.lz.itemconfigure(self.punto, fill=self.color_estado)
        self.lz.itemconfigure(self.t_fase, text=fase)
        self.lz.itemconfigure(self.t_detalle, text=detalle, fill=C["peligro"] if fase == "Error" else C["suave"])
        if fase == "Jugando":
            m = re.search(r"#(\d+)", detalle)
            if m:
                self.partidas = int(m.group(1))
        self._actualizar_stats()
        self._pedir_maquetado()  # el detalle puede ocupar más o menos líneas; «Hoy» cambia

    def _actualizar_stats(self) -> None:
        if self.inicio is None:
            self.lz.itemconfigure(self.t_sesion, text="")
            return
        seg = int(time.monotonic() - self.inicio)
        self.lz.itemconfigure(self.t_sesion, text=f"{seg // 3600:d}:{seg % 3600 // 60:02d}:{seg % 60:02d}")

    def _reloj(self) -> None:
        if self.hilo and self.hilo.is_alive():
            self._actualizar_stats()
        self.raiz.after(1000, self._reloj)

    def _escribir(self, msg: str) -> None:
        """La actividad muestra solo lo importante; el detalle completo va a macro.log."""
        limpio = msg.strip().lstrip("•").strip()
        if not limpio or limpio.startswith(("Atajos", "===")):
            return
        tipo = ("ok" if "✔" in limpio else "error" if limpio.startswith("✖") else
                "aviso" if "⚠" in limpio[:4] else
                "partida" if limpio.startswith(("▶", "Lobby", "Partida terminada")) else "")
        limpio = limpio.lstrip("✔✖⚠▶ ").replace(" → A/D", "")
        self.actividad = (self.actividad + [(limpio, tipo)])[-20:]
        self._pintar_actividad()

    def _procesar_cola(self) -> None:
        try:
            while True:
                item = self.cola.get_nowait()
                tipo = item[0]
                if tipo == "log":
                    self._escribir(item[1])
                elif tipo == "estado":
                    self._fijar_estado(item[1], item[2])
                elif tipo == "seleccion":
                    self._atender_seleccion(*item[1:])
                elif tipo == "fin":
                    self._al_terminar(item[1], item[2])
        except queue.Empty:
            pass
        self.raiz.after(100, self._procesar_cola)

    # ------------------------------- acciones -------------------------------
    def _en_marcha(self) -> bool:
        return self.hilo is not None and self.hilo.is_alive()

    def alternar(self) -> None:
        if self._en_marcha():
            self.detener()
        else:
            self.iniciar()

    def iniciar(self) -> None:
        DETENER.clear()
        self.partidas, self.inicio = 0, time.monotonic()
        self.btn_iniciar.configure(text="■   DETENER")
        self.btn_iniciar.color = "rojo"
        self._activar(self.btn_iniciar, True)
        self._fijar_estado("Iniciando", "Miro dónde está el juego…")
        self.hilo = threading.Thread(target=self._trabajo, daemon=True)
        self.hilo.start()
        if self.minimizar.get():
            self.raiz.after(1200, self.raiz.iconify)

    def _trabajo(self) -> None:
        try:
            partidas = correr_macro(True, al_crear_control=self._registrar_control,
                                    historial=self.historial, parar_en_tope=self.parar_en_tope.get())
            self.cola.put(("fin", "ok", f"Partidas jugadas: {partidas}"))
        except Detenido:
            self.cola.put(("fin", "detenida", "Detenida"))
        except (ErrorPreparacion, PasoFallido) as e:
            self.cola.put(("fin", "error", str(e)))
        except Exception as e:  # noqa: BLE001 — que el usuario vea el error en la ventana
            logging.getLogger("macro").exception("Error inesperado")
            self.cola.put(("fin", "error", f"Error inesperado: {e}. Detalles en macro.log"))

    def _registrar_control(self, control: Control) -> None:
        self.control = control

    def detener(self) -> None:
        DETENER.set()
        self._fijar_estado("Deteniendo", "Soltando teclas…")

    def _al_terminar(self, tipo: str, mensaje: str) -> None:
        self.hilo, self.control = None, None
        self.btn_iniciar.configure(text="▶   INICIAR")
        self.btn_iniciar.color = "verde"
        self._activar(self.btn_iniciar, True)
        if tipo == "error":
            self._escribir("✖ " + mensaje)
            self._fijar_estado("Error", mensaje)
        elif tipo == "ok" and self.historial.tope_hoy():
            self._fijar_estado("Terminado", "Máximo diario de XP alcanzado. Vuelve mañana")
        else:
            self._fijar_estado("Detenida" if tipo == "detenida" else "Terminado",
                               f"Esta sesión: {self.partidas} partida{'s' if self.partidas != 1 else ''}")
        self.inicio = None
        self._actualizar_stats()
        self._traer_al_frente()

    def _traer_al_frente(self) -> None:
        self.raiz.deiconify()
        self.raiz.lift()
        self.raiz.attributes("-topmost", True)
        self.raiz.after(400, lambda: self.raiz.attributes("-topmost", False))

    # -------------------- selección pedida por la macro ---------------------
    def _seleccion_desde_hilo(self, captura: Captura, titulo: str) -> Seleccion:
        listo, caja = threading.Event(), {}
        self.cola.put(("seleccion", captura, titulo, listo, caja))
        while not listo.wait(0.2):
            if DETENER.is_set():
                return None
        return caja.get("r")

    def _atender_seleccion(self, captura, titulo, listo, caja) -> None:
        self._traer_al_frente()
        self._fijar_estado("Necesito tu ayuda", f"Selecciona: {titulo}")
        try:
            caja["r"] = seleccionar_tk(self.raiz, captura, titulo)
        finally:
            listo.set()
            if self._en_marcha() and self.minimizar.get():
                self.raiz.after(500, self.raiz.iconify)

    def cerrar(self) -> None:
        if self._en_marcha():
            DETENER.set()
            self.hilo.join(timeout=3)  # deja que la macro suelte las teclas
        self.raiz.destroy()

    def ejecutar(self) -> None:
        # Si algo falla dentro de la ventana, queda escrito en el registro (la ventana
        # no tiene consola) y la ventana sigue; un cierre brusco va a fallos.log.
        def al_fallar(tipo, valor, traza) -> None:
            logging.getLogger("macro").error("Fallo en la ventana", exc_info=(tipo, valor, traza))
        self.raiz.report_callback_exception = al_fallar
        with contextlib.suppress(Exception):
            import faulthandler
            DATOS.mkdir(parents=True, exist_ok=True)
            self._fallos = open(DATOS / "fallos.log", "a", encoding="utf-8")
            faulthandler.enable(self._fallos)
        self._escribir("Lista. Pulsa INICIAR")
        if "--iniciar" in sys.argv:  # abrir y empezar directamente (p. ej. desde un acceso directo)
            self.raiz.after(1500, self.iniciar)
        self.raiz.mainloop()


# =============================================================================
# 13. PROGRAMA PRINCIPAL
# =============================================================================
def opciones() -> Dict[str, object]:
    args = sys.argv[1:]
    o: Dict[str, object] = {"consola": "--consola" in args, "solo_macro": "--solo-macro" in args,
                            "sin_abrir": "--sin-abrir" in args, "listar": "--listar" in args,
                            "calibrar": None}
    if "--calibrar" in args:
        i = args.index("--calibrar")
        o["calibrar"] = args[i + 1] if i + 1 < len(args) else ""
    if o["solo_macro"] or o["sin_abrir"] or o["calibrar"] is not None or o["listar"]:
        o["consola"] = True
    return o


def tkinter_disponible() -> bool:
    try:
        import tkinter  # noqa: F401
        return True
    except ImportError:
        return False


def asegurar_tkinter() -> bool:
    """En Linux tkinter a veces viene en un paquete aparte: lo instala y se reinicia."""
    if tkinter_disponible():
        return True
    if SISTEMA == "linux" and sys.stdin is not None and sys.stdin.isatty():
        decir("Instalando tkinter (la ventana de la app)…")
        try:
            instalar_paquetes_linux(["python3-tk", "tk", "python3-tkinter"])
        except ErrorPreparacion as e:
            decir(str(e))
            return False
        os.execv(sys.executable, [sys.executable, str(ARCHIVO), *sys.argv[1:]])
    return False


def modo_consola(o: Dict[str, object]) -> int:
    biblioteca = Biblioteca()
    if o["listar"]:
        for nombre, desc in DESCRIPCIONES.items():
            origen = ("calibrada" if (PLANTILLAS_USUARIO / f"{nombre}.png").exists()
                      else "incluida" if nombre in PLANTILLAS_INCLUIDAS else "FALTA (se pide en vivo)")
            print(f"  {nombre:16} {origen:24} {desc}")
        return 0
    try:
        if o["calibrar"] is not None:
            nombre = str(o["calibrar"])
            if nombre not in DESCRIPCIONES:
                decir("Imágenes disponibles: " + ", ".join(DESCRIPCIONES))
                return 1
            asegurar_permisos()
            return 0 if calibrar(nombre, obtener_plataforma(), biblioteca) else 1
        decir("Atajos:  F8 = pausar/reanudar   F10 = salir" +
              ("   (en Mac: fn+F8 / fn+F10)" if SISTEMA == "mac" else ""))
        partidas = correr_macro(automatico=not o["solo_macro"], abrir_juego=not o["sin_abrir"])
        decir(f"Partidas jugadas: {partidas}")
    except Detenido:
        decir("■ Detenida con F10.")
    except KeyboardInterrupt:
        DETENER.set()
        decir("■ Detenida.")
    except (ErrorPreparacion, PasoFallido) as err:
        decir(f"✖ {err}")
        return 1
    return 0


_CANDADO_INSTANCIA = None  # se mantiene abierto mientras dure el programa


def instancia_unica() -> bool:
    """Solo puede haber una macro abierta: dos a la vez se pelean por el juego (cada una
    pulsa por su cuenta y apuntan mal la XP). Devuelve False si ya hay otra; en Mac,
    además, trae su ventana al frente."""
    global _CANDADO_INSTANCIA
    DATOS.mkdir(parents=True, exist_ok=True)
    f = open(DATOS / "macro.lock", "a+")
    try:
        if SISTEMA == "windows":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        with contextlib.suppress(Exception):
            f.seek(0)
            otro = int(f.read().strip() or 0)
            if SISTEMA == "mac" and otro:
                from AppKit import NSRunningApplication
                app = NSRunningApplication.runningApplicationWithProcessIdentifier_(otro)
                if app is not None:
                    app.activateWithOptions_(1 << 1)  # NSApplicationActivateIgnoringOtherApps
        f.close()
        return False
    if SISTEMA != "windows":  # en Windows el byte bloqueado no se puede reescribir
        f.seek(0)
        f.truncate()
        f.write(str(os.getpid()))
        f.flush()
    _CANDADO_INSTANCIA = f
    return True


def principal() -> int:
    configurar_registro()
    o = opciones()
    try:
        preparar_python()  # puede re-ejecutar el archivo dentro del entorno aislado
    except ErrorPreparacion as err:
        decir(f"\n✖ {err}")
        return 1
    cargar_librerias()

    if not o["consola"] and asegurar_tkinter():
        # En Windows, abrir la ventana con pythonw (sin consola negra detrás)
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if SISTEMA == "windows" and not CONGELADO and sys.stdout is not None and pythonw.exists():
            subprocess.Popen([str(pythonw), str(ARCHIVO), *sys.argv[1:]],
                             creationflags=0x00000008 | 0x00000200)  # DETACHED | NEW_GROUP
            return 0
        if not instancia_unica():
            decir("La macro ya está abierta: uso esa ventana.")
            return 0
        App().ejecutar()
        return 0

    if not o["consola"]:
        decir("No hay soporte de ventanas (tkinter) en este Python: uso el modo consola.")
    decir(f"=== Moonly Animals · {SISTEMA} · Python {platform.python_version()} ===")
    if not (o["listar"] or o["calibrar"]) and not instancia_unica():
        decir("✖ Ya hay otra macro abierta. Ciérrala antes de abrir otra.")
        return 1
    return modo_consola(o)


if __name__ == "__main__":
    try:
        codigo = principal()
    except Exception as error:  # último recurso: que el usuario vea qué pasó
        logging.getLogger("macro").exception("Error inesperado")
        print(f"\n✖ Error inesperado: {error}\n  Detalles en {REGISTRO}")
        codigo = 1
    # En Windows, si se abrió con doble click en modo consola, no cerrar de golpe
    if (SISTEMA == "windows" and codigo != 0 and sys.stdin is not None and sys.stdin.isatty()):
        input("\nPulsa ENTER para cerrar…")
    sys.exit(codigo)

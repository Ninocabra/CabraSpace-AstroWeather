"""La ultima foto de la allsky, al repo de datos, sin que el historial engorde.

POR QUE LA PUBLICA EL MOTOR (N11, 29-12-2026). Ningun navegador puede cargar la
camara directamente: sirve por HTTPS en el puerto 85 con un certificado
autofirmado. La web la pedia a traves de `images.weserv.nl`, que desde finales de
diciembre rechaza los puertos raros (medido con portquiz.net: 80 y 8080 pasan; 85
y 8443 dan el mismo «hostname unresolvable» que la camara, que lo da hasta con la
IP a pelo). No era el DNS ni la camara. Este motor ya habla con ella en cada
pasada, asi que no hace falta ningun intermediario.

UNA RAMA DE UN SOLO COMMIT, y no un fichero en `main`. `main` guarda el historial
a proposito (es el registro de lo que dijimos), y una foto por pasada le sumaria
de 60 a 150 kB x 38 pasadas al dia: entre 0,8 y 2 GB al ano, para siempre. La rama
`camara` se reescribe entera cada vez con un commit SIN padre: quien la clona baja
dos fotos y nada mas, y `main` no se entera.

Se hace con ordenes internas de git (`hash-object`, `mktree`, `commit-tree`), que
no tocan ni el disco ni el indice ni la rama del clon: `noche.json` y `ahora.json`
se publican desde el mismo clon y no pueden notar que esto existe.

DOS FOTOS Y NO UNA. raw.githubusercontent.com cachea cada fichero 5 minutos por
separado: durante ese rato una pagina puede leer el indice de la pasada anterior,
y la foto que nombra tiene que seguir ahi. Por eso cada foto lleva su hora en el
nombre: con un nombre fijo se podria leer la hora de una debajo de la otra.

Si la camara no contesta no se publica nada: queda la ultima foto con SU hora, y la
pagina dice lo vieja que es. Nunca se le pone a una foto una hora que no sea la que
da la camara.
"""

from __future__ import annotations

import io
import re
import subprocess
from pathlib import Path

from .gitclone import SIN_VENTANA
from .numeros import volcar

BRANCH = "camara"
INDEX = "camara.json"
KEEP = 2
# La rama traida, en una referencia nuestra: no crea ramas en el clon de nadie.
LOCAL_REF = "refs/astroweather/camara"
PHOTO_NAME = re.compile(r"camara_\d{8}T\d{6}Z\.jpg")

# Lo mismo que se le pedia al intermediario. El marco de la pagina mide como mucho
# ~700 px: sobra para una pantalla densa sin mandar los 250 kB del original.
MAX_WIDTH = 1100
# La camara da 1936x1096. Mas de esto no es ella, y descomprimirlo cuesta memoria.
MAX_PIXELS = 20_000_000
QUALITY = 82

CREDIT = "Cámara todo-cielo de AstroCamp (Nerpio)"


def shrink(original: bytes) -> tuple[bytes, tuple[int, int]]:
    """El JPEG a tamano de pagina. Lanza si no es una imagen ENTERA.

    Descodificarla es la comprobacion: un JPEG cortado a medias o una pagina de
    error con codigo 200 no llegan a publicarse. Y al volver a codificarla se queda
    fuera el EXIF del original, que lleva coordenadas GPS.
    """
    from PIL import Image
    with Image.open(io.BytesIO(original), formats=("JPEG",)) as image:
        if image.width * image.height > MAX_PIXELS:
            raise ValueError(f"camara: la foto mide {image.width}x{image.height}")
        photo = image.convert("RGB")
    photo.thumbnail((MAX_WIDTH, MAX_WIDTH))
    # `convert` arrastra los metadatos y `save` escribiria el comentario del original.
    photo.info.clear()
    out = io.BytesIO()
    photo.save(out, "JPEG", quality=QUALITY, optimize=True, progressive=True)
    return out.getvalue(), photo.size


def _git(repo: Path, *args: str, data: bytes | None = None) -> str:
    """Una orden de git que tiene que salir bien. En BYTES: por aqui pasa un JPEG."""
    result = subprocess.run(("git", "-C", str(repo)) + args, input=data, check=False,
                            capture_output=True, creationflags=SIN_VENTANA)
    if result.returncode != 0:
        reason = result.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"camara: git {args[0]}: {reason}")
    return result.stdout.decode("utf-8", "replace").strip()


def _published(repo: Path) -> tuple[str, dict[str, str]]:
    """(commit, {foto: blob}) de lo que hay arriba; ("", {}) si la rama no existe.

    «No existe» lo tiene que decir el remoto. Un fallo de red no es una rama nueva:
    `_git` lanza y no se publica nada en esta pasada.
    """
    if not _git(repo, "ls-remote", "origin", f"refs/heads/{BRANCH}"):
        return "", {}
    _git(repo, "fetch", "--quiet", "--no-tags", "origin", f"+refs/heads/{BRANCH}:{LOCAL_REF}")
    # La referencia se lee UNA vez: si otra pasada la moviera entre medias, el push
    # iria sobre un commit que no es el que se ha mirado.
    commit = _git(repo, "rev-parse", LOCAL_REF)
    photos = {}
    for line in _git(repo, "ls-tree", commit).splitlines():
        meta, name = line.split("\t", 1)
        if PHOTO_NAME.fullmatch(name):
            photos[name] = meta.split()[2]
    return commit, photos


def publish(repo: Path | None = None, *, frame=None) -> str | None:
    """Baja la foto de ahora y deja la rama con ella. Devuelve el commit corto.

    None si esta maquina no tiene el repo de datos o si arriba ya hay una foto mas
    nueva. Lanza si la camara no contesta, si lo que manda no es una imagen o si no
    se puede subir: el trabajo queda en FALLO y se reintenta en la pasada siguiente.
    """
    if repo is None:
        from .webpublish import repo_path
        repo = repo_path()
        if repo is None:
            return None
    if frame is None:
        from .workers.fetch_allsky import fetch_frame
        frame = fetch_frame()

    photo, (width, height) = shrink(frame.jpeg)
    name = f"camara_{frame.taken_utc:%Y%m%dT%H%M%SZ}.jpg"
    parent, photos = _published(repo)
    if any(old > name for old in photos):       # el nombre ordena por hora
        return None
    photos[name] = _git(repo, "hash-object", "-w", "--stdin", data=photo)

    _, index = volcar({
        "foto": name,
        "tomada_utc": frame.taken_utc.isoformat(timespec="seconds"),
        "leida_utc": frame.read_utc.isoformat(timespec="seconds"),
        "ancho": width, "alto": height,
        "fuente": CREDIT,
    }, indent=1)
    entries = {INDEX: _git(repo, "hash-object", "-w", "--stdin", data=index.encode("utf-8"))}
    entries.update((kept, photos[kept]) for kept in sorted(photos)[-KEEP:])
    tree = _git(repo, "mktree", data="".join(
        f"100644 blob {blob}\t{path}\n" for path, blob in entries.items()).encode("utf-8"))
    # Sin `-p`: sin padre no hay historial que crezca.
    commit = _git(repo, "commit-tree", tree, "-m", f"Foto de {frame.taken_utc.isoformat()}")

    # Forzado, pero solo sobre lo que se acaba de leer (vacio: solo si la rama no
    # existe). Y con el destino escrito entero: este push no puede tocar `main`.
    _git(repo, "push", "--quiet", f"--force-with-lease=refs/heads/{BRANCH}:{parent}",
         "origin", f"{commit}:refs/heads/{BRANCH}")
    return commit[:7]

import base64
import hashlib
import hmac
import json
import os
import time
from pathlib import Path

from core.config import settings

WEB_USERS_FILE = Path(__file__).parent.parent / "data" / "web_users.json"

# Usuario de acceso administrativo. Configurable por env para que el deploy use
# las mismas credenciales aunque data/web_users.json (gitignored) no viaje.
WEB_ADMIN_USER_DEFAULT = "Webigma"
WEB_ADMIN_PASSWORD_DEFAULT = "WebiEnigma"


def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def _admin_user() -> str:
    return (
        os.getenv("WEB_ADMIN_USER", WEB_ADMIN_USER_DEFAULT) or WEB_ADMIN_USER_DEFAULT
    ).strip() or WEB_ADMIN_USER_DEFAULT


def _admin_password() -> str:
    return os.getenv("WEB_ADMIN_PASSWORD", WEB_ADMIN_PASSWORD_DEFAULT)


def _es_admin_inseguro(username: str, datos: dict) -> bool:
    """True para el usuario de fabrica admin/admin (se descarta al cargar)."""
    try:
        return (
            str(username).strip().lower() == "admin"
            and str((datos or {}).get("password_hash") or "") == _hash_password("admin")
        )
    except Exception:
        return False


def _entrada_admin(username: str, password: str) -> dict:
    return {
        "password_hash": _hash_password(password),
        "role": "admin",
        "nombre": username,
        "activo": True,
        "creado": __import__("datetime").datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        ),
    }


def _cargar_usuarios() -> dict:
    usuarios: dict = {}
    if os.path.exists(WEB_USERS_FILE):
        try:
            with open(WEB_USERS_FILE, encoding="utf-8") as f:
                cargado = json.load(f)
            if isinstance(cargado, dict):
                usuarios = cargado
        except Exception:
            usuarios = {}

    # Nunca se acepta el admin/admin de fabrica: se descarta al cargar.
    usuarios = {
        u: d
        for u, d in usuarios.items()
        if isinstance(d, dict) and not _es_admin_inseguro(u, d)
    }
    # Si el usuario configurado no existe, se crea con su contrasena.
    usuario = _admin_user()
    if usuario not in usuarios:
        usuarios[usuario] = _entrada_admin(usuario, _admin_password())
    return usuarios


def _guardar_usuarios(usuarios: dict):
    WEB_USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(WEB_USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(usuarios, f, indent=4, ensure_ascii=False)


def crear_usuario_web(username: str, password: str, rol: str = "operador", nombre: str = ""):
    usuarios = _cargar_usuarios()
    if username in usuarios:
        return False
    usuarios[username] = {
        "password_hash": _hash_password(password),
        "role": rol,
        "nombre": nombre or username,
        "activo": True,
        "creado": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    _guardar_usuarios(usuarios)
    return True


def verificar_login_web(username: str, password: str):
    usuarios = _cargar_usuarios()
    usuario = usuarios.get(username)
    if not usuario:
        return None
    if not usuario.get("activo", True):
        return None
    if usuario["password_hash"] != _hash_password(password):
        return None
    return {
        "username": username,
        "nombre": usuario.get("nombre", username),
        "rol": usuario.get("role", "operador")
    }


def crear_token_sesion(usuario: dict, horas: int = 12) -> str:
    """Crea un token de sesion firmado (HMAC-SHA256) para persistir el login.

    Formato: base64.urlsafe (sin '=' finales) de "username|exp_ts|firma".
    No incluye la contrasena ni datos sensibles: al verificar se recargan
    nombre y rol desde data/web_users.json."""
    username = str((usuario or {}).get("username") or "").strip()
    if not username:
        return ""
    exp_ts = int(time.time()) + int(horas * 3600)
    payload = f"{username}|{exp_ts}"
    firma = hmac.new(
        settings.secret_key.encode(), payload.encode(), hashlib.sha256
    ).hexdigest()
    token = f"{payload}|{firma}"
    return base64.urlsafe_b64encode(token.encode()).decode().rstrip("=")


def verificar_token_sesion(token: str):
    """Valida un token de sesion y devuelve el dict de usuario o None.

    Devuelve None si el token esta vacio, mal formado, expiro, la firma no
    coincide, o el usuario ya no existe/esta inactivo. El dict devuelto tiene
    la misma forma que `verificar_login_web`: {username, nombre, rol}."""
    if not token:
        return None
    if isinstance(token, (list, tuple)):
        token = token[0] if token else ""
    try:
        crudo = base64.urlsafe_b64decode(str(token) + "=" * (-len(str(token)) % 4))
        username, exp_ts_txt, firma = crudo.decode("utf-8").split("|")
        exp_ts = int(exp_ts_txt)
    except Exception:
        return None

    payload = f"{username}|{exp_ts}"
    firma_esperada = hmac.new(
        settings.secret_key.encode(), payload.encode(), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(str(firma), firma_esperada):
        return None
    if exp_ts < int(time.time()):
        return None

    usuario = _cargar_usuarios().get(username)
    if not usuario:
        return None
    if not usuario.get("activo", True):
        return None
    return {
        "username": username,
        "nombre": usuario.get("nombre", username),
        "rol": usuario.get("role", "operador"),
    }


def listar_usuarios_web() -> list[dict]:
    usuarios = _cargar_usuarios()
    return [
        {"username": u, **datos}
        for u, datos in usuarios.items()
    ]


def actualizar_usuario_web(username: str, **campos):
    usuarios = _cargar_usuarios()
    if username not in usuarios:
        return False
    if "password" in campos:
        usuarios[username]["password_hash"] = _hash_password(campos.pop("password"))
    if "rol" in campos:
        usuarios[username]["role"] = campos.pop("rol")
    if "nombre" in campos:
        usuarios[username]["nombre"] = campos.pop("nombre")
    if "activo" in campos:
        usuarios[username]["activo"] = campos.pop("activo")
    for k, v in campos.items():
        usuarios[username][k] = v
    _guardar_usuarios(usuarios)
    return True


def eliminar_usuario_web(username: str) -> bool:
    usuarios = _cargar_usuarios()
    if username not in usuarios:
        return False
    del usuarios[username]
    _guardar_usuarios(usuarios)
    return True


def asegurar_admin_por_defecto():
    """Garantiza el usuario de acceso configurado en data/web_users.json.

    Descarta el admin/admin de fabrica y crea WEB_ADMIN_USER (default
    `Webigma`) con WEB_ADMIN_PASSWORD (default `WebiEnigma`) si falta. Asi el
    acceso es el mismo en local y en el deploy aunque el JSON no viaje."""
    try:
        _guardar_usuarios(_cargar_usuarios())
    except Exception:
        pass


def es_admin_web(rol: str) -> bool:
    return rol == "admin"
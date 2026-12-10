# MWX BRANDING — ejecutable de brandeo masivo

## Objetivo
Ejecutable Windows (Tkinter) para brandear las cuentas de X de la flota:
1. Inicia sesion con un usuario del API MWX (o uno con acceso a todas las cuentas).
2. Lista las cuentas, su seccion, identidad y el branding propuesto.
3. Genera nombre, bio/descripcion y ubicacion ("Mexico"). El estilo base se
   deduce de la seccion: `justicia` (JUS), `libertad` (LIB), `movimiento` (CI),
   `institucional` (IP). Opcionalmente el operador elige una **identidad**
   (`politica`/`activista`/`ciudadana`) o **mezcla** las tres entre las cuentas
   marcadas; el registro manda sobre el estilo del tipo.
4. El operador elige la foto de perfil (y opcionalmente portada) en la app.
   La seleccion se hace por seccion/filtro (`Solo visibles`, `Sumar visibles`,
   `Quitar visibles`, `Ninguna`) y se puede excluir cuenta por cuenta con el ☑.
   Generar/ejecutar usan SOLO las cuentas marcadas.
5. Abre Chrome visible, entra a cada cuenta con sus cookies y aplica:
   foto de perfil, nombre, bio, ubicacion y (opcional) @/portada.
6. Muestra progreso, permite detener y omite cuentas sin sesion, en
   verificacion humana o bloqueadas.

## Reglas
- No cambiar el @ por defecto (requiere contrasena y puede pedir verificacion).
- No cambiar la portada por defecto.
- Nunca exponer contrasenas, cookies, tokens ni API keys en UI/logs.
- Las fotos se eligen localmente; no se suben al servidor.
- La app es un ejecutable NUEVO; no modifica el flujo de MWX APP.

## Contratos

### `cuentas/branding.py`
```python
TIPOS_BRANDING = {
    "justicia": "Justicia",
    "libertad": "Libertad",
    "movimiento": "Movimiento",
    "institucional": "Institucional",
}

normalizar_tipo_branding(valor) -> str
tipo_branding_desde_cuenta(cuenta) -> str

REGISTROS_BRANDING = {
    "politica": "Política",
    "activista": "Activista",
    "ciudadana": "Ciudadana",
}
normalizar_registro_branding(valor) -> str  # "politica"|"activista"|"ciudadana"|""

generar_branding_por_cuenta(
    cuentas,
    tipo_por_usuario=None,
    contexto="",
    usar_ia=True,
    registro_por_usuario=None,  # kwarg AL FINAL (retrocompatible)
) -> dict
```
- `cuentas`: lista de dicts o `Cuenta`. Campos usados: `usuario`, `seccion`,
  `tipo_cuenta`, `personalidad`, `nombre_mostrado`, `perfil_personalidad`,
  `handle_actual`.
- `registro_por_usuario`: `{usuario: "politica|activista|ciudadana"}`. Si se
  omite, el comportamiento es el histórico (estilo por sección).
- Respuesta:
```python
{
  "ok": True,
  "plan": {
    "usuario": {
      "tipo": "justicia|libertad|movimiento|institucional",
      "nombre": "<= 50 chars",
      "handle": "4-15 [A-Za-z0-9_]",
      "bio": "<= 160 chars",
      "ubicacion": "Mexico",
      "registro": "politica|activista|ciudadana",  # solo si se pidio
      "origen_ia": True,
    }
  },
  "error": "",
  "origen": "ia|local|mixto",
}
```
- Usa IA si hay `settings.openai_api_key` y `usar_ia=True`; si falla, fallback
  local. Nunca lanza.
- Nombres/handles unicos en el lote. Sin siglas/nombres de partidos.
- **Handles completos (1.0.6)**: se derivan del nombre con 2-3 palabras
  COMPLETAS (CamelCase o `_`), sin cortar palabras ni terminar en conector
  (`de`, `del`, `por`, `para`, `con`, `la`, `el`, ...). Una sola palabra
  generica (`unidos`, `voz`, `justicia`, `libertad`, `unidad`, `instituto`,
  `observatorio`, ...) se rechaza y se agrega `MX`, `CDMX`, `Mexico`,
  `Ciudadana`, `Nacional` o 2-4 digitos. Un handle de IA que sea generico/
  colgante se reemplaza por el generador local. Ejemplos: "Unidos por Nuestra
  Gente" -> `UnidosNuestra`/`UnidosGente`; "Justicia Ya" -> `JusticiaYa`;
  "Instituto de Estudios" -> `InstitutoMexico`.
- `reparar_handles(plan, cuentas_extra=None) -> {"plan", "reparados",
  "usuarios"}`: al ejecutar un `plan.json` viejo, regenera SOLO los handles
  presentes que sean genericos/colgantes; respeta los validos y no inventa un
  handle si la entrada no traia ninguno. La app lo llama antes de aplicar.
- Bios y nombres con estilo del tipo; sin copiar el contexto literal.
- `tipo_branding_desde_cuenta`: JUS->justicia, LIB->libertad, CI->movimiento,
  IP->institucional; vacio -> movimiento.

### `plataformas/twitter/branding.py`
```python
ejecutar_branding(
    plan,
    usuarios=None,
    fotos=None,
    portadas=None,
    usar_proxy=False,
    proxies_pais="mexico",
    esperar_captcha_seg=0,
    pausa_seg=6,
    cancelar=None,
    callback=None,
    navegadores=1,  # 1..4; kwarg AL FINAL (retrocompatible)
) -> dict
```
- `plan`: dict de `cuentas.branding`.
- `fotos`/`portadas`: `{usuario: ruta_absoluta}`. Si falta foto, no falla: aplica
  solo texto.
- `navegadores=1` (default): un `TwitterBot(usuario, modo_local=True)`
  reutilizado con `iniciar_driver(proxy_dinamico=usar_proxy)` y
  `cambiar_cuenta` por cuenta (flujo historico).
- `navegadores=2..4`: reparte las cuentas ELEGIBLES en lotes balanceados
  (cuenta entera en un solo lote) y cada lote abre su propio Chrome en un hilo
  (`ThreadPoolExecutor`). Los omitidos no abren Chrome. Un fallo de Chrome de un
  lote no detiene a los demás. El callback puede emitirse desde varios hilos:
  consumidores como la app SOLO deben encolar (thread-safe).
- Aplica con `actualizar_perfil_completo(...)` (metodo existente).
- Omite sin abrir Chrome: sin sesion (`auth_token`/`cookies_json`/`.pkl`) o
  `verificacion_pendiente`.
- Si X pide verificacion humana/bloqueo: `core.verificacion.marcar_pendiente`
  con origen `branding` y omite el resto.
- Si X confirma **suspension** ("Your account is suspended..."): ELIMINA la
  cuenta local (`Cuenta`, `AppAsignacion` y `data/cookies/twitter/<usuario>.pkl`),
  llama `marcar_suspendida_callback(usuario, motivo)` (best-effort) para
  borrarla del panel, emite `suspendida` y NO la cuenta como fallida. Resumen:
  `omitidas_suspendidas`/`usuarios_suspendidos` (y aliases
  `eliminadas_por_suspension`/`usuarios_eliminados`).
- Anti-bot: si `esperar_captcha_seg>0`, avisa por callback y espera a que el
  humano lo resuelva en el Chrome visible; reintenta UNA vez.
- `cancelar` es `threading.Event`; se revisa entre cuentas.
- Registra cada resultado en `core.registro.registrar_accion` (tipo `branding`).
- Callback (nunca obligatorio):
```python
{"tipo": "inicio|cuenta_inicio|paso|cuenta_fin|espera_captcha|verificacion|suspendida|fin",
 "usuario": "", "indice": 0, "total": 0, "ok": True, "detalle": "",
 "paso": "", "resumen": {}}
```
- Resumen: `ok, total, exitosas, fallidas, omitidas_sin_sesion,
  omitidas_verificacion, usuarios_*, resultados, cancelada, duracion_seg,
  datos_proxy_subida/bajada/total, navegadores, navegadores_usados,
  omitidas_suspendidas, usuarios_suspendidos, error`.
- Nunca lanza; cierra Chrome en `finally`.

### API (`api/main.py`, `mwx_app/api_client.py`, `mwx_app/store.py`)
- `MWX_BRANDING_USERS` (env, CSV de usernames) -> esos usuarios reciben TODAS
  las cuentas de Twitter (no solo las asignadas).
- `GET /v1/perfil?incluir_inactivas=1` devuelve tambien inactivas SOLO para
  usuarios de branding. Para usuarios normales se ignora.
- `_cuenta_payload` agrega `activa`, `status`, `pausada_activacion`,
  `verificacion_pendiente`.
- `mwx_app.store` debe copiar esos campos y respetar `activa` del payload
  (sin forzar `True` ni borrar `pausada_activacion`).
- `MWXClient.perfil(token, incluir_inactivas=False)`.

### App `mwx_branding/`
- `main.py`: `--selftest`, `--version`; prepara `DATA_DIR` y `DATABASE_URL`
  propios (`%LOCALAPPDATA%/MWX Branding`) antes de importar `core`.
- `config.py`: envuelve `mwx_app.config` con archivos de sesion propios
  (`mwx_branding_sesion.json`, `mwx_branding_recordar.json`).
- `app.py`: login, lista, detalles, fotos, generacion, ejecucion y log.
- Pantalla principal:
  - Tabla con casilla, usuario, seccion, **identidad**, nombre, @, foto, estado.
  - Panel de detalle editable (nombre, @, bio, ubicacion, foto, portada); la
    seccion es de solo lectura.
  - Seleccion: filtro por Seccion/Estado + **Solo visibles** (reemplaza),
    **Sumar visibles**, **Quitar visibles**, **Ninguna**; clic en ☑ (o barra
    espaciadora) excluye/incluye una cuenta. Generar y ejecutar usan SOLO las
    marcadas.
  - Botones: Generar propuestas / Cargar fotos por carpeta / Cargar carpeta por
    seccion / Elegir fotos una por una ("Listo" en cada cuenta) / **Eliminar
    suspendidas** / Ejecutar branding / Detener.
  - **Ejecutar branding** usa por defecto `marcados ∩ visibles` (sección,
    estado y búsqueda actuales). Checkbox «Ejecutar solo las cuentas visibles»
    (default ON); si no hay marcadas visibles avisa y no lanza. Al apagarlo,
    ejecuta todas las marcadas.
  - Opciones: usar IA, contexto, incluir inactivas, usar proxies, pausa,
    **Navegadores 1-4 (default 4)**, cambiar @ (off), portada (off), solo con
    sesion (on), **Identidad** (`Automático (sección/tipo)` — usa el
    `tipo_cuenta` de cada cuenta si lo tiene —, `Mezclar
    activista/ciudadana/politica`, o un registro fijo).
  - Progreso + log; resumen final.
- Fotos: `filedialog` png/jpg/jpeg/webp, preview con Pillow.
- La ejecucion corre en un hilo coordinador; con `navegadores>1` hay un hilo por
  Chrome. La UI solo se toca en el hilo principal (los eventos se encolan).
- Persistir el plan/fotos/**seleccion** en `DATA_DIR/data/branding/plan.json`
  (best-effort). El plan puede incluir `registro`; NUNCA `tipo`.

### Build
- `mwx_branding.spec` (PyInstaller onedir) y `build_branding.bat`.
- Salida: `dist/MWX BRANDING/MWX BRANDING.exe`.
- `config.json` junto al exe: `{"api_url": "https://mwx-api-production.up.railway.app"}`.
- Excluir modulos pesados no usados (streamlit, bot, alertas, etc.).

## Archivos que NO se tocan
- `mwx_app/ui.py`, `mwx_app/main.py`, `mwx_app/runner.py`, `mwx_app/updater.py`.
- `plataformas/twitter/selenium_bot.py` (salvo bug imprescindible, coordinar).
- `web/`, `bot/`, `alertas/`, `scheduler/`.

## Verificacion
- `compileall` global.
- `tests/run_tests.py` en verde.
- `dist/MWX BRANDING/MWX BRANDING.exe --selftest` con JSON sin secretos.
- Sin Chrome en tests; Chrome solo en smoke manual.

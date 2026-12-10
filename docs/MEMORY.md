# MEMORY — GestorRedes / MWX APP

## Estado (2026-12-10)
- Producción (Railway `mwx-app` / `mwx-api`) redeployada con releases por
  plataforma. Migración `app_config.sin_imagenes` aplicada; `JAP_API_KEY` en
  `mwx-app`; página `🛒 JAP` verificada en https://mwx.app (saldo $3.51).
- **Releases por plataforma** (sin migración de esquema): `version` Windows
  `1.1.4`; macOS `1.1.4-mac-arm64` / `1.1.4-mac-intel`. La API filtra con
  `?plataforma=` (Windows default; Mac envía su arch). Retención: 2 por
  plataforma, Windows no se borra al publicar Mac.
- Windows: 1.1.4 **obligatorio** en la BD (`sha256 ce8870a6...`, 34,253,279
  bytes); `/v1/app/version` y `/v1/app/descargar` 200.
- macOS: 1.1.4 arm64/Intel en la BD (31,759,474 / 33,057,623 bytes) y en
  GitHub `https://github.com/webi88/mwx-app/releases/tag/macos-1.1.4`.
  **Autoactualización macOS habilitada** (`puede_actualizarse` True;
  `consultar`/`descargar` usan plataforma; `preparar`/`lanzar` generan un
  `.sh` con backup/rollback, `ditto`, `xattr` y fallback a `~/Applications`).
  No se probó el reemplazo real en una Mac.
- Local: rotación de cuentas por Chrome (intercala), proxies prevalidados en
  caché y `sin_imagenes=True` sin proxy.
- JAP: `integraciones/jap.py` + página admin de 3 pestañas (Catálogo,
  Cotizador, Pedidos). El cotizador permite **0 = no comprar** por tipo y
  **compra el lote desde ahí** (confirmación, progreso y resumen). Presets
  económico 9013/8860/8413/6601/9011 y seguro 10186/8861/8555/6602/8855.
  18 tweets: 50 likes+10 RT+5 comentarios+500 vistas = **$3.071**;
  100/20/5/1000 = **$3.364**; saldo **$3.5098**. No hay X-México.
- Reportes: `JAPPedido` + `core/jap_historial.py` guardan cada lote; la página
  genera reportes para el cliente (HTML/CSV/Google Sheet) **sin proveedor,
  costos, saldo ni IDs de servicio**, y tiene Reporte manual para compras
  anteriores. `core/google_sheets.py` crea el Sheet (Resumen/Detalle), lo
  comparte por link o correo y devuelve la URL. Credenciales por
  `GOOGLE_SERVICE_ACCOUNT_B64`/JSON/FILE o `data/google_service_account.json`.
  **Aún sin credenciales de Google configuradas**: hay que crear la cuenta de
  servicio y habilitar Sheets + Drive.
- Suite **6657/6657**; `compileall` OK. Rama `macos-build-1.1.4` fusionada a
  `main` y publicada; release Mac construido desde esa rama.
- **Reporte Excel cliente (2026-11-27)**: `core/reporte_excel.py` +
  `generar_reporte_excel.py` generan un `.xlsx` con el lote de 18 publicaciones
  (50 likes/10 RT/5 comentarios/500 vistas) y las activaciones exitosas
  (612 posts/citas del 11–27 nov), con hora de inicio/fin y **sin costos,
  proveedor ni IDs**. Archivo: `data/reportes/Reporte_Acciones_MWX_2026-11-27.xlsx`
  (copia en Descargas).

## MWX BRANDING (2026-12-02)
- Ejecutable nuevo `dist/MWX BRANDING/MWX BRANDING.exe` (Windows onedir,
  ~67 MB) + `mwx_branding.spec` / `build_branding.bat`.
- Flujo: login API MWX -> lista de cuentas -> tipo Justicia/Libertad/
  Movimiento/Institucional -> nombre/@/bio/ubicación -> foto por cuenta
  (carpeta, por tipo o una por una con "Listo") -> Chrome visible aplica
  foto, nombre, bio y ubicación. @ y portada opcionales (OFF).
- API redeployada (`mwx-api` SUCCESS) con `MWX_BRANDING_USERS=branding_mwx`;
  usuario `branding_mwx` creado (credenciales en
  `data/backups/mwx_branding_credenciales.txt`; cambiar clave en el panel).
  Producción verificada: login 218 activas; `incluir_inactivas=1` 263.
- Suite **6929/6929**; `compileall` OK; selftest congelado 24/24 imports,
  `ok=true`, sin secretos. No se probó un brandeo real con Chrome/cuentas.
- **Descarga web (2026-12-03)**: releases con app `branding` (versión
  `branding-<v>`, sin migración); API `?app=branding`; pestaña
  «⬇️ Ejecutable / Actualizaciones» con selector MWX APP / MWX BRANDING.
  `branding-1.0.0` publicado en la BD local y en Supabase; `mwx-api` y
  `mwx-app` redeployadas (Online). En vivo: `?app=branding` → 1.0.0 (36 MB) y
  `version` sin `app` sigue 1.1.4. El ZIP ya se descarga desde mwx.app.
- **MWX BRANDING 1.0.1 (2026-12-04)**: fuera TIPO (filtro/tabla/detalle por
  **Sección**, plan sin `tipo`, fotos por sección) y fix del cambio de @:
  X usa `/settings/screen_name`, input `typedScreenName` y botón
  `settingsDetailSave` (deshabilitado hasta @ válido); el bot espera, guarda y
  verifica. Prueba real `AisHiteRuFatfiE` → `JusticiaMx2026` (BD local/prod:
  `handle_actual=JusticiaMx2026`, `seccion=JUS`). ZIP 1.0.1 (36,175,910 bytes,
  sha256 `9c140b68...`) publicado como `branding-1.0.1` en local y Supabase;
  la API ya lo sirve. Suite **6977/6977**.

## Ajustes MWX BRANDING 1.0.2 + MWX APP 1.1.5 (2026-12-08)
- **BRANDING**: seleccion por seccion con `Solo visibles` / `Sumar visibles` /
  `Quitar visibles` / `Ninguna` + exclusion por ☑; generar/ejecutar usan SOLO
  las cuentas marcadas (`_usuarios_objetivo` ya no cae a todos los visibles);
  columna **Identidad**.
- **BRANDING**: mix `activista / ciudadana / politica`
  (`registro_por_usuario`, reparto ~1/3) en prompt IA y fallback local;
  `registro` se guarda en `plan.json` y en el reporte. **NO** cambia
  `tipo_cuenta` en el panel remoto (es estilo de nombre/bio).
- **LOCAL**: ya no solo Tier 1. Tier 1/sin tier -> posts+citas; Tier 2 ->
  citas; Tier 3 -> RT simple; `roles_por_usuario` y rama `rt` en
  `_ejecutar_accion_local`. El dashboard Local y MWX APP muestran "Se usarán N
  de M" + omitidas (sesión/pausa/verificación/tier). Causa del reporte: BD con
  259 cuentas, 214 activas, solo 13 Tier 1, 45 Tier 2, 156 sin tier; el filtro
  Tier 1 dejaba fuera a la mayoría.
- **Builds publicados** en Supabase (obligatorio=False): `MWX BRANDING 1.0.2`
  (`MWX-BRANDING-1.0.2.zip`, 36,189,480 bytes, sha256 `d25032c1...`) y
  `MWX APP 1.1.5` (`MWX-APP-1.1.5.zip`, 34,272,159 bytes, sha256
  `c05674ec...`). `mwx-app` y `mwx-api` redeployados (Online); API en vivo
  sirve `branding-1.0.2` y `1.1.5`. Selftests congelados OK; suite **7052/7052**.
- **Pendiente**: probar en real 1 brandeo (sección + exclusión + mix) y una
  campaña local con Tier 2/3 (citas/RT). El diagnóstico del .exe usa el
  payload (`auth_token`/`cookies_json`), no los `.pkl` locales.

## MWX BRANDING 1.0.3 — 1 a 4 navegadores (2026-12-08)
- `plataformas/twitter/branding.py::ejecutar_branding(..., navegadores=1)`
  (kwarg al final): 1 = flujo histórico; 2-4 reparte las cuentas elegibles en
  lotes balanceados (cuenta entera en un lote) y cada lote abre su propio
  `TwitterBot`/Chrome con `ThreadPoolExecutor`. Omitidos no abren Chrome.
  Resumen con `navegadores`/`navegadores_usados`; contadores/resultados/proxy
  bajo lock; `_registrar` y `_marcar_pendiente` serializados con `_DB_LOCK`;
  cancelación revisada en cada cuenta y en `_dormir`; un fallo de Chrome de un
  lote no detiene a los demás.
- `mwx_branding/app.py`: spin **Navegadores 1-4 (default 4)**, se pasa al
  runner; log/reporte con solicitados/usados. La app procesa los eventos
  concurrentes en el hilo principal vía queue.
- Build `MWX BRANDING 1.0.3` (`MWX-BRANDING-1.0.3.zip`, 36,194,875 bytes,
  sha256 `d8d0946690bf75f2ade9726bd6e1d76c03e1f95105367e14bb9c256647ab3e8d`),
  selftest congelado OK; publicado en Supabase como `branding-1.0.3`
  (obligatorio=False). API en vivo lo sirve. Suite **7098/7098**.
- ⚠ 4 Chrome = más RAM/CPU (~300-500 MB por Chrome). El callback del runner se
  emite desde varios hilos; consumidores deben encolar.

## MWX BRANDING 1.0.6 — handles completos (2026-12-08)
- **Problema**: X rechazaba handles genéricos/colgantes como `unidos_por`
  ("That username has been taken"). El generador cortaba a 15 caracteres y
  podía terminar en conector o dejar una sola palabra genérica.
- `cuentas/branding.py`: nuevo generador de handles con `_STOPWORDS_HANDLE`,
  `_HANDLES_GENERICOS`, `_handle_completo`, `_palabras_handle`,
  `_candidatos_handle` y `_handle_valido`. Usa 2-3 palabras COMPLETAS
  (CamelCase o `_`), sin cortar palabras ni terminar en conector; una palabra
  genérica sola se rechaza y se agrega `MX`, `CDMX`, `Mexico`, `Ciudadana`,
  `Nacional` o 2-4 dígitos. El handle de IA que sea genérico/colgante se
  reemplaza por el local. `reparar_handles()` corrige ademas los `plan.json`
  viejos antes de ejecutar (un `unidos_por` guardado se regenera). Ejemplos
  reales: "Unidos por Nuestra Gente" -> `UnidosNuestra`; "Justicia Ya" ->
  `JusticiaYa`; "Instituto de Estudios" -> `InstitutoMexico`; "Unidad" ->
  `UnidadMexico`; "Lupita Hernández" -> `LupitaHernandez`.
- **Build**: `MWX BRANDING 1.0.6` (`MWX-BRANDING-1.0.6.zip`, 36,200,768 bytes,
  sha256 `f210a9f6582eabd7abbcf3f5cfa5a8e1d109b9344d47e1d785a1bbcb85d12af3`),
  selftest congelado OK; publicado en Supabase como `branding-1.0.6`
  (obligatorio=False). API en vivo lo sirve. Tests de branding **419/419**
  (135 cuentas, 163 runner, 51 app, 53 mix, 17 sin tipo); compileall OK.
- ⚠ X decide la disponibilidad final: si un handle completo sigue ocupado, la
  cuenta falla y se puede regenerar; el generador ya no produce fragmentos
  como `unidos_por`.

## MWX BRANDING 1.0.7 — suspensión = eliminación (2026-12-08)
- **Pedido**: cuando X confirme que una cuenta está suspendida, **borrarla**
  (no solo inactivarla) para hacer limpieza y que no atore el brandeo.
- `plataformas/twitter/branding.py`: `_es_suspension` detecta el mensaje
  ("Your account is suspended...", "cuenta suspendida", etc.) antes de
  verificación; `_marcar_suspendida` ahora **ELIMINA** la fila local de
  `Cuenta`, sus `AppAsignacion` y `data/cookies/twitter/<usuario>.pkl`. El
  runner emite `suspendida`, no cuenta como fallida, y llama
  `marcar_suspendida_callback(usuario, motivo)` para el borrado remoto.
  Resumen: `omitidas_suspendidas`/`usuarios_suspendidos` (ahora representan
  cuentas eliminadas) y aliases `eliminadas_por_suspension`/`usuarios_eliminados`.
- `api/main.py`: `POST /v1/cuentas/suspender` ahora **elimina** las cuentas
  visibles (Cuenta + AppAsignacion) en una transacción; el cliente
  `MWXClient.marcar_suspendidas` y el callback de la app la usan. La app quita
  la fila de la tabla/plan al evento `suspendida`, muestra "Eliminadas por
  suspensión" y agrega el botón **🧹 Eliminar suspendidas** para limpiar las
  que ya estaban marcadas. Las cuentas con `status` suspendido/inactivas se
  excluyen del plan (no se intentan).
- **Build**: `MWX BRANDING 1.0.7` (`MWX-BRANDING-1.0.7.zip`, 36,208,714 bytes,
  sha256 `29f6c91d88ab622df645564613acb53492586b8e60fc92ac52876237ac509a46`),
  selftest congelado OK; publicado en Supabase como `branding-1.0.7`
  (obligatorio=False). `mwx-api` redeployado (Online) con la ruta de borrado.
  Tests: runner 198/198, API branding 28/28, app 64/64, API 64/64; compileall OK.
- ⚠ Borrar una cuenta es DEFINITIVO (cookies, historial y configuración). El
  botón de limpieza pide confirmación; el borrado automático solo ocurre con
  el mensaje explícito de suspensión de X.

## Importación JUS/ciudadana + branding 1.0.8 (2026-12-08)
- **Importador**: `cuentas/importador.py` acepta el formato de 8 campos
  `usuario:password:email:email_password:M.C...<token MS>:<GUID>:<auth_token
  40hex>:<totp 16base32>`; ignora el token Microsoft y el GUID, y asigna
  email/email_password/auth_token/TOTP correctamente. Tests: 154/154.
- **50 cuentas importadas** (local + Supabase): `seccion="JUS"`,
  `tipo_cuenta="ciudadana"`, activas, con auth_token/TOTP/email; 50/50 en
  ambas BD. Aparecen en el branding al refrescar (branding_mwx ve toda la
  flota).
- **Branding 1.0.8**: `Auto` usa el `tipo_cuenta` de cada cuenta (antes solo
  la sección); las cuentas ciudadana se generan como persona real con 1-2
  fallas leves de ortografía/puntuación (prompt IA + fallback local). Nuevo
  label "Automático (sección/tipo)".
- **Build**: `MWX-BRANDING-1.0.8.zip`, 36,210,454 bytes, sha256
  `7c823fd8b8925937885e26754ac316763e2f11cd0c49a24deb6f8cff9ea5f886`,
  publicado como `branding-1.0.8` (obligatorio=False); API en vivo 200.
  Tests de branding 419/419 + importador 154; compileall OK.
- **Secciones**: las 50 nuevas quedan en **JUS**; TODAS las demás se movieron
  a **CI (Movimiento)** en local (JUS 50 / CI 259; total 309) y en Supabase
  (JUS 50 / CI 263; total 313). En el ejecutable, el filtro **JUS** muestra
  SOLO las 50 nuevas; el resto está en **CI**. Incluye mover la vieja JUS
  `zgj3f8mjv01u73` a CI.

## MWX BRANDING 1.0.9 — ejecutar solo la sección visible (2026-12-08)
- **Pedido**: al pulsar **Ejecutar branding** solo debía brandear las cuentas
  de la sección/filtro actual, no las 226 marcadas de todas.
- `mwx_branding/app.py`: checkbox **«Ejecutar solo las cuentas visibles
  (sección/estado actual)»** (default ON). `_ejecutar_branding` usa
  `marcados ∩ self._filtrados`; si no hay marcadas visibles, avisa y NO lanza.
  Al desactivarlo se ejecutan todas las marcadas (comportamiento anterior).
  Log: "Ejecutando N de M marcadas · solo visibles: sí/no".
- **Secciones**: JUS tiene SOLO las 50 nuevas; las demás (local 259 / Supabase
  263) están en CI (Movimiento). Con el filtro JUS + checkbox ON, el brandeo
  corre las 50 de justicia, no las 226.
- **Build**: `MWX-BRANDING-1.0.9.zip`, 36,211,370 bytes, sha256
  `078e5dae6d5a3a7299ee81e20879bd82e4f821c02d4b496d9d6e5aac016b56a5`,
  publicado como `branding-1.0.9` (obligatorio=False); API en vivo 200.
  Tests app 66/66, branding 419/419, importador 154; compileall OK.

## Próximo paso único
- Probar en el dashboard una campaña corta con **@suomi1994** y
  **@CoraliaQuezada** (selección manual, 1 cita + 1 comentario, 1 navegador)
  y confirmar que abren Chrome y publican. El 2026-12-09 se limpiaron 15
  marcas falsas de verificación y se corrigió el falso positivo `login=False`;
  @suomi1994/@CoraliaQuezada quedaron activas y elegibles en CI.

## Pendientes
- Verificar en producción (Railway) el fix de falsos positivos de verificación
  y el fail-fast de «cuenta sin botones de interacción» (redeploy pendiente).
- Probar el auto-update Windows 1.1.3 → 1.1.4 en una laptop.
- Probar una compra JAP pequeña real (likes/RT) y verificar estado/refill.
- Cambiar credenciales por defecto del dashboard y rotar secretos (repo
  público).

## UI/UX unificado (2026-12-10)
- Spec: `docs/specs/ui-redesign.md`. Paleta dark editorial, foco visible,
  targets ≥42 px, radios como chips, avisos neutros y copy sentence case.
- Web: `web/ui.py` nuevo sistema visual; login centrado; navegación por
  categorías + operaciones en píldoras (`?op=`/`?tab=` intactos); sidebar sin
  asistente IA ni inventario duplicados; `web/effects.py` eliminado.
- Ejecutables: `mwx_app/theme.py` con tokens/helpers compartidos; login y
  pantalla de campaña rediseñados; MWX BRANDING con pasos, filtros agrupados,
  acciones jerarquizadas, detalle Identidad/Fotos/Estado, opciones plegadas y
  progreso compacto. Servidor del login oculto tras "Configurar servidor".
- Verificación: compileall OK; suite **7292/7292** (UTF-8); Playwright en
  desktop/móvil y capturas Tk de los tres flujos. Pendiente: redeploy de
  `mwx-app` y rebuild de los `.exe` para distribuir el rediseño.

## Local: filtros por sección (2026-12-10)
- `web/operaciones/local.py`: filas con `seccion`; chips de sección (Justicia y
  Libertad siempre visibles), estado (Listas/Todas/Con sesión/Pausadas/En
  verificación), búsqueda, vista previa y acciones Sumar/Reemplazar/Quitar/
  Limpiar. El multiselect `local_cuentas` se conserva dentro de un expander.
- Resumen "Seleccionadas: N" + "Selección por sección". Tests nuevos
  `test_local_filtros.py`; suite **7318/7318**. Pendiente redeploy de
  `mwx-app`; la BD real tiene 0 cuentas en Libertad.

## Releases 1.1.6 / 1.0.10 y deploy (2026-12-10)
- Commit `577a62a`; sin push.
- MWX APP 1.1.6 obligatorio (Windows) y MWX BRANDING 1.0.10 opcional,
  publicados en Supabase; endpoints de versión y descarga verificados.
- Branding: «Usar mi internet (sin proxy)» activo por defecto para cargar
  imágenes y subir fotos; MWX APP ya usa internet local y lo indica.
- `railway up --service mwx-app --ci` OK; https://mwx.app saludable con la UI
  nueva. macOS de MWX APP pendiente (1.1.4).

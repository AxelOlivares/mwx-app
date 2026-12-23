# MEMORY — GestorRedes / MWX APP

## Estado (2026-12-23, migrado a Dokploy)
- Producción (Dokploy, proyecto `webi`): `mwx-app` (https://mwx.app) y
  `mwx-api` (https://mwx.app/v1 + /health, rutas por path en el mismo host;
  app Dokploy `mwx-api` id Hzq7QBAB_VhFBrWV2j2mm, Dockerfile `/api/Dockerfile`,
  puerto 8000, env copiado del antiguo mwx-api). `MWX_API_URL=https://mwx.app`
  en el servicio `mwx-app`. BD Supabase. DNS `mwx.app` -> 24.199.96.251.
- Releases publicadas: MWX APP Windows **1.1.10**, Mac arm64 **1.1.10-mac-arm64**; antes 1.1.9, MWX BRANDING **branding-1.0.10**,
  MWX COORDINADOR **coordinador-1.0.1** (descarga en
  `https://mwx.app/v1/app/descargar?app=coordinador`). El código local va en
  1.1.10 / 1.0.11 / 1.0.2 (rediseño UI + paridad flota local + Mac arm64);
  falta compilar y publicar los ZIP nuevos.
- **MWX COORDINADOR 1.0.1**: botón visible "Actualizar cuentas del usuario" +
  "Refrescar"; Campaña multi-usuario (lista Ctrl/Shift, aplica config e
  imágenes a todos); sub-pestaña Reparto de acciones (Números o Porcentaje:
  Posts, RT con cita, RT simple, Comentarios, Likes, Posts con imagen número/%);
  interfaz DPI-aware y adaptada a pantallas chicas (scaling ≤1.333, ventana
  acotada al área de trabajo, acciones fijadas abajo, tablas expandibles).
- **Backend reparto**: `app_config.reparto_modo`/`conteo_por_rol`/
  `imagenes_por_cuenta`/`probabilidad_imagen` (+migración); `core/app_admin.py`
  normaliza; API `_campana_payload` los entrega; panel web tiene expander
  "Reparto de acciones por cuenta"; `activaciones/local.py` respeta
  `imagenes_por_cuenta` (marca `imagen_marca`); `mwx_app/runner.py` convierte
  número/porcentaje y pasa `conteo_por_rol`/`imagenes_por_cuenta`/
  `probabilidad_imagen` al motor; resumen UI muestra el reparto.
- Usuario coordinador: `Barrios` (coordinador activo; clave definida por el
  dueño). E2E real 2026-12-15 OK (login/verificar, config porcentual y
  numérica guardada y devuelta al usuario; usuario temporal eliminado).
- Suite **7563/7563**; compileall OK; selftests congelados 1.1.9 y 1.0.1 OK;
  Playwright verificado en mwx.app (Reparto en Campaña, releases).
- Otros módulos vigentes: Inicio/rediseño web, reportes de campañas MWX APP,
  JAP + reportes/Sheets (sin credenciales Google), local multi-navegador,
  cuentas JUS/CI.
- Branding: retirada la marca anterior en reportes/Excel/web/login/lanzador y
  bundle id; todo usa **MWX**; `mwx-app` redeployado.

## Pendientes
- Cerrar `MWX COORDINADOR.exe` abierto (PID 24764) y actualizar a 1.0.1 desde
  la web; probar en laptop de pantalla chica.
- Probar una campaña real en MWX APP 1.1.9 con reparto (números/porcentaje e
  imágenes). Build macOS de MWX APP sigue 1.1.4.
- No se hizo commit ni push de esta ronda.
- (2026-12-16) 4 cuentas agregadas a BD local como LIB + tier1 activas con
  auth_token/TOTP/email: Cainbex6bjq, Betancourtzlirh, Phillips1100qyd,
  Higginsz7h9i4g. Proxies Smartproxy devuelven 407: usar "sin proxy" o rotar
  credenciales de PROXY_BASE.
- (2026-12-16) **UI NUEVA de X (XDS/base-ui) soportada en selenium_bot.py**:
  Cainbex6bjq y Phillips1100qyd quedaron con cookies completas (ct0+auth_token+
  twid, .pkl + cookies_json); fallaban por selectores viejos (tweetTextarea_0,
  data-testid reply/retweet/like/quote, articulos article[data-testid=tweet]).
  Nuevo soporte aditivo (UI clasica intacta): editores textarea[aria-autocomplete],
  botones Post/Publicar/Reply por texto dentro de dialog, menu Quote/Repost por
  [role=menuitem], like/repost por aria-pressed, toast/link por texto visible,
  reintento de apertura de menu (hidratacion) y verificacion de publicacion
  especifica. E2E real: POST 12s (con imagen+link), REPLY 11.7s (link), QUOTE
  8.2s (link) en Cain y Phillips. Verificacion falsa limpiada en BD; dashboard
  Streamlit reiniciado para cargar el codigo nuevo. Suite 7563/7563.

## Servidor ligero (2026-12-17)
- **Activaciones solo en local (ejecutables)**: retiradas del dashboard servidor
  `🎯 Activación Masiva`, `✍️ Actividad`, `⚡ RTS / Activaciones` e
  `❤️ Influencia: Likes` (nav, dispatch e Inicio). **Restaurada `🖥️ Local (flota)`**
  a pedido del dueño en «✍️ Publicar y programar» y como acceso rápido
  «Campaña local» en Inicio. Quedan 14 operaciones base y 4 categorías.
- **Calentamiento/mantenimiento**: dias alternos por defecto
  (`CALENTAMIENTO_DIAS_ALTERNOS=1`), máximo una tanda por día activo
  (`CALENTAMIENTO_UNA_POR_DIA=1`, estado `data/.calentamiento_ultimo_dia`),
  1 navegador por defecto (`MAX_BROWSERS=1`, `HEADLESS=true`); espera aleatoria
  15-45 min para la primera tanda del día. El scheduler revisa tareas cada 60 s.
- **Alertas (recomendación aplicada)**: cada **6 h** (`ALERTAS_INTERVALO_MIN=360`),
  ventana 6 h, solo `google,twitter` vía Google News, sin descargar cuerpos de
  artículos (`ALERTAS_VERIFICAR_CUERPO=0`). Resumen diario 22:00.
- **Procesos**: `supervisord.conf` solo dashboard + scheduler + bot + bot-clientes;
  eliminados Xvfb/VNC (y `vnc.sh`, paquetes del Dockerfile). Streamlit con
  `fileWatcherType=none`. Dockerfile ahora requiere rebuild en Railway.
- Verificado: `compileall` OK; suite **7567/7567**; pendiente redeploy `mwx-app`
  y revisar en Railway que no haya `ALERTAS_INTERVALO_MIN=60`,
  `MAX_BROWSERS=2/3`, `HEADLESS=false` ni `CALENTAMIENTO_*` viejos.

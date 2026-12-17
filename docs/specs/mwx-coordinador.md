# MWX COORDINADOR (ejecutable de coordinacion)

## Alcance
- Ejecutable Windows aparte (`MWX COORDINADOR.exe`) que replica SOLO las funciones
  de coordinador del panel `web/operaciones/mwx_app.py` para los otros
  ejecutables (MWX APP / MWX BRANDING):
  1. Usuarios: crear, activar/desactivar, resetear contrasena, revocar sesiones,
     marcar/quitar coordinador y eliminar.
  2. Asignar cuentas: filtros (busqueda, seccion, tier, sesion, pausadas),
     guardar reemplazando y asignar todas de una seccion.
  3. Campana: hashtags, contexto, narrativa, URLs, texto base, topes,
     navegadores, imagenes (subir/eliminar/preview) y preview.
  4. Actividad / Seguridad: eventos con filtros, revocar todas las sesiones.
  5. Ejecutable / Actualizaciones: descargar y publicar releases de MWX APP,
     MWX BRANDING y MWX COORDINADOR.
- Sin alertas, JAP, reportes, ni el resto del dashboard.

## Backend
- `AppUsuario.es_coordinador` (+ migracion SQLite/PostgreSQL) y env
  `MWX_COORDINADOR_USERS` (CSV) como alternativa.
- `core/app_admin.py`: logica de BD del panel (usuarios, asignaciones, config,
  imagenes, eventos) reutilizable por la API.
- `api/admin.py`: router `/v1/admin/*` protegido por
  `api.deps.obtener_usuario_coordinador` (403 si no es coordinador).
- `core/app_releases.py`: app `coordinador` con prefijo `coordinador-` y
  retencion/descarga separadas; `?app=coordinador` en `/v1/app/*`.
- Panel web: checkbox/columna/boton "Coordinador" en la pestana Usuarios.

## Ejecutable
- `mwx_coordinador/` (Tkinter, tema MWX): login contra `/v1/login` + verificacion
  `/v1/admin/verificar`, data dir propio `%LOCALAPPDATA%/MWX Coordinador`,
  `config.json` con la URL del API. Build: `build_coordinador.bat` +
  `mwx_coordinador.spec`.

## Criterios de exito
- Tests de API admin, releases y cliente/UI del coordinador en verde.
- Selftest congelado OK; ZIP `MWX-COORDINADOR-1.0.0.zip` publicado y descargable.

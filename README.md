# GestorRedes Telegram Bot

Sistema de gestion y automatizacion de redes sociales con bot de Telegram.

## Instalacion

### 1. Clonar el repositorio
```bash
git clone <repositorio>
cd GestorRedes-Telegram
```

### 2. Crear entorno virtual
```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate     # Windows
```

### 3. Instalar dependencias
```bash
pip install -r requirements.txt
```

### 4. Configurar variables de entorno
```bash
cp .env.example .env
# Editar .env con tus credenciales
```

### 5. Ejecutar
```bash
python -m bot.main
```

## Docker

```bash
docker-compose up -d
```

## Modo asistido remoto (VNC en Railway)

El modo asistido de Change.org abre un Chrome **visible** en la pantalla virtual
`:99` del contenedor para resolver el captcha a mano. Con VNC puedes ver y usar
esa pantalla desde tu navegador, sin depender de una maquina local:

1. En las variables del servicio de Railway define `VNC_ACTIVO=1` y una
   `VNC_PASSWORD` fuerte (opcional: `VNC_PORT` y `NOVNC_PORT`, por defecto
   5900 y 6080).
2. Crea un **TCP Proxy** al puerto `NOVNC_PORT` (6080) y abre
   `http://<host>:<puerto>/vnc.html`, donde te pedira la password. Para un
   cliente VNC nativo, crea otro TCP Proxy al `VNC_PORT` (5900).
3. En el dashboard de Change.org marca el **modo asistido** y la opcion
   **Chrome visible**: el Chrome del contenedor aparecera en la pantalla
   compartida y podras resolver el reto ahi mismo.
4. Al terminar, apaga `VNC_ACTIVO=0` (y retira el TCP Proxy).

⚠️ **Seguridad**: cualquiera con la URL y la password puede ver y pulsar esa
pantalla (incluido el Chrome con sesiones abiertas). Usa una password fuerte,
no la compartas y deja `VNC_ACTIVO=0` cuando no lo uses.

## Bot para clientes (`bot_clientes/`)

Bot de Telegram **independiente** del bot interno. Tiene dos modos de uso:

| Contexto | Quién | Opciones |
|----------|-------|----------|
| **Grupo de clientes** (`-1005538610567`) | Cualquier miembro | **Solo 🔑 código de verificación (TOTP)** + ❓ ayuda (`/start /ayuda /cancelar`) |
| **Privado del administrador** (`TELEGRAM_ADMIN_IDS`) | Dueño/equipo | **Todo**: 🔑 código, ✏️ cambiar nombre EN X, 📸 foto, 🖼️ portada, 📋 cuentas, ❓ ayuda y `/nombre` |
| **Privado de alguien que no es admin** | — | Mensaje corto ("solo funciona para el administrador; en el grupo pide tu código 2FA"), sin menú |
| **Otros grupos** | — | Silencio total |

- 🔑 **Código de verificación (TOTP)**: se genera al momento desde la semilla
  2FA guardada en `Cuenta.totp_secret` (`pyotp`). El bot **ya no revisa
  correos**. Si una cuenta no tiene semilla, el bot pide ayuda al equipo.
- ✏️📸🖼️ **Nombre/fotos/cuentas**: solo en el **privado del administrador**
  (los clientes entran a X por su cuenta con el código).
- 📋 **Cuentas**: lista las cuentas globales y su nombre **registrado** en el
  bot (desde la BD; sin credenciales).

```bash
python -m bot_clientes.main
```

Requisitos y configuración:

1. `TELEGRAM_CLIENTES_BOT_TOKEN` en `.env` (crear un bot nuevo con @BotFather,
   distinto al bot interno).
2. `TELEGRAM_CLIENTES_CHAT_ID` con el chat_id del grupo (por defecto
   `-1005538610567`; también se puede fijar en el `chat_id` de
   `data/clientes_bot.json`).
3. `data/clientes_bot.json` guarda las cuentas globales del grupo:
   `{"chat_id": -1005538610567, "cuentas": ["usuario1", ...]}`. Se siembra solo
   con las 15 cuentas si no existe y migra automáticamente el formato viejo
   (`{"clientes": {...}}`). No guarda credenciales y está en `.gitignore`.
4. **Admin** (`TELEGRAM_ADMIN_IDS`), en el privado:
   - `/nombre <usuario> <Nuevo Nombre>` actualiza el **nombre registrado en el
     bot** (escribe `Cuenta.nombre_mostrado` en la BD, sin Chrome).
   - El botón ✏️ Cambiar nombre actualiza el nombre **EN X** (Selenium).

### Uso en GRUPO (bot @vrf2fa_bot)

En el grupo los clientes solo ven **🔑 Quiero mi código de X** y **❓ Ayuda**:
eligen la cuenta (las 15 son globales del grupo) y el bot responde con el TOTP
y la mención `👤 @fulano, ...`. El bot saluda una sola vez al agregarlo
(`new_chat_members`/`my_chat_member`).

✅ **Group Privacy NO hace falta**: en el grupo solo se usan **botones y
comandos** (`/start`, `/ayuda`, `/cancelar`), no texto libre ni fotos, así que
el modo privacidad de @BotFather puede quedarse como está (con *Disable*
tampoco pasa nada).

## Comandos de Telegram

### Sistema
- `/start` - Menu principal
- `/help` - Lista de comandos
- `/status` - Estado del sistema

### Cuentas
- `/cuentas` - Listar cuentas
- `/cuentas_agregar [usuario] [plataforma] [tags] [grupo]` - Agregar cuenta
- `/cuentas_editar [usuario] [campo] [valor]` - Editar cuenta
- `/cuentas_eliminar [usuario]` - Eliminar cuenta

### Contenido
- `/contenido [tipo] [celula_id] [cliente_id]` - Generar contenido
- `/publicar [plataforma] [cuenta_id] [contenido]` - Publicar
- `/retweet [url] [cuenta_ids]` - Retweet masivo
- `/like [url] [cuenta_ids]` - Like masivo

### Alertas
- `/alertas` - Configurar alertas
- `/alertas_estado` - Ver estado
- `/alertas_historial` - Ver historial

### Scheduler
- `/programar [tipo] [plataforma] [fecha] [cuenta_ids]` - Programar tarea
- `/tareas` - Ver tareas
- `/cancelar [tarea_id]` - Cancelar tarea

### Celulas
- `/celula` - Ver celulas
- `/celula crear [nombre] [narrativa]` - Crear celula
- `/cliente` - Ver clientes
- `/cliente crear [nombre] [celula_id]` - Crear cliente
- `/entrenar [cliente_id] [instrucciones]` - Entrenar cliente

### Reportes
- `/stats` - Estadisticas
- `/reporte [cliente_id]` - Reporte por cliente
- `/resumen_diario` - Resumen del dia

## Estructura

```
gestor-redes-telegram/
├── bot/                    # Bot de Telegram
├── core/                   # Config, database, models
├── plataformas/            # Twitter, Facebook, Instagram, TikTok
├── ia/                     # Generador de contenido con Gemini
├── alertas/                # Motor de alertas
├── scheduler/              # Programador de tareas
├── cuentas/                # Grizzly SMS y creacion de cuentas
├── utils/                  # Utilidades
├── data/                   # Datos y cookies
└── config/                 # Configuracion
```

## Requisitos

- Python 3.10+
- Chrome/Chromium
- API Key de Google Gemini
- API Key de Grizzly SMS (opcional)
- Bot Token de Telegram

## MWX BRANDING (ejecutable de brandeo)

Ejecutable separado de MWX APP para entrar a las cuentas de X y cambiar el
branding (foto de perfil, nombre, bio y ubicacion "Mexico"). El estilo de
nombre/bio se deduce de la seccion: Justicia (JUS), Libertad (LIB), Movimiento
(CI) o Institucional (IP), y se puede **mezclar la identidad** entre activista,
ciudadana y politica.

- Seleccion por seccion: filtra por Seccion/Estado y usa **Solo visibles**
  (reemplaza la seleccion), **Sumar visibles**, **Quitar visibles** o
  **Ninguna**. Marca/desmarca el ☑ de cada cuenta para excluirla.
- La generacion y el brandeo usan SOLO las cuentas marcadas con ☑.
- **Ejecutar branding** usa por defecto solo las marcadas que estén **visibles**
  en la sección/estado actual (checkbox «Ejecutar solo las cuentas visibles»,
  ON). Así, con el filtro JUS solo brandea esas; desactívalo para ejecutar
  todas las marcadas.
- Identidad: `Automático (sección/tipo)` (usa el `tipo_cuenta` de cada cuenta:
  politica/activista/ciudadana), `Mezclar activista / ciudadana / politica`
  (reparto ~1/3 cada uno) o un registro fijo. El registro se guarda en
  `plan.json` y en el reporte; **no** cambia el `tipo_cuenta` del panel remoto.
  Las bios de ciudadana llevan 1-2 faltas leves de ortografia y puntuacion
  imperfecta (persona real, sin abusar).
- **Navegadores: 1 a 4** (default 4). Reparte las cuentas marcadas en lotes y
  cada lote usa su propio Chrome en paralelo para brandear mas rapido; 4 Chrome
  consume mas RAM/CPU. Los eventos del progreso llegan de varios hilos y la app
  los procesa en el hilo principal.
- **Handles completos**: 2-3 palabras completas del nombre, sin conectores
  colgantes (`de`, `por`, `la`, ...) ni una sola palabra generica; si el nombre
  es corto se agrega `MX`/`Mexico`/`Ciudadana` o un numero. Un handle de IA
  generico se reemplaza automaticamente y los `plan.json` viejos con handles
  como `unidos_por` se reparan al ejecutar.
- **Cuentas suspendidas**: cuando X confirma la suspension, la cuenta se
  **elimina** de la BD local y del panel (limpieza; borrado definitivo) y se
  quita de la lista. El boton **🧹 Eliminar suspendidas** limpia las que ya
  estaban marcadas.
- **Importacion**: `cuentas/importador.py` acepta el formato de 8 campos
  `usuario:password:email:email_password:M.C...<token MS>:<GUID>:<auth_token
  40hex>:<totp 16base32>` (ignora el token MS/GUID). En el dashboard tambien
  se puede pegar la lista y elegir seccion/tipo.

```bash
build_branding.bat
# Salida: dist/MWX BRANDING/MWX BRANDING.exe
```

- `config.json` junto al `.exe` debe tener `{"api_url": "https://mwx-api-production.up.railway.app"}`.
- Login: usuario del API. Para ver TODA la flota, el servicio `mwx-api` debe
  definir `MWX_BRANDING_USERS=usuario1,usuario2` y el usuario debe existir.
- Datos locales: `%LOCALAPPDATA%/MWX Branding` (BD SQLite, plan y reportes).
- Fotos: boton por cuenta, carpeta completa o carpeta con subcarpetas
  `justicia/ libertad/ movimiento/ institucional/`.
- Chrome debe estar instalado. El primer arranque puede descargar el driver.
- El @ y la portada son opcionales y estan apagados por defecto.
- Los proxies NO se empaquetan: copiar `data/proxies/` a
  `%LOCALAPPDATA%/MWX Branding/data/proxies` si se quieren usar.

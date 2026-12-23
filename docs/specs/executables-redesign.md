# Rediseño de ejecutables MWX (brief de diseño e interacción)

Estado: brief de `arch` (GPT-6.3 Astra) listo para implementar con `design`.
Referencia visual vinculante: `docs/specs/ui-redesign.md`.

**Dirección:** tres productos, una misma identidad. Aplicación de escritorio moderna, oscura y
editorial, donde el usuario entiende qué está pasando, qué necesita revisar y cuál es la siguiente
acción. La mejora principal debe venir de la jerarquía, la composición y la respuesta a las
interacciones, no de añadir decoración.

## 1. Diagnóstico actual

- Global: la paleta ya es adecuada; falta diferenciación de peso visual entre navegación, información y acciones.
- Global: `theme.py` ya implementa `clam`, tarjetas, botones y foco, pero faltan variantes coherentes para navegación, formularios, indicadores y tablas.
- Global: tamaños/márgenes rígidos; las 3 apps resuelven distinto geometría de ventana y escalado.
- APP: `mostrar_campana()` y `_actualizar_resumen_campana()` concentran demasiada información en frases concatenadas.
- APP: el progreso tiene barra, tiempo y cinco eventos, pero los resultados se distinguen principalmente por emojis/color.
- BRANDING: los cuatro pasos son una etiqueta estática; no orientan.
- BRANDING: ventana mínima 1080x700; detalle, filtros y pie compiten por espacio.
- BRANDING: `_refrescar_tabla()` elimina y reinserta todas las filas al filtrar (saltos de selección/scroll).
- COORDINADOR: cinco pestañas largas, subpestañas y formularios densos; origen vs destinatarios de config sin protagonismo.
- COORDINADOR: `_BaseTab._api()` hace llamadas síncronas (tema técnico aparte, no de diseño).

## 2. Sistema visual compartido

### Paleta (conservar constantes públicas de `mwx_app/theme.py`)

| Token | Color | Uso |
|---|---|---|
| `FONDO` | `#0B0F14` | Ventana y espacios entre bloques |
| `SUPERFICIE` | `#111821` | Tarjetas y paneles |
| `SUPERFICIE_ALT` | `#16202B` | Campos, selección contextual y hover |
| `BORDE` | `#243241` | Separadores discretos |
| `TEXTO` | `#E9EFF6` | Información principal |
| `TEXTO_SEC` | `#9BA9B8` | Ayudas y metadatos |
| `ACENTO` / `TINTA_ACENTO` | `#2DD4BF` / `#04211D` | Acción principal |
| `FOCO` | `#5EEAD4` | Foco visible |
| `EXITO` / `AVISO` / `PELIGRO` | `#34D399` / `#FBBF24` / `#F87171` | Estados semánticos |
| `SECUNDARIO` | `#8B7CF6` | Información secundaria excepcional |

Regla: turquesa = acción principal; verde = confirma resultados. No usar ambos como botones
principales simultáneos.

### Tipografía y dimensiones

- Windows: Segoe UI. macOS: familia del sistema (`TkDefaultFont`, fallback Helvetica Neue/Helvetica), luego Arial/disponible.
- Escala visual: título 28 px, sección 15-16 px, cuerpo 14 px, auxiliar 12 px, métricas 24-28 px. Ajustar con métricas reales de fuente.
- Espaciados 4/8/12/16/24/32; margen exterior 24 (compacto 16); tarjetas padding 16-20.
- Radios: 12/10 tarjetas/controles, cápsula para estados. `Canvas` solo donde mejore sustancialmente; no sustituir todos los controles nativos.
- Acciones >=42 px, campos >=40 px, filas de tabla 34-36 px. Contraste AA, foco 2 px.

### Componentes

| Componente | Tratamiento |
|---|---|
| Primario | Turquesa sólido, texto oscuro, una acción dominante |
| Secundario | Superficie elevada, borde fino, texto claro |
| Ghost | Fondo del contenedor, texto secundario (volver, configurar, detalles) |
| Peligro | Rojo con texto oscuro o borde rojo; separado de acciones habituales |
| Chip | Punto/símbolo + estado escrito; fondo discreto |
| Tarjeta | Borde 1 px, título breve, contenido alineado; sin sombras/degradados |
| Tabla | Cabecera diferenciada, zebra sutil, selección persistente, hover solo en fila actual |
| Scrollbar | Carril oscuro, deslizador visible |
| Campo | Etiqueta arriba, valor legible, ayuda abajo, error específico cercano |
| Banner | Resultado en una línea, acción secundaria y cierre opcional |

Centralizar estilos en `aplicar_tema()`: `Treeview`, `Treeview.Heading`, `TNotebook`,
`TNotebook.Tab`, `TEntry`, `TCombobox`, `TSpinbox`, `TScrollbar`, `Horizontal.TProgressbar`.
Evitar estilos locales divergentes.

## 3. Rediseño por ejecutable

### A. MWX APP — una pantalla que se comprende de inmediato

**Login**: tarjeta centrada de 400-440 px, marca pequeña, título "Inicia sesión" y frase explicativa.
Usuario/contraseña con etiquetas visibles. Mantener "Ver/Ocultar", "Recordar mi usuario",
"Actualizar servidor" y "Entrar". Configuración del servidor y versión al pie. Error dentro de la
tarjeta sin mover los campos. Conectando: acción deshabilitada + estado textual.

**Tu campaña**:
```
MWX APP                Sincronizada       Ajustes   Salir
Tu campaña                               @usuario

[ Cuentas disponibles ]  [ Configuración recibida ]
[ Métricas y estado   ]  [ Resumen estructurado   ]
[ Ver detalle         ]  [ Revisar configuración  ]

[ Revisión previa: conexión, información y advertencias ]
                         [ Acción principal existente ]
```
- Resumen concatenado -> pares etiqueta/valor. Conservar `_lbl_resumen` y textos contractuales.
- Indicadores de cuentas asignadas, disponibles y excluidas, con explicación consultable.
- Onboarding contextual: 1. Conecta tu cuenta -> 2. Revisa la configuración -> 3. Confirma. Sin modal obligatorio.
- Si falta configuración: "Todavía no tienes una configuración asignada. Contacta a tu coordinador".

**En curso y final**:
- Tarjeta principal con contador grande, barra de progreso, tiempo y estado actual. "Detener" siempre visible.
- Feed compacto de cinco eventos: símbolo, cuenta, descripción y resultado (información, omitido, error, éxito).
- Progreso indeterminado mientras no exista total; luego avance real. No inventar porcentajes/tiempos.
- Resumen final con métricas, incidencias y tabla de enlaces; acción secundaria "Copiar enlaces".

### B. MWX BRANDING — espacio de trabajo con cuatro pasos

```
MWX BRANDING                     Usuario       Salir
1 Cuentas   2 Identidad   3 Fotos   4 Revisar y ejecutar

Buscar…   Sección ▾   Estado ▾   Todas las opciones
Seleccionadas: N · Visibles: M · Fuera del filtro: K

[ Tabla de cuentas ]  |  [ Detalle de la cuenta ]
                      |  [ Identidad / Fotos / Vista previa ]
[ Acciones del paso ]   [ Opciones avanzadas ]  [ Acción principal ]
```
- Pasos contextuales que dirigen foco a zonas existentes; no crear 4 pantallas ni asistente obligatorio.
- Diferenciar fila en edición, cuentas marcadas y cuentas visibles. Mostrar alcance antes de confirmar.
- Mantener "Seleccionar visibles", "Limpiar" y menú "Más"; sin duplicar operaciones de selección.
- Tabla con estados escritos y símbolos; columnas prioritarias siempre visibles; `displaycolumns` en ancho reducido.
- Detalle con vista previa, contador de bio, validaciones y estado de borrador. Sección de solo lectura.
- Fotos: un único menú con las 3 modalidades. Miniatura, nombre y acciones Cambiar/Quitar.
- Pantalla estrecha: detalle alternable; preservar cuenta en edición y scroll al volver.
- Barra de acciones fija. Confirmación con alcance, cambios y advertencias. Separar acciones irreversibles.
- Progreso y último evento siempre accesibles; registro completo plegable. No ocultar fallos/eliminaciones.

### C. MWX COORDINADOR — consola administrativa clara

Decisión: conservar `ttk.Notebook` con 5 pestañas horizontales (la barra lateral consumiría espacio
en los MacBook y rompería contratos de tests).

- Pestañas: Usuarios · Asignar cuentas · Campaña · Actividad y seguridad · Actualizaciones.
- **Usuarios**: tabla dominante; detalle contextual al seleccionar. Crear/permisos/eliminar jerarquizados.
- **Asignar cuentas**: selector de usuario destacado, filtros agrupados, resumen de selección y barra inferior fija con "Actualizar cuentas del usuario".
- **Campaña**: diferenciar configuración de origen y destinatarios. Resumen de destinatarios (no depender solo de Ctrl/Shift). Antes de guardado múltiple, advertir usuarios y si se reemplazan imágenes.
- **Reparto**: selector segmentado Números/Porcentaje vinculado a las variables existentes; 5 filas alineadas, suma y preview proporcional con leyenda textual. Mostrar normalización cuando la suma no sea 100%.
- **Actividad**: filtros compactos, eventos legibles, estado vacío explicativo. "Revocar todas las sesiones" en zona de peligro separada.
- **Actualizaciones**: destacar aplicación, plataforma, versión y fecha. Separar descarga y publicación; progreso en la operación activa.
- Guardado: banner "Cambios guardados" o "Se aplicaron X de Y cambios" con avisos persistentes si es parcial.

## 4. Interacciones atractivas y viables en Tkinter

| Prio | Interacción | Implementación |
|---|---|---|
| P0 | Hover y foco | Estados `active`, `focus`, `disabled`; contraste y teclado |
| P0 | Feedback inmediato | Botón ocupado, mensaje contextual, anti doble clic |
| P0 | Navegación por teclado | Tab/Shift+Tab, Enter en login, Espacio en selección, Escape en diálogos no obligatorios |
| P1 | Banner temporal | `after` 3-4 s para éxitos; errores importantes no desaparecen solos |
| P1 | Hover de tabla | `identify_row`; actualizar solo fila anterior y actual |
| P1 | Búsqueda fluida | Debounce 150-200 ms; conservar selección y scroll |
| P1 | Detalle contextual | Doble clic abre detalle; nunca ejecuta acciones destructivas |
| P1 | Ayuda contextual | Tooltip tras 500 ms, también por foco |
| P1 | Atajos | Ctrl/Cmd+F buscar; Ctrl/Cmd+Enter guardar formularios (nunca operaciones masivas/destructivas) |
| P2 | Carga visual | Indicador discreto `Canvas` o placeholders solo durante esperas reales |
| P2 | Borradores | Mostrar estado de guardado existente; sin persistencia nueva |
| P2 | Arrastre interno | Solo si ya existe operación equivalente; sin soporte externo nuevo |

Movimiento: 120-180 ms en cambios discretos de color/borde. Sin shimmer, pulsos ni transiciones de
entrada permanentes. No simular interfaces web.

## 5. Compatibilidad y contratos no negociables

- Mantener clases, firmas, atributos, claves, callbacks, `Queue`, cancelación, sincronización, actualización y ciclo de vida.
- Solo el hilo principal toca Tk. Reutilizar `_procesar_cola`, `_despachar`, `tarea`. Cancelar temporizadores visuales al destruir la pantalla.
- **APP**: preservar `_boton_login`, `_boton_ver_password`, `_boton_refrescar`, `_lbl_sync`, `_lbl_estado`, `_lbl_resumen`, `_boton_iniciar` y textos inspeccionados por `test_mwx_app.py`.
- **BRANDING**: los tests inspeccionan código fuente: conservar `_var_navegadores`, `tk.StringVar(value="4")`, "Navegadores:", `_var_sin_proxy`, `_lbl_conexion` y etiquetas verificadas. No reintroducir `tipo` en el plan.
- **COORDINADOR**: mantener 5 pestañas, `lst_usuarios` en `extended`, `lbl_preview_cfg`, `lbl_suma_rep`, `btn_guardar`. Tests verifican orden de `pack(side="bottom")` antes de tablas y ubicación de "Refrescar".
- No modificar contratos ni pruebas de releases por cambios cosméticos.
- UTF-8: verificar acentos/eñes/símbolos con fuentes reales. No usar emojis multicolor como único significado.
- Assets resueltos en `Contents/Resources/assets`, Windows y desarrollo. Sin rutas absolutas.
- No imponer escalado de Windows en macOS; medir geometría disponible y métricas tipográficas.

## 6. Hoja de implementación priorizada

| Prio | Archivo / funciones | Cambio y aceptación |
|---|---|---|
| P0 | `mwx_app/theme.py`: `elegir_familia`, `aplicar_tema`, `boton`, `entrada`, `tarjeta`, `chip` | Sistema compartido, foco 2 px, controles cómodos |
| P0 | `mwx_app/ui.py`: `_configurar_ventana`, `mostrar_login`, `mostrar_campana` | Composición adaptable, resumen estructurado, acción principal visible |
| P0 | `mwx_branding/app.py`: `_configurar_ventana`, `mostrar_principal`, `_construir_tabla`, `_construir_detalle` | Pasos contextuales, selección inequívoca, detalle adaptable |
| P0 | `mwx_coordinador/app.py`: `_mostrar_principal`, `_tabla`, `_TabCampana._construir`, `_guardar` | Navegación clara, destinatarios explícitos, alcance visible |
| P1 | `mwx_app/ui.py`: `mostrar_en_curso`, `_actualizar_eventos`, `mostrar_fin` | Progreso comprensible, estados diferenciados |
| P1 | `mwx_branding/app.py`: `_refrescar_tabla`, `_actualizar_resumen_seleccion`, `_construir_progreso`, `_mostrar_log` | Filtros sin saltos, progreso compacto, registro accesible |
| P1 | `mwx_coordinador/app.py`: `estado`, `_actualizar_suma_reparto`, `_actualizar_preview`, `_guardado_terminado` | Feedback contextual y preview fiel |
| P2 | Tema + tres ventanas | Tooltips, atajos adicionales, detalles de carga |

### Criterios de aceptación finales

1. Capturas nativas en 1280x720, 1366x768, 1440x900 y 1512x982; Windows 100/125/150% y macOS Retina.
2. Sin botones cortados, superposiciones ni scroll obligatorio para acciones críticas.
3. Probar con 263 filas, nombres extensos, selección vacía, errores de conexión, config incompleta, progreso y resultados parciales.
4. Recorrido completo por teclado, foco visible y estados comprensibles sin depender del color.
5. Ejecutar `test_mwx_app.py`, `test_mwx_branding_app.py`, `test_mwx_coordinador.py`, `test_mwx_releases_*` y selftests congelados.
6. Comparar capturas antes/después con ventanas Tk nativas.

Orden recomendado: tema compartido -> MWX APP -> BRANDING -> COORDINADOR -> validación multiplataforma.
Primero resolver jerarquía y espacio; después añadir interacción.

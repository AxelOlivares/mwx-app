# MWX UI/UX — sistema visual unificado (web + ejecutables)

## Intención
Interfaz operativa, calmada y legible. El usuario debe entender en <5 s dónde está,
qué puede hacer y cuál es la siguiente acción. Una sola acción primaria por pantalla.
Sin decoración que compita con los datos. Estética: dark editorial, precisa, sin neón.

## Tokens
- Fondo `#0B0F14` · superficie `#111821` · superficie alta `#16202B` · borde `#243241`.
- Texto `#E9EFF6` · secundario `#9BA9B8` · acento `#2DD4BF` · tinta de acento `#04211D`.
- Éxito `#34D399` · aviso `#FBBF24` · peligro `#F87171` · violeta secundario `#8B7CF6` (escaso).
- Foco `#5EEAD4`. Nunca transmitir estado solo por color: icono + texto.
- Radios: tarjetas 12, controles 10, chips 999. Espaciado 4/8/12/16/24/32.
- Contraste mínimo AA (4.5:1 texto normal, 3:1 texto grande).

## Tipografía
- Una familia sans de sistema: `Inter, "Segoe UI", Roboto, Helvetica, Arial, sans-serif`.
- Título de página 28/34 · 600. Título de sección 15/22 · 600. Cuerpo 14/21.
- Caption 12/18 · secundario. Sin mayúsculas forzadas ni tracking decorativo.
- Líneas de texto ≤ 72 caracteres en formularios y ayudas.

## Layout
- Ancho máximo 1240 px, márgenes laterales 24 px (móvil 16).
- Jerarquía: encabezado de página → navegación contextual → contenido.
- Navegación web: 1 fila de categorías (segmented control) + 1 fila de operaciones
  (pills) + descripción breve de la operación activa. Nada de selectbox ni labels
  en MAYÚSCULAS. La operación activa siempre visible; `?op=` se conserva.
- Formularios: label arriba, ayuda debajo, error junto al campo y con acción.
- Tablas: cabecera legible, filas 32-36 px, sin líneas verticales.
- Ejecutables: encabezado con marca + cuenta + salir; pasos numerados visibles;
  acciones agrupadas por paso; opciones avanzadas plegadas; progreso en tarjeta.

## Componentes
- Botón primario: acento sólido, texto oscuro, alto ≥42 px. Secundario: superficie +
  borde. Peligro: rojo. Un solo primario por bloque.
- Campo: fondo superficie alta, borde 1 px, foco visible de 2 px, alto ≥40 px.
- Tarjeta: superficie + borde 1 px, padding 16-20. Sin glow, sin lift en hover.
- Stat: número 24-28/700 + etiqueta 12/500; color de acento solo si aporta.
- Chip de estado: punto/icono + texto corto; nunca solo color.
- Empty state: qué falta + cómo resolverlo (una acción).

## Copy
- Sentence case. Verbos directos: "Publicar", "Actualizar", "Detener", "Guardar cambios".
- Sin sinónimos para la misma acción. Una acción = un nombre en toda la app.
- Errores: qué pasó + qué hacer. Sin culpar al usuario, sin jerga interna.
- Ayudas de una línea; lo avanzado va en "Opciones avanzadas".

## Movimiento
- 120-180 ms, solo color/borde/opacidad. Sin shimmer, pulsos ni entradas animadas.
- `prefers-reduced-motion: reduce` desactiva transiciones.

## Redundancias a eliminar
- Web: asistente IA e inventario del sidebar (ya viven en Posts y Cuentas) y barra
  decorativa con reloj. El sidebar queda para cuenta, estado, clientes y ayuda.
- Ejecutables: agrupar "fotos por carpeta / por sección / una por una" en un solo
  control "Fotos"; agrupar selección en "Seleccionar visibles / Limpiar"; evitar
  botones duplicados o que hacen lo mismo con distinto nombre.

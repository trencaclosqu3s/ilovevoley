---
name: I Love Voley
description: El sitio del club de voleibol, con los colores del club, desde la grada.
colors:
  club: "#01696f"
  club-secondary: "#004d52"
  club-solid: "color-mix(in oklab, var(--brand) 78%, black)"
  club-veil: "color-mix(in oklab, var(--brand) 14%, white)"
  club-line: "color-mix(in oklab, var(--brand) 14%, #e7e5e4)"
  pavilion-paper: "color-mix(in oklab, var(--brand) 5%, #fbfaf9)"
  surface: "#ffffff"
  ink: "#1c1917"
  muted: "#57534e"
  club-night: "color-mix(in oklab, var(--brand) 7%, #0c0a09)"
  surface-night: "color-mix(in oklab, var(--brand) 6%, #1c1917)"
  club-text-night: "color-mix(in oklab, var(--brand) 45%, white)"
  ink-night: "#fafaf9"
  muted-night: "#a8a29e"
typography:
  display:
    fontFamily: "Bricolage Grotesque, system-ui, sans-serif"
    fontSize: "3.75rem"
    fontWeight: 700
    lineHeight: 1
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Bricolage Grotesque, system-ui, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 700
    lineHeight: 1.33
    letterSpacing: "-0.025em"
  title:
    fontFamily: "Bricolage Grotesque, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.4
    letterSpacing: "-0.025em"
  body:
    fontFamily: "DM Sans, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.43
  label:
    fontFamily: "DM Sans, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 500
    lineHeight: 1.33
    letterSpacing: "0.05em"
  tab:
    fontFamily: "DM Sans, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 500
    lineHeight: 1.2
rounded:
  sm: "8px"
  md: "12px"
  card: "20px"
  panel: "24px"
  dock: "26px"
  footer: "32px"
  pill: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  2xl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.club-solid}"
    textColor: "{colors.surface}"
    rounded: "{rounded.pill}"
    padding: "12px 32px"
    typography: "{typography.body}"
  button-primary-compact:
    backgroundColor: "{colors.club-solid}"
    textColor: "{colors.surface}"
    rounded: "{rounded.pill}"
    padding: "8px 16px"
  button-secondary:
    backgroundColor: "{colors.club-veil}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "12px 32px"
  button-form:
    backgroundColor: "{colors.club-solid}"
    textColor: "{colors.surface}"
    rounded: "{rounded.sm}"
    padding: "12px 24px"
  card:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.card}"
    padding: "24px"
  panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.panel}"
    padding: "24px"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "12px 16px"
    height: "44px"
  chip:
    backgroundColor: "{colors.club-veil}"
    textColor: "{colors.club-solid}"
    rounded: "{rounded.pill}"
    padding: "2px 10px"
  dock:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.dock}"
    padding: "6px"
  dock-tab-active:
    backgroundColor: "{colors.club-veil}"
    textColor: "{colors.club-solid}"
    rounded: "{rounded.card}"
    height: "52px"
  footer:
    backgroundColor: "{colors.club-solid}"
    textColor: "{colors.surface}"
    rounded: "{rounded.footer}"
    padding: "32px 16px"
---

# Design System: I Love Voley

## Overview

**Creative North Star: "La grada del club"**

I Love Voley no tiene una marca visual que imponer: es el sitio del club, y el club manda. Todo el sistema es un único color, el primario de cada `Organization`, desplegado en capas: el papel de fondo lleva un 5 % del club, las líneas un 14 %, los velos de selección un 14 % sobre blanco, y el relleno sólido es el club oscurecido. Cambia el club y cambia la app entera, sin un solo hex propio que se le cruce. Fuera de un tenant (landing, dominio raíz) el club por defecto es el teal de I Love Voley (`#01696f`).

La grada es cercana y de casa, no un estadio: superficies planas y claras, esquinas muy redondeadas, píldoras y objetivos táctiles generosos, pensados para el pulgar de una madre en el pabellón con el móvil en una mano. La densidad es media: listas de partidos y resultados legibles de un vistazo, con la tipografía display (Bricolage Grotesque) reservada para títulos y marcadores, y DM Sans para todo lo demás.

Rechaza tres mundos de forma explícita: la web federativa (tablas grises densas, sin marca, pensadas para escritorio), la app deportiva genérica (negro y neón, estética de apuestas) y el SaaS corporativo (dashboard azul neutro, KPIs, gradientes morados).

**Key Characteristics:**
- Monocromo derivado del color del club por `color-mix(in oklab, …)`; neutros stone cálidos.
- Plano con capas tonales; la sombra solo en lo que flota.
- Blando y táctil: tarjetas de 20–24 px de radio, botones píldora, objetivos ≥ 44 px.
- Móvil primero, como PWA instalada, con barra de navegación inferior flotante.
- Modo oscuro por clase `.dark`, también teñido del club.

## Colors

Un solo color, el del club, desplegado en tinta, velo, línea y papel sobre neutros stone cálidos.

Los tokens se declaran en `:root` de `ilovevoley/templates/includes/theme_tokens.html` (lo incluyen `base.html` y `base_auth.html`) a partir de `--brand` (= `Organization.primary_color`) y `--brand-dark` (= `Organization.secondary_color`); Tailwind los expone en `tailwind.config.js` (`bg-page`, `bg-surface`, `bg-tint`, `border-line`, `text-ink`, `text-muted`, `text-brand-text`, `bg-csj-purple-dark`, `accent`). Los valores de abajo son los del club por defecto.

### Primary
- **Color del club** (`--brand`, por defecto `#01696f`): el primario del tenant tal cual. Logo (`--logo`), `theme-color` del manifest, gradientes de cabecera (`brand-gradient-from`). Rara vez como relleno de texto: su contraste sobre blanco depende del club.
- **Club en tinta** (`--brand-solid` = club 78 % + negro, ≈ `#00494e`): el relleno sólido de botones primarios, footer, avatar del navbar y barra de progreso; también el texto de marca (`--brand-text`) en claro. Clase `bg-csj-purple-dark` / `text-brand-text`. Oscurecerlo garantiza contraste con texto blanco sea cual sea el club.

### Secondary
- **Detalle del club** (`--accent` = `--brand-dark`, por defecto `#004d52`): el secundario del tenant, solo en detalles: anillos de foco, `accent-color` de checkboxes y radios, selección de texto (28 %), anillo hover de miniaturas.

### Neutral
- **Papel de pabellón** (`--bg` = club 5 % + `#fbfaf9`, ≈ `#f0f2f2`): fondo de página (`bg-page`).
- **Superficie** (`--surface`, `#ffffff`): tarjetas, paneles, campos, barra inferior.
- **Velo del club** (`--tint` = club 14 % + blanco, ≈ `#dfe9ea`): estado activo de pestañas, hover de filas y menús, botón secundario, cabeceras de tabla y tarjeta.
- **Línea del club** (`--line` = club 14 % + `#e7e5e4`, ≈ `#cad3d3`): todos los bordes y separadores (`border-line`).
- **Tinta** (`--ink`, `#1c1917`, stone-900): texto principal.
- **Gris grada** (`--muted`, `#57534e`, stone-600): texto secundario, metadatos, etiquetas de tabla.
- **Noche** (`.dark`): papel = club 7 % + `#0c0a09`; superficie = club 6 % + `#1c1917`; línea = club 20 % + `#292524`; velo = club 22 % + `#1c1917`; texto de marca = club 45 % + blanco; tinta `#fafaf9`; gris `#a8a29e`.

### Named Rules
**La Regla del Club Manda.** Dentro de un tenant ningún color de marca es propio de la app: todo sale de `--brand` / `--brand-dark` por `color-mix`. Un hex de marca fijo en una plantilla es un bug.

**La Regla de la Tinta.** Texto blanco va siempre sobre `--brand-solid`, nunca sobre `--brand` crudo: el club puede ser amarillo.

**La Regla del Semáforo Aparte.** Éxito, error y aviso usan las familias green/red/yellow de Tailwind (`bg-green-100 text-green-800 border-green-300`…), nunca el color del club, para que un club rojo no convierta todo en error. Con texto blanco encima, tono 700 o más oscuro en verde, naranja y amarillo, y 600 en rojo; como texto en claro, 800 (700 en rojo).

## Typography

**Display Font:** Bricolage Grotesque (con `system-ui, sans-serif`), variable 200–800, autoalojada.
**Body Font:** DM Sans (con `system-ui, sans-serif`), variable 100–1000, autoalojada.

**Character:** Bricolage pone la voz de grada, algo de cartel de pabellón con su grotesca ancha y apretada; DM Sans es geométrica, neutra y muy legible en pantallas pequeñas. Las fuentes se sirven desde `static/fonts` porque la CSP solo permite `font-src 'self'`.

### Hierarchy
- **Display** (700, `text-5xl`–`text-7xl`, leading 1, `tabular-nums`): marcadores, cifras del Wrapped, números grandes en `text-brand-text`.
- **Headline** (700, `text-2xl`–`text-3xl`, tracking-tight): título de página. `h1, h2, h3` llevan `font-display tracking-tight` por defecto (`@layer base`).
- **Title** (700, `text-lg`–`text-xl`, tracking-tight): título de tarjeta y de sección.
- **Body** (400–500, `text-sm` 14 px): el tamaño de trabajo de la app; `text-base` solo en bloques de lectura. Campos de formulario a 16 px fijos para que iOS no haga zoom.
- **Label** (500–600, `text-xs`, `uppercase tracking-wider`, `text-muted`): cabeceras de tabla y rótulos de grupo.
- **Tab** (500, activo 700, 11 px): etiquetas de la barra inferior.

### Named Rules
**La Regla del Cartel.** Bricolage solo en títulos y cifras; nunca en párrafos, botones ni campos.

## Layout

Móvil primero. Contenedor `max-w-7xl mx-auto px-4 sm:px-6 lg:px-8`, con `py-4 sm:py-6 lg:py-8`. En `lg` aparece una barra lateral de 320 px (`lg:w-80`, `sticky top-24`) con «Este finde» y la galería del club; en móvil desaparece. Formularios y páginas de lectura se estrechan con `max-w-2xl` / `max-w-md`.

Cabecera `sticky top-0 h-16` con fondo papel al 85 % y `backdrop-blur-md`. Con sesión iniciada, por debajo de `lg` (de `xl` si la cuenta ve más iconos: gestión, administración o varios clubes) la navegación principal pasa a una barra inferior flotante y el `body` reserva `pb-24`. Lo que dependa de ese corte usa la variante `nav:` de `tailwind.config.js`, no `md:`.

Ritmo de 4 px de Tailwind: `gap-2`/`gap-3`/`gap-4` dentro de componentes, `p-4 sm:p-6` dentro de tarjetas, `gap-6`/`mb-6` entre bloques. Breakpoints de Tailwind por defecto (`sm` 640, `md` 768, `lg` 1024, `xl` 1280).

## Elevation & Depth

Plano con capas tonales. La profundidad se dice con tres pasos de papel (papel de pabellón → superficie → velo) y con la línea del club, no con sombras. La sombra aparece solo en lo que flota por encima del contenido: la barra inferior, menús desplegables, modales, avisos.

### Shadow Vocabulary
- **Flotante** (`box-shadow` de `shadow-lg shadow-black/5`): barra inferior y paneles que flotan sobre el contenido.
- **Menú** (`shadow-lg`): desplegables y popovers.
- **Foco** (`0 0 0 3px color-mix(in oklab, var(--accent) 22%, transparent)`): anillo de foco de campos; en oscuro, club al 30 %.

### Named Rules
**La Regla del Suelo de Pabellón.** Las tarjetas están apoyadas, no flotando: borde `border-line`, sin sombra. Si algo lleva sombra, es porque está por encima de la página.

## Shapes

Redondo y blando, en tres escalones: píldora (`rounded-full`) para botones de acción, chips, avatares y contadores; tarjeta (`rounded-[20px]`, `rounded-3xl` 24 px para paneles grandes) para contenedores; y 8–12 px (`rounded-lg`, `rounded-xl`) para campos, miniaturas y botones de formulario a ancho completo. La barra inferior anida radios (26 px fuera, 20 px las pestañas, con 6 px de holgura) y el footer abre con `rounded-t-[32px]`. Bordes de 1 px en `--line`; nunca bordes gruesos salvo el acento superior `border-t-4` de algunas tarjetas de autenticación.

El logo de I Love Voley se pinta como máscara SVG (`.brand-logo`) teñida con `--logo`, de modo que también toma el color del club.

## Components

### Buttons
Blandos y táctiles, siempre con objetivo cómodo para el pulgar.
- **Shape:** píldora (`rounded-full`); a ancho completo en formularios, `rounded-lg`.
- **Primary:** `bg-csj-purple-dark text-white font-bold py-3 px-8` (compacto: `px-4 py-2 text-sm font-medium`).
- **Hover / Focus:** `hover:opacity-90 transition`; foco con anillo `accent`.
- **Secondary:** `bg-tint text-ink`, misma forma, `hover:opacity-80`.
- **Ghost / icono:** `text-muted hover:text-brand-text hover:bg-tint p-2 rounded-lg`.
- `touch-manipulation` en todo lo pulsable.

### Chips
- **Style:** píldora `inline-flex px-2.5 py-0.5 rounded-full text-xs font-medium`; sobre cabeceras de marca, `bg-black/20 text-white` (aclarar el fondo con blanco baja de 4,5:1 en clubes claros); sobre superficie, `bg-tint text-brand-text`. Contadores: `bg-surface text-brand-text font-bold px-1.5`.
- **Segmentado:** contenedor `rounded-full bg-tint p-1` con opciones píldora dentro.
- **State:** el estado activo de filtros y pestañas es velo + texto de marca en negrita; el inactivo, `text-muted` sin fondo.

### Cards / Containers
- **Corner Style:** 20 px (`rounded-[20px]`) en tarjetas de listado; 24 px (`rounded-3xl`) en paneles.
- **Background:** `bg-surface`; cabeceras internas `bg-tint border-b border-line px-4 sm:px-6 py-3`.
- **Shadow Strategy:** ninguna (ver Elevación).
- **Border:** `border border-line`.
- **Internal Padding:** `p-4 sm:p-6`; `p-6 sm:p-10` en paneles de bienvenida.

### Inputs / Fields
- **Style:** `bg-surface border border-line text-ink rounded-xl`, alto mínimo 44 px, 16 px de texto, `12px 16px` de relleno (forzado en `base.html`).
- **Focus:** borde `--accent` + halo de 3 px del acento al 22 %.
- **Checkbox / radio:** nativos con `accent-color: var(--accent)`.

### Navigation
- **Cabecera:** sticky, translúcida (papel 85 % + blur), borde inferior `line`, alto 64 px. Avatar del club en `w-10 h-10 rounded-xl bg-csj-purple-dark`; nombre del club en Bricolage `text-brand-text`. Enlaces `text-muted hover:text-brand-text hover:bg-tint rounded-lg`.
- **Barra inferior (móvil):** ver componente firma.
- **Footer:** `bg-csj-purple-dark text-white rounded-t-[32px]`, enlaces `text-white/80 hover:text-white`, logo en blanco.

### Barra inferior flotante (componente firma)
Isla flotante `fixed inset-x-3 bottom-3`, `rounded-[26px] bg-surface border border-line p-1.5 shadow-lg shadow-black/5`, con cinco pestañas iguales (`flex-1 min-h-[52px] rounded-[20px]`): icono de trazo 22 px (stroke 1.8, extremos redondeados) sobre etiqueta de 11 px. La activa lleva velo del club y texto de marca en negrita, con `aria-current="page"`. Solo en móvil y con sesión iniciada.

### Barra de progreso de navegación
Línea de 3 px fija arriba en `--brand-solid` que avanza de 5 % a 92 % en 8 s sin llegar nunca al final; sin animación con `prefers-reduced-motion`.

## Do's and Don'ts

### Do:
- **Do** derivar cualquier color nuevo de `--brand` / `--brand-dark` con `color-mix(in oklab, …)` y exponerlo como token en `includes/theme_tokens.html` + `tailwind.config.js`, con su par en `.dark`.
- **Do** poner texto blanco solo sobre `bg-csj-purple-dark` (`--brand-solid`).
- **Do** usar `bg-surface border border-line rounded-[20px]` o `rounded-3xl` para cualquier contenedor nuevo.
- **Do** usar botones píldora con objetivos ≥ 44 px y `touch-manipulation`.
- **Do** reservar Bricolage Grotesque para títulos y cifras; `tabular-nums` en marcadores.
- **Do** usar green/red/yellow de Tailwind para éxito/error/aviso.

### Don't:
- **Don't** parecer la web federativa: tablas grises densas, sin marca, pensadas para escritorio.
- **Don't** parecer una app deportiva genérica: fondos negros con neón, estética de apuestas.
- **Don't** parecer un SaaS corporativo: dashboard azul neutro, tarjetas de KPI, gradientes morados.
- **Don't** escribir un hex de marca fijo dentro de un tenant (`#9B7FBF`, `#F4D47C` y la familia `csj-*` son nombres heredados; usa los tokens).
- **Don't** poner sombra a tarjetas apoyadas en la página.
- **Don't** usar el color del club para estados de error o aviso.
- **Don't** cargar fuentes de terceros: la CSP solo permite `font-src 'self'`.

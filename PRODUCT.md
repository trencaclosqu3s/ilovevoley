# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Familias del club** (principal): padres y madres que, desde el móvil, en la grada o en casa, siguen resultados, calendario, fotos, vídeos y la ficha de sus hijos/as.
- **Jugadores/as** (principal): deportistas, muchos menores o adolescentes, que consultan su ficha, su cromo, su Wrapped de temporada, sus vídeos y fotos.
- Audiencias secundarias: staff y managers del club (suben contenido, moderan miembros y vínculos de fichas, montan plantillas desde el acta) y público sin cuenta (portal de competición, «¿Dónde juega el rival?»; «Este finde» pide cuenta).

## Product Purpose

Plataforma multi-tenant por club de voleibol que reúne en un solo sitio, con la marca del club, lo que hoy está repartido entre la web federativa, grupos de WhatsApp y carpetas de Drive: competiciones y resultados federativos, fotos, vídeos y directos, y las plantillas históricas. Éxito: que familias y jugadores/as la usen como el sitio del club, y que cada temporada quede guardada.

## Positioning

- **Todo en uno por club**: resultados federativos importados, contenido multimedia y plantillas del propio club, bajo su subdominio, colores y escudo.
- **Memoria histórica**: fichas globales de `Person` con roles por temporada, cromo descargable y Wrapped de fin de temporada; el recorrido de cada jugador/a año a año.
- **Directo desde la grada**: integración con el marcador de grada (voley-scoreboard): directo de YouTube anunciado por push, marcador en vivo en la ficha del partido, jugadas marcadas y clips 9:16.
- **Privacidad de menores**: consentimiento de fotos aplicado al mostrar, solicitud de retirada con página de transparencia, moderación por club y vínculo cuenta ↔ ficha aprobado por un moderador. Más seguro que un grupo de WhatsApp.

## Operating Context

- Uso mayoritario como PWA instalada en el móvil; funciona con cola de subida tolerante a mala cobertura, fallback offline y vista «Este finde» disponible sin conexión.
- Ritmo semanal de partidos (fin de semana) y ciclo anual de temporada (`YYYY-YY`, corte el 1 de septiembre).
- Datos de competición que llegan por scraping federativo (voleibolib / RFEVB, pista y vóley playa); actas manuales fotografiadas leídas con Gemini.
- Avisos por Web Push, email y feed iCal en el idioma de cada destinatario.

## Capabilities and Constraints

- Multi-tenant por subdominio; cada `Organization` tiene colores, logotipo y home configurable (`default_home`). El dominio raíz muestra la landing con los colores corporativos.
- Idiomas `es` y `ca`, sin prefijo de URL; toda cadena nueva necesita traducción al catalán.
- Modo claro por defecto; el oscuro se elige a mano y se recuerda en el dispositivo (`localStorage`).
- Stack existente: Django con plantillas server-side, Tailwind (`tailwind.config.js`, `ilovevoley/static/css/input.css`), admin con django-unfold.
- Roles de membresía: `admin`, `manager`, `member`. Contacto y notas de una ficha solo visibles para quien puede editarla.
- Terminología de producto: «Tú» (vista propia), cromo, Wrapped, «Este finde», «¿Dónde juega el rival?», acta, ficha provisional.

## Brand Commitments

- Nombre del producto: **I Love Voley**.
- La identidad visual de cada club (colores y escudo) manda dentro de su tenant; en el Wrapped sale del club del rol de esa temporada, no del dominio.
- El rival en los contenidos es siempre el equipo, nunca un jugador concreto.

## Evidence on Hand

- Datos reales de competición, clubes, equipos y plantillas en la base de datos; fotos y vídeos reales de los clubes (sujetos a consentimiento).
- No hay testimonios, métricas de uso ni casos de éxito documentados: no inventarlos.

## Product Principles

1. **El club primero**: cada pantalla dentro de un tenant es del club, no de la plataforma.
2. **Menores protegidos por defecto**: ninguna decisión de diseño puede exponer fotos o datos que el consentimiento o los permisos no permiten.
3. **Pensado para la grada**: lo que se consulta el fin de semana (resultados, directo, calendario, fotos) está a un toque desde el móvil y aguanta mala cobertura.
4. **La temporada se guarda**: el contenido se organiza por temporada para que el histórico de cada jugador/a sea un valor, no un archivo muerto.

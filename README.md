# RetosApp — MVP

App social de rankings y retos entre grupos pequeños (amigos, familia,
compañeros). Backend Flask + SQLAlchemy (SQLite).

**En migración a app móvil (React Native)**: `api/` es ahora una API
JSON pura autenticada con JWT — ver la sección "API JSON / JWT" más
abajo para la lista completa de endpoints. `dashboard/` (el frontend
Jinja2 original) sigue en el repo sin borrar, pero sus formularios ya
no funcionan de punta a punta porque golpean estos mismos endpoints y
ahora reciben JSON en vez de una redirección con sesión — es la
consecuencia esperada de convertir la API, no un bug.

## Cómo correrla

```bash
pip install -r requirements.txt
python run.py
```

Abre `http://localhost:5000`. La base de datos SQLite y las tablas se
crean solas en `instance/retos.db` la primera vez que arranca la app
(no hace falta correr migraciones para el MVP).

Al arrancar, la app también levanta en el mismo proceso un scheduler
(APScheduler) que revisa cada hora si hay temporadas vencidas y las
cierra solas — ver "Cierre automático de temporada" más abajo.

Para verificar que el flujo completo funciona de punta a punta (registro
→ crear comunidad → unirse → crear reto → subir evidencia → votar →
ranking → cierre de temporada → perfil), hay un script de humo:

```bash
python test_flujo_completo.py
```

Corre contra una base SQLite en memoria, no toca `instance/retos.db`.

### Tests unitarios

```bash
pip install -r requirements-dev.txt
pytest
```

Un archivo por módulo en `tests/` (motor de puntos, temporadas,
adaptadores, zona geográfica, auth, cierre en background, comunidades
HTTP, foro, avatar, verificación de salud), además del script de humo de arriba que sigue siendo la prueba
end-to-end de referencia.

## API JSON / JWT (para la app móvil React Native)

### Autenticación

JWT (`flask-jwt-extended`), no sesión/cookie. `POST /login` (o
`/registro`) devuelve un `access_token`; todas las rutas protegidas lo
piden en el header:

```
Authorization: Bearer <access_token>
```

El token dura 30 días (`JWT_ACCESS_TOKEN_EXPIRES` en `config.py`) — no
hay refresh token ni blacklist en este MVP (no se pidieron); el paso
natural si hace falta invalidar antes de que expire (ej. "cerrar
sesión en todos los dispositivos") es agregar una blacklist de tokens
revocados. `JWT_SECRET_KEY` usa `SECRET_KEY` por defecto; se puede fijar
aparte con la variable de entorno `JWT_SECRET_KEY`.

### Formato de respuesta

Todas las respuestas siguen la misma forma:

```jsonc
{ "ok": true,  "data": { ... } }        // éxito
{ "ok": false, "error": "mensaje" }     // error (validación, 401, 403, 404...)
```

Los errores HTTP genéricos (403 de una acción sin permiso, 404 de un
recurso que no existe, 405, un JWT ausente/inválido/expirado, etc.) ya
vienen en este mismo formato — no hace falta manejarlos aparte por
endpoint, los normaliza un error handler global en `app.py`.

### CORS

Abierto a cualquier origen por ahora (`flask-cors`, sin restringir
`origins`) para no bloquear la app móvil en desarrollo. **Restringir a
los dominios reales antes de producción** (`CORS(app, origins=[...])`
en `app.py`).

### Endpoints

Los que no dicen "no" en Auth requieren el header `Authorization:
Bearer <token>`. El body puede mandarse como JSON
(`Content-Type: application/json`, lo normal desde React Native) o
form-encoded, salvo donde dice "multipart" (subida de archivo).

| Método | Ruta | Auth | Body | Devuelve (`data`) |
|---|---|---|---|---|
| POST | `/registro` | no | `nombre, email, password, color?, icono?` | `access_token, usuario` |
| POST | `/login` | no | `email, password` | `access_token, usuario` |
| POST | `/logout` | sí | — | `mensaje` (borrar el token del lado del cliente) |
| GET | `/verificar-email/<token>` | no | — | `mensaje, usuario` |
| POST | `/reenviar-verificacion` | sí | — | `mensaje` |
| POST | `/olvidaste-password` | no | `email` | `mensaje` (siempre igual, exista o no el email) |
| POST | `/resetear-password/<token>` | no | `password` | `mensaje` |
| GET | `/perfil-actual` | sí | — | `usuario` (chico, para validar el token guardado al abrir la app) |
| GET | `/perfil/` | sí | — | `usuario, comunidades[], historial[]` (el "cuadro de trofeos" completo) |
| PATCH | `/perfil/avatar` | sí | config parcial o completa (ej. `{"pelo_color":"rubio"}`) | `usuario` |
| GET | `/comunidades/` | sí | — | `comunidades[]` (membresías del usuario) |
| POST | `/comunidades/crear` | sí | `nombre, tipo?("grupo_codigo"\|"zona_geografica"), codigo_postal?` | `comunidad` |
| POST | `/comunidades/unirse` | sí | `tipo?, codigo?` (grupo_codigo) o `tipo, codigo_postal, direccion` (zona_geografica) | `comunidad` |
| GET | `/comunidades/<id>` | sí, miembro | — | `comunidad, membresia, temporada, ranking[], tipos_reto[], envios_pendientes[], temporadas_cerradas[]` |
| POST | `/comunidades/<id>/cerrar_temporada` | sí, admin | — | `mensaje, temporada` |
| POST | `/comunidades/<id>/retos/crear` | sí, admin | `nombre, descripcion?, puntos_base, nivel_confianza("alto"\|"medio"\|"bajo")` + si es `"alto"`: `metrica_requerida("pasos"\|"distancia_km"\|"calorias"), valor_objetivo` | `tipo_reto` |
| POST | `/comunidades/<id>/retos/<reto_id>/envios` | sí, miembro | **multipart**: campo `foto` (archivo) | `envio` (incluye `foto_url`) |
| POST | `/comunidades/<id>/retos/<reto_id>/verificar_salud` | sí, miembro | `metrica, valor, fuente?("health_connect" por defecto)` | `envio` (`estado:"aprobado"` directo, `foto_url: null`) |
| POST | `/envios/<envio_id>/votar` | sí, miembro | `aprueba: "si"\|"no"` | `envio` |
| GET | `/comunidades/<id>/foro?pagina=1` | sí, miembro | — | `publicaciones[], pagina, por_pagina, total, total_paginas` |
| POST | `/comunidades/<id>/foro` | sí, miembro | `texto?` + **multipart opcional**: campo `foto` (al menos uno de los dos) | `publicacion` |
| DELETE | `/foro/<publicacion_id>` | sí, dueño o admin | — | `mensaje` |
| GET | `/uploads/<archivo>` | no | — | el archivo de imagen tal cual (no es JSON) |

Notas rápidas para armar la app:
- `unirse` con `tipo=zona_geografica` nunca devuelve ni acepta ver la
  dirección de otros miembros — se guarda solo para validar el código
  postal (`MembresiaComunidad.datos_extra_json`, nunca serializado).
- `POST .../cerrar_temporada` responde al toque; el cierre real
  (ranking final + archivo de resultados) corre en background —
  pollear `GET /comunidades/<id>` hasta que `temporada.estado` deje de
  ser `"cerrando"` para saber cuándo terminó.
- `nivel_confianza="alto"` ahora dispara verificación automática (ver
  "Verificación automática de retos" más abajo) — `"medio"`/`"bajo"`
  siguen siendo evidencia + votación como siempre, sin diferencia real
  entre ellos todavía.
- El foro es de moderación básica a propósito (MVP): borrar la propia
  publicación, o cualquiera si sos admin de la comunidad — no hay
  reportes ni edición todavía. Cada publicación trae `puede_borrar`
  ya calculado (dueño o admin) para no tener que recalcularlo en la
  app. `por_pagina` es fijo (`PUBLICACIONES_FORO_POR_PAGINA` en
  `config.py`, 20 por defecto), no se puede pedir otro tamaño de
  página desde el cliente.

## Avatar por capas

Reemplaza el placeholder viejo (color + ícono emoji). El catálogo
canónico —8 categorías (`cara`, `piel`, `ojos`, `pelo_estilo`,
`pelo_color`, `ropa_estilo`, `ropa_color`, `accesorio`), cada una con
sus opciones válidas— vive en `core/avatar.py` y está espejado a mano
en `retos-app-movil/avatar/catalogo.ts` (quien de verdad dibuja el
avatar, con `react-native-svg`). El backend solo valida y guarda:
`Usuario.avatar_config_json` es el mismo campo JSON de siempre, ahora
con estas claves en vez de `color`/`icono`.

- Un usuario nuevo arranca con `AVATAR_POR_DEFECTO` (ver
  `core/avatar.py`).
- `PATCH /perfil/avatar` acepta una config **parcial** — solo la
  categoría que cambió — y la fusiona con lo ya guardado
  (`core/avatar.fusionar_avatar_config`). Cualquier PATCH exitoso deja
  la config en formato nuevo y completo (las 8 categorías presentes),
  incluso si la cuenta todavía tenía el formato viejo.
- Agregar una opción nueva a una categoría existente, o una categoría
  entera nueva, no rompe avatares ya guardados: `avatar_config_valida()`
  no exige que estén todas las categorías presentes, y tanto el
  backend como `<Avatar>` (móvil) usan el default para las que falten.
  Este mismo catálogo es el punto pensado para vender skins a futuro
  (marcar una opción como premium es metadata del catálogo, no
  requiere tocar el esquema ni la config guardada de nadie).
- Cuentas viejas (formato `{"color","icono"}`) no se migran a la
  fuerza: `<Avatar>` (móvil) detecta el formato legado y sigue
  mostrando el círculo de color + emoji hasta que el usuario entra al
  editor y guarda un cambio.

## Verificación automática de retos (Health Connect)

`nivel_confianza="alto"` ya no es solo una etiqueta: dispara
verificación automática con datos de salud, sin foto ni votación. Hoy
solo está integrado **Health Connect en Android** — no hay Apple
HealthKit ni Strava todavía (deliberadamente fuera de alcance de este
paso).

- **`core/verificadores/`** es un paquete nuevo, hermano de
  `adaptadores/` pero para un problema distinto: `adaptadores/`
  decide "cómo se entra a una comunidad", `verificadores/` decide
  "cómo se aprueba un reto sin evidencia+votación". Mismo patrón
  (interfaz base + registro central en `__init__.py`) para poder sumar
  una fuente nueva (Apple HealthKit, Strava, un pulsómetro, lo que
  sea) sin tocar `core/motor_puntos.py` ni `api/`: una clase nueva que
  herede de `VerificadorSaludBase`, declarar qué métricas sabe
  reportar, y registrarla.
- Al crear un reto con `nivel_confianza="alto"` hay que mandar
  `metrica_requerida` (una de `core.verificadores.base.METRICAS_CONOCIDAS`:
  `"pasos"`, `"distancia_km"`, `"calorias"`) y `valor_objetivo` (el
  umbral a alcanzar o superar). Quedan en `null` para retos
  `"medio"`/`"bajo"`.
- `POST .../verificar_salud` recibe lo que la app ya leyó de Health
  Connect (`metrica`, `valor`) y crea el `Envio` **ya aprobado**
  (`foto_url: null`) si `valor >= valor_objetivo` — sin pasar por
  `envios_pendientes` ni votación. El backend nunca habla con Health
  Connect directamente (es una API on-device, no hay forma); confía en
  que la app leyó el dato real porque Health Connect exige permiso
  explícito del usuario para leerlo.
- Antifraude básico: mismo límite de 1 envío por `tipo_reto` cada 24h
  que ya existía para evidencia por foto (`usuario_puede_enviar()`,
  reusado tal cual — es la misma tabla `Envio` la que cuenta, no
  importa cómo se aprobó). La fuente queda auditada en
  `Envio.fuente_verificacion` / `metrica_reportada` / `valor_reportado`
  para poder revisar patrones sospechosos más adelante si hace falta.

## Decisiones tomadas (confirmadas contigo antes de codear)

El enunciado dejaba explícitamente algunas cosas a mi criterio o sin
especificar. Estas fueron las decisiones, ya conversadas:

1. **Autenticación**: originalmente sesión de Flask (Flask-Login), con
   `email` + `password_hash` (por eso `Usuario` tiene dos campos más
   de los que pedía el modelo mínimo). Con la migración a app móvil,
   `api/` pasó a JWT (`flask-jwt-extended`) — ver "API JSON / JWT" más
   arriba; `email`/`password_hash` siguen siendo la base de identidad
   en ambos esquemas, solo cambió cómo se prueba "quién soy" en cada
   request.
2. **Admin de comunidad**: es un campo `rol` (`admin`/`miembro`) en
   `MembresiaComunidad`, no "quien creó la comunidad" de forma
   implícita. El creador queda como `admin` automáticamente al crear
   la comunidad, pero el modelo ya permite tener varios admins o ceder
   el rol más adelante sin tocar el esquema.
3. **Frontend**: originalmente HTML + Jinja2 renderizado desde Flask
   (`dashboard/templates/` y `dashboard/static/`), sin frontend
   separado. Con la migración a React Native, `api/` es ahora una API
   JSON pura pensada para ese frontend nuevo; `dashboard/` queda en el
   repo sin borrar pero sin garantía de seguir funcionando de punta a
   punta (ver nota al principio del README).
4. **Fotos de evidencia**: subida real de archivo, guardada en
   `uploads/` en disco y servida por una ruta de Flask
   (`/uploads/<archivo>`). Cada archivo se guarda con un nombre único
   (`uuid + nombre original`) para evitar colisiones. Sigue aceptando
   `multipart/form-data` igual que antes — lo que cambió es que la
   respuesta ahora es JSON con la URL guardada, no un redirect.

## Arquitectura

```
core/            Lógica de dominio pura, sin saber nada de HTTP.
  modelo_eventos.py   Modelo canónico (todas las tablas SQLAlchemy).
  motor_puntos.py     Reglas de envío, votación y cálculo de ranking.
  temporadas.py       Ciclo de vida de temporadas (crear / cerrar).
  avatar.py           Catálogo del avatar por capas + validación.
  verificadores/      Cómo se aprueba un reto sin evidencia+votación.
    base.py               Interfaz abstracta VerificadorSaludBase.
    health_connect.py     Único verificador implementado hoy (Android).

adaptadores/     Cómo se entra a una comunidad, por tipo.
  base.py             Interfaz abstracta ComunidadAdapterBase.
  grupo_codigo.py     Grupo por código de invitación aleatorio.
  zona_geografica.py  Zona por código postal autodeclarado.

api/             API JSON (capa HTTP), un módulo por área.
  auth.py, comunidades.py, retos.py, envios.py, perfil.py, foro.py
  auth_utils.py       usuario_actual() a partir del JWT de la request.
  respuestas.py        Formato {ok, data} / {ok, error} consistente.
  serializadores.py    Modelo de core/ -> dict serializable a JSON.

dashboard/       Frontend Jinja2 original + estáticos + ruta de
                 /uploads. Sin borrar, pero sus formularios ya no
                 funcionan de punta a punta (ver nota arriba).
```

### Por qué esta separación importa para escalar

- **core/ no importa nada de Flask salvo `current_app.config`** (para
  leer constantes como "3 votos" o "24 horas"). Si mañana la app se
  parte en un backend API + frontend separado, `core/` no cambia —
  y así fue: la migración de sesión a JWT y de HTML a JSON tocó
  `api/`, `app.py`, `extensions.py` y `config.py`, pero ni un archivo
  de `core/` ni de `adaptadores/`.
- **adaptadores/base.py es el único lugar que sabe "cómo se entra a
  una comunidad"**. Agregar un tipo nuevo (una verificación GPS
  adicional para zonas, de empresa por dominio de correo — ambos
  fuera de alcance en este MVP) es crear una clase nueva que herede de
  `ComunidadAdapterBase` e implemente `generar_credencial_acceso` y
  `validar_credencial`, y registrarla en `adaptadores/__init__.py`.
  Nada en `api/` ni en `core/` necesita tocarse — así se agregó
  `zona_geografica.py` sin tocar `grupo_codigo.py`. Cada adaptador
  también puede guardar datos propios por membresía sin tocar el
  esquema común (`datos_extra_membresia()`, ver "Tipos de comunidad"
  más abajo).
- **El puntaje de la temporada activa no se guarda en una columna
  aparte**: se calcula en caliente sumando `puntos_base` de los
  `Envio` con `estado="aprobado"` cuyo `timestamp` cae dentro del
  rango `[fecha_inicio, fecha_fin)` de la temporada
  (`core/motor_puntos.calcular_ranking_temporada`). Esto es lo que
  hace que "la temporada nueva arranca en 0" sea automático: no hay
  ningún contador que resetear, la temporada nueva simplemente no
  tiene envíos todavía. El histórico sí es una tabla física
  (`ResultadoTemporada`) y ese nunca se borra.

## Cómo quedaron implementadas las reglas de negocio del enunciado

1. **3 votos positivos mínimo, de miembros de la misma comunidad, sin
   auto-voto** → `core/motor_puntos.usuario_puede_votar` /
   `registrar_voto`. Al llegar a 3 votos positivos el envío pasa a
   `aprobado` automáticamente (`_revisar_cierre_votacion`), y como el
   ranking se calcula sobre envíos aprobados, los puntos "se acreditan"
   solos, sin un paso adicional.
2. **Máx. 1 envío por usuario y tipo de reto cada 24h** →
   `core/motor_puntos.usuario_puede_enviar`, se valida antes de crear
   cualquier `Envio`.
3. **Auditoría**: cada `Envio` guarda `usuario_id` y `timestamp`
   siempre (son columnas obligatorias, no opcionales); no se construyó
   detección automática de patrones, tal como pedía el alcance.
4. **Cierre de temporada** → `core/temporadas.cerrar_temporada`:
   calcula el ranking final, guarda un `ResultadoTemporada` por cada
   miembro (top 3 con `recompensa_otorgada` = oro/plata/bronce),
   marca la temporada como `cerrada` y crea la siguiente. Puede
   dispararse manualmente (botón de admin en el dashboard,
   `POST /comunidades/<id>/cerrar_temporada`) o automáticamente cuando
   se vence el plazo, vía el cron en proceso descrito en "Cierre
   automático de temporada" más abajo.
5. **Perfil con avatar, comunidades e historial tipo "cuadro de
   trofeos"** → `api/perfil.py` + `dashboard/templates/perfil.html`.

## Flujo de uso (en el orden que pediste)

1. `/registro` — crear cuenta (nombre, email, contraseña, avatar
   placeholder: color + ícono).
2. `/comunidades/crear` — crea comunidad, genera código de invitación
   de 6 caracteres, te vuelve admin.
3. `/comunidades/unirse` — otro usuario entra con el código.
4. Dentro de la comunidad (admin): "+ Crear tipo de reto" — nombre,
   puntos, nivel de confianza. `metodo_verificacion` queda fijo en
   `"votacion"`.
5. Cualquier miembro sube una foto como evidencia de un reto.
6. Otros miembros votan 👍/👎 el envío pendiente.
7. Al tercer voto positivo, el envío se aprueba solo y los puntos
   aparecen de inmediato en el ranking en vivo de la comunidad.
8. Admin cierra la temporada cuando quiere (botón "Cerrar temporada").
9. El historial queda visible para siempre en `/perfil/` de cada
   usuario.

## Tipos de comunidad

Dos adaptadores implementados hoy (`adaptadores/`), ambos detrás de la
misma interfaz `ComunidadAdapterBase` — nada en `api/`/`core/` sabe
cuál es cuál:

- **`grupo_codigo`** — el original: código de invitación aleatorio de
  6 caracteres, para grupos privados (amigos, familia, compañeros).
- **`zona_geografica`** — un barrio, urbanización o campus (el nombre
  es genérico a propósito, no asume que siempre es residencial). El
  admin define el código postal que representa la zona al crearla
  (queda en `Comunidad.codigo_invitacion`, igual que el código de
  invitación); para unirse, cualquiera escribe su dirección completa y
  su código postal, y se valida que el código postal coincida.
  **No hay verificación por GPS** — se investigó y no existe un dato
  confiable y gratuito de límites de barrio en ningún proveedor (ni
  Google Maps), así que es 100% autodeclarado por ahora.
  - La dirección se guarda (`MembresiaComunidad.datos_extra_json`)
    solo para uso interno de esa verificación — **nunca se muestra en
    ninguna plantilla ni a otros miembros**, ni siquiera al admin; lo
    único visible de un miembro sigue siendo su nombre + avatar, igual
    que en `grupo_codigo`. Cubierto por
    `tests/test_comunidades_http.py::test_direccion_nunca_aparece_en_el_detalle_de_la_comunidad`.
  - Punto de extensión ya dejado abierto para el futuro: una
    verificación GPS adicional (ej. una insignia de "vecino
    verificado" al confirmar la ubicación real al menos una vez) se
    agregaría implementando `datos_extra_membresia()` en el adaptador,
    sin tocar `ComunidadAdapterBase.unirse()` ni nada fuera de
    `adaptadores/`.

Al crear o unirse a una comunidad, el tipo se elige con un selector en
el formulario (`crear_comunidad.html` / `unirse_comunidad.html`); los
campos específicos de cada tipo se muestran/ocultan con CSS `:has()`,
sin JavaScript.

## Fuera de alcance en este MVP (tal como se pidió)

Google Fit/Apple Health y otra verificación por sensores/wearables,
verificación geográfica por GPS real (ver arriba — hoy es por código
postal autodeclarado), comunidades de empresa por dominio de correo,
sistema de avatar por capas, moderación con IA, pagos, foros. El punto
de extensión para todo esto ya está preparado en `adaptadores/`
(nuevos tipos de comunidad) y en `core/modelo_eventos.TipoReto` (los
otros niveles de `nivel_confianza`); el resto requiere diseño propio
cuando se priorice.

## Verificación de email y recuperación de contraseña

`core/emails.py` genera tokens firmados (itsdangerous, usando
`SECRET_KEY`, sin dependencias nuevas) para dos flujos:

- Al registrarse, se manda un link a `/verificar-email/<token>`
  (válido `TOKEN_EXPIRACION_VERIFICACION_HORAS`, 24h por defecto). El
  usuario puede seguir usando la app sin verificar — el layout muestra
  un aviso con link para reenviarlo (`/reenviar-verificacion`).
- `/olvidaste-password` → `/resetear-password/<token>` (válido
  `TOKEN_EXPIRACION_RESET_HORAS`, 1h por defecto). El mensaje tras
  pedir el reset es siempre el mismo exista o no el email, para no
  revelar qué correos están registrados.

No hay proveedor SMTP configurado (decisión tomada con el usuario): en
vez de mandar el correo de verdad, `enviar_email()` lo imprime en la
consola del servidor (`flask run` / `python run.py`) — ahí es donde
hay que copiar el link mientras se prueba localmente. Para envío real,
el único punto que hay que tocar es el cuerpo de esa función (por
ejemplo con `smtplib` y las variables `MAIL_SERVER`/`MAIL_REMITENTE` de
`config.py`, que ya están ahí como punto de extensión).

## Cierre automático de temporada

`core/temporadas.cerrar_temporadas_vencidas()` cierra toda temporada
activa cuya `fecha_fin` ya pasó (mismo `cerrar_temporada()` de siempre,
solo que aplicado en lote). `app.py` arranca un `BackgroundScheduler`
de APScheduler que llama a esa función cada
`INTERVALO_CRON_TEMPORADAS_MIN` minutos (60 por defecto) mientras la
app está corriendo — no depende de configurar cron/Task Scheduler del
sistema operativo. Se puede desactivar con `HABILITAR_CRON_TEMPORADAS
= False`; se desactiva solo bajo `pytest`/`TESTING`. El botón manual
de "Cerrar temporada" sigue funcionando igual para cuando un admin
quiera cerrarla antes de que se cumpla el plazo.

## Cierre de temporada en background

Tanto el botón manual como el cron corren `core/temporadas.cerrar_temporada`,
que calcula el ranking final y archiva un `ResultadoTemporada` por
miembro — para una comunidad grande esto puede tardar. Por eso
`api/comunidades.cerrar_temporada` no lo hace dentro de la request:

1. Marca la temporada como `"cerrando"` (estado transitorio, además de
   `activa`/`cerrada`) y responde de inmediato.
2. Un hilo (`threading.Thread`, daemon) hace el trabajo pesado con su
   propio `app_context` y la deja `"cerrada"` al terminar.
3. Mientras está `"cerrando"`, el dashboard de la comunidad no muestra
   el botón (evita doble clic) y se refresca solo cada 3s hasta ver la
   temporada nueva. `obtener_temporada_activa()` trata `"cerrando"`
   igual que `"activa"` para no crear una temporada de más mientras
   tanto.

   ⚠️ **Bug corregido**: el `<meta http-equiv="refresh">` que hace ese
   refresco vivía en un `{% block head_extra %}` envuelto en
   `{% if temporada.estado == "cerrando" %}` en la plantilla hija — pero
   en Jinja2 un `{% block %}` de una plantilla hija que hace `extends`
   se registra como override del bloque del padre **sin importar** el
   `{% if %}` que lo rodee (es de las plantillas hijas que Jinja
   registra en una pasada previa, no evalúa el `if` al vuelo). Resultado:
   la página se recargaba sola cada 3s **siempre**, sin importar el
   estado real, cortando cualquier formulario en uso a mitad de camino
   (reportado como "subir evidencia no funciona" cuando el usuario
   tardaba más de 3s en elegir el archivo). Arreglado moviendo el
   `{% if %}` **adentro** del bloque, en `comunidad_detalle.html`.
   Cubierto por `tests/test_comunidades_http.py::test_auto_refresh_*`.

No se usa una cola de tareas externa (RQ/Celery + Redis, que sí se
consideró): un hilo en el mismo proceso alcanza para el tamaño "grupos
pequeños" del MVP y no exige instalar/correr nada aparte. Si el
proyecto crece a comunidades grandes, migrar de `threading.Thread` a
una cola real es el paso natural — `_iniciar_cierre_en_background()`
en `api/comunidades.py` es el único lugar que habría que tocar.

## Bugs corregidos (reportados en uso real)

- **CSS no cargaba (`/static/css/style.css` → 404)**: `Flask(__name__)`
  registra por defecto su propia ruta `/static/<archivo>` apuntando a
  una carpeta `static/` en la raíz que no existe — el frontend real
  vive en `dashboard/static/` (blueprint propio, con su propia ruta
  `/static/<archivo>`). Como las dos rutas eran idénticas, la de Flask
  le ganaba el enrutamiento a la del blueprint y el CSS real nunca se
  servía, aunque `url_for('dashboard.static', ...)` generara la URL
  "correcta". Arreglado con `Flask(__name__, static_folder=None)` en
  `app.py` para que solo quede la ruta del blueprint.
- **Subir evidencia "no funcionaba"**: con archivos chicos sí subía
  bien; el bug aparecía con fotos de tamaño realista de celular
  (fácilmente varios MB): al superar `MAX_CONTENT_LENGTH` (8 MB),
  Werkzeug devolvía una página cruda `413 Request Entity Too Large`
  sin ningún manejo — parecía que la app estaba rota. Se agregó
  `@app.errorhandler(413)` en `app.py` que redirige de vuelta con un
  mensaje claro ("la foto pesa demasiado, máx. 8 MB") en vez del error
  crudo.

De paso: texto de ayuda sobre qué significa cada `nivel_confianza` al
crear un tipo de reto (`crear_reto.html`, deja explícito que hoy todos
funcionan como "Bajo": evidencia + votación), y un pulido visual del
CSS (paleta, tipografía, sombras, estados de foco, responsive básico).

## Limitaciones conocidas del MVP (para tener en cuenta)

- Sigue habiendo un límite de tamaño de imagen de 8 MB por request
  (`MAX_CONTENT_LENGTH` en `config.py`) — ya no rompe la app (ver
  arriba), pero fotos más pesadas que eso se siguen rechazando, sin
  compresión automática del lado del servidor.

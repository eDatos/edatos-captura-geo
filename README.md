# e-capturaGeo — OpenStreetMap privado + OSMCha (ISTAC)

Meta-repositorio (superproyecto git) del proyecto **e-capturaGeo**: un OpenStreetMap privado con el
editor **iD** integrado y la consola de revisión de cambios **OSMCha** (con mapa antes/después).
Todo se levanta con **Docker Compose** en dos grupos de contenedores —los proyectos Compose
`custom-osm` y `osmcha`, nombres internos definidos en `up.sh`— que trabajan juntos:

- **`custom-osm`** — el OSM privado: editar el mapa con iD y alimentar el feed que consume OSMCha.
- **`osmcha`** — la consola de revisión de changesets, con augmented diffs (antes/después).

Este repo **no copia el código** de los componentes: cada subcarpeta es un **submódulo** fijado a un
commit concreto de su fork (ver [Submódulos y forks](#submódulos-y-forks)). Clonarlo con
`--recurse-submodules` reproduce el montaje completo en un estado coherente y versionado.

---

## Prerrequisitos

- **Docker Desktop** con Docker Compose **v2.24+** (se usa `!override` y `--env-file`).
- **git ≥ 2.12** (submódulos).
- **Credenciales del GitLab interno** (`git.arte-consultores.com`) para clonar los forks.
- **Clonar en disco local**, no en una unidad de red:
  - en unidad de red los *locks* de git fallan, y
  - Docker Desktop no monta *bind-mounts* desde unidades de red (el montaje usa **named volumes**
    para esquivarlo, pero el clon en local evita los problemas de git).
- **Windows**: deja que `.gitattributes` gestione los finales de línea (LF en los `*.sh`). Si tienes
  `core.autocrlf=true` global, el `.gitattributes` del repo ya fuerza LF en los scripts.

---

## 1. Clonar el repositorio (con submódulos)

```bash
git clone --recurse-submodules \
  https://git.arte-consultores.com/istac/e-capturaGeo/e-capturaGeo.git
cd e-capturaGeo
```

Si ya lo clonaste **sin** `--recurse-submodules`, inicializa los submódulos:

```bash
git submodule update --init --recursive
```

Comprueba que los 8 módulos están en su commit fijado (sin prefijo `+`/`-`):

```bash
git submodule status
```

Y configura los 8 clones (una vez): añade el remoto `upstream` = repo oficial de GitHub —el clonado
solo crea `origin`, y sin `upstream` no se puede rebasar sobre el upstream, que es el principio
inviolable del proyecto— y fija el `core.autocrlf` que necesita `openstreetmap-cgimap`:

```bash
bash etc/scripts/bash/setup-submodules.sh     # sin Git Bash: etc\scripts\cmd\setup-submodules.cmd
```

Es idempotente y no toca el checkout de los submódulos, así que se puede relanzar en cualquier
momento, incluso a mitad de un evolutivo.

---

## 2. Configurar el entorno

Toda la configuración específica de entorno (URLs, puertos, credenciales, claves OAuth) sale del
**common metadata de eDatos** —la tabla compartida `tb_data_configurations`, bajo el prefijo
`edatos.captura-geo.`—, igual que en el resto de aplicaciones de la plataforma. El fichero local
`deploy.env.<entorno>` solo dice **dónde está esa tabla**. Créalo a partir de la plantilla:

```bash
cp deploy.env.example deploy.env.local
```

(`deploy.env.*` está *gitignored*: nunca se versiona; la plantilla `deploy.env.example` sí.)

### Conexión al common metadata

Rellena el bloque de arranque. Es lo **único** que hay en ese fichero: no existe forma de fijar
localmente ninguno de los demás parámetros.

```bash
EDATOS_CONFIGURATION_DB_URL=jdbc:postgresql://host:5432/metadata
EDATOS_CONFIGURATION_DB_USERNAME=usuario_de_solo_lectura
EDATOS_CONFIGURATION_DB_PASSWORD=<contraseña CIFRADA>
EDATOS_CONFIGURATION_DB_SCHEMA=metamac_common_metadata_bd
```

La contraseña va cifrada en formato `EDatosEncryptor` (el mismo de las aplicaciones Java). Para
generarla:

```bash
docker run --rm edatos-config:v1 python -m edatos_config encrypt "la contraseña"
```

La imagen `edatos-config:v1` la construye cualquier ejecución de `resolve-config.sh` o `up.sh`,
antes de comprobar nada: si aún no la tienes, lanza `bash etc/scripts/bash/resolve-config.sh local`
aunque aborte por falta de conexión.

La configuración se extrae **en cada arranque**: no se cachea entre ejecuciones. Cambiar un valor
en la tabla y volver a lanzar `up.sh` basta para que llegue a los contenedores. Y si falta una clave
obligatoria o la tabla no responde, `up.sh` aborta **antes de levantar nada**, diciendo cuál falla.

### Sembrar la tabla

En `etc/db/common-metadata/postgresql/01-create/` hay un script, con la misma estructura que
`edatos-registries`, que ejecuta a mano quien administre el common metadata (este repo sólo lee):
`01-edatos-captura-geo-import-data.sql`, una plantilla con `FILL_*` y, bajo cada clave, el valor de
**DESARROLLO** comentado.

Los valores de cada entorno se rellenan al ejecutarlo y no se versionan aquí: la tabla es la fuente
de la verdad y las credenciales no entran en el repo. Como no hay modo offline, para trabajar en
local necesitas un common metadata alcanzable con ese script cargado y los `FILL_*` puestos a los
valores de Docker Desktop (`localhost`, `host.docker.internal` y los puertos publicados).

Tres claves son **de la plataforma** y este repo no las siembra, porque las comparten todas las
aplicaciones de eDatos: `metamac.navbar.url` (barra de navegación), `metamac.app.style.css.url`
(hoja de estilos del tema Alisios) y `metamac.security.cas_service_logout_url` (cierre de sesión del
CAS; esta última es opcional). Comprueba que existan antes de arrancar.

---

## 3. Primer arranque (construye las imágenes)

Los scripts viven en `etc/scripts/bash/` (los nativos de Windows, en `etc/scripts/cmd/`) y se lanzan
siempre **desde la raíz del repo**: resuelven la raíz a partir de su propia ubicación, así que la
ruta es solo la invocación, no un `cd`.

```bash
bash etc/scripts/bash/up.sh local --build
```

`up.sh local --build`:
1. hace `source` de `deploy.env.local`,
2. renderiza las plantillas `.dev.*` a los `.env*` reales que leen los compose,
3. levanta **ambos** grupos con `docker compose ... up -d --build` — `web` y `cgimap` compilan
   directamente desde el working tree de sus submódulos (`openstreetmap-website`,
   `openstreetmap-cgimap`), igual que `osmcha-django`/`osmcha-frontend`/`osmx-adiff-builder`,
4. imprime las URLs al terminar.

En arranques posteriores (sin cambios de código) basta `bash etc/scripts/bash/up.sh` (sin `--build`).

---

## 4. Sembrar el pipeline de augmented diffs

**Una vez por despliegue** (y de nuevo tras `down.sh -v`), con el stack `custom-osm` ya levantado:

```bash
bash etc/scripts/bash/bootstrap-adiff.sh local
```

Es **idempotente**: crea el `state.txt` inicial del feed por minuto (osmdbt) y siembra el espejo
OSMExpress (`planet.osmx`) fijando su número de secuencia. Solo los changesets **nuevos** (tras la
semilla) generan su `.adiff`.

---

## 5. Acceder y comprobar

| Qué | Dónde | Acceso |
|---|---|---|
| OSM (web + API + iD) | http://localhost:8088 | login **CAS** (SSO) — ver [Autenticación CAS](#autenticación-cas-oidc) |
| Editor iD | http://localhost:8088/edit | |
| OSMCha (revisión) | http://localhost:8000 | login **CAS** vía OSM (solo roles ADMINISTRADOR/TECNICO_DIFUSION) |
| Mapa antes/después (adiff) | http://localhost:8083 | `/changesets/<id>.adiff` |
| Feeds internos | http://localhost:8082 (changesets) · http://localhost:8084 (por minuto) | |

> Son los valores del entorno local por defecto; URLs/puertos se parametrizan en `deploy.env.<entorno>`.
> El usuario `admin` (creado en el primer arranque) sigue existiendo para registrar las apps OAuth,
> pero con CAS activo **no** puede entrar por web (login solo-CAS); su recuperación es vía consola Rails.

**Prueba de humo:**
1. Entra en http://localhost con un usuario CAS que tenga el rol `CAPTURA_GEO#TECNICO_PRODUCCION`,
   `#TECNICO_DIFUSION` o `#ADMINISTRADOR`.
2. En http://localhost/edit (iD), crea o mueve un nodo y pulsa **Upload**.
3. En http://localhost:8000 (OSMCha), con un usuario `TECNICO_DIFUSION` o `ADMINISTRADOR`, el
   changeset aparece en la lista; al abrirlo se ve el mapa **antes/después**.

---

## Autenticación CAS (OIDC)

El acceso a OSM y OSMCha se delega en el **CAS corporativo** (Apereo, modo OpenID Connect).

- **El OSM es el único cliente CAS.** Registra el proveedor OpenID Connect `cas` y, en el primer
  login, **autoaprovisiona** la cuenta OSM. OSMCha **no cambia su flujo**: sigue autenticando vía
  OAuth2 contra el OSM (token y comentado de changesets intactos), de modo que su login queda
  igualmente detrás del CAS.
- **Control de acceso por el claim `acl`.** El token del CAS trae una lista `acl` de cadenas
  `CAPTURA_GEO#<ROL>`. Un usuario sin **ningún** rol para `CAPTURA_GEO` recibe **error de login**.
- **Mapeo de roles** (parametrizable en `deploy.env`):

  | Rol CAS (`acl`) | Rol OSM | OSM | OSMCha |
  |---|---|---|---|
  | `ADMINISTRADOR` | `administrator` + `moderator` | admin total | staff + superuser |
  | `TECNICO_DIFUSION` | `moderator` | editor de mapa | acceso revisor |
  | `TECNICO_PRODUCCION` | (ninguno) | editor de mapa | **sin acceso** |
  | (sin `CAPTURA_GEO`) | — | **login denegado** | **login denegado** |

**Configuración** (en `deploy.env.<entorno>`, ver `deploy.env.example`): `CAS_OIDC_ISSUER`,
`CAS_OIDC_CLIENT_ID`, `CAS_OIDC_CLIENT_SECRET`, `CAS_OIDC_REDIRECT_URI`, `CAS_OIDC_SCOPE`,
`CAS_APP_CODE`, `CAS_ACL_CLAIM`, `CAS_ROLE_{ADMIN,OSMCHA,MAPPER}` y, para OSMCha,
`OSMCHA_ACCESS_OSM_ROLES` / `OSMCHA_ADMIN_OSM_ROLE`.

**En el CAS** hay que registrar el cliente (`CAS_OIDC_CLIENT_ID`) con
`redirect_uri = ${OSM_PUBLIC_URL}/auth/cas/callback`, liberar los scopes `openid profile groups` y
asegurar que el claim `acl` se incluye. (Al ir OSMCha vía OSM, no necesita su propio redirect en el CAS.)

> **Reconstrucción obligatoria:** los cambios viven en el `Gemfile` y en `start.sh` del `web`, así que
> tras pinchar estos submódulos hay que **`bash etc/scripts/bash/up.sh local --build`** (regenera el tarball de código y
> resuelve la nueva gema `omniauth_openid_connect`).

**Desactivar CAS (dev local sin CAS):** deja `CAS_OIDC_ISSUER=` vacío (el OSM vuelve al login por
contraseña) y `OSMCHA_ACCESS_OSM_ROLES=` vacío (OSMCha desactiva el gate de roles).

---

## Operación diaria

```bash
bash etc/scripts/bash/up.sh                  # levantar ambos grupos (datos conservados)
bash etc/scripts/bash/down.sh                # parar ambos grupos (datos conservados en named volumes)
bash etc/scripts/bash/down.sh -v             # parar y BORRAR los volúmenes (hay que re-sembrar: bootstrap-adiff.sh)
```

Ver estado de los contenedores:

```bash
cd osm-seed      && docker compose -p custom-osm -f compose/web.yml          -f compose/override.local.yml ps
cd osmcha-django && docker compose -p osmcha      -f docker-compose.yml       -f override.local.yml ps
```

> Para el ciclo editar → probar → commitear de un cambio de código (y qué relanzar según el fichero
> que toques), ver "Desarrollar un evolutivo".

---

## Otros entornos (p. ej. dominio real con HTTPS)

```bash
cp deploy.env.example deploy.env.prod    # crea la config del nuevo entorno
# rellenar SOLO el bloque EDATOS_CONFIGURATION_* (dónde está el common metadata de ese entorno) y:
bash etc/scripts/bash/up.sh prod
bash etc/scripts/bash/bootstrap-adiff.sh prod
```

Los valores del entorno no van en ese fichero, sino en la tabla `tb_data_configurations` de **ese**
common metadata: siémbrala con
`etc/db/common-metadata/postgresql/01-create/01-edatos-captura-geo-import-data.sql`.

Para un dominio real: `osm.internal_url` = `osm.public_url`, `osm.server_protocol=https`,
`oauth.insecure_transport=0`, y **regenerar las apps OAuth** en ese OSM (los uid/secret son
por-instancia). El mapeo completo clave ↔ variable está en `config/deploy_env.py`, y el detalle de
las reglas de coherencia en la cabecera de `deploy.env.example`.

---

## Submódulos y forks

Los 8 componentes son forks ISTAC alojados en el GitLab interno (grupo
[`istac/e-capturaGeo`](https://git.arte-consultores.com/istac/e-capturaGeo)), enlazados aquí como
submódulos. Cada clon tiene `origin` = fork GitLab y `upstream` = repo oficial de GitHub.

| Submódulo | Commit upstream base | Upstream |
|---|---|---|
| openstreetmap-website | `137ed39c` | openstreetmap/openstreetmap-website |
| iD | `9cfc2359` (tag v2.41.0) | openstreetmap/iD |
| openstreetmap-cgimap | `01e33669` | zerebubuth/openstreetmap-cgimap |
| osm-seed | `07680419` | developmentseed/osm-seed |
| osmcha | `293c4ce1` | OSMCha/osmcha |
| osmcha-django | `65c42102` | OSMCha/osmcha-django |
| osmcha-frontend | `ccca4398` | OSMCha/osmcha-frontend |
| osmx-adiff-builder | `9159ce94` | OSMCha/osmx-adiff-builder |

La rama de desarrollo de todos los forks es **`develop`**.

- La columna **Commit upstream base** es el commit de `develop` del que partimos. En la mayoría
  coincide con el commit fijado por el meta-repo; en `osm-seed`, `osmcha-django` y
  `osmx-adiff-builder` el meta-repo fija un commit posterior (base + cambios propios).
- Commits exactos fijados en el meta-repo: `git submodule status`. (`.gitmodules` no guarda commits:
  solo la ruta, la URL y la rama que sigue `--remote`; ver "Desarrollar un evolutivo".)

### Desarrollar un evolutivo

El código vive en el submódulo; el meta-repo solo mueve el puntero. **No hace falta commitear para
probar**: las imágenes se construyen desde el working tree de cada submódulo, con cambios sin
commitear incluidos.

`.gitmodules` declara `branch = .` en los 8 módulos, así que `--remote` sigue **la rama del mismo
nombre** que la del meta-repo (en `develop`, el `develop` de cada fork; en `master`, su `master`).
Solo `--remote` lee esa clave: el clonado, `git submodule update` y el CI usan siempre el **commit
fijado**, así que el puntero nunca flota. Detalle y alternativas en CLAUDE.md, "Syncing the
submodules".

**0. Antes de abrir el ticket: `develop` al día.** Tras clonar (o tras cualquier `git pull` del
meta-repo) los submódulos quedan en detached HEAD, y mezclar ahí deja el resultado colgando, así que
primero se pasan a la rama:

```bash
git switch develop && git submodule foreach 'git switch develop'
git submodule update --remote --merge      # trae lo publicado en el develop de cada fork
```

Pruébalo con `bash etc/scripts/bash/up.sh local --build` y, si arranca, commitea los punteros: así el ticket no parte
de una base vieja.

**1. Abrir el ticket.** Rama en el meta-repo y, con **el mismo nombre**, en cada módulo que vayas a
tocar (parte del commit fijado, que es donde ya está el working tree):

```bash
git switch -c EDATOS-XXXX-Descripcion develop
git -C <modulo> switch -c EDATOS-XXXX-Descripcion
```

Créala solo en los módulos que toques. Las 8 (incluidas las vacías) solo compensan si vas a saltar de
máquina a mitad del ticket antes de consolidar los punteros —el único caso en que `--remote` aporta
algo dentro de un ticket—; el `foreach` copia el nombre del meta-repo y evita el error de tipeo:

```bash
git submodule foreach 'git switch -c "$(git -C "$toplevel" symbolic-ref --short HEAD)" && git push -u origin HEAD'
```

**2. Editar y probar.** Qué relanzar según lo que toques:

| Qué tocas | Qué ejecutar |
|---|---|
| `openstreetmap-website/app/views/**` (ERB) o `app/assets/stylesheets/**` (SCSS) | nada, recarga el navegador; requiere `up.sh local --dev` (la primera vez, `--dev --build`) |
| Cualquier otro Ruby: `app/controllers`, `app/models`, `lib/`, `config/initializers` | `up.sh local --build` — el override de dev solo bind-montea `views`, `stylesheets` y `start.sh` |
| `Gemfile`, `images/web/Dockerfile`, `images/web/start.sh` | `up.sh local --build` |
| `openstreetmap-cgimap`, `osmcha-django`, `osmcha-frontend`, `osmx-adiff-builder` | `up.sh local --build` (en `osmcha-django` el bind-mount `.:/app` está eliminado a propósito) |
| `iD/dist/**` (el bundle ya compilado) | `up.sh local --build` |
| `iD/modules/**`, `iD/css/**`, `iD/data/**`, `iD/svg/**` (la fuente) | `npm install && npm run all` dentro de `iD/`, y luego `up.sh local --build` |
| Overrides de compose, plantillas `.dev.*` | `up.sh local` |
| Un valor del common metadata | `up.sh local` (se re-extrae en cada arranque) |

`--build` reconstruye los dos grupos, pero la caché de Docker solo recompila de verdad el módulo que
cambiaste, y `up.sh --build` ya reinicia el frontend de OSMCha (evita el 502). Comprueba en
`:8088` / `:8000` / `:8083` y commitea solo cuando funcione.

iD son **dos filas** porque de su árbol solo se consume `dist/`: la imagen `web` copia ese directorio
sobre el que instala yarn, así que un cambio en la fuente no llega hasta que lanzas el build de iD que
lo regenera (`dist/` va committeado en el repo de iD, como hace upstream en cada release). Y no tiene
recarga en caliente ni con `--dev`: ese override solo bind-montea `app/views` y `app/assets/stylesheets`
de `openstreetmap-website`, no `node_modules`, y `start.sh` no reprecompila assets al arrancar. Detalle
en CLAUDE.md, "Building images from the local clones".

**3. Ojo al detached HEAD.** Con `submodule.recurse = true`, cada `git pull`/`git switch` del
meta-repo re-detacha los 8 módulos al commit fijado. No pierdes commits (siguen colgando de la rama
del módulo), pero uno hecho sobre detached HEAD se queda huérfano en el siguiente checkout:

```bash
git submodule foreach -q 'printf "%-24s %s\n" "$name" "$(git symbolic-ref --short -q HEAD || echo DETACHED)"'
```

**4. Consolidar: un commit por módulo + uno del meta-repo.** Formato del mensaje en CLAUDE.md,
"Commit message convention".

```bash
git -C <modulo> commit -am "EDATOS-XXXX - feat(scope): Se añade…" && git -C <modulo> push -u origin HEAD
git add <modulo1> <modulo2> && git commit -m "EDATOS-XXXX - feat(scope): Se añade…" && git push
```

Un evolutivo multi-módulo = ramas en cada submódulo afectado + **un único commit** en el meta-repo
que avanza todos los punteros (el MR del meta-repo "ata" los MRs de cada módulo). Con
`push.recurseSubmodules = on-demand` el push del meta-repo arrastra los commits de módulo que
falten, pero solo si el submódulo está en una rama (ver paso 3).

**5. Traer lo último de `develop` a mitad de ticket** (no lee `.gitmodules`, así que da igual el
valor de `branch`):

```bash
git submodule foreach 'git fetch -q origin && git merge --no-edit origin/develop'
```

**6. Retomar en otra máquina.** Con los punteros ya commiteados, `git switch <rama>` y
`git submodule update --init --recursive` reproducen el stack exacto. Si empujaste trabajo de módulo
**sin** avanzar los punteros, ahí es donde necesitas la rama en los 8 forks y `--remote --merge`.

- `--remote` busca el nombre de rama **literal**, así que falla en los forks donde no exista.
  `master` y `develop` están en los 8; una rama de ticket, normalmente no.
- Config recomendada (una vez): `git config --global submodule.recurse true` y
  `git config --global push.recurseSubmodules on-demand`.
- Los remotos `upstream` de los 8 clones los crea `setup-submodules.sh` (paso 1), no el clonado:
  `.gitmodules` solo define `origin`.

---

## Integración continua (CI)

> EDATOS-5941: el pipeline **no vive en este repo** sino en `sistemas`:
> `gitlab-ci/.gitlab-ci-e-capturageo.yml`. Construye las 8 imágenes, espeja `memcached` y `redis` en
> `docker.arte-consultores.com/edatos` y dispara el despliegue del stack `captura-geo` en `edatos-stack`.

Ajustes del proyecto GitLab `istac/e-capturaGeo` que el `.yml` no puede hacer por sí mismo:

1. *Settings → CI/CD → CI/CD configuration file* =
   `gitlab-ci/.gitlab-ci-e-capturageo.yml@istac/sistemas`. Sin `:refname` se lee de `master` de
   `sistemas`; para probar antes de fusionar ese MR, añadir `:EDATOS-5941-IC_OSM_y_OSMCha` y quitarlo al
   fusionar. Activarlo **solo cuando el fichero exista** en la rama apuntada.
2. **Job token**: el pipeline corre en este meta-repo, y las URLs de `.gitmodules` son relativas, así
   que en **cada uno de los 8 forks**, *Settings → CI/CD → Job token permissions (allowlist)* → añadir
   `istac/e-capturaGeo`. Quien empuja necesita además lectura en los forks.
3. Variables visibles en el proyecto: `SISTEMAS_ACCESS_TOKEN`, `ARTE_DOCKER_REGISTRY_PASS`,
   `SSH_PRIVATE_KEY`; y permiso del usuario para crear pipelines en `master` de `edatos-stack`.

Los submódulos se clonan **solo en los jobs de imagen** (`GIT_SUBMODULE_STRATEGY: recursive`,
`GIT_SUBMODULE_FORCE_HTTPS`, `GIT_SUBMODULE_DEPTH: 1` y `GIT_SUBMODULE_PATHS` por imagen). Las ramas:
en `develop` build y trigger son automáticos; en las demás, manuales; en `master`, manuales con
`.release_rules_template`. La versión es `1.0.0-<fecha>-<IID>-SNAPSHOT` en ramas y sin `-SNAPSHOT` en
`master`. El iD que se empaqueta es el `iD/dist` **commiteado** del submódulo: un cambio en
`iD/modules/**` exige regenerarlo y commitearlo antes.

## Despliegue en Docker Swarm (arte/dev)

EDATOS-5941. Resumen operativo; el diseño y los porqués están en `CLAUDE.md`, "Deployment (Swarm)".

- **Orden del primer despliegue** (no es automático): (0) instancia PostgreSQL dedicada con la apidb y
  la BD de OSMCha, claves sembradas, cliente CAS, MR de `sistemas` fusionado y HAProxy desplegado;
  (1) publicar las 10 imágenes con el pipeline; (2) **solo entonces** fusionar el alta en
  `edatos-stack` (antes, el 404 de una imagen rompe `prepare deployment` de toda la plataforma);
  (3) lanzar `prepare deployment` a mano con `TARGET_STACK=captura-geo`; (4) `deploy develop`.
- **Releer el common metadata** tras cambiar una fila: en el manager,
  `docker service update --force edatos_captura_geo_<servicio>`.
- **Cambiar el puntero o la plantilla de la config**: subir `captura_geo.bootstrap_env_version` por
  encima del mayor del historial y relanzar con `TARGET_STACK=captura-geo`.
- **Antes de desplegar una versión con migraciones**: respaldo lógico de la apidb y de la BD de
  OSMCha (`web` y `django` migran al arrancar y usan `failure_action: pause`).
- **Restricción de nodo**: todos los servicios caen en el mismo nodo (`captura_geo.node_constraint`),
  porque comparten directorios de `/data/edatos/captura-geo`.

### Validar el prefijo en local

En arte el OSM y OSMCha cuelgan de `/cuestionarios-geoespaciales` y
`/cuestionarios-geoespaciales-internal` del mismo dominio. Para reproducirlo en local sin Traefik hay
un proxy efímero que da un único origen (`http://localhost:8090`) con las mismas reglas:

1. En el common metadata **local**, añadir el path a las URLs (y deshacerlo al terminar):
   `osm.public_url` = `http://localhost:8090/cuestionarios-geoespaciales`,
   `osm.internal_url` = `http://host.docker.internal:8090/cuestionarios-geoespaciales`,
   `osmcha.public_url` = `http://localhost:8090/cuestionarios-geoespaciales-internal`,
   `adiff.public_url` = `http://localhost:8090/cuestionarios-geoespaciales/adiff` y
   `cas.oidc.redirect_uri` = `http://localhost:8090/cuestionarios-geoespaciales/auth/cas/callback`
   (registrado también en el CAS de desarrollo).
2. `bash etc/scripts/bash/up.sh local --build --prefix`: el prefijo se hornea en los assets de `web`
   y `--prefix` levanta además el proxy (servicio `prefix-proxy`, profile `prefix` de
   `osm-seed/compose/override.local.yml`), que toma los prefijos y los puertos de la misma
   configuración. Navegar por `http://localhost:8090/cuestionarios-geoespaciales/`.
3. Comprobar: home, `/edit` (iD carga **y guarda**), `/api/0.6/map` servido por CGImap, ningún 404 en
   la pestaña de red, recarga de enlaces profundos (`/history`, `/changesets/<id>` de OSMCha),
   login/logout CAS, admin de Django con estilos y el mapa antes/después de OSMCha.
4. Quitar el path de las URLs y `bash etc/scripts/bash/up.sh local --build` (sin `--prefix`, que
   además retira el proxy); repetir las comprobaciones en la raíz.

---

## Resolución de problemas (resumen)

| Síntoma | Causa / arreglo |
|---|---|
| `up.sh` aborta con `Configuration property not found: edatos.captura-geo.…` | esa clave no está en `tb_data_configurations`. No hay valores por defecto a propósito: siémbrala con el script de `etc/db/common-metadata/…/01-create/`. No se levantó nada, así que basta añadir la fila y repetir. |
| `up.sh` aborta con `Could not decrypt the configuration value for property …` | una clave `.password` no contiene un criptograma de `EDatosEncryptor` (suele ser la contraseña en claro). Regenérala: `docker run --rm edatos-config:v1 python -m edatos_config encrypt "…"`. |
| `up.sh` aborta con `Error trying to connect to the common metadata database` | el bloque `EDATOS_CONFIGURATION_*` de `deploy.env.<entorno>` es incorrecto o la tabla no es alcanzable. Recuerda que esa contraseña también va **cifrada**. La URL se lee desde el contenedor que hace la extracción, así que una BD en tu propia máquina es `host.docker.internal`, nunca `localhost`. |
| Cambio un valor en la tabla y no llega a los contenedores | los contenedores en marcha conservan los valores de su último arranque. Vuelve a lanzar `up.sh <entorno>`, que los extrae de nuevo. |
| `web` en bucle de reinicio tras suspender el equipo | `pid file` obsoleto de Apache. Arreglado en `images/web/start.sh`; apaño: `up.sh` + `--force-recreate web`. |
| Login OSM da **422 (CSRF)** | `OPENSTREETMAP_memcache_servers` debe ser `memcache:11211` (las sesiones no persisten si está vacío). |
| Home OSM **500** (`scopes for nil`) | uids/secret OAuth incorrectos; fija los reales (`OSM_ID_KEY`/`OSM_WEB_CLIENT_ID`/`OSM_WEB_KEY`) en `deploy.env.<entorno>`. |
| Login OSMCha **401** | el override de `django` reescribe `api.openstreetmap.org` → `OSM_INTERNAL_URL` con sed (requiere `user: root`). |
| Login OSM con CAS pero **sin botón CAS** / sigue pidiendo contraseña | `CAS_OIDC_ISSUER` no llegó al contenedor; revisa `deploy.env`, re-renderiza con `up.sh` y **reconstruye** (`--build`, el `Gemfile`/`start.sh` cambiaron). |
| Login CAS → **"Acceso denegado: tu cuenta no tiene ningún rol"** | el `acl` del CAS no trae ningún `CAPTURA_GEO#<ROL>`; revisa el release del claim y los roles del usuario en el CAS. |
| OSMCha → **403 "not authorized"** con usuario válido | es un `TECNICO_PRODUCCION` (sin `moderator`/`administrator`): por diseño no accede a OSMCha. Para revisar necesita `TECNICO_DIFUSION` o `ADMINISTRADOR`. |
| OSMCha **502 Bad Gateway** en `/api/...` tras `--build` | el nginx del frontend cacheó la IP vieja del contenedor `django` (recreado por el build). `up.sh --build` ya reinicia el frontend; si pasa, `docker restart osmcha-frontend-1`. |
| `adiff-builder` en **bucle de reinicio** (`$'\r'`, `syntax error`) | scripts con CRLF por `git core.autocrlf=true` (Windows). El Dockerfile ya normaliza a LF; recomendable `git config --global core.autocrlf input` y reclonar/renormalizar. |
| `cgimap` no responde tras reiniciar `db` | reiniciar `cgimap`. |

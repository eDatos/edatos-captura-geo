# Custom-OSM — OpenStreetMap privado + OSMCha (ISTAC / e-capturaGeo)

Meta-repositorio (superproyecto git) del montaje **Custom-OSM**: un OpenStreetMap privado con el
editor **iD** integrado y la consola de revisión de cambios **OSMCha** (con mapa antes/después).
Todo se levanta con **Docker Compose** en dos grupos de contenedores que trabajan juntos:

- **`custom-osm`** — el OSM privado: editar el mapa con iD y alimentar el feed que consume OSMCha.
- **`osmcha`** — la consola de revisión de changesets, con augmented diffs (antes/después).

Este repo **no copia el código** de los componentes: cada subcarpeta es un **submódulo** fijado a un
commit concreto de su fork (ver [Submódulos y forks](#submódulos-y-forks)). Clonarlo con
`--recurse-submodules` reproduce el montaje completo en un estado coherente y versionado.

> Documentación en profundidad (arquitectura, pines de versión, gotchas): `ENTORNO-LOCAL.md`,
> `ENTORNO-LOCAL-SIMPLIFICADO.md` e `INFORME-DESPLIEGUE-OSM-iD-OSMCha.md`, en el workspace ISTAC
> (carpeta `04-git/`, junto a este repo). No forman parte del meta-repo.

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

---

## 2. Configurar el entorno

Toda la configuración específica de entorno (URLs, puertos, credenciales, claves OAuth) vive en un
**único fichero** `deploy.env.<entorno>`. Crea el de tu entorno a partir de la plantilla:

```bash
cp deploy.env.example deploy.env.local
```

Los valores por defecto de la plantilla **reproducen el entorno local** (Docker Desktop) y ya traen
unas claves OAuth funcionales para `localhost`, así que para un montaje local **no hace falta tocar
nada**. Revisa/ajusta credenciales solo si lo necesitas. (`deploy.env.*` está *gitignored*: nunca se
versiona; la plantilla `deploy.env.example` sí.)

---

## 3. Primer arranque (construye las imágenes)

Desde la raíz del repo:

```bash
bash up.sh local --build
```

`up.sh local --build`:
1. hace `source` de `deploy.env.local`,
2. renderiza las plantillas `.dev.*` a los `.env*` reales que leen los compose,
3. ejecuta `osm-seed/compose/build-local-src.sh` (genera los `*-src.tar` de `web` y `cgimap` desde
   los clones locales, sin depender de GitHub),
4. levanta **ambos** grupos con `docker compose ... up -d --build`,
5. imprime las URLs al terminar.

En arranques posteriores (sin cambios de código) basta `bash up.sh` (sin `--build`).

---

## 4. Sembrar el pipeline de augmented diffs

**Una vez por despliegue** (y de nuevo tras `down.sh -v`), con el stack `custom-osm` ya levantado:

```bash
bash bootstrap-adiff.sh local
```

Es **idempotente**: crea el `state.txt` inicial del feed por minuto (osmdbt) y siembra el espejo
OSMExpress (`planet.osmx`) fijando su número de secuencia. Solo los changesets **nuevos** (tras la
semilla) generan su `.adiff`.

---

## 5. Acceder y comprobar

| Qué | Dónde | Acceso |
|---|---|---|
| OSM (web + API + iD) | http://localhost | usuario **`admin`** / **`CustomOSM2026`** |
| Editor iD | http://localhost/edit | |
| OSMCha (revisión) | http://localhost:8000 | login vía OSM (OAuth) |
| Mapa antes/después (adiff) | http://localhost:8083 | `/changesets/<id>.adiff` |
| Feeds internos | http://localhost:8082 (changesets) · http://localhost:8084 (por minuto) | |

> Son los valores del entorno local por defecto; URLs/puertos se parametrizan en `deploy.env.<entorno>`.

**Prueba de humo:**
1. Entra en http://localhost como `admin` / `CustomOSM2026`.
2. En http://localhost/edit (iD), crea o mueve un nodo y pulsa **Upload**.
3. En http://localhost:8000 (OSMCha) el changeset aparece en la lista; al abrirlo se ve el mapa
   **antes/después**.

---

## Operación diaria

```bash
bash up.sh                  # levantar ambos grupos (datos conservados)
bash down.sh                # parar ambos grupos (datos conservados en named volumes)
bash down.sh -v             # parar y BORRAR los volúmenes (hay que re-sembrar: bootstrap-adiff.sh)
```

Ver estado de los contenedores:

```bash
cd osm-seed      && docker compose -p custom-osm -f compose/web.yml          -f compose/override.local.yml ps
cd osmcha-django && docker compose -p osmcha      -f docker-compose.yml       -f override.local.yml ps
```

---

## Otros entornos (p. ej. dominio real con HTTPS)

```bash
cp deploy.env.example deploy.env.prod    # crea la config del nuevo entorno
# editar deploy.env.prod (URLs, puertos, credenciales, claves OAuth) y:
bash up.sh prod
bash bootstrap-adiff.sh prod
```

Para un dominio real: `OSM_INTERNAL_URL = OSM_PUBLIC_URL`, `SERVER_PROTOCOL=https`,
`OAUTHLIB_INSECURE_TRANSPORT=0`, y **regenerar las apps OAuth** en ese OSM (las `*_KEY`/`*_SECRET`
son por-instancia). Cabecera de `deploy.env.example` y `ENTORNO-LOCAL.md` §"Parametrización por
entorno" tienen el detalle.

---

## Submódulos y forks

Los 8 componentes son forks ISTAC alojados en el GitLab interno (grupo
[`istac/e-capturaGeo`](https://git.arte-consultores.com/istac/e-capturaGeo)), enlazados aquí como
submódulos. Cada clon tiene `origin` = fork GitLab y `upstream` = repo oficial de GitHub.

| Submódulo | Rama de trabajo | Upstream |
|---|---|---|
| openstreetmap-website | develop | openstreetmap/openstreetmap-website |
| iD | develop (tag v2.41.0) | openstreetmap/iD |
| openstreetmap-cgimap | develop | zerebubuth/openstreetmap-cgimap |
| osm-seed | EDATOS-5784-Montaje_inicial_OSM | developmentseed/osm-seed |
| osmcha | develop | OSMCha/osmcha |
| osmcha-django | EDATOS-5784-Montaje_inicial_OSM | OSMCha/osmcha-django |
| osmcha-frontend | develop | OSMCha/osmcha-frontend |
| osmx-adiff-builder | EDATOS-5784-Montaje_inicial_OSM | OSMCha/osmx-adiff-builder |

- **`develop`** = commit base del estudio. **`EDATOS-5784-Montaje_inicial_OSM`** = `develop` +
  cambios propios Custom-OSM (solo en `osm-seed`, `osmcha-django`, `osmx-adiff-builder`).
- Commits exactos fijados: `git submodule status` (o `.gitmodules`).

### Desarrollar un evolutivo

El código vive en el submódulo; el meta-repo solo mueve el puntero. Un cambio = **dos commits**:

```bash
cd <modulo>                          # tras clonar queda en detached HEAD
git checkout <rama-de-trabajo>       # develop o EDATOS-5784-Montaje_inicial_OSM
# ...editar, commit...
git push origin <rama>
cd .. && git add <modulo> && git commit -m "<modulo> -> <sha>" && git push
```

Un evolutivo multi-módulo = ramas en cada submódulo afectado + un único commit en el meta-repo que
avanza todos los punteros (el MR del meta-repo "ata" los MRs de cada módulo).

- Avanzar un módulo al último de su rama: `git submodule update --remote --merge <modulo>` y
  commitear el nuevo puntero.
- Config recomendada (una vez): `git config --global submodule.recurse true` y
  `git config --global push.recurseSubmodules on-demand`.

### Clonar sin submódulos (alternativa)

Los scripts `clone-repos.cmd` (Windows) / `clone-repos.sh` (Linux/macOS/WSL) clonan cada fork por
separado en el **tip de su rama** (no en el commit fijado por el meta-repo) y fijan `upstream` =
GitHub. Útil si no quieres el superproyecto; para un montaje reproducible usa el clonado con
submódulos del paso 1.

---

## Integración continua (CI)

> El `.gitlab-ci.yml` de este montaje **se define en un proyecto externo** (no vive en este repo).
> Esta nota es para quien configure esa pipeline.

Como este es un **superproyecto con submódulos**, para que el runner haga checkout de los 8 módulos
en sus commits fijados, la configuración de CI debe incluir (a nivel de pipeline o de job):

```yaml
variables:
  GIT_SUBMODULE_STRATEGY: recursive     # clona los 8 submódulos en el commit fijado
  GIT_SUBMODULE_FORCE_HTTPS: "true"     # usa el CI_JOB_TOKEN sobre el HTTPS interno
  # GIT_SUBMODULE_DEPTH: 1              # opcional: acelera el checkout
```

Además, como las URLs de los submódulos son **relativas** (`../<repo>.git`) y apuntan a los forks
hermanos del grupo `istac/e-capturaGeo`, el **CI job token** del proyecto que ejecute la pipeline
debe estar autorizado a leer este meta-repo y cada fork: en `e-capturaGeo` **y** en los 8 forks,
*Settings → CI/CD → Job token permissions (allowlist)* → añadir el proyecto de CI externo.

Sin esas dos cosas, el runner clona el meta-repo pero deja los submódulos vacíos, o falla al
autenticar contra los forks.

---

## Resolución de problemas (resumen)

| Síntoma | Causa / arreglo |
|---|---|
| `web` en bucle de reinicio tras suspender el equipo | `pid file` obsoleto de Apache. Arreglado en `images/web/start.sh`; apaño: `up.sh` + `--force-recreate web`. |
| Login OSM da **422 (CSRF)** | `OPENSTREETMAP_memcache_servers` debe ser `memcache:11211` (las sesiones no persisten si está vacío). |
| Home OSM **500** (`scopes for nil`) | uids/secret OAuth incorrectos; fija los reales (`OSM_ID_KEY`/`OSM_WEB_CLIENT_ID`/`OSM_WEB_KEY`) en `deploy.env.<entorno>`. |
| Login OSMCha **401** | el override de `django` reescribe `api.openstreetmap.org` → `OSM_INTERNAL_URL` con sed (requiere `user: root`). |
| `cgimap` no responde tras reiniciar `db` | reiniciar `cgimap`. |

Detalle completo de gotchas y pines de versión en `ENTORNO-LOCAL.md` (carpeta `04-git/`).

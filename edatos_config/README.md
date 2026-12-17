# edatos-config

Cliente Python para el **common metadata** de eDatos: la base de datos donde la plataforma
centraliza la configuracion de todas sus aplicaciones, en la tabla `tb_data_configurations`.

Es el equivalente de `org.siemac.edatos.core.common.conf.ConfigurationServiceImpl`
(libreria `edatos-core-common`) para aplicaciones Python, con el mismo formato de cifrado, de
modo que un valor generado por el encriptador Java se lee aqui y al reves.

El paquete es **autocontenido**: no importa nada de la aplicacion que lo aloja, asi que se
puede extraer tal cual como libreria independiente. Aqui llega vendorizado desde
`ipc-calculator`, sin cambios de codigo.

## Quien lo usa en este repo

Este meta-repo no es una aplicacion: es la orquestacion de dos grupos de contenedores. El
unico consumidor de la libreria es **`config/deploy_env.py`**, que traduce las claves del
common metadata a las variables que ya consumen las plantillas `.dev.*` y los ficheros
compose, y **`resolve-config.sh`**, que lo ejecuta y escribe `.runtime/deploy.env.<entorno>`.
Ver `CLAUDE.md`, seccion "How configuration fits together".

## Garantia de solo lectura

**La libreria nunca escribe en el common metadata.** La tabla es de la plataforma y la
comparten todas las aplicaciones. Tres capas lo garantizan:

1. Cada sesion se abre con `readonly=True`: es el propio PostgreSQL el que rechaza cualquier
   escritura (`cannot execute ... in a read-only transaction`).
2. Las unicas dos sentencias del paquete son `SELECT`.
3. Los tests del proyecto de origen comprueban ambas cosas y ademas rastrean el codigo en
   busca de sentencias de escritura.

Se recomienda ademas dar a la aplicacion un rol con `SELECT` y nada mas, para que la garantia
no dependa solo del cliente.

## Configuracion de arranque

Lo unico que la aplicacion guarda en su propio fichero es **donde esta la tabla**. Son las
mismas cuatro propiedades que lee la implementacion Java
(`environment.edatos.configuration.db.*`), aqui como variables de entorno. En este repo viven
en `deploy.env.<entorno>` (ver `deploy.env.example`):

| Variable | Obligatoria | Descripcion |
| --- | --- | --- |
| `EDATOS_CONFIGURATION_DB_URL` | si | `jdbc:postgresql://host:puerto/bd` (tambien vale sin el prefijo `jdbc:`) |
| `EDATOS_CONFIGURATION_DB_USERNAME` | si | Usuario de solo lectura |
| `EDATOS_CONFIGURATION_DB_PASSWORD` | si | Contraseña **cifrada** (ver mas abajo) |
| `EDATOS_CONFIGURATION_DB_DRIVER_NAME` | no | Se acepta y se ignora; existe por paridad con las apps Java |
| `EDATOS_CONFIGURATION_DB_SCHEMA` | no | Fija el `search_path` (p. ej. `metamac_common_metadata_bd`) |
| `EDATOS_CONFIGURATION_TABLE` | no | Por defecto `tb_data_configurations` |
| `EDATOS_CONFIGURATION_REFRESH_SECONDS` | no | Por defecto `0`: la configuracion es una foto del arranque |
| `EDATOS_CONFIGURATION_CONNECT_TIMEOUT_SECONDS` | no | Por defecto `10` |

Si falta la url, el usuario o la contraseña se lanza `ConfigurationError` y el arranque se
aborta: es preferible fallar rapido a levantar el entorno a medio configurar.

## Uso

```python
from edatos_config import build_service_from_env

configuration = build_service_from_env("edatos.captura-geo.")

url = configuration.retrieve_property("osm.public_url")        # obligatoria
port = configuration.retrieve_int("osm.web_port")              # obligatoria y entera
password = configuration.retrieve_property("osm.db.password")  # descifrada al vuelo
```

- El **prefijo** se aplica en la busqueda: se pide `osm.public_url` y se consulta
  `edatos.captura-geo.osm.public_url`. Cada aplicacion tiene el suyo. Los mensajes de error
  nombran siempre la clave completa, porque quien tiene que arreglarlo trabaja sobre la tabla
  compartida, donde la misma clave corta pertenece a varias aplicaciones.
- Hay claves que **no son de ninguna aplicacion** sino de la plataforma (las define
  `edatos-core-utils`): se guardan sin prefijo y se leen con `unprefixed()`, que devuelve una
  vista de la misma tabla y de la misma foto en cache —no abre una segunda conexion— con la
  misma familia de getters. En este montaje son tres:

  ```python
  platform = configuration.unprefixed()
  navbar = platform.retrieve_property("metamac.navbar.url")
  theme = platform.retrieve_property("metamac.app.style.css.url")
  logout = platform.find_property("metamac.security.cas_service_logout_url")  # opcional
  ```
- Hay **dos familias de lectura**, y elegir es una decision de diseño del consumidor:
  - **`retrieve_*`** (`retrieve_property`, `retrieve_int`, `retrieve_float`,
    `retrieve_bool`): la propiedad es obligatoria. Si falta, `PropertyNotFoundError`; si
    esta pero mal formada, `ConfigurationError`. Sin red de seguridad, a proposito: lo que
    hay en la tabla lo decide quien la administra, y suponer un valor taparia el hueco.
  - **`get`, `get_int`, `get_float`, `get_bool`**, que reciben un valor por defecto y lo
    usan tanto si la clave falta como si su valor esta mal formado. Para consumidores que
    de verdad puedan seguir sin la propiedad.
  - **`find_property`** devuelve `None` si la clave falta o esta vacia, sin lanzar nada.

  `config/deploy_env.py` usa **solo** la familia `retrieve_*` para sus claves: no define
  valores por defecto. La unica excepcion es
  `metamac.security.cas_service_logout_url`, que se lee con `find_property` porque el OSM
  conserva un respaldo derivado de `cas.oidc.issuer_uri`.
- La tabla entera se carga **una vez** y se cachea. Con `EDATOS_CONFIGURATION_REFRESH_SECONDS`
  mayor que cero, como mucho una vez por intervalo se compara `max(last_updated)` con el visto
  al cargar y solo se recarga si cambio. No hay hilos de fondo. `reload()` fuerza la recarga.
  En este repo el refresco no aporta nada: el proceso vive lo que dura `up.sh`.
- `properties()` devuelve una foto de las claves de la aplicacion, con el prefijo ya quitado y
  los valores **en crudo**: las `.password` siguen cifradas, asi que volcarla no filtra nada.

### Sin base de datos (tests u otros escenarios)

Tipa la configuracion contra `PropertySource`, no contra `ConfigurationService`, y podras
sustituirla sin tocar nada mas:

```python
from edatos_config import InMemoryPropertySource

source = InMemoryPropertySource({"edatos.captura-geo.osm.public_url": "http://localhost:8088"})
```

## Cifrado de valores

Toda clave que **termine en `.password`** se descifra automaticamente al leerla. Es la
convencion de la plataforma, no una decision de esta libreria.

El algoritmo es el de `EDatosEncryptor`: `PBEWithMD5AndDES` con una contraseña fija y 100
iteraciones, salt aleatorio de 8 bytes antepuesto al criptograma y el conjunto en Base64.

Para generar un valor cifrado (sustituye al proyecto `encryptor` en Java):

```bash
python -m edatos_config encrypt "mi contraseña"
python -m edatos_config decrypt "3jW7X1fFROYFfvuvbWhVPCkulQWNPhBV0ZVg9Rew7kk="
```

En este repo, sin Python en el host, se ejecuta dentro de la imagen del resolutor:

```bash
docker run --rm edatos-config:v1 python -m edatos_config encrypt "mi contraseña"
```

## Estructura

| Fichero | Contenido |
| --- | --- |
| `bootstrap.py` | `BootstrapConfig.from_env()` y el parseo de URLs JDBC |
| `encryptor.py` | `encrypt` / `decrypt` compatibles con `EDatosEncryptor` |
| `repository.py` | Lectura de `tb_data_configurations` (solo `SELECT`) |
| `service.py` | Cache, prefijo, descifrado y getters tipados |
| `source.py` | `PropertySource` (el contrato) e `InMemoryPropertySource` |
| `errors.py` | `ConfigurationError`, `PropertyNotFoundError`, `DecryptionError` |
| `__main__.py` | CLI de cifrado |

## Dependencias

`cryptography` para el cifrado. `psycopg2` solo hace falta si se usa
`PostgresConfigurationRepository`, y se importa de forma perezosa: el encriptador y el source
en memoria funcionan sin driver de base de datos instalado. Ambas las instala
`etc/edatos-config/Dockerfile`.

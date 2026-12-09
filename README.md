# daop-core-client

SDK de Python para que los productos del ecosistema DAOP (Agente DAOP, DAOP Restaurant y los que vengan) usen **DAOP Core**: cuentas, empresas (tenants), módulos del plan y cuota de IA.

Una sola dependencia (`requests`). Python ≥ 3.10. Requiere DAOP Core ≥ 1.4.0.

## Instalar

Se instala desde Git con una versión fija (repositorio público; no requiere credenciales).

```bash
pip install "daop-core-client @ git+https://github.com/Diegojedap/daop-sdk-python@v0.1.1"
```

En `requirements.txt`:

```
daop-core-client @ git+https://github.com/Diegojedap/daop-sdk-python@v0.1.1
```

Fija siempre una etiqueta (`@vX.Y.Z`) y revisa el [CHANGELOG](CHANGELOG.md) antes de subir de versión.

## Configurar

```python
from daop_core import CoreClient

core = CoreClient.desde_entorno()   # None si DAOP_CORE_URL no está definida
```

| Variable | Qué es |
|---|---|
| `DAOP_CORE_URL` | URL de Core (https; http solo en localhost) |
| `DAOP_CORE_SERVICE_KEY` | Clave de servicio: en Core, `SERVICE_API_KEYS="<producto>:<clave>"` (≥ 32 caracteres) |
| `DAOP_CORE_MODULO` | Código del módulo del producto en el catálogo de Core (`POST /modulos`) |
| `DAOP_CORE_TIMEOUT` | Segundos por petición (5) |
| `DAOP_CORE_CACHE_TENANT` | Segundos que se reutiliza el estado de un tenant (60) |
| `DAOP_CORE_HTTP_INTERNO` | `1` permite http fuera de localhost (solo en red privada cifrada) |

O directamente: `CoreClient("https://core.daop.co", service_key="...", modulo="restaurant")`.

## Usar

### Cuentas (panel de un producto)

```python
from daop_core import ROLES_ADMIN, ErrorCore

tokens = core.login(correo, password)            # ErrorCore(401, "CREDENCIALES_INVALIDAS")
yo = core.yo(tokens["access_token"])             # {id, tenant_id, nombre, correo, rol, ...}
if yo["rol"] not in ROLES_ADMIN: ...             # PROPIETARIO, SOCIO, ADMIN_EMPRESA, ADMIN_GENERAL
if tokens["autorizacion_pendiente"]:
    core.autorizar(tokens["access_token"])       # Ley 1581: tras aceptar la política
tokens = core.refrescar(tokens["refresh_token"]) # rotativo: el anterior deja de valer
core.logout(tokens["refresh_token"])             # no lanza
```

### Servicios (sin usuario: chat público, webhooks, tareas)

```python
if not core.tenant_disponible(tenant_id):       # activo y con el módulo en su plan
    return 404
if not core.hay_cuota(tenant_id, tokens_estimados=3000):
    return 429
respuesta = llamar_al_modelo(...)
core.registrar_consumo(tenant_id, uso.prompt_tokens, uso.completion_tokens, "gpt-4o-mini", costo_usd)
```

### Errores

| Excepción | Cuándo | Qué hacer |
|---|---|---|
| `ErrorCore(status, codigo)` | Core respondió 4xx; `codigo` es su `detail` ([catálogo](https://github.com/Diegojedap/DAOP-Core/blob/main/docs/ERRORS.md)) | Traducirlo para el usuario |
| `CoreNoDisponible` | Red, timeout, 5xx o clave de servicio rechazada al consultar un tenant | Responder 503; no llamar al modelo sin poder controlar la cuota |

`registrar_consumo` y `logout` no lanzan: un consumo no registrado queda en el log (`Consumo NO registrado`) para conciliarlo.

## Desarrollo

```bash
pip install -e ".[dev]"
pytest -q && ruff check .
```

Los tests usan un Core falso (sin red). Cada versión se prueba además contra la API real de Core antes de publicarse.

**Publicar una versión:** subir `version` en `pyproject.toml` y `__version__`, actualizar el CHANGELOG (con la versión mínima de Core), y crear la etiqueta `vX.Y.Z`. Los productos actualizan la etiqueta en su `requirements.txt`.

Licencia propietaria de código visible ([LICENSE](LICENSE)): puede instalarse y usarse para integrarse con DAOP Core; no es software libre.

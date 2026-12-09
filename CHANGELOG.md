# Changelog

Versionado semántico. Cada versión indica la versión mínima de DAOP Core con la que se probó (`daop_core.CORE_MINIMO`).

## [0.1.1] - 2026-12-09

### Cambiado
- El repositorio pasa a ser público para que los productos públicos (Agente DAOP) puedan
  instalarlo sin credenciales. Licencia propietaria de código visible: uso permitido solo para
  integrarse con DAOP Core.

## [0.1.0] — 2026-12-09

Primera versión, extraída de `jarvis/core_cliente.py` del Agente DAOP y convertida en una clase configurable.

### Añadido
- `CoreClient` con cuentas (`login`, `yo`, `refrescar`, `logout`, `estado_autorizacion`, `autorizar`) y servicios (`estado_tenant` con caché por tenant y módulo, `tenant_disponible`, `hay_cuota`, `registrar_consumo`).
- `CoreClient.desde_entorno()` con las variables `DAOP_CORE_*`; exige https salvo localhost o `DAOP_CORE_HTTP_INTERNO=1`.
- Errores `ErrorCore` (con el `codigo` de Core) y `CoreNoDisponible` (red, timeout o 5xx).
- El id del tenant se escapa en la URL; la clave de servicio no aparece en `repr` ni en logs.
- Probado contra DAOP Core 1.5.0 (flujo completo de cuentas, módulo y cuota).

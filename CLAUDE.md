# CLAUDE.md

SDK público de Python de **DAOP Core** (`daop-core-client`, módulo `daop_core`). Lo usan los productos del ecosistema DAOP (Agente DAOP y los creados con `plantilla-producto`) para cuentas, tenants, módulos del plan y cuota de IA. Código y documentación en español.

**Contexto del ecosistema**: [docs/ECOSISTEMA.md de DAOP-Core](https://github.com/Diegojedap/DAOP-Core/blob/main/docs/ECOSISTEMA.md).

## Comandos

```powershell
pip install -e ".[dev]"
pytest
ruff check .
```

## Reglas

- Una sola dependencia (`requests`); Python ≥ 3.10. Código en `src/daop_core/cliente.py`, tests en `tests/test_cliente.py` (sin red).
- El contrato debe coincidir con la API de Core (rutas, `X-Service-Key`, códigos de error). Si Core cambia un contrato, cambia aquí con test y sube la versión.
- **Repositorio público**: nada de URLs internas reales, claves ni datos de clientes.
- Versionado SemVer: `pyproject.toml` + `CHANGELOG.md` + etiqueta `vX.Y.Z`. Los productos fijan la etiqueta en su `requirements.txt`.
- Git: rama → PR → el dueño decide la fusión.

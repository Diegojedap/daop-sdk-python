"""SDK de DAOP Core para los productos del ecosistema DAOP."""
from daop_core.cliente import (
    ROLES_ADMIN,
    SUPER_ADMIN,
    CoreClient,
    CoreNoDisponible,
    ErrorCore,
    validar_url,
)

__version__ = "0.1.1"
# Versión mínima de DAOP Core con la que se probó este SDK (API /servicios y /auth)
CORE_MINIMO = "1.4.0"

__all__ = [
    "CORE_MINIMO",
    "ROLES_ADMIN",
    "SUPER_ADMIN",
    "CoreClient",
    "CoreNoDisponible",
    "ErrorCore",
    "__version__",
    "validar_url",
]

"""Cliente HTTP de DAOP Core para los productos del ecosistema.

Dos tipos de llamadas:

- **Cuentas** (en nombre de una persona): login, ``/auth/me``, refresh rotativo,
  logout y autorización de tratamiento de datos. Usan el JWT del usuario.
- **Servicios** (en nombre de un tenant, sin usuario; p. ej. un chat público):
  estado del tenant y del módulo, y gate de cuota de IA (check antes de llamar al
  modelo, consume después). Usan la clave de servicio ``X-Service-Key``.

Nunca registra tokens, contraseñas ni la clave de servicio en los logs.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from urllib.parse import quote, urlparse

import requests

logger = logging.getLogger("daop_core")

# Roles de Core que administran una empresa (pueden entrar al panel de un producto)
ROLES_ADMIN = frozenset({"PROPIETARIO", "SOCIO", "ADMIN_EMPRESA", "ADMIN_GENERAL"})
SUPER_ADMIN = "SUPER_ADMIN"
_LOCALES = {"localhost", "127.0.0.1", "::1"}


class ErrorCore(Exception):
    """Core respondió con un error. ``codigo`` es el ``detail`` de Core (p. ej. ``SIN_PERMISO``)."""

    def __init__(self, status: int, codigo: str):
        super().__init__(f"{status} {codigo}")
        self.status = status
        self.codigo = codigo


class CoreNoDisponible(Exception):
    """Core no respondió (red, timeout o 5xx). Trátalo como fallo temporal: 503."""


def validar_url(url: str, *, permitir_http: bool = False) -> str:
    """Normaliza la URL de Core. Exige https salvo en localhost o con ``permitir_http``
    (red privada cifrada): por esa conexión viajan contraseñas y claves."""
    url = (url or "").strip().rstrip("/")
    partes = urlparse(url)
    if partes.scheme not in ("http", "https") or not partes.hostname:
        raise ValueError("La URL de DAOP Core debe ser http(s)://host[:puerto]")
    if partes.scheme == "http" and not permitir_http and partes.hostname not in _LOCALES:
        raise ValueError(
            "La URL de DAOP Core debe usar https (o permitir_http=True en una red privada cifrada)."
        )
    return url


class CoreClient:
    """Cliente de DAOP Core. Seguro para hilos; reutiliza conexiones.

    >>> core = CoreClient("https://core.daop.co", service_key="...", modulo="restaurant")
    >>> core.tenant_disponible("2b1c...")  # activo y con el módulo en su plan
    """

    def __init__(
        self,
        url: str,
        *,
        service_key: str | None = None,
        modulo: str | None = None,
        timeout: float = 5.0,
        cache_tenant_s: float = 60.0,
        permitir_http: bool = False,
        session: requests.Session | None = None,
    ) -> None:
        self.url = validar_url(url, permitir_http=permitir_http)
        self.service_key = service_key or ""
        self.modulo = modulo
        self.timeout = timeout
        self.cache_tenant_s = cache_tenant_s
        self._sesion = session or requests.Session()
        self._cache: dict[tuple[str, str | None], tuple[float, dict]] = {}
        self._lock = threading.Lock()

    def __repr__(self) -> str:  # sin la clave
        return f"CoreClient(url={self.url!r}, modulo={self.modulo!r})"

    @classmethod
    def desde_entorno(cls, prefijo: str = "DAOP_CORE_", *, debug: bool = False) -> CoreClient | None:
        """Crea el cliente con ``{prefijo}URL``, ``SERVICE_KEY``, ``MODULO``, ``TIMEOUT``,
        ``CACHE_TENANT`` y ``HTTP_INTERNO``. Devuelve None si no hay URL (producto sin Core).
        Lanza ValueError si la configuración es insegura o incompleta."""
        e = os.environ
        url = e.get(prefijo + "URL", "")
        if not url:
            return None
        clave = e.get(prefijo + "SERVICE_KEY", "")
        if not clave:
            raise ValueError(f"{prefijo}URL requiere {prefijo}SERVICE_KEY (clave de servicio de Core).")
        return cls(
            url,
            service_key=clave,
            modulo=e.get(prefijo + "MODULO") or None,
            timeout=float(e.get(prefijo + "TIMEOUT", "5")),
            cache_tenant_s=float(e.get(prefijo + "CACHE_TENANT", "60")),
            permitir_http=debug or e.get(prefijo + "HTTP_INTERNO") == "1",
        )

    # ── Transporte ──────────────────────────────────────────────────────────

    def _http(self, metodo: str, ruta: str, **kw: Any) -> tuple[int, Any]:
        """Hace la petición y devuelve (status, cuerpo JSON o None)."""
        try:
            r = self._sesion.request(metodo, self.url + ruta, timeout=self.timeout, **kw)
        except requests.RequestException as exc:
            raise CoreNoDisponible(type(exc).__name__) from None
        try:
            cuerpo = r.json() if r.content else None
        except ValueError:
            cuerpo = None
        return r.status_code, cuerpo

    def _pedir(self, metodo: str, ruta: str, esperado: tuple[int, ...], **kw: Any) -> Any:
        status, cuerpo = self._http(metodo, ruta, **kw)
        if status >= 500:
            raise CoreNoDisponible(str(status))
        if status not in esperado:
            detalle = cuerpo.get("detail") if isinstance(cuerpo, Mapping) else None
            if isinstance(detalle, Mapping):  # el 429 de cuota trae un objeto
                detalle = detalle.get("codigo")
            raise ErrorCore(status, detalle if isinstance(detalle, str) else "ERROR")
        return cuerpo

    @staticmethod
    def _bearer(access: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {access}"}

    def _servicio(self) -> dict[str, str]:
        if not self.service_key:
            raise ValueError("Esta operación necesita service_key (clave de servicio de Core).")
        return {"X-Service-Key": self.service_key}

    # ── Cuentas ─────────────────────────────────────────────────────────────

    def login(self, correo: str, password: str) -> dict:
        """``{access_token, refresh_token, token_type, autorizacion_pendiente}``."""
        return self._pedir("POST", "/auth/login", (200,), json={"correo": correo, "password": password})

    def yo(self, access: str) -> dict:
        """Usuario del token: ``{id, tenant_id, nombre, correo, rol, activo, ...}``."""
        return self._pedir("GET", "/auth/me", (200,), headers=self._bearer(access))

    def refrescar(self, refresh: str) -> dict:
        """Refresh rotativo: devuelve un ``access_token`` y un ``refresh_token`` nuevos.
        Reutilizar un refresh ya usado → ErrorCore 401 (Core lo audita como posible robo)."""
        return self._pedir("POST", "/auth/refresh", (200,), json={"refresh_token": refresh})

    def logout(self, refresh: str) -> bool:
        """Revoca el refresh en Core. No lanza: cerrar la sesión local no debe fallar por esto."""
        try:
            self._pedir("POST", "/auth/logout", (204,), json={"refresh_token": refresh})
            return True
        except (ErrorCore, CoreNoDisponible) as exc:
            logger.warning("No se pudo revocar la sesión en Core: %s", exc)
            return False

    def estado_autorizacion(self, access: str) -> dict:
        return self._pedir("GET", "/privacidad/autorizacion", (200,), headers=self._bearer(access))

    def autorizar(self, access: str) -> None:
        """Registra la autorización de tratamiento de datos (Ley 1581) del usuario."""
        self._pedir("POST", "/privacidad/autorizacion", (201,), headers=self._bearer(access),
                    json={"otorgada": True})

    # ── Servicios (sin usuario) ─────────────────────────────────────────────

    def estado_tenant(self, tenant_id: str, modulo: str | None = None) -> dict:
        """``{tenant_id, nombre, estado, activo, modulo, modulo_habilitado}``, con caché."""
        modulo = modulo or self.modulo
        clave = (tenant_id, modulo)
        ahora = time.monotonic()
        with self._lock:
            guardado = self._cache.get(clave)
            if guardado and ahora - guardado[0] < self.cache_tenant_s:
                return guardado[1]
        estado = self._pedir(
            "GET", f"/servicios/tenants/{quote(tenant_id, safe='')}", (200,),
            headers=self._servicio(), params={"modulo": modulo} if modulo else None,
        )
        with self._lock:
            self._cache[clave] = (ahora, estado)
        return estado

    def limpiar_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def tenant_disponible(self, tenant_id: str | None, modulo: str | None = None) -> bool:
        """True si el tenant existe, está activo y su plan incluye el módulo (si se indica).
        Un tenant inexistente da False; una clave mal configurada lanza CoreNoDisponible
        (no es culpa del usuario final)."""
        if not tenant_id:
            return False
        try:
            estado = self.estado_tenant(tenant_id, modulo)
        except ErrorCore as exc:
            if exc.status == 404:
                return False
            logger.error("Core rechazó la consulta del tenant: %s", exc)
            raise CoreNoDisponible(exc.codigo) from None
        modulo_ok = estado.get("modulo_habilitado")
        return bool(estado.get("activo")) and (modulo_ok is None or bool(modulo_ok))

    def hay_cuota(self, tenant_id: str, tokens_estimados: int) -> bool:
        """Gate previo a llamar al modelo. False sin cuota, sin plan o con el tenant bloqueado."""
        try:
            self._pedir(
                "POST", f"/servicios/tenants/{quote(tenant_id, safe='')}/quotas/check", (200,),
                headers=self._servicio(), json={"estimated_tokens": max(1, int(tokens_estimados))},
            )
            return True
        except ErrorCore as exc:
            if exc.status in (404, 429) or exc.codigo == "TENANT_INACTIVO":
                return False
            raise

    def registrar_consumo(
        self, tenant_id: str, prompt_tokens: int, completion_tokens: int, modelo_ia: str,
        costo_usd: float | Decimal | str,
    ) -> bool:
        """Reporta el consumo real. No lanza: el gasto ya ocurrió; un fallo queda en el log
        (``Consumo NO registrado``) para conciliarlo."""
        costo = Decimal(str(costo_usd)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        try:
            self._pedir(
                "POST", f"/servicios/tenants/{quote(tenant_id, safe='')}/quotas/consume", (201,),
                headers=self._servicio(),
                json={"prompt_tokens": int(prompt_tokens), "completion_tokens": int(completion_tokens),
                      "modelo": modelo_ia, "costo": str(costo)},
            )
            return True
        except (ErrorCore, CoreNoDisponible, ValueError) as exc:
            logger.error(
                "Consumo NO registrado en Core (tenant %s, %s+%s tokens, modelo %s): %s",
                tenant_id, prompt_tokens, completion_tokens, modelo_ia, exc,
            )
            return False

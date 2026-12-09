"""Tests del cliente con un Core falso (sin red)."""
from __future__ import annotations

import json
import logging

import pytest
import requests

from daop_core import CoreClient, CoreNoDisponible, ErrorCore, validar_url

CLAVE = "clave-de-servicio-" + "x" * 20
TENANT = "2b1c3d4e-0000-4000-8000-000000000001"


class Respuesta:
    def __init__(self, status: int, cuerpo=None, texto: bytes | None = None):
        self.status_code = status
        if texto is None:
            texto = json.dumps(cuerpo).encode() if cuerpo is not None else b""
        self.content = texto

    def json(self):
        return json.loads(self.content)


class SesionFalsa:
    """Imita requests.Session.request y guarda cada llamada."""

    def __init__(self):
        self.llamadas: list[dict] = []
        self.respuestas: dict[tuple[str, str], object] = {}

    def responder(self, metodo, ruta, status, cuerpo=None, texto=None):
        self.respuestas[(metodo, ruta)] = Respuesta(status, cuerpo, texto)

    def fallar(self, metodo, ruta, exc):
        self.respuestas[(metodo, ruta)] = exc

    def request(self, metodo, url, timeout=None, **kw):
        ruta = url.removeprefix("https://core.test")
        self.llamadas.append({"metodo": metodo, "ruta": ruta, "timeout": timeout, **kw})
        r = self.respuestas[(metodo, ruta)]
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def sesion():
    return SesionFalsa()


@pytest.fixture
def core(sesion):
    return CoreClient("https://core.test/", service_key=CLAVE, modulo="restaurant", session=sesion)


# ── Configuración ──────────────────────────────────────────────────────────

@pytest.mark.parametrize(("url", "permitir", "ok"), [
    ("https://core.daop.co/", False, "https://core.daop.co"),
    ("http://localhost:8000", False, "http://localhost:8000"),
    ("http://core.interno:8000", True, "http://core.interno:8000"),
])
def test_validar_url_valida(url, permitir, ok):
    assert validar_url(url, permitir_http=permitir) == ok


@pytest.mark.parametrize("url", ["http://core.daop.co", "ftp://core", "core.daop.co", ""])
def test_validar_url_rechaza(url):
    with pytest.raises(ValueError):
        validar_url(url)


def test_desde_entorno(monkeypatch):
    for v in ("URL", "SERVICE_KEY", "MODULO", "HTTP_INTERNO", "TIMEOUT"):
        monkeypatch.delenv("DAOP_CORE_" + v, raising=False)
    assert CoreClient.desde_entorno() is None  # producto sin Core
    monkeypatch.setenv("DAOP_CORE_URL", "https://core.test")
    with pytest.raises(ValueError, match="SERVICE_KEY"):
        CoreClient.desde_entorno()
    monkeypatch.setenv("DAOP_CORE_SERVICE_KEY", CLAVE)
    monkeypatch.setenv("DAOP_CORE_MODULO", "restaurant")
    monkeypatch.setenv("DAOP_CORE_TIMEOUT", "2.5")
    c = CoreClient.desde_entorno()
    assert (c.url, c.modulo, c.timeout) == ("https://core.test", "restaurant", 2.5)
    monkeypatch.setenv("DAOP_CORE_URL", "http://core.interno")
    with pytest.raises(ValueError, match="https"):
        CoreClient.desde_entorno()
    monkeypatch.setenv("DAOP_CORE_HTTP_INTERNO", "1")
    assert CoreClient.desde_entorno().url == "http://core.interno"


def test_repr_no_muestra_la_clave(core):
    assert CLAVE not in repr(core)


# ── Cuentas ────────────────────────────────────────────────────────────────

def test_login_y_yo(core, sesion):
    sesion.responder("POST", "/auth/login", 200, {"access_token": "a", "refresh_token": "r"})
    sesion.responder("GET", "/auth/me", 200, {"rol": "ADMIN_EMPRESA"})
    assert core.login("ana@x.co", "secreta")["access_token"] == "a"
    assert core.yo("a")["rol"] == "ADMIN_EMPRESA"
    assert sesion.llamadas[0]["json"] == {"correo": "ana@x.co", "password": "secreta"}
    assert sesion.llamadas[1]["headers"] == {"Authorization": "Bearer a"}
    assert sesion.llamadas[0]["timeout"] == 5.0


def test_error_de_core_trae_el_codigo(core, sesion):
    sesion.responder("POST", "/auth/login", 401, {"detail": "CREDENCIALES_INVALIDAS"})
    with pytest.raises(ErrorCore) as e:
        core.login("ana@x.co", "mala")
    assert (e.value.status, e.value.codigo) == (401, "CREDENCIALES_INVALIDAS")


def test_respuesta_sin_json(core, sesion):
    sesion.responder("GET", "/auth/me", 403, texto=b"<html>proxy</html>")
    with pytest.raises(ErrorCore) as e:
        core.yo("a")
    assert e.value.codigo == "ERROR"


@pytest.mark.parametrize("falla", ["500", "timeout"])
def test_core_caido(core, sesion, falla):
    if falla == "500":
        sesion.responder("GET", "/auth/me", 503, {"detail": "x"})
    else:
        sesion.fallar("GET", "/auth/me", requests.Timeout())
    with pytest.raises(CoreNoDisponible):
        core.yo("a")


def test_refresh_autorizacion_y_logout(core, sesion, caplog):
    sesion.responder("POST", "/auth/refresh", 200, {"access_token": "a2", "refresh_token": "r2"})
    sesion.responder("GET", "/privacidad/autorizacion", 200, {"vigente": False})
    sesion.responder("POST", "/privacidad/autorizacion", 201, {})
    sesion.responder("POST", "/auth/logout", 204)
    assert core.refrescar("r")["refresh_token"] == "r2"
    assert core.estado_autorizacion("a")["vigente"] is False
    core.autorizar("a")
    assert sesion.llamadas[-1]["json"] == {"otorgada": True}
    assert core.logout("r2") is True
    sesion.responder("POST", "/auth/logout", 401, {"detail": "NO_AUTENTICADO"})
    with caplog.at_level(logging.WARNING, logger="daop_core"):
        assert core.logout("r2") is False  # no lanza
    assert "r2" not in caplog.text


# ── Servicios ──────────────────────────────────────────────────────────────

def test_estado_tenant_con_cache_por_modulo(core, sesion):
    ruta = f"/servicios/tenants/{TENANT}"
    sesion.responder("GET", ruta, 200, {"activo": True, "modulo_habilitado": True})
    assert core.tenant_disponible(TENANT) is True
    assert core.tenant_disponible(TENANT) is True
    assert len(sesion.llamadas) == 1  # caché
    assert sesion.llamadas[0]["params"] == {"modulo": "restaurant"}
    assert sesion.llamadas[0]["headers"] == {"X-Service-Key": CLAVE}
    core.tenant_disponible(TENANT, modulo="agente")
    assert len(sesion.llamadas) == 2  # otra clave de caché
    core.limpiar_cache()
    core.estado_tenant(TENANT)
    assert len(sesion.llamadas) == 3


@pytest.mark.parametrize(("cuerpo", "esperado"), [
    ({"activo": False, "modulo_habilitado": True}, False),
    ({"activo": True, "modulo_habilitado": False}, False),
    ({"activo": True, "modulo_habilitado": None}, True),  # sin módulo pedido
])
def test_tenant_disponible_segun_estado(core, sesion, cuerpo, esperado):
    sesion.responder("GET", f"/servicios/tenants/{TENANT}", 200, cuerpo)
    assert core.tenant_disponible(TENANT) is esperado


def test_tenant_inexistente_y_clave_mala(core, sesion):
    assert core.tenant_disponible(None) is False
    sesion.responder("GET", f"/servicios/tenants/{TENANT}", 404, {"detail": "NO_ENCONTRADO"})
    assert core.tenant_disponible(TENANT) is False
    core.limpiar_cache()
    sesion.responder("GET", f"/servicios/tenants/{TENANT}", 403, {"detail": "SERVICIO_NO_AUTORIZADO"})
    with pytest.raises(CoreNoDisponible):
        core.tenant_disponible(TENANT)


def test_id_de_tenant_se_escapa(core, sesion):
    sesion.responder("GET", "/servicios/tenants/..%2Fauth%2Fme", 404, {"detail": "NO_ENCONTRADO"})
    assert core.tenant_disponible("../auth/me") is False


def test_operaciones_de_servicio_exigen_clave(sesion):
    c = CoreClient("https://core.test", session=sesion)
    with pytest.raises(ValueError, match="service_key"):
        c.estado_tenant(TENANT)


@pytest.mark.parametrize(("status", "cuerpo", "esperado"), [
    (200, {"permitido": True}, True),
    (429, {"detail": {"codigo": "CUOTA_IA_EXCEDIDA", "razon": "sin saldo"}}, False),
    (404, {"detail": "NO_ENCONTRADO"}, False),
    (403, {"detail": "TENANT_INACTIVO"}, False),
])
def test_hay_cuota(core, sesion, status, cuerpo, esperado):
    sesion.responder("POST", f"/servicios/tenants/{TENANT}/quotas/check", status, cuerpo)
    assert core.hay_cuota(TENANT, 0) is esperado
    assert sesion.llamadas[0]["json"] == {"estimated_tokens": 1}


def test_hay_cuota_con_clave_mala_lanza(core, sesion):
    sesion.responder("POST", f"/servicios/tenants/{TENANT}/quotas/check", 403,
                     {"detail": "SERVICIO_NO_AUTORIZADO"})
    with pytest.raises(ErrorCore):
        core.hay_cuota(TENANT, 100)


def test_registrar_consumo(core, sesion, caplog):
    ruta = f"/servicios/tenants/{TENANT}/quotas/consume"
    sesion.responder("POST", ruta, 201, {"id": "t"})
    assert core.registrar_consumo(TENANT, 10, 5, "gpt-x", 0.0000126) is True
    assert sesion.llamadas[0]["json"] == {
        "prompt_tokens": 10, "completion_tokens": 5, "modelo": "gpt-x", "costo": "0.000013"}
    sesion.fallar("POST", ruta, requests.ConnectionError())
    with caplog.at_level(logging.ERROR, logger="daop_core"):
        assert core.registrar_consumo(TENANT, 10, 5, "gpt-x", "0.01") is False  # no lanza
    assert "Consumo NO registrado" in caplog.text and CLAVE not in caplog.text

"""
API FastAPI para gestionar prospectos pendientes y disparar llamadas con Vapi.

Endpoints:
  - GET  /vapi/pendientes   -> lista prospectos con estado "pendiente" en PocketBase
  - POST /vapi/disparar     -> dispara una llamada de Vapi para un prospecto (por id o telefono)

Autenticacion: header  X-API-Key: <API_KEY>
"""

import os
from typing import Optional

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

load_dotenv()

# ---------------------------------------------------------------------------
# Configuracion (variables de entorno)
# ---------------------------------------------------------------------------
API_KEY = os.getenv("API_KEY", "")
POCKETBASE_URL = os.getenv("POCKETBASE_URL", "").rstrip("/")
POCKETBASE_TOKEN = os.getenv("POCKETBASE_TOKEN", "")  # token admin (opcional si la coleccion es publica)
PB_COLLECTION = os.getenv("PB_COLLECTION", "prospectos")

VAPI_API_KEY = os.getenv("VAPI_API_KEY", "")
VAPI_PHONE_NUMBER_ID = os.getenv("VAPI_PHONE_NUMBER_ID", "")
VAPI_ASSISTANT_ID = os.getenv("VAPI_ASSISTANT_ID", "")
VAPI_BASE_URL = os.getenv("VAPI_BASE_URL", "https://api.vapi.ai")

REQUEST_TIMEOUT = 20.0

app = FastAPI(title="Vapi Dispatcher API", version="1.0.0")

# ---------------------------------------------------------------------------
# Autenticacion por API Key
# ---------------------------------------------------------------------------
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def verificar_api_key(api_key: Optional[str] = Security(api_key_header)) -> str:
    if not API_KEY:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="API_KEY no configurada en el servidor",
        )
    if not api_key or api_key != API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key invalida o ausente",
        )
    return api_key


# ---------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------
class DisparoRequest(BaseModel):
    id: Optional[str] = Field(default=None, description="ID del registro en PocketBase")
    telefono: Optional[str] = Field(default=None, description="Telefono del prospecto (E.164)")


class DisparoResponse(BaseModel):
    ok: bool
    prospecto_id: str
    telefono: str
    vapi_call_id: Optional[str] = None
    estado: str
    detalle: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers PocketBase
# ---------------------------------------------------------------------------
def _pb_headers() -> dict:
    headers = {"Content-Type": "application/json"}
    if POCKETBASE_TOKEN:
        headers["Authorization"] = f"Bearer {POCKETBASE_TOKEN}"
    return headers


async def pb_listar_pendientes() -> list[dict]:
    """Devuelve todos los registros con estado='pendiente'."""
    if not POCKETBASE_URL:
        raise HTTPException(500, "POCKETBASE_URL no configurada")
    url = f"{POCKETBASE_URL}/api/collections/{PB_COLLECTION}/records"
    params = {"filter": 'estado="pendiente"', "perPage": 200, "sort": "-created"}
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        r = await client.get(url, headers=_pb_headers(), params=params)
    if r.status_code != 200:
        raise HTTPException(502, f"PocketBase respondio {r.status_code}: {r.text[:300]}")
    return r.json().get("items", [])


async def pb_buscar_prospecto(disparo: DisparoRequest) -> dict:
    """Busca un prospecto por id o por telefono."""
    if not POCKETBASE_URL:
        raise HTTPException(500, "POCKETBASE_URL no configurada")
    url = f"{POCKETBASE_URL}/api/collections/{PB_COLLECTION}/records"
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        if disparo.id:
            r = await client.get(f"{url}/{disparo.id}", headers=_pb_headers())
            if r.status_code == 404:
                raise HTTPException(404, f"Prospecto con id '{disparo.id}' no encontrado")
            if r.status_code != 200:
                raise HTTPException(502, f"PocketBase respondio {r.status_code}: {r.text[:300]}")
            return r.json()

        # Busqueda por telefono
        tel = (disparo.telefono or "").strip()
        if not tel:
            raise HTTPException(400, "Debes enviar 'id' o 'telefono'")
        r = await client.get(
            url,
            headers=_pb_headers(),
            params={"filter": f'telefono="{tel}"', "perPage": 1},
        )
        if r.status_code != 200:
            raise HTTPException(502, f"PocketBase respondio {r.status_code}: {r.text[:300]}")
        items = r.json().get("items", [])
        if not items:
            raise HTTPException(404, f"Prospecto con telefono '{tel}' no encontrado")
        return items[0]


async def pb_actualizar_estado(record_id: str, data: dict) -> dict:
    url = f"{POCKETBASE_URL}/api/collections/{PB_COLLECTION}/records/{record_id}"
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        r = await client.patch(url, headers=_pb_headers(), json=data)
    if r.status_code != 200:
        raise HTTPException(502, f"No se pudo actualizar PocketBase ({r.status_code}): {r.text[:300]}")
    return r.json()


# ---------------------------------------------------------------------------
# Helper Vapi
# ---------------------------------------------------------------------------
async def vapi_crear_llamada(telefono: str, prospecto: dict) -> dict:
    if not VAPI_API_KEY:
        raise HTTPException(500, "VAPI_API_KEY no configurada")
    payload = {
        "phoneNumberId": VAPI_PHONE_NUMBER_ID,
        "assistantId": VAPI_ASSISTANT_ID,
        "customer": {
            "number": telefono,
            "name": prospecto.get("nombre", ""),
        },
        "assistantOverrides": {
            "variableValues": {
                "nombre": prospecto.get("nombre", ""),
                "empresa": prospecto.get("empresa", ""),
            }
        },
    }
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        r = await client.post(
            f"{VAPI_BASE_URL}/call",
            headers={
                "Authorization": f"Bearer {VAPI_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
    if r.status_code not in (200, 201):
        raise HTTPException(502, f"Vapi respondio {r.status_code}: {r.text[:300]}")
    return r.json()


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/vapi/pendientes", dependencies=[Depends(verificar_api_key)])
async def listar_pendientes():
    """Lista los prospectos con estado 'pendiente' en PocketBase."""
    items = await pb_listar_pendientes()
    return {"total": len(items), "pendientes": items}


@app.post("/vapi/disparar", response_model=DisparoResponse, dependencies=[Depends(verificar_api_key)])
async def disparar_llamada(disparo: DisparoRequest):
    """
    Dispara una llamada de Vapi para UN prospecto (por `id` o `telefono`).
    Solo dispara si el prospecto esta en estado 'pendiente'.
    Tras disparar, actualiza PocketBase: estado='disparado' + vapi_call_id.
    """
    prospecto = await pb_buscar_prospecto(disparo)

    estado_actual = prospecto.get("estado", "")
    if estado_actual != "pendiente":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El prospecto esta en estado '{estado_actual}', no 'pendiente'",
        )

    telefono = prospecto.get("telefono", "").strip()
    if not telefono:
        raise HTTPException(400, "El prospecto no tiene telefono")

    llamada = await vapi_crear_llamada(telefono, prospecto)
    vapi_call_id = llamada.get("id")

    actualizado = await pb_actualizar_estado(
        prospecto["id"],
        {"estado": "disparado", "vapi_call_id": vapi_call_id or ""},
    )

    return DisparoResponse(
        ok=True,
        prospecto_id=prospecto["id"],
        telefono=telefono,
        vapi_call_id=vapi_call_id,
        estado=actualizado.get("estado", "disparado"),
        detalle="Llamada creada en Vapi y prospecto marcado como disparado",
    )

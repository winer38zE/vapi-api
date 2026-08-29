# Vapi Dispatcher API

API FastAPI para listar prospectos **pendientes** de PocketBase y **disparar** llamadas individuales con Vapi.

## Endpoints

| Metodo | Ruta              | Descripcion                                                        |
|--------|-------------------|-------------------------------------------------------------------|
| GET    | `/vapi/pendientes` | Lista prospectos con `estado="pendiente"`                         |
| POST   | `/vapi/disparar`   | Dispara llamada Vapi para un prospecto (`id` o `telefono`) y lo marca `disparado` |
| GET    | `/health`          | Healthcheck (sin auth)                                            |

Auth: header `X-API-Key: <API_KEY>`.

## Setup

```bash
cd vapi_api
uv venv && source .venv/bin/activate
uv pip install fastapi uvicorn httpx python-dotenv
cp .env.example .env   # rellena tus valores
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Coleccion PocketBase esperada (`prospectos`)

Campos: `nombre`, `telefono`, `empresa`, `sitio_web`, `estado` (`nuevo|pendiente|disparado`), `vapi_call_id`.

## Ejemplos

```bash
# Listar pendientes
curl -H "X-API-Key: $API_KEY" http://localhost:8000/vapi/pendientes

# Disparar por id
curl -X POST -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"id": "RECORD_ID"}' http://localhost:8000/vapi/disparar

# Disparar por telefono
curl -X POST -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"telefono": "+34600123456"}' http://localhost:8000/vapi/disparar
```

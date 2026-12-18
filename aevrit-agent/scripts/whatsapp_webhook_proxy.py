"""Narrowly-scoped loopback proxy exposing ONLY /api/connect/whatsapp/webhook.

Returns 404 for every other path so no private AEVRIT API, UI, or database
endpoint is ever reachable via the temporary cloudflared tunnel.
"""
from fastapi import FastAPI, Request, Response
import httpx

TARGET = "http://127.0.0.1:8000/api/connect/whatsapp/webhook"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/api/connect/whatsapp/webhook")
async def proxy_verify(request: Request) -> Response:
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(TARGET, params=dict(request.query_params))
    return Response(content=r.content, status_code=r.status_code, media_type="text/plain")


@app.post("/api/connect/whatsapp/webhook")
async def proxy_inbound(request: Request) -> Response:
    raw = await request.body()
    headers = {
        "Content-Type": request.headers.get("content-type", "application/json"),
        "X-Hub-Signature-256": request.headers.get("x-hub-signature-256", ""),
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        r = await client.post(TARGET, content=raw, headers=headers)
    return Response(content=r.content, status_code=r.status_code, media_type="application/json")

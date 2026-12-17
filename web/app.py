"""FastAPI backend, WebSocket telemetry stream, and export endpoints."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine import (
    DiningPhilosophersEngine,
    SyncMode,
    format_cli_banner,
    get_student_attribution,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


class ConfigUpdateRequest(BaseModel):
    mode: SyncMode | None = None
    num_philosophers: int | None = Field(default=None, ge=3, le=10)
    think_time_ms: int | None = Field(default=None, ge=0, le=10000)
    eat_time_ms: int | None = Field(default=None, ge=0, le=10000)
    time_to_die_ms: int | None = Field(default=None, ge=100, le=30000)
    speed: float | None = Field(default=None, ge=0.1, le=10.0)


class ControlRequest(BaseModel):
    action: str
    mode: SyncMode | None = None


def create_app(auto_start: bool = True) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    engine = DiningPhilosophersEngine(auto_start=False)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if auto_start:
            engine.start()
        try:
            yield
        finally:
            engine.stop()

    app = FastAPI(
        title="Dining Philosophers Problem Simulator",
        version="1.0.0",
        description="Multithreaded OS synchronization simulator with live telemetry dashboard",
        lifespan=lifespan,
    )
    app.state.engine = engine

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/attribution")
    async def attribution() -> dict[str, str]:
        return get_student_attribution()

    @app.get("/api/state")
    async def get_state() -> dict[str, Any]:
        return engine.get_snapshot()

    @app.post("/api/config")
    async def update_config(payload: ConfigUpdateRequest) -> dict[str, Any]:
        try:
            engine.update_config(
                mode=payload.mode,
                num_philosophers=payload.num_philosophers,
                think_time_ms=payload.think_time_ms,
                eat_time_ms=payload.eat_time_ms,
                time_to_die_ms=payload.time_to_die_ms,
                speed=payload.speed,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return engine.get_snapshot()

    @app.post("/api/control")
    async def control_simulation(payload: ControlRequest) -> dict[str, Any]:
        action = payload.action.strip().lower()
        if action == "start":
            engine.start()
        elif action == "pause":
            engine.pause()
        elif action == "resume":
            engine.resume()
        elif action == "step":
            engine.step()
        elif action == "reset":
            engine.reset()
        elif action == "force_deadlock":
            engine.force_deadlock()
        elif action == "switch_mode":
            if payload.mode is None:
                raise HTTPException(status_code=400, detail="mode is required for switch_mode")
            engine.set_mode(payload.mode)
        else:
            raise HTTPException(status_code=400, detail=f"Unknown control action: {payload.action}")
        return engine.get_snapshot()

    @app.get("/api/export/json")
    async def export_json() -> Response:
        content = engine.export_json_report()
        return Response(
            content=content,
            media_type="application/json",
            headers={
                "Content-Disposition": 'attachment; filename="dining_philosophers_report.json"'
            },
        )

    @app.get("/api/export/csv")
    async def export_csv() -> Response:
        content = engine.export_csv_report()
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="dining_philosophers_report.csv"'
            },
        )

    @app.websocket("/ws")
    async def websocket_stream(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            while True:
                await websocket.send_json(engine.get_snapshot())
                await asyncio.sleep(0.06)
        except WebSocketDisconnect:
            pass
        except Exception:
            pass

    return app


app = create_app(auto_start=True)


if __name__ == "__main__":
    import uvicorn

    print(format_cli_banner("127.0.0.1", 8000))
    uvicorn.run("web.app:app", host="127.0.0.1", port=8000, log_level="info")

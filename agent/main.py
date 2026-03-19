"""
FastAPI application that wraps the Google ADK agent.

Endpoints
---------
GET  /           — simple HTML upload form for browser testing
POST /convert    — upload a video file; returns the converted MP3
GET  /health     — liveness probe
"""

import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools.mcp_tool.mcp_toolset import MCPToolset, SseConnectionParams as SseServerParams
from google.genai import types as genai_types

from agent import MCP_SERVER_URL, create_agent

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SHARED_DIR = Path(os.environ.get("SHARED_DIR", "/shared"))
PORT = int(os.environ.get("AGENT_PORT", "8000"))
APP_NAME = "video_to_audio_app"

SUPPORTED_VIDEO_EXTENSIONS: set[str] = {
    ".mp4", ".avi", ".mov", ".mkv", ".webm",
    ".flv", ".wmv", ".m4v", ".3gp", ".ts",
    ".mpeg", ".mpg", ".m2ts", ".vob",
}

# ---------------------------------------------------------------------------
# App lifespan — open / close the MCP connection once for the process
# ---------------------------------------------------------------------------

_runner: Runner | None = None
_session_service: InMemorySessionService | None = None
_mcp_toolset: MCPToolset | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _runner, _session_service, _mcp_toolset

    SHARED_DIR.mkdir(parents=True, exist_ok=True)

    _mcp_toolset = MCPToolset(
        connection_params=SseServerParams(url=f"{MCP_SERVER_URL}/sse")
    )

    _session_service = InMemorySessionService()

    adk_agent = create_agent(_mcp_toolset)

    _runner = Runner(
        agent=adk_agent,
        app_name=APP_NAME,
        session_service=_session_service,
    )

    yield

    # Clean up MCP connection
    try:
        await _mcp_toolset.__aexit__(None, None, None)
    except Exception:
        pass


app = FastAPI(
    title="Video → Audio Converter",
    description="Upload a video file and receive an MP3 audio file in return.",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


async def run_agent(message: str) -> str:
    """Run a single-turn agent interaction and return the final text response."""
    session = await _session_service.create_session(
        app_name=APP_NAME, user_id="api_user"
    )
    user_content = genai_types.Content(
        role="user",
        parts=[genai_types.Part(text=message)],
    )

    final_text = ""
    async for event in _runner.run_async(
        user_id="api_user",
        session_id=session.id,
        new_message=user_content,
    ):
        if event.is_final_response():
            if event.content and event.content.parts:
                final_text = event.content.parts[0].text
            break

    return final_text


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
async def index():
    supported = ", ".join(sorted(SUPPORTED_VIDEO_EXTENSIONS))
    return f"""
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Video → Audio Converter</title>
  <style>
    body {{ font-family: sans-serif; max-width: 600px; margin: 60px auto; padding: 0 20px; }}
    h1   {{ color: #333; }}
    input[type=file] {{ margin: 16px 0; display: block; }}
    button {{ padding: 10px 24px; background: #1a73e8; color: #fff;
              border: none; border-radius: 4px; cursor: pointer; font-size: 1rem; }}
    button:hover {{ background: #1558b0; }}
    p.note {{ font-size: .85rem; color: #666; }}
  </style>
</head>
<body>
  <h1>Video → Audio Converter</h1>
  <form method="post" action="/convert" enctype="multipart/form-data">
    <label for="file"><strong>Select a video file:</strong></label>
    <input type="file" id="file" name="file" accept="video/*">
    <button type="submit">Convert to MP3</button>
  </form>
  <p class="note">Supported formats: {supported}</p>
</body>
</html>
"""


@app.post("/convert")
async def convert_video(file: UploadFile = File(...)):
    """
    Accept a video upload, run the ADK agent to convert it via the MCP server,
    and stream the resulting MP3 back to the caller.
    """
    original_name = Path(file.filename or "upload")
    suffix = original_name.suffix.lower()

    # --- Fast-fail on obviously wrong extension before touching disk --------
    if suffix not in SUPPORTED_VIDEO_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_VIDEO_EXTENSIONS))
        raise HTTPException(
            status_code=415,
            detail=(
                f"'{suffix}' is not a recognised video format. "
                f"Supported formats: {supported}"
            ),
        )

    # --- Persist upload to the shared volume --------------------------------
    uid = uuid.uuid4().hex[:8]
    input_filename = f"{uid}_{original_name.name}"
    output_filename = f"{uid}_{original_name.stem}.mp3"

    input_path = SHARED_DIR / input_filename
    output_path = SHARED_DIR / output_filename

    try:
        contents = await file.read()
        input_path.write_bytes(contents)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save upload: {exc}") from exc

    # --- Ask the agent to perform the conversion ----------------------------
    prompt = (
        f"Please convert the video file '{input_filename}' to audio "
        f"and save the result as '{output_filename}'."
    )

    try:
        agent_response = await run_agent(prompt)
    except Exception as exc:
        input_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Agent error: {exc}") from exc

    # --- Check the agent reported success and the file was produced ---------
    if not output_path.exists():
        input_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=500,
            detail=f"Conversion failed. Agent said: {agent_response}",
        )

    if "ERROR" in agent_response.upper():
        input_path.unlink(missing_ok=True)
        output_path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail=agent_response)

    # --- Clean up input and return the audio file ---------------------------
    input_path.unlink(missing_ok=True)

    return FileResponse(
        path=str(output_path),
        media_type="audio/mpeg",
        filename=f"{original_name.stem}.mp3",
        background=None,   # FileResponse handles the stream; cleanup below is deferred
    )


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=False)

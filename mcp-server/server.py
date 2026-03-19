"""
MCP Server: Video-to-Audio Conversion

Exposes a single tool `convert_video_to_audio` that uses ffmpeg to extract
audio from a video file and save it as an MP3.  Files are exchanged via a
shared directory that is mounted into both containers.
"""

import os
import subprocess
from pathlib import Path

import uvicorn
from mcp.server import Server
from mcp.server.sse import SseServerTransport
from mcp.types import TextContent, Tool
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.routing import Mount, Route

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SHARED_DIR = Path(os.environ.get("SHARED_DIR", "/shared"))
PORT = int(os.environ.get("MCP_PORT", "8001"))

SUPPORTED_VIDEO_FORMATS: set[str] = {
    ".mp4", ".avi", ".mov", ".mkv", ".webm",
    ".flv", ".wmv", ".m4v", ".3gp", ".ts",
    ".mpeg", ".mpg", ".m2ts", ".vob",
}

# ---------------------------------------------------------------------------
# MCP server definition
# ---------------------------------------------------------------------------

mcp = Server("video-to-audio")


@mcp.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="convert_video_to_audio",
            description=(
                "Convert a video file to an MP3 audio file. "
                "Both paths are relative filenames inside the shared directory."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "input_filename": {
                        "type": "string",
                        "description": "Filename of the source video inside the shared directory.",
                    },
                    "output_filename": {
                        "type": "string",
                        "description": "Desired filename for the output MP3 inside the shared directory.",
                    },
                },
                "required": ["input_filename", "output_filename"],
            },
        )
    ]


@mcp.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name != "convert_video_to_audio":
        return [TextContent(type="text", text=f"Unknown tool: {name}")]

    input_filename: str = arguments["input_filename"]
    output_filename: str = arguments["output_filename"]

    input_path = SHARED_DIR / input_filename
    output_path = SHARED_DIR / output_filename

    # --- Validate input file exists ----------------------------------------
    if not input_path.exists():
        return [
            TextContent(
                type="text",
                text=f"ERROR: Input file '{input_filename}' was not found in the shared directory.",
            )
        ]

    # --- Validate video format ---------------------------------------------
    suffix = input_path.suffix.lower()
    if suffix not in SUPPORTED_VIDEO_FORMATS:
        supported = ", ".join(sorted(SUPPORTED_VIDEO_FORMATS))
        return [
            TextContent(
                type="text",
                text=(
                    f"ERROR: '{suffix}' is not a recognised video format. "
                    f"Supported formats: {supported}"
                ),
            )
        ]

    # --- Probe the file with ffprobe to confirm it really is a video --------
    probe_cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=codec_type",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(input_path),
    ]
    probe = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=30)
    if probe.stdout.strip() != "video":
        return [
            TextContent(
                type="text",
                text=(
                    f"ERROR: '{input_filename}' does not appear to contain a video stream "
                    "and cannot be converted."
                ),
            )
        ]

    # --- Run ffmpeg conversion ---------------------------------------------
    ffmpeg_cmd = [
        "ffmpeg",
        "-i", str(input_path),
        "-vn",                    # strip video
        "-acodec", "libmp3lame",  # MP3 encoder
        "-ab", "192k",            # audio bitrate
        "-ar", "44100",           # sample rate
        "-y",                     # overwrite without asking
        str(output_path),
    ]
    try:
        result = subprocess.run(
            ffmpeg_cmd,
            capture_output=True,
            text=True,
            timeout=600,
        )
    except subprocess.TimeoutExpired:
        return [TextContent(type="text", text="ERROR: Conversion timed out after 10 minutes.")]

    if result.returncode != 0:
        return [
            TextContent(
                type="text",
                text=f"ERROR: ffmpeg conversion failed.\n{result.stderr[-2000:]}",
            )
        ]

    size_mb = output_path.stat().st_size / (1024 * 1024)
    return [
        TextContent(
            type="text",
            text=(
                f"SUCCESS: '{input_filename}' converted to '{output_filename}' "
                f"({size_mb:.2f} MB)."
            ),
        )
    ]


# ---------------------------------------------------------------------------
# SSE transport wiring (Starlette)
# ---------------------------------------------------------------------------

sse_transport = SseServerTransport("/messages/")


async def handle_sse(request: Request) -> None:
    async with sse_transport.connect_sse(
        request.scope, request.receive, request._send
    ) as (read_stream, write_stream):
        await mcp.run(
            read_stream,
            write_stream,
            mcp.create_initialization_options(),
        )


starlette_app = Starlette(
    routes=[
        Route("/sse", endpoint=handle_sse),
        Mount("/messages/", app=sse_transport.handle_post_message),
        Route("/health", endpoint=lambda _: __import__("starlette.responses", fromlist=["JSONResponse"]).JSONResponse({"status": "ok"})),
    ]
)

if __name__ == "__main__":
    SHARED_DIR.mkdir(parents=True, exist_ok=True)
    uvicorn.run(starlette_app, host="0.0.0.0", port=PORT)

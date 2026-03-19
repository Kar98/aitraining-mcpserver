"""
Google ADK Agent definition for video-to-audio conversion.

The agent is intentionally lean: it delegates all file-format knowledge and
actual conversion work to the MCP server tool, keeping its own instructions
focused on orchestration and user communication.
"""

import os

from google.adk.agents import Agent
from google.adk.tools.mcp_tool.mcp_toolset import MCPToolset, SseConnectionParams as SseServerParams

MCP_SERVER_URL = os.environ.get("MCP_SERVER_URL", "http://mcp-server:8001")

AGENT_INSTRUCTION = """
You are a video-to-audio conversion assistant.

Your job:
1. When the user asks to convert a video, call `convert_video_to_audio` with the
   exact filenames provided to you by the system.
2. Relay the tool's response back to the user clearly:
   - On SUCCESS: confirm that conversion is complete and name the output file.
   - On ERROR (unrecognised format, missing file, ffmpeg failure): report the
     error message exactly as returned by the tool so the user understands
     what went wrong.
3. Do not attempt to convert files yourself or call any other tools.
4. Do not hallucinate filenames — use only the names given to you.
"""


def create_agent(toolset: MCPToolset) -> Agent:
    """Build and return the ADK Agent wired to the given MCP toolset."""
    return Agent(
        name="video_to_audio_agent",
        model="gemini-2.5-flash",
        description="Converts video files to MP3 audio using an MCP conversion server.",
        instruction=AGENT_INSTRUCTION,
        tools=[toolset],
    )

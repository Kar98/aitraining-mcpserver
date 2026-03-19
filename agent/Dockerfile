FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY agent.py .
COPY main.py .

# Shared volume mount point
RUN mkdir -p /shared

ENV SHARED_DIR=/shared \
    AGENT_PORT=8000 \
    MCP_SERVER_URL=http://mcp-server:8001

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["python", "main.py"]

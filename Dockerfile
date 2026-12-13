FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    AGENT_PORT=8001 \
    AGENT_MAILBOX=true

WORKDIR /app
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock \
    && groupadd --gid 10001 agent \
    && useradd --uid 10001 --gid 10001 --no-create-home agent \
    && mkdir /state && chown agent:agent /state

COPY agent.py review_repo.py fetch_users_ping.py llm_client.py register_stub.py ./
USER 10001:10001
WORKDIR /state
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD python -c "import socket; socket.create_connection(('127.0.0.1',8001),timeout=3).close()"
CMD ["python", "/app/agent.py"]

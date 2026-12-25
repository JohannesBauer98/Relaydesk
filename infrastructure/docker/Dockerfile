FROM python:3.12-slim AS packages
WORKDIR /build
COPY agent agent
COPY scripts scripts
COPY docs/operations/diagnostics.md docs/operations/
COPY apps/agent apps/agent
COPY packages/relaydesk_client packages/relaydesk_client
COPY packages/relaydesk_diagnostics packages/relaydesk_diagnostics
COPY apps/console/vendor/LUCIDE-LICENSE.txt apps/console/vendor/
COPY LICENSE VERSION ./
RUN python scripts/build/package_agents.py

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY apps/server/requirements.txt VERSION ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=packages /build/downloads downloads
COPY apps/server/server server
COPY packages/relaydesk_diagnostics relaydesk_diagnostics
COPY apps/console console
RUN mkdir /app/skills /app/diagnostics && chown 10001:10001 /app/skills /app/diagnostics
USER 10001:10001
EXPOSE 8787
CMD ["uvicorn","server.main:app","--host","0.0.0.0","--port","8787","--no-access-log","--no-proxy-headers"]

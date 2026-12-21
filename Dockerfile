FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/server server
COPY src/ui ui
RUN mkdir /app/skills && chown 10001:10001 /app/skills
USER 10001:10001
EXPOSE 8787
CMD ["uvicorn","server.main:app","--host","0.0.0.0","--port","8787","--no-access-log","--no-proxy-headers"]

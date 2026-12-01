FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY aqi_server ./aqi_server
RUN pip install --no-cache-dir .

EXPOSE 8080
CMD ["aqi-server", "--config", "/app/config.yaml", "serve"]

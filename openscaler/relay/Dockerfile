FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir websockets
COPY server.py ./
COPY ../shared ./shared/
ENV OPENSCALER_HOST=0.0.0.0 \
    OPENSCALER_PORT=8765 \
    OPENSCALER_HTTP_PORT=8080
EXPOSE 8765 8080
CMD ["python", "server.py"]

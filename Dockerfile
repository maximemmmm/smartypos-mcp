FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py ./
COPY data ./data
ENV MCP_HOST=0.0.0.0 PORT=8081
USER nobody
EXPOSE 8081
CMD ["python", "server.py"]

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py mcp_stats.py stats_rules.json ./
COPY data ./data
ENV MCP_HOST=0.0.0.0 PORT=8081
EXPOSE 8081
CMD ["python", "server.py"]

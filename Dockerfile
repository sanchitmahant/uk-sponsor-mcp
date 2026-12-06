FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

EXPOSE 8085
CMD ["uvicorn", "uk_sponsor_mcp.api:app", "--host", "0.0.0.0", "--port", "8085"]

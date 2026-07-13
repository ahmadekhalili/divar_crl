FROM python:3.11-slim

ARG FASTAPI_PORT=8001

WORKDIR /app/divar_crl

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    nano \
    && rm -rf /var/lib/apt/lists/*

# Copy fastapi_app requirements and install
COPY ./divar_crl .

RUN pip install --no-cache-dir -r fastapi_app/requirements.txt

# Expose port for fastapi and future for django
EXPOSE ${FASTAPI_PORT}
EXPOSE 8000

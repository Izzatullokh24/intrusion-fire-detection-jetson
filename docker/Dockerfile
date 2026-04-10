FROM nvcr.io/nvidia/deepstream:7.0-triton-multiarch

# System deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3-pip \
    python3-gi \
    gir1.2-gst-rtsp-server-1.0 \
    mosquitto-clients \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Node.js for dashboard build
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Python dependencies
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

# Build React dashboard
COPY dashboard/package*.json dashboard/
RUN cd dashboard && npm ci --production=false
COPY dashboard/ dashboard/
RUN cd dashboard && npm run build

# App code
COPY pipeline/ pipeline/
COPY backend/ backend/
COPY model/ model/

# Expose ports: FastAPI (8000), Dashboard (3000)
EXPOSE 8000 3000

CMD ["python3", "-m", "pipeline.main"]

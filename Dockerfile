FROM debian:bookworm-slim AS xmrig-build
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates git cmake build-essential libuv1-dev libssl-dev libhwloc-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN git clone --depth 1 https://github.com/xmrig/xmrig.git .
RUN mkdir build && cd build && cmake .. -DWITH_HWLOC=ON -DWITH_TLS=ON \
    && cmake --build . -j"$(nproc)"

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    libuv1 libssl3 libhwloc15 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=xmrig-build /src/build/xmrig /usr/local/bin/xmrig
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN useradd --system --uid 10001 --create-home miner \
    && mkdir -p /data && chown -R miner:miner /data /app
USER miner
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data XMRIG_BIN=/usr/local/bin/xmrig
EXPOSE 8080
CMD ["gunicorn", "--workers", "1", "--threads", "8", "--bind", "0.0.0.0:8080", "--timeout", "30", "app.main:app"]

FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-calc bash fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY vendor/rewardkit /opt/rewardkit
RUN pip install --no-cache-dir openpyxl==3.1.5 /opt/rewardkit
WORKDIR /app
COPY data/ /app/

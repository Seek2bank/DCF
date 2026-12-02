ARG BASE_IMAGE=diffusion-smt:research-20261123
FROM ${BASE_IMAGE}
USER root
RUN apt-get -o Acquire::Retries=3 update && apt-get -o Acquire::Retries=3 install -y --no-install-recommends libreoffice-calc fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
RUN python3 -m pip install --no-cache-dir openpyxl==3.1.5
WORKDIR /app

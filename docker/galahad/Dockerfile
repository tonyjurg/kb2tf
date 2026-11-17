# Local build: fetch GaLAHaD code and weights from their upstream repositories.
# The model repository uses Git LFS, so this image can be several gigabytes.
FROM python:3.10-slim

ARG TAGGER_REPOSITORY=https://github.com/instituutnederlandsetaal/int-huggingface-tagger.git
ARG MODEL_REPOSITORY=https://github.com/instituutnederlandsetaal/galahad-huggingface-models.git
ARG TAGGER_REF=master
ARG MODEL_REF=master

ENV DEBIAN_FRONTEND=noninteractive \
    GALAHAD_ROOT=/opt/int-huggingface-tagger \
    GALAHAD_PORT=8765 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
      bash git git-lfs libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && git lfs install

RUN git clone "${TAGGER_REPOSITORY}" /opt/int-huggingface-tagger \
    && git -C /opt/int-huggingface-tagger checkout "${TAGGER_REF}" \
    && git clone "${MODEL_REPOSITORY}" /opt/galahad-huggingface-models \
    && git -C /opt/galahad-huggingface-models checkout "${MODEL_REF}" \
    && git -C /opt/galahad-huggingface-models lfs pull \
    && ln -s /opt/galahad-huggingface-models/models /opt/int-huggingface-tagger/models \
    && python -m venv /opt/int-huggingface-tagger/.venv \
    && PATH="/opt/int-huggingface-tagger/.venv/bin:$PATH" bash /opt/int-huggingface-tagger/requirements.sh \
    && PATH="/opt/int-huggingface-tagger/.venv/bin:$PATH" pip install /opt/int-huggingface-tagger

COPY service.py /opt/galahad-service/service.py
EXPOSE 8765
CMD ["python", "/opt/galahad-service/service.py"]

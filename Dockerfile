FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY evalharness ./evalharness
COPY agent ./agent
COPY sandbox ./sandbox
COPY dataset ./dataset
COPY scripts ./scripts
COPY cassettes ./cassettes
COPY calibration ./calibration

RUN pip install --no-cache-dir httpx

# Replays the committed cassettes; mount ./reports to keep the output.
CMD ["python", "-m", "evalharness", "ladder", "--mode", "replay", "--calibrate"]

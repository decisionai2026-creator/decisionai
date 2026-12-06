# Built from the repository root: docker build -f backend/Dockerfile .
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# The models are many small fits: a few threads each is much faster than all cores (especially on Windows/WSL)
ENV OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ .
COPY data/Decisionai_Dataset_v2.zip /srv/data/Decisionai_Dataset_v2.zip
ENV DEMO_DATASET=/srv/data/Decisionai_Dataset_v2.zip
EXPOSE 8000
# SEED_DEMO=1 loads the demo store (Nile Home Store) on first start; it is skipped if it already exists.
CMD ["sh", "-c", "if [ \"$SEED_DEMO\" = \"1\" ]; then python scripts/seed.py; fi && uvicorn app.main:app --host 0.0.0.0 --port 8000"]

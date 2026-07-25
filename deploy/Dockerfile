FROM python:3.13-slim

ARG LMT_UID=10001
ARG LMT_GID=10001

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid "${LMT_GID}" lmt \
    && useradd --uid "${LMT_UID}" --gid "${LMT_GID}" --create-home --shell /usr/sbin/nologin lmt

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=lmt:lmt . .
RUN mkdir -p /data && chown -R lmt:lmt /data /app

USER lmt
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]

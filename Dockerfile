# PaperPrism demo image (Railway or any Docker host).
# Only the public demo_papers/ corpus is bundled into papers/.
FROM python:3.10-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PAPERPRISM_HOST=0.0.0.0 \
    PAPERPRISM_DEMO=1

# pymupdf 1.26.4 is the last release with cp39-abi3 wheels compatible with Python 3.10.
RUN pip install --no-cache-dir pymupdf==1.26.4

COPY *.py ./
COPY web ./web
COPY demo_papers ./papers
RUN mkdir -p /app/papers/imported /app/store

# Railway injects $PORT; server.py reads PORT first.
EXPOSE 8765
CMD ["python", "server.py"]

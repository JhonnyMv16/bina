FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
WORKDIR /reference
RUN pip install --no-cache-dir setuptools==70.3.0 numpy==1.23.5 pandas==2.3.0 && pip install --no-cache-dir --no-deps https://github.com/crypticorn-ai/pandas-ta-classic/archive/b465491f226d9e07fffd4e59cd0affc9284521ca.tar.gz && useradd -u 10001 -m robot
COPY --chown=robot:robot reference_engine /reference
RUN mkdir -p /run/bina-reference && chown robot:robot /run/bina-reference
USER robot
CMD ["python","server.py"]

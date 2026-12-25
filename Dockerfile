FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY download_models.py .
RUN HF_HUB_DISABLE_XET=1 HF_HUB_DOWNLOAD_TIMEOUT=180 python download_models.py small
RUN HF_HUB_DISABLE_XET=1 HF_HUB_DOWNLOAD_TIMEOUT=360 python -c "from huggingface_hub import snapshot_download; snapshot_download('Nimruz/Nava-ct2', local_dir='models/whisper-nava', allow_patterns=['*.json','model.bin','vocabulary.*'])"
COPY dastyar.py transcript.py chat_api.py index.html ./
USER 10001:10001
EXPOSE 8080
CMD ["python", "chat_api.py"]

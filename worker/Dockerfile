FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg rsync openssh-client \
 && rm -rf /var/lib/apt/lists/* \
 && useradd -u 1000 -m loafing
RUN pip install --no-cache-dir onnxruntime==1.23.2 numpy pillow tzdata
WORKDIR /app
COPY feat.onnx probes.json feat.py names.py seal.py loafing.py ./
USER loafing
ENV PYTHONUNBUFFERED=1
CMD ["python", "loafing.py"]

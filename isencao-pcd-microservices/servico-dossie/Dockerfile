FROM python:3.11-slim

WORKDIR /app
COPY servico-dossie/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY servico-dossie/worker.py .

CMD ["python", "-u", "worker.py"]
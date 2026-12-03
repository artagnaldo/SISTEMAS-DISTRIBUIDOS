FROM python:3.11-slim

WORKDIR /app
COPY gateway-solicitacoes/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY protos/validacao.proto .
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. validacao.proto

COPY gateway-solicitacoes/main.py .

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
FROM python:3.11-slim

WORKDIR /app
COPY servico-validacao/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY protos/validacao.proto .
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. validacao.proto

COPY servico-validacao/server.py .

EXPOSE 50051
CMD ["python", "-u", "server.py"]
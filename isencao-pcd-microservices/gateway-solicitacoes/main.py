import json
import os
from typing import List, Optional
import uuid
from fastapi import FastAPI, HTTPException
import grpc
import pika
from pydantic import BaseModel
import validacao_pb2
import validacao_pb2_grpc

VALIDACAO_HOST = os.getenv("VALIDACAO_HOST", "servico-validacao:50051")
RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
FILA = "fila_dossies"

app = FastAPI(
    title="Sistema Facilitador de Isenção PcD - Gateway",
    description="Orquestração de microsserviços via HTTP/REST, gRPC e RabbitMQ",
    version="1.0.0",
)

# Armazenamento em memória para o estado dos protocolos e dossiês
solicitacoes_db = {}


class CondutorIn(BaseModel):
    nome: str
    cpf: str
    cnh: str


class SolicitacaoIn(BaseModel):
    perfil: str  # "PCD_CONDUTOR" ou "PCD_NAO_CONDUTOR"
    nome_requerente: str
    cpf_requerente: str
    veiculo_zero_km: bool = True
    validade_laudo_medico: str  # YYYY-MM-DD
    numero_cnh: Optional[str] = ""
    validade_cnh: Optional[str] = ""
    cnh_possui_restricao: bool = False
    condutores_autorizados: List[CondutorIn] = []


def publicar_evento_rabbitmq(mensagem: dict):
    connection = pika.BlockingConnection(pika.ConnectionParameters(host=RABBITMQ_HOST))
    channel = connection.channel()
    channel.queue_declare(queue=FILA, durable=True)
    channel.basic_publish(
        exchange="",
        routing_key=FILA,
        body=json.dumps(mensagem),
        properties=pika.BasicProperties(delivery_mode=2),
    )
    connection.close()


@app.get("/health")
def health():
    return {"status": "online"}


@app.post("/solicitacoes", status_code=202)
def criar_solicitacao(payload: SolicitacaoIn):
    # 1. Comunicação síncrona via gRPC com o motor de validação (Gatekeeper RF08)
    with grpc.insecure_channel(VALIDACAO_HOST) as channel:
        stub = validacao_pb2_grpc.ValidadorIsencaoStub(channel)
        grpc_req = validacao_pb2.SolicitacaoRequest(
            perfil=payload.perfil,
            nome_requerente=payload.nome_requerente,
            cpf_requerente=payload.cpf_requerente,
            veiculo_zero_km=payload.veiculo_zero_km,
            validade_laudo_medico=payload.validade_laudo_medico,
            numero_cnh=payload.numero_cnh or "",
            validade_cnh=payload.validade_cnh or "",
            cnh_possui_restricao=payload.cnh_possui_restricao,
            condutores_autorizados=[
                validacao_pb2.CondutorAutorizado(nome=c.nome, cpf=c.cpf, cnh=c.cnh)
                for c in payload.condutores_autorizados
            ],
        )
        resposta_grpc = stub.ValidarSolicitacao(grpc_req)

    # Se houver inconsistência, bloqueia o avanço imediatamente (RF08)
    if not resposta_grpc.aprovado:
        raise HTTPException(
            status_code=422,
            detail={
                "mensagem": "Solicitação bloqueada na etapa de validação (Gatekeeper RF08).",
                "inconsistencias": list(resposta_grpc.erros),
            },
        )

    # 2. Solicitação validada: cria protocolo e envia para fila RabbitMQ
    protocolo = f"PCD-{uuid.uuid4().hex[:8].upper()}"
    solicitacoes_db[protocolo] = {
        "protocolo": protocolo,
        "status": "PROCESSANDO_DOSSIE",
        "dossie_final": None,
    }

    publicar_evento_rabbitmq(
        {
            "protocolo": protocolo,
            "dados": payload.model_dump(),
            "checklist_orgaos": list(resposta_grpc.checklist_orgaos),
        }
    )

    return {
        "protocolo": protocolo,
        "status": "PROCESSANDO_DOSSIE",
        "mensagem": "Dados validados via gRPC. Evento enviado ao RabbitMQ para geração do dossiê.",
    }


@app.put("/interno/dossies/{protocolo}")
def receber_dossie_concluido(protocolo: str, dossie: dict):
    if protocolo not in solicitacoes_db:
        raise HTTPException(status_code=404, detail="Protocolo não encontrado.")
    solicitacoes_db[protocolo]["status"] = "DOSSIE_CONCLUIDO"
    solicitacoes_db[protocolo]["dossie_final"] = dossie
    return {"mensagem": "Dossiê atualizado com sucesso."}


@app.get("/solicitacoes/{protocolo}")
def consultar_solicitacao(protocolo: str):
    if protocolo not in solicitacoes_db:
        raise HTTPException(status_code=404, detail="Protocolo não encontrado.")
    return solicitacoes_db[protocolo]
from datetime import timedelta, timezone
from datetime import timedelta, timezone
from datetime import datetime, timedelta, timezone
import json
import os
import time
import pika
import requests

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
GATEWAY_URL = os.getenv("GATEWAY_URL", "http://gateway-solicitacoes:8000")
FILA = "fila_dossies"
FUSO_LOCAL = timezone(timedelta(hours=-3))


def mascarar_cpf(cpf: str) -> str:
    digitos = "".join(filter(str.isdigit, cpf))
    if len(digitos) == 11:
        return f"***.{digitos[3:6]}.{digitos[6:9]}-**"
    return "***"


def processar_mensagem(ch, method, properties, body):
    evento = json.loads(body.decode("utf-8"))
    protocolo = evento["protocolo"]
    dados = evento["dados"]
    checklist = evento["checklist_orgaos"]

    print(f"[servico-dossie] Gerando dossiê final para protocolo {protocolo}...")

    # RF10: Compilação do dossiê validado + RNF05: Mascaramento LGPD
    dossie_final = {
        "protocolo": protocolo,
        "status_dossie": "VALIDADO_PRONTO_PARA_ENVIO",
        "gerado_em": datetime.now(FUSO_LOCAL).isoformat(),
        "requerente": {
            "nome": dados["nome_requerente"],
            "cpf_mascarado": mascarar_cpf(dados["cpf_requerente"]),
            "perfil": dados["perfil"],
        },
        "condutores_autorizados": [
            {"nome": c["nome"], "cpf_mascarado": mascarar_cpf(c["cpf"])}
            for c in dados.get("condutores_autorizados", [])
        ],
        "checklist_documental_aprovado": checklist,
        "proximos_passos_governamentais": [
            "Protocolar IPI no portal SISEN da Receita Federal anexando este dossiê.",
            "Após deferimento do IPI, protocolar ICMS/IPVA na SEFAZ Estadual.",
            "Apresentar cartas de isenção na concessionária para faturamento do veículo 0 km.",
        ],
    }

    # Notifica o Gateway via HTTP/REST sobre a conclusão do dossiê
    resp = requests.put(
        f"{GATEWAY_URL}/interno/dossies/{protocolo}",
        json=dossie_final,
        timeout=10,
    )
    resp.raise_for_status()
    print(f"[servico-dossie] Dossiê {protocolo} enviado ao Gateway com sucesso.")
    ch.basic_ack(delivery_tag=method.delivery_tag)


def iniciar_consumidor():
    while True:
        try:
            connection = pika.BlockingConnection(
                pika.ConnectionParameters(host=RABBITMQ_HOST, heartbeat=60)
            )
            channel = connection.channel()
            channel.queue_declare(queue=FILA, durable=True)
            channel.basic_qos(prefetch_count=1)
            channel.basic_consume(queue=FILA, on_message_callback=processar_mensagem)
            print("[servico-dossie] Aguardando eventos no RabbitMQ...")
            channel.start_consuming()
        except Exception as exc:
            print(f"[servico-dossie] Aguardando RabbitMQ ficar disponível ({exc})...")
            time.sleep(5)


if __name__ == "__main__":
    iniciar_consumidor()
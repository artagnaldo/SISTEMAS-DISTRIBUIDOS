# Sistema de Isenção PcD — Arquitetura de Microsserviços

Sistema distribuído baseado em microsserviços para validação prévia e montagem automatizada de dossiês de isenção de impostos (**IPI, ICMS e IPVA**) na aquisição de veículos novos (0 km) por Pessoas com Deficiência (PcD).

A aplicação atua como um *Gatekeeper* automatizado antes do protocolo nos órgãos governamentais (**Receita Federal / SISEN**, **SEFAZ Estadual** e **Detran**), bloqueando inconsistências documentais de forma síncrona e gerando o dossiê consolidado com mascaramento de dados pessoais (LGPD) de forma assíncrona.

---

## Arquitetura e Fluxo de Comunicação

A solução combina três paradigmas de comunicação entre processos, orquestrados em um cluster **Kubernetes**:

```text
+---------+   1. POST /solicitacoes (REST)   +----------------------+
| Cliente | -------------------------------> | gateway-solicitacoes |
|         | <------------------------------- |   (FastAPI :8000)    |
+---------+   4. HTTP 202 (Protocolo)        +----------------------+
                                                |        |        ^
                  2. ValidarSolicitacao (gRPC)  |        |        | 6. PUT /interno/dossies/{id}
                  +-----------------------------+        |        |    (Callback HTTP/REST)
                  v                                      |        |
      +-----------------------+                          |        |
      |   servico-validacao   |    3. Publica evento     |        |
      |  (gRPC Server :50051) |       (AMQP / fila)      |        |
      +-----------------------+                          v        |
                                                +------------+    |
                                                |  RabbitMQ  |    |
                                                |   (:5672)  |    |
                                                +------------+    |
                                                       |          |
                                    5. Consome evento  |          |
                                                       v          |
                                                +----------------+--+
                                                |   servico-dossie  |
                                                | (Worker Python)   |
                                                +-------------------+
```

### Justificativa dos Protocolos
* **HTTP/REST (`FastAPI`):** Utilizado na borda da aplicação (`gateway-solicitacoes`) para exposição da API pública e no retorno interno (*callback*) de conclusão do dossiê.
* **gRPC (`Protocol Buffers`):** Utilizado na comunicação síncrona entre o Gateway e o `servico-validacao`, garantindo contrato binário estrito (`.proto`), tipagem forte e baixa latência na verificação das regras de negócio.
* **RabbitMQ (`AMQP`):** Utilizado para desacoplar a geração do dossiê (`servico-dossie`) por meio da fila durável `fila_dossies`, permitindo resposta imediata (`202 Accepted`) ao cliente enquanto o processamento ocorre em segundo plano.

---

## Microsserviços e Tecnologias

| Componente | Tecnologia | Porta / Serviço K8s | Responsabilidade |
| :--- | :--- | :--- | :--- |
| **`gateway-solicitacoes`** | Python 3.11, FastAPI, Uvicorn | `8000` (`NodePort 30080`) | Ponto de entrada REST, orquestração do fluxo, cliente gRPC, produtor RabbitMQ e armazenamento de estado dos protocolos. |
| **`servico-validacao`** | Python 3.11, `grpcio`, Protobuf | `50051` (`ClusterIP`) | Servidor gRPC síncrono (*Gatekeeper*) que aplica regras de elegibilidade, prazos documentais e limites de condutores. |
| **`rabbitmq`** | RabbitMQ 3 | `5672` (`ClusterIP`) | Broker de mensageria responsável pela fila persistente `fila_dossies`. |
| **`servico-dossie`** | Python 3.11, `pika`, `requests` | Worker interno | Consumidor assíncrono que aplica mascaramento LGPD, gera o checklist documental com timestamp (`UTC-3`) e notifica o Gateway. |

---

## Regras de Negócio e Conformidade

* **RF08 (Gatekeeper de Validação):** Nenhuma solicitação avança para a fila de processamento sem aprovação prévia via gRPC. Pedidos inválidos são interrompidos imediatamente com `HTTP 422 Unprocessable Entity`.
* **RF09 (Limite de Condutores):** Para o perfil `PCD_NAO_CONDUTOR`, o sistema permite no máximo **3 condutores autorizados**.
* **RF10 (Compilação de Dossiê):** Montagem automática do checklist documental específico para `PCD_CONDUTOR` (exigindo CNH Especial com restrição averbada) ou `PCD_NAO_CONDUTOR`, acompanhado do roteiro sequencial junto ao SISEN, SEFAZ e concessionária.
* **RNF01 (Exclusividade 0 km):** Bloqueia solicitações para veículos usados (`veiculo_zero_km: false`).
* **RNF05 (Privacidade / LGPD):** O `servico-dossie` mascara os CPFs do requerente e dos condutores (`***.654.321-**`) antes de consolidar o dossiê final.

---

## Estrutura do Projeto

```text
isencao-pcd-microservices/
├── gateway-solicitacoes/
│   ├── Dockerfile
│   ├── main.py
│   └── requirements.txt
├── servico-validacao/
│   ├── Dockerfile
│   ├── server.py
│   └── requirements.txt
├── servico-dossie/
│   ├── Dockerfile
│   ├── worker.py
│   └── requirements.txt
├── protos/
│   └── validacao.proto
├── k8s/
│   ├── 00-rabbitmq.yaml
│   ├── 01-gateway.yaml
│   ├── 02-validacao.yaml
│   └── 03-dossie.yaml
├── testar.py
└── Documentação Técnica
```

---

## Pré-requisitos

* **Docker Desktop** com o cluster **Kubernetes** habilitado e ativo.
* **`kubectl`** configurado para o contexto `docker-desktop`.
* **Python 3.11+** instalado no ambiente local (utiliza apenas bibliotecas padrão para o script `testar.py`).

---

## Instruções de Execução (Windows)

Abra o **Prompt de Comando (`cmd`)** na pasta raiz `isencao-pcd-microservices` e siga as etapas abaixo.

### 1. Construir as imagens Docker locais

```cmd
docker build -t gateway-solicitacoes:1.0 -f gateway-solicitacoes/Dockerfile .
docker build -t servico-validacao:1.0 -f servico-validacao/Dockerfile .
docker build -t servico-dossie:1.0 -f servico-dossie/Dockerfile .
```

### 2. Implantar os recursos no Kubernetes

```cmd
kubectl apply -f k8s/
```

### 3. Verificar o estado dos Pods e Services

```cmd
kubectl get pods
kubectl get services
```

Aguarde até que todos os quatro Pods (`gateway-solicitacoes`, `servico-validacao`, `servico-dossie` e `rabbitmq`) apresentem status **`1/1 Running`**.

### 4. Executar a bateria automatizada de testes

```cmd
py testar.py
```

---

## Cenários Validados pelo `testar.py`

O script `testar.py` abre automaticamente o túnel `port-forward` na porta `30080`, executa o ciclo completo da aplicação e exibe os logs dos Pods ao final:

1. **Teste 1 — Bloqueio de Regra via gRPC (`HTTP 422`):** Envia uma solicitação inválida (veículo usado e 4 condutores autorizados) e comprova a rejeição síncrona pelo `servico-validacao` (`RNF01` e `RF09`).
2. **Teste 2 — Fluxo Assíncrono (`HTTP 202`):** Envia uma solicitação válida (`PCD_CONDUTOR`), valida via gRPC, publica o evento no RabbitMQ e retorna o código de protocolo com status `PROCESSANDO_DOSSIE`.
3. **Teste 3 — Consulta do Dossiê Final (`HTTP 200`):** Consulta `GET /solicitacoes/{protocolo}` após o processamento do `servico-dossie`, exibindo o status `DOSSIE_CONCLUIDO`, o timestamp local (`-03:00`), o CPF mascarado (LGPD) e o checklist documental aprovado.
4. **Evidência nos Logs:** Exibe as entradas recentes de `gateway-solicitacoes`, `servico-validacao` e `servico-dossie`, comprovando a chamada interna `PUT /interno/dossies/{protocolo}` realizada entre os Pods do cluster.

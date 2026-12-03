import json
import subprocess
import time
import urllib.error
import urllib.request

BASE_URL = "http://127.0.0.1:30080"


def requisicao(metodo, rota, dados=None):
    url = f"{BASE_URL}{rota}"
    corpo = json.dumps(dados).encode("utf-8") if dados else None
    headers = {"Content-Type": "application/json"} if dados else {}
    req = urllib.request.Request(url, data=corpo, headers=headers, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def garantir_tunel():
    try:
        requisicao("GET", "/health")
        return None
    except Exception:
        proc = subprocess.Popen(
            ["kubectl", "port-forward", "service/gateway-solicitacoes", "30080:8000"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(20):
            if proc.poll() is not None:
                _, erro_kubectl = proc.communicate()
                raise RuntimeError(f"Falha ao abrir port-forward:\n{erro_kubectl.strip()}")
            time.sleep(0.5)
            try:
                requisicao("GET", "/health")
                return proc
            except Exception:
                pass
        proc.terminate()
        raise RuntimeError("Tempo esgotado aguardando o gateway-solicitacoes responder na porta 30080.")


def exibir_logs(deploy):
    print(f"\n--- Logs recentes: {deploy} ---")
    subprocess.run(["kubectl", "logs", "--tail=5", f"deployment/{deploy}"], check=False)


def main():
    tunel = garantir_tunel()
    try:
        print("=== TESTE 1: Bloqueio de regra via gRPC (esperado HTTP 422) ===")
        status, resp = requisicao(
            "POST",
            "/solicitacoes",
            {
                "perfil": "PCD_NAO_CONDUTOR",
                "nome_requerente": "João Silva",
                "cpf_requerente": "12345678901",
                "veiculo_zero_km": False,
                "validade_laudo_medico": "2027-06-01",
                "condutores_autorizados": [
                    {"nome": "C1", "cpf": "111", "cnh": "01"},
                    {"nome": "C2", "cpf": "222", "cnh": "02"},
                    {"nome": "C3", "cpf": "333", "cnh": "03"},
                    {"nome": "C4", "cpf": "444", "cnh": "04"},
                ],
            },
        )
        print(f"Status HTTP: {status}")
        print(json.dumps(resp, indent=2, ensure_ascii=False))

        print("\n=== TESTE 2: Solicitação válida (HTTP -> gRPC -> RabbitMQ -> Dossiê) ===")
        status, resp = requisicao(
            "POST",
            "/solicitacoes",
            {
                "perfil": "PCD_CONDUTOR",
                "nome_requerente": "Romário Lopes",
                "cpf_requerente": "98765432100",
                "veiculo_zero_km": True,
                "validade_laudo_medico": "2027-08-15",
                "numero_cnh": "12345678900",
                "validade_cnh": "2028-05-20",
                "cnh_possui_restricao": True,
                "condutores_autorizados": [],
            },
        )
        print(f"Status HTTP: {status}")
        print(json.dumps(resp, indent=2, ensure_ascii=False))

        if status != 202:
            print("\nAviso: O Teste 2 não retornou 202. Verifique se o Pod 'rabbitmq' está Running.")
            return

        protocolo = resp["protocolo"]
        time.sleep(2)

        print(f"\n=== TESTE 3: Consulta do Dossiê Final ({protocolo}) ===")
        status, dossie = requisicao("GET", f"/solicitacoes/{protocolo}")
        print(f"Status HTTP: {status}")
        print(json.dumps(dossie, indent=2, ensure_ascii=False))

        print("\n=== EVIDÊNCIA DE COMUNICAÇÃO NOS PODS ===")
        exibir_logs("gateway-solicitacoes")
        exibir_logs("servico-validacao")
        exibir_logs("servico-dossie")
    finally:
        if tunel:
            tunel.terminate()


if __name__ == "__main__":
    main()
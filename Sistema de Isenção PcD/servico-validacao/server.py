from concurrent import futures
from datetime import date, timedelta
import grpc
import validacao_pb2
import validacao_pb2_grpc


class ValidadorIsencaoServicer(validacao_pb2_grpc.ValidadorIsencaoServicer):
    def ValidarSolicitacao(self, request, context):
        erros = []
        hoje = date.today()
        limite_seguranca = hoje + timedelta(days=30)

        # RNF01: Exclusividade para veículos 0 km
        if not request.veiculo_zero_km:
            erros.append("RNF01: O benefício contempla exclusivamente veículos novos (0 km).")

        # RF02: Validação de prazo de validade do Laudo Médico
        try:
            validade_laudo = date.fromisoformat(request.validade_laudo_medico)
            if validade_laudo < hoje:
                erros.append("RF02: O Laudo Médico está vencido.")
            elif validade_laudo < limite_seguranca:
                erros.append(
                    "RF02: Laudo Médico vence em menos de 30 dias; providencie renovação antes do protocolo na Receita/SEFAZ."
                )
        except ValueError:
            erros.append("RF02: Data de validade do Laudo Médico inválida (use YYYY-MM-DD).")

        # Regras específicas por Perfil de Usuário (RF01 e RF09)
        if request.perfil == "PCD_CONDUTOR":
            if not request.numero_cnh.strip():
                erros.append("Perfil PcD Condutor exige número da CNH Especial.")
            if not request.cnh_possui_restricao:
                erros.append("A CNH do PcD Condutor deve possuir restrição médica averbada pelo Detran.")
            try:
                validade_cnh = date.fromisoformat(request.validade_cnh)
                if validade_cnh < hoje:
                    erros.append("RF02: A CNH Especial está vencida.")
            except ValueError:
                erros.append("RF02: Data de validade da CNH inválida (use YYYY-MM-DD).")

            if len(request.condutores_autorizados) > 0:
                erros.append("Perfil PcD Condutor não permite indicar condutores autorizados.")

        elif request.perfil == "PCD_NAO_CONDUTOR":
            qtd = len(request.condutores_autorizados)
            if qtd == 0:
                erros.append("RF09: PcD Não Condutor deve indicar ao menos 1 condutor autorizado.")
            elif qtd > 3:
                erros.append(f"RF09: Limite máximo de 3 condutores autorizados excedido ({qtd} informados).")
        else:
            erros.append("Perfil inválido. Use 'PCD_CONDUTOR' ou 'PCD_NAO_CONDUTOR'.")

        checklist = [
            "1. Laudo Médico Padrão Receita Federal/Detran",
            "2. Requerimento de Isenção de IPI (Sistema SISEN - Receita Federal)",
            "3. Requerimento de Isenção de ICMS e IPVA (SEFAZ Estadual)",
            "4. Documentos Pessoais (RG, CPF e Comprovante de Residência)",
        ]
        if request.perfil == "PCD_CONDUTOR":
            checklist.append("5. CNH Especial com restrição averbada")
        else:
            checklist.append("5. CNH e documentos dos Condutores Autorizados (até 3)")

        aprovado = len(erros) == 0
        return validacao_pb2.ValidacaoResponse(
            aprovado=aprovado,
            erros=erros,
            checklist_orgaos=checklist if aprovado else [],
        )


def serve():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    validacao_pb2_grpc.add_ValidadorIsencaoServicer_to_server(ValidadorIsencaoServicer(), server)
    server.add_insecure_port("[::]:50051")
    print("[servico-validacao] Servidor gRPC ativo na porta 50051...")
    server.start()
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
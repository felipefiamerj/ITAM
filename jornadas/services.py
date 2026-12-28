from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from chamados.models import (
    Chamado,
    ChamadoItemSolicitado,
    EtapaFluxoChamado,
    PrioridadeChamado,
    ServicoChamado,
    StatusChamado,
    StatusTermoAceite,
)
from chamados.services import excluir_chamado_administrativo
from equipamentos.models import (
    DocumentoEquipamento,
    Equipamento,
    MovimentacaoEquipamento,
    TipoDocumentoEquipamento,
    TipoEquipamento,
)
from equipamentos.services import aplicar_movimentacao_equipamento
from notifications.services import notificar_time_operacional, notificar_usuarios

from .models import (
    AcaoAtivoJornada,
    JornadaAtivo,
    JornadaColaborador,
    JornadaEvento,
    JornadaTarefa,
    StatusAtivoJornada,
    StatusJornada,
    StatusTarefaJornada,
    TipoJornada,
)

TIPOS_COM_DADOS = {
    TipoEquipamento.CELULAR,
    TipoEquipamento.DESKTOP_AVANCADO,
    TipoEquipamento.DESKTOP_PADRAO,
    TipoEquipamento.DESKTOP_PLUS,
    TipoEquipamento.IPAD_TABLET,
    TipoEquipamento.MACBOOK,
    TipoEquipamento.NOTEBOOK_AVANCADO,
    TipoEquipamento.NOTEBOOK_PADRAO,
    TipoEquipamento.ULTRABOOK,
}


TAREFAS_POR_TIPO = {
    TipoJornada.ADMISSAO: (
        (
            "aprovacao_gestor",
            "Aprovação do gestor",
            "Confirmar perfil, data e recursos solicitados.",
            "Gestão",
            True,
            False,
        ),
        (
            "separacao_estoque",
            "Separação do kit",
            "Reservar e separar os itens do kit aprovado.",
            "Estoque",
            True,
            False,
        ),
        (
            "configuracao_equipamentos",
            "Configuração dos equipamentos",
            "Aplicar padrão corporativo, atualizações e validações antes da entrega.",
            "Tecnologia",
            False,
            True,
        ),
        (
            "entrega_equipamentos",
            "Entrega dos equipamentos",
            "Registrar patrimônio e entrega ao colaborador.",
            "Tecnologia",
            True,
            False,
        ),
        (
            "termo_assinado",
            "Termo de responsabilidade",
            "Obter o aceite digital do colaborador.",
            "Colaborador",
            True,
            False,
        ),
    ),
    TipoJornada.TRANSFERENCIA: (
        (
            "aprovacao_gestor",
            "Aprovação do gestor",
            "Confirmar a transferência e o novo perfil de trabalho.",
            "Gestão",
            True,
            False,
        ),
        (
            "revisao_ativos",
            "Revisão dos ativos atuais",
            "Conferir compatibilidade e localização dos ativos do colaborador.",
            "Tecnologia",
            False,
            True,
        ),
        (
            "atualizacao_localizacao",
            "Atualização de site e setor",
            "Atualizar cadastro e contexto operacional do colaborador.",
            "Administração",
            False,
            True,
        ),
        (
            "entrega_equipamentos",
            "Entrega de itens adicionais",
            "Registrar eventual entrega vinculada à transferência.",
            "Tecnologia",
            True,
            False,
        ),
        (
            "confirmacao_transferencia",
            "Confirmação da transferência",
            "Validar a conclusão com gestor e colaborador.",
            "Gestão",
            False,
            True,
        ),
    ),
    TipoJornada.DESLIGAMENTO: (
        (
            "confirmacao_gestor",
            "Confirmação do desligamento",
            "Confirmar data e escopo com o gestor responsável.",
            "Gestão",
            False,
            True,
        ),
        (
            "recolhimento_ativos",
            "Recolhimento de ativos",
            "Recolher todos os patrimônios sob responsabilidade do colaborador.",
            "Tecnologia",
            True,
            False,
        ),
        (
            "limpeza_dados",
            "Limpeza de dados certificada",
            "Anexar certificado de limpeza para todo ativo com armazenamento de dados.",
            "Segurança",
            True,
            False,
        ),
        (
            "revogacao_acessos",
            "Revogação de acessos",
            "Registrar a evidência de bloqueio das contas e acessos corporativos.",
            "Segurança",
            False,
            True,
        ),
        (
            "validacao_final",
            "Validação final",
            "Revisar pendências antes de desativar o colaborador.",
            "Administração",
            True,
            False,
        ),
    ),
}


def _prazo_jornada(jornada, *, horas=18, dias_antes=0):
    data = jornada.data_efetiva - timedelta(days=dias_antes)
    valor = datetime.combine(data, time(hour=horas))
    return timezone.make_aware(valor, timezone.get_current_timezone())


def registrar_evento(jornada, tipo, titulo, *, descricao="", usuario=None, dados=None):
    return JornadaEvento.objects.create(
        jornada=jornada,
        tipo=tipo,
        titulo=titulo,
        descricao=descricao or "",
        realizado_por=usuario,
        dados=dados or {},
    )


def _criar_chamado_jornada(jornada, usuario):
    configuracao = {
        TipoJornada.ADMISSAO: (
            ServicoChamado.ENTREGA,
            f"Admissao - {jornada.colaborador.nome_completo}",
            "Preparar e entregar os recursos previstos para a admissao.",
        ),
        TipoJornada.TRANSFERENCIA: (
            ServicoChamado.INSTALACAO,
            f"Transferencia - {jornada.colaborador.nome_completo}",
            "Revisar recursos, perfil e localizacao para a transferencia.",
        ),
        TipoJornada.DESLIGAMENTO: (
            ServicoChamado.RECOLHIMENTO,
            f"Desligamento - {jornada.colaborador.nome_completo}",
            "Recolher os ativos, certificar a limpeza de dados e encerrar os acessos.",
        ),
    }
    servico, titulo, descricao = configuracao[jornada.tipo]
    chamado = Chamado.objects.create(
        titulo=titulo,
        descricao=f"{descricao}\n\nJornada: {jornada.pk}",
        servico_realizado=servico,
        solicitante=usuario,
        destinatario=jornada.colaborador,
        responsavel=jornada.responsavel,
        prioridade=PrioridadeChamado.ALTA if jornada.tipo == TipoJornada.DESLIGAMENTO else PrioridadeChamado.MEDIA,
    )

    if jornada.kit_id and jornada.tipo in {TipoJornada.ADMISSAO, TipoJornada.TRANSFERENCIA}:
        itens = []
        for item_kit in jornada.kit.itens.all():
            for _ in range(item_kit.quantidade):
                observacao = item_kit.observacao
                if not item_kit.obrigatorio:
                    observacao = f"Item opcional. {observacao}".strip()
                itens.append(
                    ChamadoItemSolicitado(
                        chamado=chamado,
                        tipo_equipamento=item_kit.tipo_equipamento,
                        tipo_outro=item_kit.tipo_outro,
                        quantidade=1,
                        observacao=observacao,
                    )
                )
        ChamadoItemSolicitado.objects.bulk_create(itens)
        if itens:
            chamado.tipo_equipamento_solicitado = itens[0].tipo_equipamento
            chamado.save(update_fields=["tipo_equipamento_solicitado", "updated_at"])

    return chamado


def _capturar_ativos_atuais(jornada):
    acao = AcaoAtivoJornada.DEVOLVER if jornada.tipo == TipoJornada.DESLIGAMENTO else AcaoAtivoJornada.REVISAR
    ativos = Equipamento.objects.filter(responsavel=jornada.colaborador).order_by("id_patrimonio")
    registros = [
        JornadaAtivo(
            jornada=jornada,
            equipamento=equipamento,
            acao=acao,
            patrimonio_snapshot=equipamento.id_patrimonio,
            responsavel_snapshot=jornada.colaborador.nome_completo,
            localizacao_snapshot=equipamento.localizacao_resumida,
        )
        for equipamento in ativos
    ]
    JornadaAtivo.objects.bulk_create(registros, ignore_conflicts=True)
    if jornada.tipo == TipoJornada.DESLIGAMENTO and registros and jornada.chamado_id:
        chamado = jornada.chamado
        chamado.equipamento = registros[0].equipamento
        chamado.save(update_fields=["equipamento", "updated_at"])


def _criar_tarefas(jornada):
    prazo = _prazo_jornada(jornada)
    tarefas = []
    for ordem, (codigo, titulo, descricao, area, automatica, exige_evidencia) in enumerate(
        TAREFAS_POR_TIPO[jornada.tipo],
        start=1,
    ):
        responsavel = jornada.gestor if "gestor" in codigo else jornada.responsavel
        tarefas.append(
            JornadaTarefa(
                jornada=jornada,
                codigo=codigo,
                titulo=titulo,
                descricao=descricao,
                area=area,
                responsavel=responsavel,
                automatica=automatica,
                exige_evidencia=exige_evidencia,
                prazo=prazo,
                ordem=ordem,
            )
        )
    JornadaTarefa.objects.bulk_create(tarefas)


@transaction.atomic
def iniciar_jornada(jornada, *, usuario):
    jornada = (
        JornadaColaborador.objects.select_for_update(of=("self",))
        .select_related("colaborador", "kit", "gestor")
        .get(pk=jornada.pk)
    )
    if jornada.status != StatusJornada.PLANEJAMENTO:
        raise ValidationError("A jornada ja foi iniciada.")

    jornada.chamado = _criar_chamado_jornada(jornada, usuario)
    jornada.status = StatusJornada.EM_ANDAMENTO
    jornada.iniciado_em = timezone.now()
    jornada.atualizado_por = usuario
    jornada.save(update_fields=["chamado", "status", "iniciado_em", "atualizado_por", "updated_at"])
    _capturar_ativos_atuais(jornada)
    _criar_tarefas(jornada)
    registrar_evento(
        jornada,
        "inicio",
        "Jornada iniciada",
        descricao=f"Chamado #{jornada.chamado_id} criado e tarefas operacionais geradas.",
        usuario=usuario,
    )

    link = reverse("detalhe_jornada", kwargs={"pk": jornada.pk})
    destinatarios = [jornada.responsavel, jornada.gestor]
    notificar_usuarios(
        destinatarios,
        f"Nova jornada: {jornada.get_tipo_display()}",
        f"{jornada.colaborador.nome_completo} - data efetiva {jornada.data_efetiva:%d/%m/%Y}.",
        link=link,
    )
    return sincronizar_jornada(jornada, usuario=usuario)


def _concluir_tarefa_automatica(jornada, codigo, concluida, *, evidencia="", usuario=None):
    tarefa = jornada.tarefas.filter(codigo=codigo, automatica=True).first()
    if not tarefa:
        return False
    status_anterior = tarefa.status
    novo_status = StatusTarefaJornada.CONCLUIDA if concluida else StatusTarefaJornada.PENDENTE
    if status_anterior == novo_status:
        return False
    tarefa.status = novo_status
    tarefa.evidencia = evidencia if concluida else ""
    tarefa.concluida_em = timezone.now() if concluida else None
    tarefa.concluida_por = usuario if concluida else None
    tarefa.save(update_fields=["status", "evidencia", "concluida_em", "concluida_por", "updated_at"])
    registrar_evento(
        jornada,
        "tarefa_automatica",
        f"Tarefa {tarefa.get_status_display().lower()}: {tarefa.titulo}",
        descricao=evidencia,
        usuario=usuario,
        dados={"codigo": codigo, "status_anterior": status_anterior, "status_novo": novo_status},
    )
    return True


def _ativos_com_certificado(jornada):
    ativos_com_dados = list(
        jornada.ativos.filter(equipamento__tipo__in=TIPOS_COM_DADOS).values_list("equipamento_id", flat=True)
    )
    if not ativos_com_dados:
        return set(), set()
    certificados = set(
        DocumentoEquipamento.objects.filter(
            equipamento_id__in=ativos_com_dados,
            tipo=TipoDocumentoEquipamento.CERTIFICADO_LIMPEZA_DADOS,
            created_at__gte=jornada.created_at,
        ).values_list("equipamento_id", flat=True)
    )
    return set(ativos_com_dados), certificados


@transaction.atomic
def sincronizar_jornada(jornada, *, usuario=None):
    jornada = (
        JornadaColaborador.objects.select_for_update(of=("self",))
        .select_related("chamado", "colaborador", "responsavel", "gestor")
        .get(pk=jornada.pk)
    )
    if not jornada.ativa or not jornada.chamado_id:
        return jornada

    chamado = jornada.chamado
    aprovado = bool(
        chamado.aprovado_em
        or chamado.fluxo_etapa
        in {
            EtapaFluxoChamado.APROVADO_PARA_RETIRADA,
            EtapaFluxoChamado.EM_SEPARACAO,
            EtapaFluxoChamado.PRONTO_PARA_ENTREGA,
            EtapaFluxoChamado.ENCERRADO,
        }
    )
    _concluir_tarefa_automatica(
        jornada,
        "aprovacao_gestor",
        aprovado,
        evidencia=f"Aprovacao registrada no chamado #{chamado.pk}." if aprovado else "",
        usuario=usuario or chamado.aprovado_por,
    )

    itens = list(chamado.itens_solicitados.all())
    separados = bool(
        not itens
        or chamado.fluxo_etapa
        in {
            EtapaFluxoChamado.EM_SEPARACAO,
            EtapaFluxoChamado.PRONTO_PARA_ENTREGA,
            EtapaFluxoChamado.ENCERRADO,
        }
    )
    _concluir_tarefa_automatica(
        jornada,
        "separacao_estoque",
        separados,
        evidencia=f"Separacao acompanhada pelo chamado #{chamado.pk}." if separados else "",
        usuario=usuario,
    )

    itens_entregues = [item for item in itens if item.equipamento_entregue_id]
    entrega_concluida = bool(
        (not itens and jornada.tipo == TipoJornada.TRANSFERENCIA) or (itens and len(itens_entregues) == len(itens))
    )
    _concluir_tarefa_automatica(
        jornada,
        "entrega_equipamentos",
        entrega_concluida,
        evidencia=f"{len(itens_entregues)}/{len(itens)} item(ns) entregues." if itens else "Nao ha itens adicionais.",
        usuario=usuario,
    )
    for item in itens_entregues:
        equipamento = item.equipamento_entregue
        JornadaAtivo.objects.get_or_create(
            jornada=jornada,
            equipamento=equipamento,
            acao=AcaoAtivoJornada.ENTREGAR,
            defaults={
                "status": StatusAtivoJornada.CONCLUIDO,
                "patrimonio_snapshot": equipamento.id_patrimonio,
                "responsavel_snapshot": jornada.colaborador.nome_completo,
                "localizacao_snapshot": equipamento.localizacao_resumida,
                "concluido_por": item.entregue_por,
                "concluido_em": item.entregue_em,
            },
        )

    aceite = getattr(chamado, "aceite_digital", None)
    termo_assinado = bool(aceite and aceite.status == StatusTermoAceite.ASSINADO)
    _concluir_tarefa_automatica(
        jornada,
        "termo_assinado",
        termo_assinado,
        evidencia=f"Termo do chamado #{chamado.pk} assinado." if termo_assinado else "",
        usuario=usuario or (aceite.assinado_por if aceite else None),
    )

    if jornada.tipo == TipoJornada.DESLIGAMENTO:
        ativos = list(jornada.ativos.filter(acao=AcaoAtivoJornada.DEVOLVER))
        recolhidos = all(ativo.status in {StatusAtivoJornada.CONCLUIDO, StatusAtivoJornada.EXCECAO} for ativo in ativos)
        _concluir_tarefa_automatica(
            jornada,
            "recolhimento_ativos",
            recolhidos,
            evidencia=f"{len(ativos)} ativo(s) tratado(s)." if recolhidos else "",
            usuario=usuario,
        )
        exigidos, certificados = _ativos_com_certificado(jornada)
        limpeza_concluida = exigidos == certificados
        _concluir_tarefa_automatica(
            jornada,
            "limpeza_dados",
            limpeza_concluida,
            evidencia=f"{len(certificados)}/{len(exigidos)} certificado(s) anexado(s).",
            usuario=usuario,
        )
        pendencias_validacao = (
            jornada.tarefas.filter(obrigatoria=True)
            .exclude(codigo="validacao_final")
            .exclude(status__in=[StatusTarefaJornada.CONCLUIDA, StatusTarefaJornada.DISPENSADA])
            .exists()
        )
        ativos_pendentes = jornada.ativos.filter(status=StatusAtivoJornada.PENDENTE).exists()
        _concluir_tarefa_automatica(
            jornada,
            "validacao_final",
            not pendencias_validacao and not ativos_pendentes and limpeza_concluida,
            evidencia="Controles obrigatorios revisados e sem pendencias.",
            usuario=usuario,
        )

    bloqueios = bloqueios_conclusao(jornada)
    novo_bloqueio = "\n".join(bloqueios)
    novo_status = StatusJornada.BLOQUEADA if jornada.atrasada and bloqueios else StatusJornada.EM_ANDAMENTO
    if jornada.bloqueio_atual != novo_bloqueio or jornada.status != novo_status:
        jornada.bloqueio_atual = novo_bloqueio
        jornada.status = novo_status
        jornada.atualizado_por = usuario or jornada.atualizado_por
        jornada.save(update_fields=["bloqueio_atual", "status", "atualizado_por", "updated_at"])
    return jornada


def bloqueios_conclusao(jornada):
    tarefas = jornada.tarefas.filter(obrigatoria=True).exclude(
        status__in=[StatusTarefaJornada.CONCLUIDA, StatusTarefaJornada.DISPENSADA]
    )
    bloqueios = [f"Tarefa pendente: {tarefa.titulo}." for tarefa in tarefas]

    ativos_pendentes = jornada.ativos.filter(status=StatusAtivoJornada.PENDENTE)
    for ativo in ativos_pendentes:
        bloqueios.append(f"Ativo pendente: {ativo.patrimonio_snapshot} ({ativo.get_acao_display().lower()}).")

    if jornada.tipo == TipoJornada.DESLIGAMENTO:
        atuais = Equipamento.objects.filter(responsavel=jornada.colaborador)
        registrados = set(jornada.ativos.values_list("equipamento_id", flat=True))
        for equipamento in atuais.exclude(pk__in=registrados):
            bloqueios.append(f"Ativo nao mapeado na jornada: {equipamento.id_patrimonio}.")
        exigidos, certificados = _ativos_com_certificado(jornada)
        faltantes = exigidos - certificados
        for equipamento in Equipamento.objects.filter(pk__in=faltantes):
            bloqueios.append(f"Certificado de limpeza pendente: {equipamento.id_patrimonio}.")
    return bloqueios


@transaction.atomic
def atualizar_tarefa(tarefa, *, status, evidencia, usuario):
    tarefa = JornadaTarefa.objects.select_for_update().select_related("jornada").get(pk=tarefa.pk)
    if tarefa.automatica:
        raise ValidationError("Esta tarefa e atualizada automaticamente pelo sistema.")
    if not tarefa.jornada.ativa:
        raise ValidationError("A jornada nao aceita novas alteracoes.")
    if status == StatusTarefaJornada.CONCLUIDA and tarefa.exige_evidencia and not evidencia.strip():
        raise ValidationError("Registre a evidencia antes de concluir a tarefa.")
    if status == StatusTarefaJornada.DISPENSADA and not usuario.is_admin:
        raise ValidationError("Somente administradores podem dispensar uma tarefa obrigatoria.")

    status_anterior = tarefa.status
    tarefa.status = status
    tarefa.evidencia = evidencia.strip()
    tarefa.concluida_por = (
        usuario if status in {StatusTarefaJornada.CONCLUIDA, StatusTarefaJornada.DISPENSADA} else None
    )
    tarefa.concluida_em = timezone.now() if tarefa.concluida_por else None
    tarefa.save(update_fields=["status", "evidencia", "concluida_por", "concluida_em", "updated_at"])
    registrar_evento(
        tarefa.jornada,
        "tarefa",
        f"Tarefa atualizada: {tarefa.titulo}",
        descricao=tarefa.evidencia,
        usuario=usuario,
        dados={"status_anterior": status_anterior, "status_novo": status},
    )
    return sincronizar_jornada(tarefa.jornada, usuario=usuario)


@transaction.atomic
def tratar_ativo_jornada(ativo, *, acao, observacao, usuario):
    ativo = JornadaAtivo.objects.select_for_update().select_related("jornada", "equipamento").get(pk=ativo.pk)
    if not ativo.jornada.ativa:
        raise ValidationError("A jornada nao aceita novas alteracoes.")
    if ativo.status != StatusAtivoJornada.PENDENTE:
        raise ValidationError("Este ativo ja foi tratado na jornada.")
    observacao = observacao.strip()

    if acao == "excecao":
        if not usuario.is_admin:
            raise ValidationError("Somente administradores podem registrar excecoes de patrimonio.")
        if not observacao:
            raise ValidationError("Informe a justificativa da excecao.")
        ativo.status = StatusAtivoJornada.EXCECAO
    elif acao == "devolver":
        if ativo.acao != AcaoAtivoJornada.DEVOLVER:
            raise ValidationError("Este ativo nao possui devolucao pendente.")
        equipamento = Equipamento.objects.select_for_update().get(pk=ativo.equipamento_id)
        if equipamento.responsavel_id != ativo.jornada.colaborador_id:
            raise ValidationError("O equipamento nao esta mais atribuido a este colaborador. Sincronize a jornada.")
        movimento = MovimentacaoEquipamento.objects.create(
            equipamento=equipamento,
            tipo="devolucao",
            descricao=f"Devolucao vinculada a jornada de desligamento {ativo.jornada_id}.",
            usuario_anterior=ativo.jornada.colaborador,
            realizado_por=usuario,
            chamado=ativo.jornada.chamado,
            observacoes=observacao,
        )
        aplicar_movimentacao_equipamento(equipamento, movimento)
        ativo.status = StatusAtivoJornada.CONCLUIDO
    elif acao == "revisar":
        if ativo.acao != AcaoAtivoJornada.REVISAR:
            raise ValidationError("Este ativo nao possui revisao pendente.")
        ativo.status = StatusAtivoJornada.CONCLUIDO
    else:
        raise ValidationError("Acao invalida.")

    ativo.observacao = observacao
    ativo.concluido_por = usuario
    ativo.concluido_em = timezone.now()
    ativo.save(update_fields=["status", "observacao", "concluido_por", "concluido_em", "updated_at"])
    registrar_evento(
        ativo.jornada,
        "ativo",
        f"Ativo tratado: {ativo.patrimonio_snapshot}",
        descricao=observacao,
        usuario=usuario,
        dados={"acao": acao, "status": ativo.status},
    )
    return sincronizar_jornada(ativo.jornada, usuario=usuario)


@transaction.atomic
def concluir_jornada(jornada, *, usuario):
    jornada = (
        JornadaColaborador.objects.select_for_update(of=("self",)).select_related("colaborador").get(pk=jornada.pk)
    )
    if not jornada.ativa:
        raise ValidationError("Esta jornada ja foi encerrada.")
    jornada = sincronizar_jornada(jornada, usuario=usuario)
    bloqueios = bloqueios_conclusao(jornada)
    if bloqueios:
        raise ValidationError(bloqueios)

    colaborador = jornada.colaborador
    if jornada.tipo in {TipoJornada.ADMISSAO, TipoJornada.TRANSFERENCIA}:
        campos = []
        for campo, valor in (
            ("site", jornada.site_destino),
            ("setor", jornada.setor_destino),
            ("andar_sala", jornada.andar_sala_destino),
        ):
            if valor and getattr(colaborador, campo) != valor:
                setattr(colaborador, campo, valor)
                campos.append(campo)
        if campos:
            campos.append("updated_at")
            colaborador.save(update_fields=campos)
    elif jornada.tipo == TipoJornada.DESLIGAMENTO:
        if colaborador.pk == usuario.pk:
            raise ValidationError("Voce nao pode concluir o proprio desligamento.")
        colaborador.ativo = False
        colaborador.is_active = False
        colaborador.save(update_fields=["ativo", "is_active", "updated_at"])

    if jornada.chamado_id and jornada.chamado.status not in {StatusChamado.ENCERRADO, StatusChamado.CANCELADO}:
        chamado = jornada.chamado
        chamado.status = StatusChamado.ENCERRADO
        chamado.solucao = (
            f"Jornada de {jornada.get_tipo_display().lower()} concluida com todos os controles obrigatorios."
        )
        chamado.responsavel = usuario
        chamado.save()

    jornada.status = StatusJornada.CONCLUIDA
    jornada.concluido_em = timezone.now()
    jornada.bloqueio_atual = ""
    jornada.atualizado_por = usuario
    jornada.save(update_fields=["status", "concluido_em", "bloqueio_atual", "atualizado_por", "updated_at"])
    registrar_evento(
        jornada,
        "conclusao",
        "Jornada concluida",
        descricao="Todos os controles obrigatorios foram validados.",
        usuario=usuario,
    )
    return jornada


@transaction.atomic
def cancelar_jornada(jornada, *, usuario, motivo):
    jornada = (
        JornadaColaborador.objects.select_for_update(of=("self",))
        .select_related("chamado", "colaborador")
        .get(pk=jornada.pk)
    )
    if not usuario.is_admin:
        raise ValidationError("Somente administradores podem cancelar jornadas.")
    if not jornada.ativa:
        raise ValidationError("Esta jornada já foi encerrada.")
    motivo = motivo.strip()
    if len(motivo) < 10:
        raise ValidationError("Informe um motivo de cancelamento com pelo menos 10 caracteres.")

    reservas_liberadas = 0
    if jornada.chamado_id and jornada.chamado.status not in {StatusChamado.CANCELADO, StatusChamado.ENCERRADO}:
        reservas_liberadas = excluir_chamado_administrativo(
            chamado=jornada.chamado,
            usuario=usuario,
            motivo=f"Jornada cancelada: {motivo}",
        )
    elif jornada.chamado_id and jornada.chamado.status == StatusChamado.ENCERRADO:
        raise ValidationError("O chamado vinculado já foi encerrado; conclua a jornada em vez de cancelá-la.")

    jornada.status = StatusJornada.CANCELADA
    jornada.cancelado_em = timezone.now()
    jornada.bloqueio_atual = ""
    jornada.atualizado_por = usuario
    jornada.save(update_fields=["status", "cancelado_em", "bloqueio_atual", "atualizado_por", "updated_at"])
    registrar_evento(
        jornada,
        "cancelamento",
        "Jornada cancelada",
        descricao=motivo,
        usuario=usuario,
        dados={"reservas_liberadas": reservas_liberadas, "chamado": jornada.chamado_id},
    )
    return jornada


def verificar_jornadas_atrasadas():
    hoje = timezone.localdate()
    agora = timezone.now()
    jornadas = JornadaColaborador.objects.filter(
        status__in=[StatusJornada.EM_ANDAMENTO, StatusJornada.BLOQUEADA],
        data_efetiva__lt=hoje,
    ).select_related("colaborador", "responsavel", "gestor")
    total = 0
    for jornada in jornadas:
        jornada = sincronizar_jornada(jornada)
        if not jornada.bloqueio_atual:
            continue
        if jornada.alerta_atraso_em and jornada.alerta_atraso_em >= agora - timedelta(hours=20):
            continue
        link = reverse("detalhe_jornada", kwargs={"pk": jornada.pk})
        notificar_usuarios(
            [jornada.responsavel, jornada.gestor],
            f"Jornada atrasada: {jornada.colaborador.nome_completo}",
            jornada.bloqueio_atual.splitlines()[0],
            link=link,
        )
        jornada.alerta_atraso_em = agora
        jornada.save(update_fields=["alerta_atraso_em", "updated_at"])
        total += 1
    if total:
        notificar_time_operacional(
            "Jornadas com pendencias vencidas",
            f"{total} jornada(s) exigem atencao operacional.",
            link=reverse("lista_jornadas") + "?status=bloqueada",
        )
    return total

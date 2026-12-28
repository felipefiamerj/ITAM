from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.forms import SensitiveActionConfirmationForm
from equipamentos.models import DocumentoEquipamento, TipoDocumentoEquipamento

from .forms import (
    CancelarJornadaForm,
    ConcluirJornadaForm,
    JornadaAtivoAcaoForm,
    JornadaColaboradorForm,
    JornadaTarefaForm,
    KitEquipamentoForm,
    KitEquipamentoItemFormSet,
)
from .models import (
    JornadaAtivo,
    JornadaColaborador,
    JornadaTarefa,
    KitEquipamento,
    StatusJornada,
    StatusTarefaJornada,
    TipoJornada,
)
from .services import (
    TIPOS_COM_DADOS,
    atualizar_tarefa,
    bloqueios_conclusao,
    cancelar_jornada,
    concluir_jornada,
    iniciar_jornada,
    sincronizar_jornada,
    tratar_ativo_jornada,
)


def _exigir_operacional(request):
    if request.user.is_solicitante:
        messages.error(request, "Acesso restrito ao time operacional.")
        return redirect("dashboard")
    return None


def _exigir_admin(request):
    if not request.user.is_admin:
        messages.error(request, "Acesso restrito a administradores.")
        return redirect("lista_jornadas")
    return None


def _mensagens_validacao(exc):
    if hasattr(exc, "messages"):
        return exc.messages
    return [str(exc)]


@login_required
def lista_jornadas(request):
    denied = _exigir_operacional(request)
    if denied:
        return denied

    queryset = JornadaColaborador.objects.select_related(
        "colaborador", "gestor", "responsavel", "kit", "chamado"
    ).annotate(
        total_tarefas=Count("tarefas", filter=Q(tarefas__obrigatoria=True), distinct=True),
        tarefas_concluidas=Count(
            "tarefas",
            filter=Q(
                tarefas__obrigatoria=True,
                tarefas__status__in=[StatusTarefaJornada.CONCLUIDA, StatusTarefaJornada.DISPENSADA],
            ),
            distinct=True,
        ),
    )
    q = (request.GET.get("q") or "").strip()
    tipo = (request.GET.get("tipo") or "").strip()
    status = (request.GET.get("status") or "").strip()
    responsavel = (request.GET.get("responsavel") or "").strip()
    if q:
        queryset = queryset.filter(
            Q(colaborador__matricula__icontains=q)
            | Q(colaborador__first_name__icontains=q)
            | Q(colaborador__last_name__icontains=q)
            | Q(motivo__icontains=q)
            | Q(chamado__titulo__icontains=q)
        )
    if tipo in TipoJornada.values:
        queryset = queryset.filter(tipo=tipo)
    if status in StatusJornada.values:
        queryset = queryset.filter(status=status)
    if responsavel == "meus":
        queryset = queryset.filter(responsavel=request.user)

    page_obj = Paginator(queryset.order_by("-data_efetiva", "-created_at"), 20).get_page(request.GET.get("page"))
    totais = JornadaColaborador.objects.aggregate(
        ativas=Count("id", filter=Q(status__in=[StatusJornada.EM_ANDAMENTO, StatusJornada.BLOQUEADA])),
        bloqueadas=Count("id", filter=Q(status=StatusJornada.BLOQUEADA)),
        admissoes=Count(
            "id", filter=Q(tipo=TipoJornada.ADMISSAO, status__in=[StatusJornada.EM_ANDAMENTO, StatusJornada.BLOQUEADA])
        ),
        desligamentos=Count(
            "id",
            filter=Q(tipo=TipoJornada.DESLIGAMENTO, status__in=[StatusJornada.EM_ANDAMENTO, StatusJornada.BLOQUEADA]),
        ),
        concluidas=Count("id", filter=Q(status=StatusJornada.CONCLUIDA)),
        historico=Count("id"),
    )
    por_tipo = {
        item["tipo"]: item["total"] for item in JornadaColaborador.objects.values("tipo").annotate(total=Count("id"))
    }
    chart_data = {
        "labels": ["Admissoes", "Transferencias", "Desligamentos"],
        "values": [
            por_tipo.get(TipoJornada.ADMISSAO, 0),
            por_tipo.get(TipoJornada.TRANSFERENCIA, 0),
            por_tipo.get(TipoJornada.DESLIGAMENTO, 0),
        ],
    }
    query = request.GET.copy()
    query.pop("page", None)
    return render(
        request,
        "jornadas/lista.html",
        {
            "page_obj": page_obj,
            "totais": totais,
            "q": q,
            "tipo": tipo,
            "status": status,
            "responsavel": responsavel,
            "tipo_choices": TipoJornada.choices,
            "status_choices": StatusJornada.choices,
            "query_string": query.urlencode(),
            "chart_data": chart_data,
        },
    )


@login_required
def criar_jornada(request):
    denied = _exigir_admin(request)
    if denied:
        return denied
    form = JornadaColaboradorForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        jornada = form.save(commit=False)
        jornada.gestor = jornada.gestor or jornada.colaborador.gestor
        jornada.criado_por = request.user
        jornada.atualizado_por = request.user
        jornada.save()
        try:
            iniciar_jornada(jornada, usuario=request.user)
        except ValidationError as exc:
            for mensagem in _mensagens_validacao(exc):
                messages.error(request, mensagem)
            return redirect("detalhe_jornada", pk=jornada.pk)
        messages.success(request, "Jornada iniciada com chamado, tarefas e controles vinculados.")
        return redirect("detalhe_jornada", pk=jornada.pk)
    return render(request, "jornadas/form.html", {"form": form})


@login_required
def detalhe_jornada(request, pk):
    denied = _exigir_operacional(request)
    if denied:
        return denied
    jornada = get_object_or_404(
        JornadaColaborador.objects.select_related(
            "colaborador", "colaborador__gestor", "gestor", "responsavel", "kit", "chamado"
        ),
        pk=pk,
    )
    if jornada.ativa:
        jornada = sincronizar_jornada(jornada, usuario=request.user)
    tarefas = jornada.tarefas.select_related("responsavel", "concluida_por").all()
    ativos = list(jornada.ativos.select_related("equipamento", "concluido_por").all())
    certificados = set(
        DocumentoEquipamento.objects.filter(
            equipamento_id__in=[ativo.equipamento_id for ativo in ativos],
            tipo=TipoDocumentoEquipamento.CERTIFICADO_LIMPEZA_DADOS,
            created_at__gte=jornada.created_at,
        ).values_list("equipamento_id", flat=True)
    )
    for ativo in ativos:
        ativo.exige_certificado = ativo.equipamento.tipo in TIPOS_COM_DADOS
        ativo.tem_certificado = ativo.equipamento_id in certificados
    eventos = jornada.eventos.select_related("realizado_por").all()[:50]
    bloqueios = bloqueios_conclusao(jornada) if jornada.ativa else []
    if jornada.ativa and jornada.tipo == TipoJornada.DESLIGAMENTO and jornada.colaborador_id == request.user.pk:
        bloqueios.append("Você não pode concluir o próprio desligamento.")
    return render(
        request,
        "jornadas/detalhe.html",
        {
            "jornada": jornada,
            "tarefas": tarefas,
            "ativos": ativos,
            "eventos": eventos,
            "bloqueios": bloqueios,
        },
    )


@require_POST
@login_required
def atualizar_tarefa_view(request, pk, tarefa_id):
    denied = _exigir_operacional(request)
    if denied:
        return denied
    jornada = get_object_or_404(JornadaColaborador, pk=pk)
    tarefa = get_object_or_404(JornadaTarefa, pk=tarefa_id, jornada=jornada)
    form = JornadaTarefaForm(request.POST, instance=tarefa)
    if form.is_valid():
        try:
            atualizar_tarefa(
                tarefa,
                status=form.cleaned_data["status"],
                evidencia=form.cleaned_data["evidencia"],
                usuario=request.user,
            )
        except ValidationError as exc:
            for mensagem in _mensagens_validacao(exc):
                messages.error(request, mensagem)
        else:
            messages.success(request, f"Tarefa atualizada: {tarefa.titulo}.")
    else:
        for erros in form.errors.values():
            for erro in erros:
                messages.error(request, erro)
    return redirect(f"{reverse('detalhe_jornada', kwargs={'pk': jornada.pk})}#tarefas")


@require_POST
@login_required
def tratar_ativo_view(request, pk, ativo_id):
    denied = _exigir_operacional(request)
    if denied:
        return denied
    jornada = get_object_or_404(JornadaColaborador, pk=pk)
    ativo = get_object_or_404(JornadaAtivo, pk=ativo_id, jornada=jornada)
    form = JornadaAtivoAcaoForm(request.POST)
    if form.is_valid():
        try:
            tratar_ativo_jornada(
                ativo,
                acao=form.cleaned_data["acao"],
                observacao=form.cleaned_data["observacao"],
                usuario=request.user,
            )
        except ValidationError as exc:
            for mensagem in _mensagens_validacao(exc):
                messages.error(request, mensagem)
        else:
            messages.success(request, f"Ativo {ativo.patrimonio_snapshot} atualizado na jornada.")
    else:
        messages.error(request, "Revise a acao e a observacao informadas.")
    return redirect(f"{reverse('detalhe_jornada', kwargs={'pk': jornada.pk})}#ativos")


@login_required
def concluir_jornada_view(request, pk):
    denied = _exigir_admin(request)
    if denied:
        return denied
    jornada = get_object_or_404(
        JornadaColaborador.objects.select_related("colaborador", "chamado"),
        pk=pk,
    )
    if jornada.ativa:
        jornada = sincronizar_jornada(jornada, usuario=request.user)
    bloqueios = bloqueios_conclusao(jornada) if jornada.ativa else []
    if jornada.ativa and jornada.tipo == TipoJornada.DESLIGAMENTO and jornada.colaborador_id == request.user.pk:
        bloqueios.append("Você não pode concluir o próprio desligamento.")
    confirmation_form = ConcluirJornadaForm(request.POST or None)
    security_form = SensitiveActionConfirmationForm(request.POST or None, user=request.user)
    if request.method == "POST":
        if bloqueios:
            messages.error(request, "Resolva todos os bloqueios antes de concluir a jornada.")
        elif not confirmation_form.is_valid():
            pass
        elif jornada.tipo == TipoJornada.DESLIGAMENTO and not security_form.is_valid():
            pass
        else:
            try:
                concluir_jornada(jornada, usuario=request.user)
            except ValidationError as exc:
                for mensagem in _mensagens_validacao(exc):
                    messages.error(request, mensagem)
            else:
                messages.success(request, "Jornada concluída e registrada na linha do tempo.")
                return redirect("detalhe_jornada", pk=jornada.pk)
    return render(
        request,
        "jornadas/concluir.html",
        {
            "jornada": jornada,
            "bloqueios": bloqueios,
            "confirmation_form": confirmation_form,
            "security_form": security_form,
            "exige_seguranca": jornada.tipo == TipoJornada.DESLIGAMENTO,
        },
    )


@login_required
def cancelar_jornada_view(request, pk):
    denied = _exigir_admin(request)
    if denied:
        return denied
    jornada = get_object_or_404(
        JornadaColaborador.objects.select_related("colaborador", "chamado"),
        pk=pk,
    )
    cancel_form = CancelarJornadaForm(request.POST or None)
    security_form = SensitiveActionConfirmationForm(request.POST or None, user=request.user)
    if request.method == "POST" and cancel_form.is_valid() and security_form.is_valid():
        try:
            cancelar_jornada(
                jornada,
                usuario=request.user,
                motivo=cancel_form.cleaned_data["motivo"],
            )
        except ValidationError as exc:
            for mensagem in _mensagens_validacao(exc):
                messages.error(request, mensagem)
        else:
            messages.success(request, "Jornada e chamado cancelados com registro de auditoria.")
            return redirect("detalhe_jornada", pk=jornada.pk)
    return render(
        request,
        "jornadas/cancelar.html",
        {
            "jornada": jornada,
            "cancel_form": cancel_form,
            "security_form": security_form,
        },
    )


@login_required
def lista_kits(request):
    denied = _exigir_admin(request)
    if denied:
        return denied
    kits = KitEquipamento.objects.prefetch_related("itens").annotate(total_jornadas=Count("jornadas"))
    return render(request, "jornadas/kits.html", {"kits": kits})


@login_required
def editar_kit(request, pk=None):
    denied = _exigir_admin(request)
    if denied:
        return denied
    kit = get_object_or_404(KitEquipamento, pk=pk) if pk else KitEquipamento(criado_por=request.user)
    form = KitEquipamentoForm(request.POST or None, instance=kit)
    formset = KitEquipamentoItemFormSet(request.POST or None, instance=kit, prefix="itens")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        kit = form.save()
        formset.instance = kit
        formset.save()
        messages.success(request, "Kit salvo. Novas jornadas ja podem utiliza-lo.")
        return redirect("lista_kits_jornada")
    return render(request, "jornadas/kit_form.html", {"form": form, "formset": formset, "kit": kit})

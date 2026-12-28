import json
from collections import defaultdict
from datetime import timedelta

from auditlog.models import LogEntry
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Exists, OuterRef, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_GET, require_POST

from accounts.forms import SensitiveActionConfirmationForm
from accounts.models import NivelAcesso, Usuario
from chamados.models import Chamado, EtapaFluxoChamado, PrioridadeChamado, StatusChamado
from chamados.views import painel_tecnico as painel_tecnico_view
from equipamentos.health import build_telemetry_health
from equipamentos.models import (
    AgenteMonitoramento,
    AlertaCicloVida,
    CampanhaInventarioFisico,
    DivergenciaInventario,
    DocumentoEquipamento,
    Equipamento,
    StatusEquipamento,
    StatusMonitoramento,
    TipoDocumentoEquipamento,
    TipoEquipamento,
)
from estoque.models import reservas_ativas_queryset
from estoque.views import estoque_view as estoque_workspace_view
from itam.charting import build_choice_chart
from notifications.models import Notification

from .analytics import build_dashboard_payload, dashboard_filter_options, normalize_dashboard_filters
from .backup_service import (
    BackupOperationError,
    configure_backup_task,
    get_backup_task_status,
    get_restore_status,
    list_backup_sets,
    run_backup_now,
    start_restore_point,
)
from .decision import build_decision_center
from .forms import BackupConfigurationForm, RelatorioAgendadoForm, RestoreValidationForm
from .health_service import overall_health_status, perform_system_health_checks
from .models import (
    BackupConfiguration,
    DashboardPreference,
    ExecucaoRelatorioAgendado,
    RelatorioAgendado,
    RestoreValidation,
    StatusExecucaoRelatorio,
    SystemHealthComponent,
    SystemHealthEvent,
    SystemHealthStatus,
)
from .reporting import enviar_relatorio_agendado
from .search import build_search_payload

FLUXO_CHAMADO_DASHBOARD = [
    {
        'status': StatusChamado.FILA,
        'label': 'Fila',
        'description': 'Chamados aguardando triagem ou assunção pelo time.',
    },
    {
        'status': StatusChamado.EM_ATENDIMENTO,
        'label': 'Em atendimento',
        'description': 'Chamados que já estão com um responsável definido.',
    },
    {
        'status': StatusChamado.ENCERRADO,
        'label': 'Encerrado',
        'description': 'Chamados finalizados e prontos para consulta.',
    },
]


def _chamados_fluxo_dashboard(chamados):
    contagem_por_status = {
        item['status']: item['total']
        for item in chamados.values('status').annotate(total=Count('id'))
    }
    recentes = list(
        chamados.select_related('solicitante', 'destinatario', 'responsavel').order_by('-updated_at', '-created_at')[:40]
    )

    fluxo = []
    for etapa in FLUXO_CHAMADO_DASHBOARD:
        status = etapa['status']
        fluxo.append(
            {
                'status': status,
                'label': etapa['label'],
                'description': etapa['description'],
                'count': contagem_por_status.get(status, 0),
                'items': [chamado for chamado in recentes if chamado.status == status][:5],
            }
        )

    return fluxo


def _portal_solicitante_context(request):
    chamados = Chamado.objects.filter(Q(solicitante=request.user) | Q(destinatario=request.user)).select_related(
        'equipamento',
        'solicitante',
        'destinatario',
        'responsavel',
        'aprovado_por',
    ).prefetch_related('itens_solicitados').order_by('-updated_at', '-created_at')
    chamados_abertos = chamados.exclude(status=StatusChamado.ENCERRADO)
    status_resumo = list(chamados.values('status').annotate(total=Count('id')).order_by('status'))
    equipamentos_usuario = (
        Equipamento.objects.filter(responsavel=request.user, status=StatusEquipamento.EM_USO)
        .select_related('responsavel')
        .order_by('tipo', 'id_patrimonio')
    )
    notificacoes = Notification.objects.filter(user=request.user).order_by('-created_at')

    return {
        'portal_chamados_total': chamados.count(),
        'portal_chamados_abertos': chamados_abertos.count(),
        'portal_chamados_triagem': chamados.filter(fluxo_etapa='triagem').count(),
        'portal_chamados_aguardando_aprovacao': chamados.filter(fluxo_etapa='aguardando_aprovacao').count(),
        'portal_chamados_em_andamento': chamados.filter(status=StatusChamado.EM_ATENDIMENTO).count(),
        'portal_chamados_encerrados': chamados.filter(status=StatusChamado.ENCERRADO).count(),
        'portal_chamados_pendentes_aprovacao': chamados.filter(
            fluxo_etapa='aguardando_aprovacao',
            destinatario=request.user,
        ).count(),
        'portal_equipamentos': equipamentos_usuario[:6],
        'portal_equipamentos_total': equipamentos_usuario.count(),
        'portal_notificacoes': notificacoes[:5],
        'portal_notificacoes_nao_lidas': notificacoes.filter(is_read=False).count(),
        'portal_chamados_recentes': chamados[:8],
        'dashboard_charts': {
            'equipamentos_por_status': build_choice_chart(
                status_resumo,
                StatusChamado.choices,
                'status',
            ),
        },
    }


@login_required
def dashboard_view(request):
    if request.user.is_solicitante:
        return render(request, 'dashboard/portal_solicitante.html', _portal_solicitante_context(request))

    if request.user.is_admin:
        preference = DashboardPreference.objects.filter(user=request.user).first()
        filter_source = request.GET if request.GET else (preference.filters if preference else {})
        payload = build_dashboard_payload(filter_source)
        metrics = payload['metrics']
        context = {
            'total_equipamentos': metrics['assets_total']['value'],
            'equipamentos_em_uso': metrics['assets_in_use']['value'],
            'chamados_abertos': metrics['tickets_open']['value'],
            'chamados_sla_risco': metrics['sla_risk']['value'],
            'dashboard_charts': payload['charts'],
            'dashboard_initial_payload': payload,
            'dashboard_filter_options': dashboard_filter_options(),
            'dashboard_filters': payload['filters'],
            'dashboard_preference_saved': bool(preference),
            'dashboard_preference_updated_at': preference.updated_at if preference else None,
        }
        return render(request, 'dashboard/index.html', context)
    if request.user.is_analista:
        return estoque_workspace_view(request)

    if request.user.is_tecnico:
        return painel_tecnico_view(request)

    return render(request, 'dashboard/index.html', {})


@login_required
@require_GET
def dashboard_data_view(request):
    if not request.user.is_admin:
        return JsonResponse({'detail': 'Acesso negado.'}, status=403)
    return JsonResponse(build_dashboard_payload(request.GET))


@login_required
@require_POST
def dashboard_preference_view(request):
    if not request.user.is_admin:
        return JsonResponse({'detail': 'Acesso negado.'}, status=403)
    try:
        body = json.loads(request.body or b'{}')
    except (TypeError, ValueError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Conteudo invalido.'}, status=400)

    filters = normalize_dashboard_filters(body.get('filters', {}))
    preference, _created = DashboardPreference.objects.update_or_create(
        user=request.user,
        defaults={'filters': filters},
    )
    return JsonResponse(
        {
            'saved': True,
            'filters': preference.filters,
            'updated_at': timezone.localtime(preference.updated_at).isoformat(),
        }
    )


def build_relatorios_context():
    chamados = Chamado.objects.select_related('solicitante', 'destinatario', 'responsavel', 'equipamento')
    chamados_abertos = chamados.exclude(status=StatusChamado.ENCERRADO)
    chamados_encerrados = chamados.filter(status=StatusChamado.ENCERRADO)
    equipamentos = Equipamento.objects.select_related('responsavel', 'criado_por')

    chamado_status_resumo = list(chamados.values('status').annotate(total=Count('id')).order_by('status'))
    chamado_prioridade_resumo = list(chamados_abertos.values('prioridade').annotate(total=Count('id')).order_by('prioridade'))
    equipamento_status_resumo = list(equipamentos.values('status').annotate(total=Count('id')).order_by('status'))

    tempos_fechamento = [
        (chamado.data_fechamento - chamado.created_at).total_seconds() / 3600
        for chamado in chamados_encerrados.order_by('-data_fechamento', '-updated_at')[:50]
        if chamado.data_fechamento
    ]

    tempo_medio_fechamento = round(sum(tempos_fechamento) / len(tempos_fechamento), 1) if tempos_fechamento else 0

    return {
        'relatorios': {
            'chamados_total': chamados.count(),
            'chamados_abertos': chamados_abertos.count(),
            'chamados_encerrados': chamados_encerrados.count(),
            'chamados_criticos': chamados_abertos.filter(prioridade=PrioridadeChamado.CRITICA).count(),
            'chamados_aguardando_aprovacao': chamados.filter(fluxo_etapa=EtapaFluxoChamado.AGUARDANDO_APROVACAO).count(),
            'equipamentos_total': equipamentos.count(),
            'equipamentos_em_estoque': equipamentos.filter(status=StatusEquipamento.EM_ESTOQUE).count(),
            'equipamentos_em_uso': equipamentos.filter(status=StatusEquipamento.EM_USO).count(),
            'equipamentos_em_manutencao': equipamentos.filter(status=StatusEquipamento.EM_MANUTENCAO).count(),
            'equipamentos_alerta': equipamentos.filter(score_saude__lt=70).count(),
            'reservas_ativas': reservas_ativas_queryset().count(),
            'usuarios_pendentes': Usuario.objects.filter(solicitacao_pendente=True).count(),
            'usuarios_ativos': Usuario.objects.filter(ativo=True, solicitacao_pendente=False).count(),
            'tempo_medio_fechamento': tempo_medio_fechamento,
        },
        'dashboard_charts': {
            'chamados_por_status': build_choice_chart(chamado_status_resumo, StatusChamado.choices, 'status'),
            'chamados_por_prioridade': build_choice_chart(
                chamado_prioridade_resumo,
                PrioridadeChamado.choices,
                'prioridade',
            ),
            'equipamentos_por_status': build_choice_chart(
                equipamento_status_resumo,
                StatusEquipamento.choices,
                'status',
            ),
            'chamados_abertos_por_prioridade': build_choice_chart(
                chamado_prioridade_resumo,
                PrioridadeChamado.choices,
                'prioridade',
            ),
        },
        'atividade_recente': LogEntry.objects.filter(
            content_type__app_label__in=['accounts', 'chamados', 'equipamentos', 'estoque']
        )
        .select_related('actor', 'content_type')
        .order_by('-timestamp')[:20],
        'chamados_recentes': chamados.order_by('-updated_at', '-created_at')[:10],
    }


@login_required
def relatorios_view(request):
    if not request.user.is_operacional:
        return redirect('dashboard')

    context = build_relatorios_context()
    return render(request, 'dashboard/relatorios.html', context)


@login_required
def relatorios_agendados_view(request):
    if not request.user.is_admin:
        messages.error(request, 'Acesso negado.')
        return redirect('relatorios')

    editing_report = None
    edit_pk = request.GET.get('editar')
    if edit_pk:
        editing_report = get_object_or_404(RelatorioAgendado, pk=edit_pk)

    form = RelatorioAgendadoForm(instance=editing_report)
    if request.method == 'POST' and request.POST.get('action') in {'create', 'save'}:
        report_id = request.POST.get('relatorio_id')
        editing_report = get_object_or_404(RelatorioAgendado, pk=report_id) if report_id else None
        form = RelatorioAgendadoForm(request.POST, instance=editing_report)
        if form.is_valid():
            relatorio = form.save(commit=False)
            relatorio.atualizado_por = request.user
            relatorio.save()
            messages.success(
                request,
                'Relatorio agendado atualizado.' if editing_report else 'Relatorio agendado criado.',
            )
            return redirect('relatorios_agendados')

    relatorios = RelatorioAgendado.objects.select_related('atualizado_por').prefetch_related('execucoes')
    relatorio_items = []
    for relatorio in relatorios:
        execucoes_relatorio = list(relatorio.execucoes.all())
        relatorio_items.append(
            {
                'obj': relatorio,
                'ultima_execucao': execucoes_relatorio[0] if execucoes_relatorio else None,
                'destinatarios': relatorio.destinatarios_lista,
            }
        )
    execucoes = list(ExecucaoRelatorioAgendado.objects.select_related('relatorio').order_by('-started_at')[:30])
    report_stats = {
        'total': len(relatorio_items),
        'ativos': sum(1 for item in relatorio_items if item['obj'].ativo),
        'falhas_recentes': sum(1 for item in execucoes if item.status == StatusExecucaoRelatorio.FALHA),
    }
    return render(
        request,
        'dashboard/relatorios_agendados.html',
        {
            'form': form,
            'editing_report': editing_report,
            'relatorio_items': relatorio_items,
            'execucoes': execucoes,
            'report_stats': report_stats,
        },
    )


def _is_configured_value(value):
    return bool(str(value or '').strip())


def _first_admin_next_step(steps):
    for step in steps:
        if not step['done']:
            return step
    return None


@login_required
def primeiros_passos_view(request):
    if not request.user.is_admin:
        messages.error(request, 'Acesso negado.')
        return redirect('dashboard')

    now = timezone.now()
    assets = Equipamento.objects.all()
    total_assets = assets.count()
    assets_with_location = assets.exclude(site='').exclude(setor='').count()
    assets_with_lifecycle = assets.filter(
        data_aquisicao__isnull=False,
        valor_aquisicao__isnull=False,
        garantia_ate__isnull=False,
    ).exclude(fornecedor='').count()
    monitored_assets = assets.filter(monitoramento_ativo=True).count()
    online_cutoff = now - timedelta(minutes=15)
    online_assets = assets.filter(last_seen_at__gte=online_cutoff).count()
    active_divergences = DivergenciaInventario.objects.filter(ativa=True).count()

    admins = Usuario.objects.filter(nivel_acesso=NivelAcesso.ADMIN, ativo=True, solicitacao_pendente=False)
    admin_count = admins.count()
    admins_without_2fa = admins.filter(two_factor_enabled=False).count()

    backup_configuration = BackupConfiguration.load()
    backup_sets = list_backup_sets(limit=6)
    latest_backup = next((backup for backup in backup_sets if backup.status == 'complete'), None)
    latest_restore_validation = RestoreValidation.objects.select_related('recorded_by').first()

    active_agents = AgenteMonitoramento.objects.filter(ativo=True).count()
    bound_agents = AgenteMonitoramento.objects.filter(ativo=True, equipamento_vinculado__isnull=False).count()
    unsigned_agents = AgenteMonitoramento.objects.filter(ativo=True, signature_required=False).count()
    outdated_agents = sum(1 for agent in AgenteMonitoramento.objects.filter(ativo=True) if agent.atualizacao_pendente)

    reports_total = RelatorioAgendado.objects.count()
    active_reports = RelatorioAgendado.objects.filter(ativo=True).count()
    email_ready = all(
        [
            _is_configured_value(getattr(settings, 'EMAIL_HOST', '')),
            _is_configured_value(getattr(settings, 'EMAIL_HOST_USER', '')),
            _is_configured_value(getattr(settings, 'EMAIL_HOST_PASSWORD', '')),
        ]
    )

    campaigns_total = CampanhaInventarioFisico.objects.count()
    active_campaigns = CampanhaInventarioFisico.objects.filter(status='em_andamento').count()
    qr_ready = _is_configured_value(getattr(settings, 'ITAM_QR_BASE_URL', ''))
    system_components_ready = SystemHealthComponent.objects.exists()
    critical_components = SystemHealthComponent.objects.filter(status=SystemHealthStatus.CRITICAL).count()
    documents_total = DocumentoEquipamento.objects.count()

    location_percent = round((assets_with_location / total_assets) * 100) if total_assets else 0
    lifecycle_percent = round((assets_with_lifecycle / total_assets) * 100) if total_assets else 0
    agent_binding_percent = round((bound_agents / active_agents) * 100) if active_agents else 0

    steps = [
        {
            'icon': 'fa-shield-halved',
            'title': 'Acesso e 2FA',
            'done': admin_count > 0 and admins_without_2fa == 0,
            'summary': 'Administradores protegidos antes de restaurar backup ou executar acoes criticas.',
            'metric': f'{admin_count} admin(s)',
            'detail': 'Todos com 2FA ativo' if admins_without_2fa == 0 else f'{admins_without_2fa} admin(s) sem 2FA',
            'url': reverse('lista_usuarios'),
            'action': 'Revisar usuarios',
        },
        {
            'icon': 'fa-sitemap',
            'title': 'Estrutura operacional',
            'done': total_assets > 0 and location_percent >= 80,
            'summary': 'Patrimonios com site, setor e local para busca, inventario fisico e auditoria.',
            'metric': f'{location_percent}% localizados',
            'detail': f'{assets_with_location} de {total_assets} ativo(s)',
            'url': reverse('equipamentos'),
            'action': 'Abrir equipamentos',
        },
        {
            'icon': 'fa-calendar-check',
            'title': 'Ciclo de vida',
            'done': total_assets > 0 and lifecycle_percent >= 80,
            'summary': 'Compra, valor, fornecedor e garantia alimentados para prever troca e custo.',
            'metric': f'{lifecycle_percent}% completos',
            'detail': f'{documents_total} documento(s) anexado(s)',
            'url': reverse('lifecycle_dashboard'),
            'action': 'Ver ciclo de vida',
        },
        {
            'icon': 'fa-laptop-code',
            'title': 'Agente Windows',
            'done': active_agents > 0 and unsigned_agents == 0 and active_divergences == 0,
            'summary': 'Telemetria vinculada por token, divergencias claras e versao do agente controlada.',
            'metric': f'{online_assets} online',
            'detail': f'{active_divergences} divergencia(s), {outdated_agents} atualizacao(oes) pendente(s)',
            'url': reverse('asset_health'),
            'action': 'Ver saude dos ativos',
        },
        {
            'icon': 'fa-database',
            'title': 'Backup e restauracao',
            'done': bool(latest_backup) and bool(latest_restore_validation),
            'summary': 'Retencao, horarios, ponto restauravel e ultimo teste de restauracao registrados.',
            'metric': f'{backup_configuration.retention_days} dia(s)',
            'detail': (
                f'Ultimo backup em {timezone.localtime(latest_backup.created_at).strftime("%d/%m/%Y %H:%M")}'
                if latest_backup
                else 'Nenhum backup completo encontrado'
            ),
            'url': reverse('backup_configuration'),
            'action': 'Abrir backups',
        },
        {
            'icon': 'fa-heart-pulse',
            'title': 'Saude do sistema',
            'done': system_components_ready and critical_components == 0,
            'summary': 'PostgreSQL, Redis, Celery, disco e backup acompanhados em uma tela propria.',
            'metric': 'Sem criticos' if critical_components == 0 else f'{critical_components} critico(s)',
            'detail': 'Monitoramento registrado' if system_components_ready else 'Execute a primeira verificacao',
            'url': reverse('system_health'),
            'action': 'Ver sistema',
        },
        {
            'icon': 'fa-envelope-open-text',
            'title': 'Relatorios automaticos',
            'done': email_ready and active_reports > 0,
            'summary': 'Resumos semanais ou mensais enviados por email e registrados no historico.',
            'metric': f'{active_reports} ativo(s)',
            'detail': 'Email configurado' if email_ready else 'Configurar SMTP',
            'url': reverse('relatorios_agendados'),
            'action': 'Configurar relatorios',
        },
        {
            'icon': 'fa-qrcode',
            'title': 'QR e inventario fisico',
            'done': qr_ready and campaigns_total > 0,
            'summary': 'Campanhas por site ou setor para achar ausentes, desconhecidos e local divergente.',
            'metric': f'{campaigns_total} campanha(s)',
            'detail': f'{active_campaigns} em andamento',
            'url': reverse('campanhas_inventario_fisico'),
            'action': 'Abrir campanhas',
        },
    ]

    completed_steps = sum(1 for step in steps if step['done'])
    readiness_percent = round((completed_steps / len(steps)) * 100)
    next_step = _first_admin_next_step(steps)

    context = {
        'steps': steps,
        'completed_steps': completed_steps,
        'readiness_percent': readiness_percent,
        'next_step': next_step,
        'total_steps': len(steps),
        'summary_cards': [
            {'label': 'Ativos cadastrados', 'value': total_assets, 'icon': 'fa-boxes-stacked'},
            {'label': 'Ativos monitorados', 'value': monitored_assets, 'icon': 'fa-satellite-dish'},
            {'label': 'Agentes vinculados', 'value': f'{agent_binding_percent}%', 'icon': 'fa-link'},
            {'label': 'Relatorios ativos', 'value': active_reports, 'icon': 'fa-paper-plane'},
        ],
        'reports_total': reports_total,
    }
    return render(request, 'dashboard/primeiros_passos.html', context)


@login_required
def decision_center_view(request):
    if not request.user.is_operacional:
        messages.error(request, 'Acesso negado.')
        return redirect('dashboard')
    return render(request, 'dashboard/decision_center.html', build_decision_center())


@login_required
def executar_relatorio_agendado_view(request, pk):
    if not request.user.is_admin:
        messages.error(request, 'Acesso negado.')
        return redirect('relatorios')
    if request.method != 'POST':
        return redirect('relatorios_agendados')

    relatorio = get_object_or_404(RelatorioAgendado, pk=pk)
    execucao = enviar_relatorio_agendado(relatorio)
    if execucao.status == StatusExecucaoRelatorio.SUCESSO:
        messages.success(request, 'Relatorio enviado e registrado.')
    else:
        messages.error(request, f'Falha ao enviar relatorio: {execucao.erro}')
    return redirect('relatorios_agendados')


@login_required
def alternar_relatorio_agendado_view(request, pk):
    if not request.user.is_admin:
        messages.error(request, 'Acesso negado.')
        return redirect('relatorios')
    if request.method != 'POST':
        return redirect('relatorios_agendados')

    relatorio = get_object_or_404(RelatorioAgendado, pk=pk)
    relatorio.ativo = not relatorio.ativo
    relatorio.atualizado_por = request.user
    relatorio.save(update_fields=['ativo', 'atualizado_por', 'updated_at'])
    messages.success(request, 'Agendamento atualizado.')
    return redirect('relatorios_agendados')


def _backup_chart(backup_sets):
    daily = defaultdict(lambda: {'count': 0, 'bytes': 0})
    for backup_set in backup_sets:
        local_date = timezone.localtime(backup_set.created_at).date()
        daily[local_date]['count'] += 1
        daily[local_date]['bytes'] += backup_set.total_bytes

    dates = sorted(daily)
    return {
        'labels': [item.strftime('%d/%m') for item in dates],
        'counts': [daily[item]['count'] for item in dates],
        'sizes_mb': [round(daily[item]['bytes'] / (1024 * 1024), 2) for item in dates],
    }


@login_required
def backup_configuration_view(request):
    if not request.user.is_admin:
        messages.error(request, 'Acesso negado.')
        return redirect('dashboard')

    configuration = BackupConfiguration.load()
    form = BackupConfigurationForm(request.POST or None, instance=configuration)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'run_now':
            requested_at = timezone.now()
            try:
                run_backup_now()
            except BackupOperationError as exc:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse({'started': False, 'error': str(exc)}, status=500)
                messages.error(request, f'Nao foi possivel iniciar o backup: {exc}')
            else:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse({'started': True, 'requested_at': requested_at.isoformat()})
                messages.success(request, 'Backup iniciado. O historico sera atualizado quando ele terminar.')
            return redirect('backup_configuration')

        if action == 'restore':
            if request.POST.get('confirmation') != 'RESTAURAR':
                return JsonResponse({'started': False, 'error': 'Confirmacao invalida.'}, status=400)
            security_form = SensitiveActionConfirmationForm(request.POST, user=request.user)
            if not security_form.is_valid():
                errors = security_form.non_field_errors()
                if not errors:
                    errors = [message for field_errors in security_form.errors.values() for message in field_errors]
                error = str(errors[0]) if errors else 'Confirmacao de seguranca invalida.'
                return JsonResponse({'started': False, 'error': error}, status=403)
            try:
                operation_id = start_restore_point(
                    request.POST.get('manifest', ''),
                    retention_days=configuration.retention_days,
                    schedule_times=configuration.schedule_times,
                    initiated_by=request.user.matricula,
                )
            except BackupOperationError as exc:
                return JsonResponse({'started': False, 'error': str(exc)}, status=400)
            return JsonResponse(
                {
                    'started': True,
                    'operation_id': str(operation_id),
                    'status_url': reverse('restore_status', kwargs={'operation_id': operation_id}),
                }
            )

        if form.is_valid():
            try:
                configure_backup_task(
                    form.cleaned_data['retention_days'],
                    form.cleaned_data['schedule_times'],
                )
            except BackupOperationError as exc:
                form.add_error(None, f'Nao foi possivel atualizar o agendamento: {exc}')
            else:
                configuration = form.save(commit=False)
                configuration.updated_by = request.user
                configuration.save()
                messages.success(request, 'Configuracao de backup atualizada.')
                return redirect('backup_configuration')

    backup_sets = list_backup_sets(limit=None)
    total_size = sum(item.total_bytes for item in backup_sets)
    return render(
        request,
        'dashboard/backups.html',
        {
            'form': form,
            'configuration': configuration,
            'task_status': get_backup_task_status(),
            'backup_sets': backup_sets[:30],
            'backup_count': len(backup_sets),
            'restore_point_count': sum(item.restorable for item in backup_sets),
            'backup_total_size_mb': round(total_size / (1024 * 1024), 1),
            'backup_chart': _backup_chart(backup_sets),
        },
    )


@login_required
def backup_status_view(request):
    if not request.user.is_admin:
        return JsonResponse({'detail': 'Acesso negado.'}, status=403)

    requested_at = parse_datetime(request.GET.get('requested_at', ''))
    if requested_at is None:
        return JsonResponse({'detail': 'Data da solicitacao invalida.'}, status=400)
    if timezone.is_naive(requested_at):
        requested_at = timezone.make_aware(requested_at, timezone.get_current_timezone())

    task_status = get_backup_task_status()
    completed_backups = [item for item in list_backup_sets(limit=5) if item.status == 'complete']
    latest_backup = completed_backups[0] if completed_backups else None
    complete = bool(latest_backup and latest_backup.created_at >= requested_at)
    running = task_status.state == 'Running' or task_status.last_result in (267009, 0x41301)
    failed = bool(
        not complete
        and not running
        and task_status.last_run
        and task_status.last_run >= requested_at
        and task_status.last_result not in (None, 0)
    )

    return JsonResponse(
        {
            'complete': complete,
            'running': running,
            'failed': failed,
            'task_state': task_status.state,
            'status_label': task_status.last_result_label,
            'latest_backup_at': latest_backup.created_at.isoformat() if latest_backup else None,
            'error': task_status.error,
        }
    )


@login_required
def restore_status_view(request, operation_id):
    if not request.user.is_admin:
        return JsonResponse({'detail': 'Acesso negado.'}, status=403)
    try:
        payload = get_restore_status(operation_id)
    except BackupOperationError as exc:
        return JsonResponse({'detail': str(exc)}, status=404)
    return JsonResponse(payload)


def _format_bytes(value):
    size = float(value or 0)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if size < 1024 or unit == 'TB':
            return f'{size:.1f} {unit}' if unit != 'B' else f'{int(size)} B'
        size /= 1024
    return f'{size:.1f} TB'


def _health_component_cards(components):
    ui = {
        'database': ('fa-database', 'Dados'),
        'redis': ('fa-bolt', 'Tempo real'),
        'celery': ('fa-gears', 'Automacoes'),
        'disk': ('fa-hard-drive', 'Servidor'),
        'backup': ('fa-box-archive', 'Continuidade'),
        'restore_validation': ('fa-clock-rotate-left', 'Recuperacao'),
        'security': ('fa-shield-halved', 'Ambiente'),
    }
    cards = []
    for component in components:
        icon, category = ui.get(component.component_key, ('fa-circle-info', 'Sistema'))
        detail_lines = []
        details = component.details or {}
        if component.component_key == 'disk':
            detail_lines = [
                f'{details.get("free_percent", 0)}% livre',
                f'{_format_bytes(details.get("free_bytes"))} disponiveis',
            ]
        elif component.component_key == 'backup':
            detail_lines = [
                f'{details.get("restorable_count", 0)} ponto(s) restauravel(is)',
                f'Tarefa: {details.get("task_state") or "indisponivel"}',
            ]
        elif component.component_key == 'database':
            engine = str(details.get('engine', '')).rsplit('.', 1)[-1]
            detail_lines = [engine.upper()] if engine else []
        elif component.component_key == 'security':
            detail_lines = [str(details.get('environment', '')).title()]
            if details.get('admin_without_two_factor'):
                detail_lines.append(f'{details["admin_without_two_factor"]} administrador(es) sem 2FA')
        elif component.component_key == 'restore_validation' and details.get('backup_manifest'):
            detail_lines = [details['backup_manifest']]
        elif component.component_key == 'redis':
            detail_lines = ['Cache e canais']
        elif component.component_key == 'celery':
            detail_lines = ['Worker e tarefas periodicas']

        cards.append(
            {
                'key': component.component_key,
                'name': component.name,
                'category': category,
                'icon': icon,
                'status': component.status,
                'status_label': component.get_status_display(),
                'summary': component.summary,
                'checked_at': component.checked_at,
                'status_changed_at': component.status_changed_at,
                'details': detail_lines,
                'disk_percent': details.get('free_percent') if component.component_key == 'disk' else None,
            }
        )
    return cards


ASSET_HEALTH_TYPES = [
    TipoEquipamento.DESKTOP_AVANCADO,
    TipoEquipamento.DESKTOP_PADRAO,
    TipoEquipamento.DESKTOP_PLUS,
    TipoEquipamento.MACBOOK,
    TipoEquipamento.NOTEBOOK_AVANCADO,
    TipoEquipamento.NOTEBOOK_PADRAO,
    TipoEquipamento.ULTRABOOK,
]

SYSTEM_HEALTH_COMPONENT_KEYS = ['database', 'redis', 'celery', 'disk', 'backup']


def _agent_version(equipment):
    if equipment.last_telemetria_agente and equipment.last_telemetria_agente.versao_agente:
        return equipment.last_telemetria_agente.versao_agente
    payload = equipment.last_telemetria_payload if isinstance(equipment.last_telemetria_payload, dict) else {}
    metadata = {}
    if equipment.last_telemetria_agente and isinstance(equipment.last_telemetria_agente.metadata, dict):
        metadata = equipment.last_telemetria_agente.metadata
    for key in ('agent_version', 'agentVersion', 'version', 'versao_agente'):
        value = payload.get(key) or metadata.get(key)
        if value:
            return str(value)
    return ''


def _metric_by_key(health, key):
    for metric in health['metrics']:
        if metric['key'] == key:
            return metric
    return None


def _asset_priority_item(kind, severity, title, description, action_label, url, icon, equipment=None, count=None):
    return {
        'kind': kind,
        'severity': severity,
        'title': title,
        'description': description,
        'action_label': action_label,
        'url': url,
        'icon': icon,
        'equipment': equipment,
        'count': count,
    }


def _document_gap_queryset():
    invoice = DocumentoEquipamento.objects.filter(
        equipamento_id=OuterRef('pk'),
        tipo=TipoDocumentoEquipamento.NOTA_FISCAL,
    )
    return (
        Equipamento.objects.exclude(status=StatusEquipamento.DESCARTADO)
        .select_related('responsavel')
        .annotate(has_invoice=Exists(invoice))
        .filter(
            Q(has_invoice=False)
            | Q(data_aquisicao__isnull=True)
            | Q(valor_aquisicao__isnull=True)
            | Q(fornecedor='')
            | Q(garantia_ate__isnull=True)
        )
    )


def _asset_operational_priorities(assets_qs, active_divergences, assets):
    priorities = []
    offline_assets = [asset for asset in assets if asset['heartbeat_status'] == SystemHealthStatus.CRITICAL]
    warning_assets = [
        asset
        for asset in assets
        if asset['health']['status'] in {SystemHealthStatus.WARNING, SystemHealthStatus.CRITICAL}
        and asset not in offline_assets
    ]
    lifecycle_alerts = list(
        AlertaCicloVida.objects
        .filter(ativo=True, equipamento__tipo__in=ASSET_HEALTH_TYPES)
        .select_related('equipamento')
        .order_by('severidade', '-atualizado_em')[:6]
    )
    document_gaps = list(_document_gap_queryset().filter(tipo__in=ASSET_HEALTH_TYPES).order_by('id_patrimonio')[:6])

    for asset in offline_assets[:4]:
        equipment = asset['equipment']
        last_seen = equipment.last_seen_at
        if last_seen:
            when = timezone.localtime(last_seen).strftime('%d/%m/%Y %H:%M')
            description = f'Ultimo sinal recebido em {when}. Verifique se o agente esta rodando e se o notebook esta ligado.'
        else:
            description = 'Este ativo nunca enviou heartbeat. Instale ou revise o agente Windows vinculado ao patrimonio.'
        priorities.append(
            _asset_priority_item(
                'heartbeat',
                'critical',
                f'{equipment.id_patrimonio} sem heartbeat',
                description,
                'Abrir diagnostico',
                reverse('detalhe_equipamento', args=[equipment.id_patrimonio]) + '#inventory-title',
                'fa-heart-pulse',
                equipment=equipment,
            )
        )

    if active_divergences.exists():
        first = active_divergences.select_related('equipamento').order_by('-ultima_verificacao_em').first()
        priorities.append(
            _asset_priority_item(
                'divergence',
                'warning',
                f'{active_divergences.count()} divergencia(s) de inventario',
                (
                    f'Exemplo: {first.equipamento.id_patrimonio} esta com '
                    f'{first.get_campo_display()} diferente entre cadastro e agente.'
                ),
                'Ver divergencias',
                '#asset-divergences',
                'fa-code-compare',
                equipment=first.equipamento,
                count=active_divergences.count(),
            )
        )

    for alert in lifecycle_alerts[:3]:
        priorities.append(
            _asset_priority_item(
                'lifecycle',
                alert.severidade,
                alert.titulo,
                alert.descricao,
                'Abrir ciclo de vida',
                reverse('detalhe_equipamento', args=[alert.equipamento.id_patrimonio]) + '#lifecycle-title',
                'fa-clock-rotate-left',
                equipment=alert.equipamento,
            )
        )

    for equipment in document_gaps[:3]:
        gaps = []
        if not getattr(equipment, 'has_invoice', False):
            gaps.append('nota fiscal')
        if not equipment.data_aquisicao:
            gaps.append('data de compra')
        if equipment.valor_aquisicao is None:
            gaps.append('valor')
        if not equipment.fornecedor:
            gaps.append('fornecedor')
        if not equipment.garantia_ate:
            gaps.append('garantia')
        priorities.append(
            _asset_priority_item(
                'documents',
                'warning',
                f'{equipment.id_patrimonio} com cadastro incompleto',
                f'Falta preencher: {", ".join(gaps[:4])}. Isso reduz a confianca do ciclo de vida.',
                'Completar cadastro',
                reverse('editar_equipamento', args=[equipment.id_patrimonio]),
                'fa-file-circle-exclamation',
                equipment=equipment,
            )
        )

    for asset in warning_assets[:3]:
        equipment = asset['equipment']
        priorities.append(
            _asset_priority_item(
                'telemetry',
                asset['health']['status'],
                f'{equipment.id_patrimonio} com saude em atencao',
                asset['health']['summary'],
                'Abrir seguranca',
                reverse('detalhe_endpoint', args=[equipment.id_patrimonio]),
                'fa-gauge-high',
                equipment=equipment,
            )
        )

    seen = set()
    deduped = []
    for item in priorities:
        key = (item['kind'], item['equipment'].pk if item['equipment'] else item['title'])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped[:8]


def _asset_readiness_summary(assets_qs, monitored_qs, active_divergences):
    today = timezone.localdate()
    warranty_limit = today + timedelta(days=60)
    document_gap_count = _document_gap_queryset().filter(tipo__in=ASSET_HEALTH_TYPES).count()
    lifecycle_alert_count = AlertaCicloVida.objects.filter(ativo=True, equipamento__tipo__in=ASSET_HEALTH_TYPES).count()
    warranties_due = assets_qs.filter(garantia_ate__gte=today, garantia_ate__lte=warranty_limit).count()
    no_agent = assets_qs.filter(monitoramento_ativo=False).count()
    return [
        {
            'label': 'Heartbeat',
            'value': monitored_qs.count(),
            'total': assets_qs.count(),
            'status': 'healthy' if no_agent == 0 else 'warning',
            'hint': f'{no_agent} ativo(s) sem monitoramento ativo.',
            'icon': 'fa-signal',
        },
        {
            'label': 'Divergencias',
            'value': active_divergences.count(),
            'total': None,
            'status': 'healthy' if active_divergences.count() == 0 else 'warning',
            'hint': 'Campos detectados pelo agente diferentes do cadastro.',
            'icon': 'fa-code-compare',
        },
        {
            'label': 'Ciclo de vida',
            'value': lifecycle_alert_count,
            'total': None,
            'status': 'healthy' if lifecycle_alert_count == 0 else 'critical',
            'hint': f'{warranties_due} garantia(s) vencendo em ate 60 dias.',
            'icon': 'fa-arrows-rotate',
        },
        {
            'label': 'Documentos',
            'value': document_gap_count,
            'total': None,
            'status': 'healthy' if document_gap_count == 0 else 'warning',
            'hint': 'Nota fiscal, fornecedor, valor, compra e garantia.',
            'icon': 'fa-folder-open',
        },
    ]


def _asset_health_context():
    stale_minutes = getattr(settings, 'ITAM_HEARTBEAT_STALE_MINUTES', 10)
    cutoff = timezone.now() - timedelta(minutes=stale_minutes)
    active_divergences = DivergenciaInventario.objects.filter(ativa=True, equipamento__tipo__in=ASSET_HEALTH_TYPES)
    divergence_count = active_divergences.count()
    divergence_counts = {
        item['equipamento_id']: item['total']
        for item in active_divergences.values('equipamento_id').annotate(total=Count('id'))
    }
    assets_qs = Equipamento.objects.filter(tipo__in=ASSET_HEALTH_TYPES)
    monitored_qs = assets_qs.filter(monitoramento_ativo=True)
    monitored = list(
        monitored_qs
        .select_related('last_telemetria_agente')
        .order_by('-last_seen_at', 'id_patrimonio')[:50]
    )
    assets = []
    for equipment in monitored:
        if equipment.last_seen_at is None:
            heartbeat_status = SystemHealthStatus.CRITICAL
            heartbeat_label = 'Nunca recebido'
        elif equipment.last_seen_at < cutoff or equipment.monitoramento_status == StatusMonitoramento.OFFLINE:
            heartbeat_status = SystemHealthStatus.CRITICAL
            heartbeat_label = 'Sem sinal'
        elif equipment.monitoramento_status == StatusMonitoramento.ALERTA:
            heartbeat_status = SystemHealthStatus.WARNING
            heartbeat_label = 'Alerta'
        elif equipment.monitoramento_status == StatusMonitoramento.ONLINE:
            heartbeat_status = SystemHealthStatus.HEALTHY
            heartbeat_label = 'Online'
        else:
            heartbeat_status = SystemHealthStatus.UNKNOWN
            heartbeat_label = 'Sem status'
        health = build_telemetry_health(
            equipment,
            divergence_count=divergence_counts.get(equipment.pk, 0),
        )
        assets.append(
            {
                'equipment': equipment,
                'heartbeat_status': heartbeat_status,
                'heartbeat_label': heartbeat_label,
                'health': health,
                'cpu': _metric_by_key(health, 'cpu'),
                'memory': _metric_by_key(health, 'memory'),
                'disk': _metric_by_key(health, 'disk'),
                'battery': _metric_by_key(health, 'battery'),
                'agent_version': _agent_version(equipment),
                'agent_update_pending': bool(
                    equipment.last_telemetria_agente and equipment.last_telemetria_agente.atualizacao_pendente
                ),
                'agent_signature_required': bool(
                    equipment.last_telemetria_agente and equipment.last_telemetria_agente.signature_required
                ),
            }
        )

    divergences = list(
        active_divergences
        .select_related('equipamento')
        .order_by('-ultima_verificacao_em')[:50]
    )
    health_counts = defaultdict(int)
    for asset in assets:
        health_counts[asset['health']['status']] += 1
    priorities = _asset_operational_priorities(assets_qs, active_divergences, assets)
    readiness = _asset_readiness_summary(assets_qs, monitored_qs, active_divergences)
    return {
        'assets': assets,
        'total_count': assets_qs.count(),
        'monitored_count': monitored_qs.count(),
        'online_count': sum(asset['heartbeat_status'] == SystemHealthStatus.HEALTHY for asset in assets),
        'offline_count': sum(asset['heartbeat_status'] == SystemHealthStatus.CRITICAL for asset in assets),
        'divergences': divergences,
        'divergence_count': divergence_count,
        'healthy_count': health_counts[SystemHealthStatus.HEALTHY],
        'warning_count': health_counts[SystemHealthStatus.WARNING],
        'critical_count': health_counts[SystemHealthStatus.CRITICAL],
        'unknown_count': health_counts[SystemHealthStatus.UNKNOWN],
        'stale_minutes': stale_minutes,
        'priorities': priorities,
        'readiness': readiness,
    }


def _health_chart(events):
    today = timezone.localdate()
    dates = [today - timedelta(days=offset) for offset in range(13, -1, -1)]
    daily = {date: {'issues': 0, 'recoveries': 0} for date in dates}
    for event in events:
        local_date = timezone.localtime(event.occurred_at).date()
        if local_date not in daily:
            continue
        if event.status == SystemHealthStatus.HEALTHY and event.previous_status in {
            SystemHealthStatus.WARNING,
            SystemHealthStatus.CRITICAL,
        }:
            daily[local_date]['recoveries'] += 1
        elif event.status in {SystemHealthStatus.WARNING, SystemHealthStatus.CRITICAL}:
            daily[local_date]['issues'] += 1
    return {
        'labels': [date.strftime('%d/%m') for date in dates],
        'issues': [daily[date]['issues'] for date in dates],
        'recoveries': [daily[date]['recoveries'] for date in dates],
    }


@login_required
def system_health_view(request):
    if not request.user.is_admin:
        messages.error(request, 'Acesso negado.')
        return redirect('dashboard')

    backup_sets = [backup for backup in list_backup_sets(limit=30) if backup.restorable]
    restore_form = RestoreValidationForm(
        backup_sets=backup_sets,
        initial={'tested_at': timezone.localtime().strftime('%Y-%m-%dT%H:%M')},
    )
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'check_now':
            perform_system_health_checks(source='manual')
            messages.success(request, 'Diagnostico do sistema atualizado.')
            return redirect('system_health')
        if action == 'record_restore_test':
            restore_form = RestoreValidationForm(request.POST, backup_sets=backup_sets)
            if restore_form.is_valid():
                validation = restore_form.save(commit=False)
                validation.recorded_by = request.user
                validation.save()
                perform_system_health_checks(source='manual')
                messages.success(request, 'Validacao de restauracao registrada.')
                return redirect('system_health')

    components = list(SystemHealthComponent.objects.filter(component_key__in=SYSTEM_HEALTH_COMPONENT_KEYS))
    newest_check = max((component.checked_at for component in components), default=None)
    if newest_check is None or newest_check < timezone.now() - timedelta(minutes=10):
        components = [
            component
            for component in perform_system_health_checks(source='manual')
            if component.component_key in SYSTEM_HEALTH_COMPONENT_KEYS
        ]
    events = list(
        SystemHealthEvent.objects
        .filter(component_key__in=SYSTEM_HEALTH_COMPONENT_KEYS)
        .order_by('-occurred_at')[:50]
    )
    overall_status = overall_health_status(components)
    status_meta = {
        SystemHealthStatus.HEALTHY: {
            'label': 'Operação saudável',
            'tone': 'success',
            'icon': 'fa-circle-check',
        },
        SystemHealthStatus.WARNING: {
            'label': 'Atenção necessária',
            'tone': 'warning',
            'icon': 'fa-triangle-exclamation',
        },
        SystemHealthStatus.CRITICAL: {
            'label': 'Ação imediata',
            'tone': 'danger',
            'icon': 'fa-circle-exclamation',
        },
    }[overall_status]
    last_checked_at = max((component.checked_at for component in components), default=None)
    context = {
        'component_cards': _health_component_cards(components),
        'overall_status': overall_status,
        'status_meta': status_meta,
        'healthy_count': sum(component.status == SystemHealthStatus.HEALTHY for component in components),
        'warning_count': sum(component.status == SystemHealthStatus.WARNING for component in components),
        'critical_count': sum(component.status == SystemHealthStatus.CRITICAL for component in components),
        'last_checked_at': last_checked_at,
        'events': events[:20],
        'health_chart': _health_chart(events),
        'restore_validations': RestoreValidation.objects.select_related('recorded_by')[:10],
        'restore_form': restore_form,
        'has_restore_points': bool(backup_sets),
    }
    return render(request, 'dashboard/system_health.html', context)


@login_required
def asset_health_view(request):
    if not request.user.is_operacional:
        messages.error(request, 'Acesso negado.')
        return redirect('dashboard')

    telemetry = _asset_health_context()
    context = {
        'telemetry': telemetry,
        'stale_minutes': telemetry['stale_minutes'],
    }
    return render(request, 'dashboard/asset_health.html', context)


@login_required
def auditoria_api_view(request):
    if not request.user.is_operacional:
        return JsonResponse({'detail': 'Acesso negado.'}, status=403)

    entries = (
        LogEntry.objects.filter(content_type__app_label__in=['accounts', 'chamados', 'equipamentos', 'estoque'])
        .select_related('actor', 'content_type')
        .order_by('-timestamp')[:50]
    )
    return JsonResponse(
        {
            'results': [
                {
                    'object_repr': entry.object_repr,
                    'actor': entry.actor.nome_completo if entry.actor else None,
                    'action': entry.get_action_display(),
                    'content_type': entry.content_type.model,
                    'timestamp': timezone.localtime(entry.timestamp).strftime('%d/%m/%Y %H:%M'),
                }
                for entry in entries
            ]
        }
    )


@login_required
def busca_view(request):
    payload = build_search_payload(request.user, request.GET.get('q', ''))
    return render(request, 'dashboard/busca.html', payload)


@login_required
def busca_global_api(request):
    return JsonResponse(build_search_payload(request.user, request.GET.get('q', '')))

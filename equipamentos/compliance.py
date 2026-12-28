from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

from notifications.services import notificar_admins

from .models import (
    AlertaCicloVida,
    DivergenciaInventario,
    DocumentoEquipamento,
    Equipamento,
    OrigemConformidade,
    PlanoAcaoConformidade,
    StatusEquipamento,
    StatusPlanoConformidade,
    TipoDocumentoEquipamento,
)

COMPLIANCE_CATEGORIES = (
    ('critical', 'Críticos'),
    ('lifecycle', 'Ciclo de vida'),
    ('documents', 'Cadastro e documentos'),
    ('offline', 'Ativos offline'),
    ('divergences', 'Divergências'),
    ('plans', 'Planos de ação'),
)
FINAL_PLAN_STATUSES = {
    StatusPlanoConformidade.CONCLUIDO,
    StatusPlanoConformidade.RISCO_ACEITO,
}


def assets_with_document_gaps():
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


def _document_gaps(equipment):
    gaps = []
    has_invoice = getattr(equipment, 'has_invoice', None)
    if has_invoice is None:
        has_invoice = equipment.documentos.filter(tipo=TipoDocumentoEquipamento.NOTA_FISCAL).exists()
    if not has_invoice:
        gaps.append('nota fiscal')
    if not equipment.data_aquisicao:
        gaps.append('data de aquisição')
    if equipment.valor_aquisicao is None:
        gaps.append('valor de aquisição')
    if not equipment.fornecedor:
        gaps.append('fornecedor')
    if not equipment.garantia_ate:
        gaps.append('garantia')
    return gaps


def compliance_summary():
    active_alerts = AlertaCicloVida.objects.filter(ativo=True)
    open_plans = PlanoAcaoConformidade.objects.exclude(status__in=FINAL_PLAN_STATUSES)
    return {
        'critical': active_alerts.filter(severidade='critical').count(),
        'warning': active_alerts.filter(severidade='warning').count(),
        'documents': assets_with_document_gaps().count(),
        'offline': Equipamento.objects.filter(monitoramento_ativo=True, monitoramento_status='offline').count(),
        'divergences': DivergenciaInventario.objects.filter(ativa=True).count(),
        'open_plans': open_plans.count(),
        'overdue_plans': open_plans.filter(prazo__lt=timezone.localdate()).count(),
    }


def _search_assets(queryset, query, prefix=''):
    if not query:
        return queryset
    return queryset.filter(
        Q(**{f'{prefix}id_patrimonio__icontains': query})
        | Q(**{f'{prefix}marca__icontains': query})
        | Q(**{f'{prefix}modelo__icontains': query})
        | Q(**{f'{prefix}responsavel__first_name__icontains': query})
        | Q(**{f'{prefix}responsavel__last_name__icontains': query})
    )


def _finding_from_lifecycle(alert):
    return {
        'equipamento': alert.equipamento,
        'origem': OrigemConformidade.CICLO_VIDA,
        'origem_label': OrigemConformidade.CICLO_VIDA.label,
        'controle': alert.tipo,
        'titulo': alert.titulo,
        'descricao': alert.descricao,
        'severidade': alert.severidade,
        'detectado_em': alert.detectado_em,
        'ativo': alert.ativo,
    }


def _finding_from_offline(equipment):
    return {
        'equipamento': equipment,
        'origem': OrigemConformidade.TELEMETRIA,
        'origem_label': OrigemConformidade.TELEMETRIA.label,
        'controle': 'offline',
        'titulo': 'Ativo sem heartbeat',
        'descricao': 'O agente de monitoramento está offline e requer diagnóstico.',
        'severidade': 'critical',
        'detectado_em': equipment.last_seen_at or equipment.updated_at,
        'ativo': True,
    }


def _finding_from_divergence(divergence):
    return {
        'equipamento': divergence.equipamento,
        'origem': OrigemConformidade.INVENTARIO,
        'origem_label': OrigemConformidade.INVENTARIO.label,
        'controle': f'divergencia_{divergence.campo}',
        'titulo': f'Divergência de {divergence.get_campo_display().lower()}',
        'descricao': f'Cadastro: {divergence.valor_cadastrado}. Detectado: {divergence.valor_detectado}.',
        'severidade': 'warning',
        'detectado_em': divergence.detectada_em,
        'ativo': divergence.ativa,
    }


def _finding_from_documents(equipment):
    gaps = _document_gaps(equipment)
    return {
        'equipamento': equipment,
        'origem': OrigemConformidade.DOCUMENTOS,
        'origem_label': OrigemConformidade.DOCUMENTOS.label,
        'controle': 'dossie_aquisicao',
        'titulo': 'Dossiê de aquisição incompleto',
        'descricao': f'Pendências: {", ".join(gaps)}.',
        'severidade': 'warning',
        'detectado_em': equipment.created_at,
        'ativo': bool(gaps),
    }


def _finding_from_plan(plan):
    active = compliance_finding_for(plan.equipamento, plan.origem, plan.controle) is not None
    return {
        'equipamento': plan.equipamento,
        'origem': plan.origem,
        'origem_label': plan.get_origem_display(),
        'controle': plan.controle,
        'titulo': plan.titulo,
        'descricao': plan.acao,
        'severidade': plan.severidade,
        'detectado_em': plan.detectado_em,
        'ativo': active,
        'plano': plan,
    }


def _findings_queryset(category, query, status=''):
    if category in {'critical', 'lifecycle'}:
        queryset = AlertaCicloVida.objects.filter(ativo=True).select_related('equipamento', 'equipamento__responsavel')
        if category == 'critical':
            queryset = queryset.filter(severidade='critical')
        queryset = _search_assets(queryset, query, prefix='equipamento__')
        return queryset.order_by('severidade', '-detectado_em'), _finding_from_lifecycle

    if category == 'offline':
        queryset = Equipamento.objects.filter(
            monitoramento_ativo=True,
            monitoramento_status='offline',
        ).select_related('responsavel')
        queryset = _search_assets(queryset, query)
        return queryset.order_by('last_seen_at', 'id_patrimonio'), _finding_from_offline

    if category == 'divergences':
        queryset = DivergenciaInventario.objects.filter(ativa=True).select_related(
            'equipamento',
            'equipamento__responsavel',
        )
        queryset = _search_assets(queryset, query, prefix='equipamento__')
        return queryset.order_by('-detectada_em'), _finding_from_divergence

    if category == 'documents':
        queryset = _search_assets(assets_with_document_gaps(), query)
        return queryset.order_by('id_patrimonio'), _finding_from_documents

    queryset = PlanoAcaoConformidade.objects.select_related('equipamento', 'equipamento__responsavel', 'responsavel')
    if status:
        queryset = queryset.filter(status=status)
    queryset = _search_assets(queryset, query, prefix='equipamento__')
    return queryset.order_by('prazo', '-updated_at'), _finding_from_plan


def compliance_findings_page(*, category='critical', query='', status='', page_number=None, per_page=20):
    valid_categories = {value for value, _label in COMPLIANCE_CATEGORIES}
    category = category if category in valid_categories else 'critical'
    queryset, adapter = _findings_queryset(category, query, status=status)
    paginator = Paginator(queryset, per_page)
    page = paginator.get_page(page_number)
    findings = [adapter(item) for item in page.object_list]

    pairs = {(item['equipamento'].pk, item['origem'], item['controle']) for item in findings if 'plano' not in item}
    plans_by_key = {
        (plan.equipamento_id, plan.origem, plan.controle): plan
        for plan in PlanoAcaoConformidade.objects.filter(
            equipamento_id__in={pair[0] for pair in pairs},
        ).select_related('responsavel')
    }
    for finding in findings:
        finding.setdefault(
            'plano',
            plans_by_key.get((finding['equipamento'].pk, finding['origem'], finding['controle'])),
        )
    page.object_list = findings
    return page, category


def compliance_finding_for(equipment, origin, control):
    if origin == OrigemConformidade.CICLO_VIDA:
        alert = equipment.alertas_ciclo_vida.filter(ativo=True, tipo=control).first()
        return _finding_from_lifecycle(alert) if alert else None
    if origin == OrigemConformidade.TELEMETRIA and control == 'offline':
        if equipment.monitoramento_ativo and equipment.monitoramento_status == 'offline':
            return _finding_from_offline(equipment)
        return None
    if origin == OrigemConformidade.INVENTARIO and control.startswith('divergencia_'):
        divergence = equipment.divergencias_inventario.filter(
            ativa=True,
            campo=control.removeprefix('divergencia_'),
        ).first()
        return _finding_from_divergence(divergence) if divergence else None
    if origin == OrigemConformidade.DOCUMENTOS and control == 'dossie_aquisicao':
        finding = _finding_from_documents(equipment)
        return finding if finding['ativo'] else None
    return None


def send_compliance_digest():
    summary = compliance_summary()
    if any(summary[key] for key in ('critical', 'offline', 'divergences', 'overdue_plans')):
        notificar_admins(
            'Resumo diário de conformidade',
            (
                f'{summary["critical"]} achado(s) crítico(s), {summary["offline"]} ativo(s) offline, '
                f'{summary["divergences"]} divergência(s) e {summary["overdue_plans"]} plano(s) vencido(s).'
            ),
            reverse('central_conformidade'),
        )
    return summary

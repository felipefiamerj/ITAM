from datetime import timedelta

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from chamados.models import Chamado, StatusChamado, StatusTermoAceite
from equipamentos.endpoint_inventory import ENDPOINT_TYPES
from equipamentos.models import (
    DivergenciaInventario,
    DocumentoEquipamento,
    Equipamento,
    StatusEquipamento,
)


def _asset_label(asset):
    return f'{asset.id_patrimonio} · {asset.tipo_display}'


def _asset_action(asset, action, url_name='detalhe_equipamento'):
    return {
        'label': action,
        'url': reverse(url_name, kwargs={'id_patrimonio': asset.id_patrimonio}),
    }


def _asset_reason(asset, title, explanation, severity, score, category, action, evidence):
    severity_labels = {
        'critical': 'Critico',
        'warning': 'Atencao',
        'preventive': 'Preventivo',
        'data': 'Cadastro',
    }
    tone = {
        'critical': 'critical',
        'warning': 'warning',
        'preventive': 'healthy',
        'data': 'unknown',
    }.get(severity, 'warning')
    return {
        'asset': asset,
        'asset_label': _asset_label(asset),
        'title': title,
        'explanation': explanation,
        'severity': severity,
        'severity_label': severity_labels.get(severity, 'Atencao'),
        'tone': tone,
        'score': score,
        'category': category,
        'action': action,
        'evidence': evidence,
    }


def _terms_signed_for_asset(asset):
    return Chamado.objects.filter(
        Q(equipamento=asset) | Q(itens_solicitados__equipamento_entregue=asset),
        aceite_digital__status=StatusTermoAceite.ASSINADO,
    ).distinct().exists()


def _open_tickets_for_asset(asset):
    return Chamado.objects.filter(
        Q(equipamento=asset) | Q(itens_solicitados__equipamento_entregue=asset)
    ).exclude(status=StatusChamado.ENCERRADO).distinct().count()


def build_decision_center(limit=18):
    today = timezone.localdate()
    now = timezone.now()
    heartbeat_limit = now - timedelta(minutes=30)

    assets = list(
        Equipamento.objects.select_related('responsavel', 'last_telemetria_agente')
        .exclude(status=StatusEquipamento.DESCARTADO)
        .order_by('score_saude', 'id_patrimonio')[:500]
    )
    asset_ids = [asset.pk for asset in assets]

    active_divergences = {
        item['equipamento_id']: item['total']
        for item in DivergenciaInventario.objects.filter(ativa=True)
        .values('equipamento_id')
        .annotate(total=Count('id'))
    }
    documents_by_asset = set(
        DocumentoEquipamento.objects.filter(equipamento__in=assets).values_list('equipamento_id', flat=True)
    )
    open_tickets_by_asset = _open_tickets_by_asset(asset_ids)
    signed_term_asset_ids = _signed_term_asset_ids(asset_ids)

    recommendations = []
    for asset in assets:
        open_tickets = open_tickets_by_asset.get(asset.pk, 0)
        divergence_count = active_divergences.get(asset.pk, 0)

        if asset.monitoramento_ativo and (not asset.last_seen_at or asset.last_seen_at < heartbeat_limit):
            recommendations.append(
                _asset_reason(
                    asset,
                    'Ativo monitorado sem heartbeat',
                    'O ativo deveria enviar telemetria, mas o ultimo sinal esta ausente ou atrasado. Isso reduz a confianca do inventario automatico.',
                    'critical',
                    96,
                    'Telemetria',
                    _asset_action(asset, 'Abrir diagnostico', 'detalhe_endpoint') if asset.tipo in ENDPOINT_TYPES else _asset_action(asset, 'Abrir ativo'),
                    asset.last_seen_at.strftime('%d/%m/%Y %H:%M') if asset.last_seen_at else 'Nunca reportou',
                )
            )

        if asset.status == StatusEquipamento.EM_USO and not asset.responsavel_id:
            recommendations.append(
                _asset_reason(
                    asset,
                    'Em uso sem responsavel',
                    'O patrimonio esta marcado como em uso, mas nao existe colaborador vinculado. Em auditoria, isso enfraquece a rastreabilidade.',
                    'critical',
                    94,
                    'Responsabilidade',
                    _asset_action(asset, 'Vincular responsavel'),
                    asset.get_status_display(),
                )
            )

        if asset.status == StatusEquipamento.EM_USO and asset.pk not in signed_term_asset_ids:
            recommendations.append(
                _asset_reason(
                    asset,
                    'Sem termo assinado',
                    'O ativo esta em uso e nao foi encontrado termo digital assinado ligado ao patrimonio. Regularizar isso protege a entrega.',
                    'warning',
                    86,
                    'Termos',
                    _asset_action(asset, 'Abrir ativo'),
                    'Nenhuma assinatura vinculada',
                )
            )

        if not asset.site or not asset.setor:
            recommendations.append(
                _asset_reason(
                    asset,
                    'Localizacao incompleta',
                    'Site e setor sao base para inventario fisico, filtros, campanhas por local e recuperacao rapida do ativo.',
                    'data',
                    74,
                    'Cadastro',
                    _asset_action(asset, 'Completar cadastro'),
                    f'Site: {asset.site or "-"} · Setor: {asset.setor or "-"}',
                )
            )

        missing_lifecycle = [
            label
            for label, ok in [
                ('compra', bool(asset.data_aquisicao)),
                ('valor', bool(asset.valor_aquisicao)),
                ('fornecedor', bool(asset.fornecedor)),
                ('garantia', bool(asset.garantia_ate)),
            ]
            if not ok
        ]
        if missing_lifecycle:
            recommendations.append(
                _asset_reason(
                    asset,
                    'Ciclo de vida incompleto',
                    'Sem dados de compra, custo e garantia, o sistema perde previsao de substituicao e controle financeiro.',
                    'data',
                    70,
                    'Ciclo de vida',
                    _asset_action(asset, 'Completar ciclo'),
                    ', '.join(missing_lifecycle),
                )
            )

        if asset.garantia_ate and asset.garantia_ate < today:
            recommendations.append(
                _asset_reason(
                    asset,
                    'Garantia vencida',
                    'Esse ativo ja saiu da cobertura informada. Vale planejar substituicao, contrato ou estoque reserva.',
                    'preventive',
                    62,
                    'Garantia',
                    {'label': 'Ver ciclo de vida', 'url': reverse('lifecycle_dashboard')},
                    asset.garantia_ate.strftime('%d/%m/%Y'),
                )
            )

        if divergence_count:
            recommendations.append(
                _asset_reason(
                    asset,
                    'Divergencia entre agente e cadastro',
                    'O agente encontrou informacao diferente do cadastro. Corrigir isso aumenta a confianca operacional.',
                    'warning',
                    84,
                    'Inventario',
                    _asset_action(asset, 'Ver divergencias'),
                    f'{divergence_count} divergencia(s)',
                )
            )

        if open_tickets >= 3:
            recommendations.append(
                _asset_reason(
                    asset,
                    'Chamados recorrentes',
                    'Muitos chamados no mesmo patrimonio indicam possivel problema cronico, mau uso ou necessidade de troca.',
                    'warning',
                    82,
                    'Chamados',
                    _asset_action(asset, 'Analisar historico'),
                    f'{open_tickets} chamado(s) aberto(s)',
                )
            )

        if asset.pk not in documents_by_asset:
            recommendations.append(
                _asset_reason(
                    asset,
                    'Sem documentos anexados',
                    'Nota fiscal, garantia ou comprovantes fortalecem auditoria, manutencao e descarte.',
                    'data',
                    58,
                    'Documentos',
                    _asset_action(asset, 'Anexar documento'),
                    'Nenhuma evidencia',
                )
            )

    recommendations = sorted(recommendations, key=lambda item: item['score'], reverse=True)[:limit]
    total_assets = len(assets)
    located_assets = sum(1 for asset in assets if asset.site and asset.setor)
    lifecycle_ready = sum(
        1
        for asset in assets
        if asset.data_aquisicao and asset.valor_aquisicao and asset.fornecedor and asset.garantia_ate
    )
    monitored_assets = sum(1 for asset in assets if asset.monitoramento_ativo)
    assets_with_docs = sum(1 for asset in assets if asset.pk in documents_by_asset)
    confidence_parts = [
        located_assets / total_assets if total_assets else 0,
        lifecycle_ready / total_assets if total_assets else 0,
        assets_with_docs / total_assets if total_assets else 0,
        max(0, 1 - (len(active_divergences) / total_assets)) if total_assets else 0,
    ]
    confidence = round((sum(confidence_parts) / len(confidence_parts)) * 100) if total_assets else 0

    severity_counts = {
        'critical': sum(1 for item in recommendations if item['severity'] == 'critical'),
        'warning': sum(1 for item in recommendations if item['severity'] == 'warning'),
        'preventive': sum(1 for item in recommendations if item['severity'] == 'preventive'),
        'data': sum(1 for item in recommendations if item['severity'] == 'data'),
    }
    top_recommendation = recommendations[0] if recommendations else None

    return {
        'confidence': confidence,
        'recommendations': recommendations,
        'top_recommendation': top_recommendation,
        'severity_counts': severity_counts,
        'metrics': [
            {'label': 'Ativos analisados', 'value': total_assets, 'icon': 'fa-boxes-stacked'},
            {'label': 'Monitorados', 'value': monitored_assets, 'icon': 'fa-satellite-dish'},
            {'label': 'Com localizacao', 'value': located_assets, 'icon': 'fa-location-dot'},
            {'label': 'Ciclo completo', 'value': lifecycle_ready, 'icon': 'fa-calendar-check'},
        ],
        'category_counts': _category_counts(recommendations),
    }


def _category_counts(recommendations):
    counts = {}
    for item in recommendations:
        counts[item['category']] = counts.get(item['category'], 0) + 1
    return [{'label': key, 'value': value} for key, value in sorted(counts.items(), key=lambda pair: pair[1], reverse=True)]


def _open_tickets_by_asset(asset_ids):
    counts = {}
    if not asset_ids:
        return counts

    direct_rows = (
        Chamado.objects.exclude(status=StatusChamado.ENCERRADO)
        .filter(equipamento_id__in=asset_ids)
        .values('equipamento_id')
        .annotate(total=Count('id', distinct=True))
    )
    for row in direct_rows:
        counts[row['equipamento_id']] = counts.get(row['equipamento_id'], 0) + row['total']

    item_rows = (
        Chamado.objects.exclude(status=StatusChamado.ENCERRADO)
        .filter(itens_solicitados__equipamento_entregue_id__in=asset_ids)
        .values('itens_solicitados__equipamento_entregue_id')
        .annotate(total=Count('id', distinct=True))
    )
    for row in item_rows:
        asset_id = row['itens_solicitados__equipamento_entregue_id']
        counts[asset_id] = counts.get(asset_id, 0) + row['total']
    return counts


def _signed_term_asset_ids(asset_ids):
    signed = set()
    if not asset_ids:
        return signed

    signed.update(
        Chamado.objects.filter(
            equipamento_id__in=asset_ids,
            aceite_digital__status=StatusTermoAceite.ASSINADO,
        ).values_list('equipamento_id', flat=True)
    )
    signed.update(
        Chamado.objects.filter(
            itens_solicitados__equipamento_entregue_id__in=asset_ids,
            aceite_digital__status=StatusTermoAceite.ASSINADO,
        ).values_list('itens_solicitados__equipamento_entregue_id', flat=True)
    )
    signed.discard(None)
    return signed

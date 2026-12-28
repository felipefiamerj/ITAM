from calendar import monthrange
from datetime import datetime, timedelta
from urllib.parse import urlencode

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.urls import reverse
from django.utils import timezone

from accounts.models import Usuario
from chamados.models import (
    Chamado,
    ChamadoItemSolicitado,
    PrioridadeChamado,
    SLANivel,
    StatusChamado,
)
from equipamentos.models import Equipamento, StatusEquipamento, TipoEquipamento

DASHBOARD_PERIODS = {
    '30': 'Ultimos 30 dias',
    '90': 'Ultimos 90 dias',
    '180': 'Ultimos 6 meses',
    '365': 'Ultimos 12 meses',
    'all': 'Todo o historico',
}
DEFAULT_DASHBOARD_FILTERS = {
    'period': '180',
    'site': '',
    'sector': '',
    'asset_type': '',
    'asset_status': '',
    'ticket_status': '',
    'ticket_priority': '',
    'sla': '',
    'month': '',
}


def _raw_value(raw, key):
    value = raw.get(key, '') if hasattr(raw, 'get') else ''
    return str(value or '').strip()


def normalize_dashboard_filters(raw):
    filters = DEFAULT_DASHBOARD_FILTERS.copy()
    period = _raw_value(raw, 'period')
    filters['period'] = period if period in DASHBOARD_PERIODS else DEFAULT_DASHBOARD_FILTERS['period']

    filters['site'] = _raw_value(raw, 'site')[:100]
    filters['sector'] = _raw_value(raw, 'sector')[:100]

    allowed_values = {
        'asset_type': {value for value, _label in TipoEquipamento.choices},
        'asset_status': {value for value, _label in StatusEquipamento.choices},
        'ticket_status': {value for value, _label in StatusChamado.choices},
        'ticket_priority': {value for value, _label in PrioridadeChamado.choices},
        'sla': {value for value, _label in SLANivel.choices},
    }
    for key, choices in allowed_values.items():
        value = _raw_value(raw, key)
        filters[key] = value if value in choices else ''

    month = _raw_value(raw, 'month')
    try:
        filters['month'] = datetime.strptime(month, '%Y-%m').strftime('%Y-%m') if month else ''
    except ValueError:
        filters['month'] = ''
    return filters


def dashboard_filter_options():
    sites = {
        value.strip()
        for value in Equipamento.objects.exclude(site='').values_list('site', flat=True).distinct()
        if value and value.strip()
    }
    sites.update(
        value.strip()
        for value in Usuario.objects.exclude(site='').values_list('site', flat=True).distinct()
        if value and value.strip()
    )
    sectors = {
        value.strip()
        for value in Equipamento.objects.exclude(setor='').values_list('setor', flat=True).distinct()
        if value and value.strip()
    }
    sectors.update(
        value.strip()
        for value in Usuario.objects.exclude(setor='').values_list('setor', flat=True).distinct()
        if value and value.strip()
    )
    used_types = set(Equipamento.objects.values_list('tipo', flat=True).distinct())
    return {
        'periods': [{'value': value, 'label': label} for value, label in DASHBOARD_PERIODS.items()],
        'sites': sorted(sites, key=str.casefold),
        'sectors': sorted(sectors, key=str.casefold),
        'asset_types': [
            {'value': value, 'label': str(label)}
            for value, label in TipoEquipamento.choices
            if value in used_types
        ],
        'asset_statuses': [{'value': value, 'label': str(label)} for value, label in StatusEquipamento.choices],
        'ticket_statuses': [{'value': value, 'label': str(label)} for value, label in StatusChamado.choices],
    }


def _date_bounds(filters):
    today = timezone.localdate()
    if filters['month']:
        month_start = datetime.strptime(filters['month'], '%Y-%m').date().replace(day=1)
        month_end = month_start.replace(day=monthrange(month_start.year, month_start.month)[1])
        return month_start, min(month_end, today)
    if filters['period'] == 'all':
        return None, None
    days = int(filters['period'])
    return today - timedelta(days=days - 1), today


def _previous_bounds(start, end):
    if not start or not end:
        return None, None
    duration = end - start
    previous_end = start - timedelta(days=1)
    return previous_end - duration, previous_end


def _blank_or_exact(queryset, field, value):
    if value == '__blank__':
        return queryset.filter(Q(**{f'{field}__isnull': True}) | Q(**{field: ''}))
    return queryset.filter(**{field: value})


def _filter_querysets(filters, start=None, end=None):
    assets = Equipamento.objects.all()
    tickets = Chamado.objects.all()

    if start:
        assets = assets.filter(created_at__date__gte=start)
        tickets = tickets.filter(created_at__date__gte=start)
    if end:
        assets = assets.filter(created_at__date__lte=end)
        tickets = tickets.filter(created_at__date__lte=end)

    site = filters['site']
    if site:
        assets = _blank_or_exact(assets, 'site', site)
        if site == '__blank__':
            tickets = tickets.filter(
                Q(destinatario__site='')
                | Q(destinatario__site__isnull=True)
                | Q(solicitante__site='')
                | Q(solicitante__site__isnull=True)
            )
        else:
            tickets = tickets.filter(
                Q(destinatario__site=site) | Q(solicitante__site=site) | Q(equipamento__site=site)
            )

    sector = filters['sector']
    if sector:
        assets = _blank_or_exact(assets, 'setor', sector)
        if sector == '__blank__':
            tickets = tickets.filter(
                Q(destinatario__setor='')
                | Q(destinatario__setor__isnull=True)
                | Q(solicitante__setor='')
                | Q(solicitante__setor__isnull=True)
            )
        else:
            tickets = tickets.filter(
                Q(destinatario__setor=sector) | Q(solicitante__setor=sector) | Q(equipamento__setor=sector)
            )

    asset_type = filters['asset_type']
    if asset_type:
        assets = assets.filter(tipo=asset_type)
        tickets = tickets.filter(
            Q(equipamento__tipo=asset_type)
            | Q(itens_solicitados__tipo_equipamento=asset_type)
            | Q(tipo_equipamento_solicitado=asset_type)
        )
    if filters['asset_status']:
        assets = assets.filter(status=filters['asset_status'])
    if filters['ticket_status']:
        tickets = tickets.filter(status=filters['ticket_status'])
    if filters['ticket_priority']:
        tickets = tickets.filter(prioridade=filters['ticket_priority'])
    if filters['sla']:
        tickets = tickets.filter(sla_nivel=filters['sla'])
    return assets.distinct(), tickets.distinct()


def _choice_chart(queryset, field, choices):
    rows = queryset.values(field).annotate(total=Count('id', distinct=True)).order_by(field)
    totals = {str(row[field]): int(row['total'] or 0) for row in rows}
    labels_by_key = {str(value): str(label) for value, label in choices}
    keys = [str(value) for value, _label in choices if totals.get(str(value), 0)]
    return {
        'labels': [labels_by_key.get(key, key) for key in keys],
        'values': [totals[key] for key in keys],
        'keys': keys,
    }


def _top_choice_chart(queryset, field, choices, limit=10):
    rows = queryset.values(field).annotate(total=Count('id', distinct=True)).order_by('-total', field)[:limit]
    labels_by_key = {str(value): str(label) for value, label in choices}
    keys = [str(row[field]) for row in rows]
    return {
        'labels': [labels_by_key.get(key, key) for key in keys],
        'values': [int(row['total'] or 0) for row in rows],
        'keys': keys,
    }


def _label_chart(queryset, field, limit=8):
    rows = queryset.values(field).annotate(total=Count('id', distinct=True)).order_by('-total', field)[:limit]
    return {
        'labels': [str(row[field] or 'Nao informado') for row in rows],
        'values': [int(row['total'] or 0) for row in rows],
        'keys': [str(row[field]) if row[field] else '__blank__' for row in rows],
    }


def _monthly_chart(queryset, months=6):
    first_of_month = timezone.localdate().replace(day=1)
    month_starts = []
    for offset in range(months - 1, -1, -1):
        month_number = first_of_month.month - offset
        year = first_of_month.year
        while month_number <= 0:
            month_number += 12
            year -= 1
        month_starts.append(first_of_month.replace(year=year, month=month_number))

    counts = {
        row['month'].date(): int(row['total'] or 0)
        for row in queryset.order_by().annotate(month=TruncMonth('created_at'))
        .values('month')
        .annotate(total=Count('id', distinct=True))
        if row['month']
    }
    return {
        'labels': [value.strftime('%m/%Y') for value in month_starts],
        'values': [counts.get(value, 0) for value in month_starts],
        'keys': [value.strftime('%Y-%m') for value in month_starts],
    }


def _percent_change(current, previous):
    if not previous:
        return 100 if current else None
    return round(((current - previous) / previous) * 100)


def _metric(value, previous=None, fallback='Base filtrada'):
    change = _percent_change(value, previous) if previous is not None else None
    if change is None:
        detail = fallback
    elif change == 0:
        detail = 'Estavel contra o periodo anterior'
    elif change > 0:
        detail = f'{change}% acima do periodo anterior'
    else:
        detail = f'{abs(change)}% abaixo do periodo anterior'
    return {'value': int(value or 0), 'change': change, 'detail': detail}


def _add_months(value, months):
    total_months = value.month - 1 + int(months or 0)
    year = value.year + total_months // 12
    month = total_months % 12 + 1
    day = min(value.day, monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def _forecast_payload(assets, open_tickets):
    today = timezone.localdate()
    horizon = today + timedelta(days=90)
    replacement_90 = 0
    replacement_overdue = 0
    lifecycle_rows = assets.exclude(status=StatusEquipamento.DESCARTADO).values_list(
        'data_aquisicao',
        'vida_util_estimada_meses',
    )
    for acquired_at, lifetime_months in lifecycle_rows.iterator(chunk_size=2000):
        if not acquired_at or not lifetime_months:
            continue
        replacement_date = _add_months(acquired_at, lifetime_months)
        if replacement_date < today:
            replacement_overdue += 1
        elif replacement_date <= horizon:
            replacement_90 += 1

    warranty_90 = assets.filter(garantia_ate__gte=today, garantia_ate__lte=horizon).count()
    demand_rows = ChamadoItemSolicitado.objects.filter(
        chamado_id__in=open_tickets.values('pk'),
        equipamento_entregue__isnull=True,
    ).values('tipo_equipamento').annotate(total=Sum('quantidade'))
    demand = {row['tipo_equipamento']: int(row['total'] or 0) for row in demand_rows}
    stock_rows = assets.filter(status=StatusEquipamento.EM_ESTOQUE).values('tipo').annotate(total=Count('id'))
    stock = {row['tipo']: int(row['total'] or 0) for row in stock_rows}
    shortages = {key: max(0, quantity - stock.get(key, 0)) for key, quantity in demand.items()}
    shortages = {key: value for key, value in shortages.items() if value}
    return {
        'replacement_90': replacement_90,
        'replacement_overdue': replacement_overdue,
        'warranty_90': warranty_90,
        'stock_gap': sum(shortages.values()),
        'stock_types': len(shortages),
        'horizon_days': 90,
    }


def _insight(tone, icon, title, text, metric='', url=''):
    return {
        'tone': tone,
        'icon': icon,
        'title': title,
        'text': text,
        'metric': str(metric),
        'url': url,
    }


def _series_spike(chart, minimum_value):
    completed_values = chart['values'][:-1]
    if len(completed_values) < 3:
        return None
    candidates = []
    for index, value in enumerate(completed_values):
        baseline_values = completed_values[:index] + completed_values[index + 1 :]
        baseline = sum(baseline_values) / len(baseline_values) if baseline_values else 0
        if value >= minimum_value and value >= max(minimum_value, baseline * 2):
            candidates.append(
                {
                    'index': index,
                    'value': value,
                    'baseline': baseline,
                    'score': value / max(baseline, 1),
                }
            )
    return max(candidates, key=lambda item: item['score'], default=None)


def _build_insights(metrics, charts, forecasts, links):
    insights = []
    anomaly_count = 0
    sla_risk = metrics['sla_risk']['value']
    if sla_risk:
        anomaly_count += 1
        insights.append(
            _insight(
                'critical',
                'fa-stopwatch',
                'SLA exige acao',
                f'{sla_risk} chamado(s) estao em alerta ou escalonados no recorte atual.',
                sla_risk,
                links['tickets'],
            )
        )

    ticket_spike = _series_spike(charts['tickets_by_month'], minimum_value=3)
    if ticket_spike:
        anomaly_count += 1
        period_label = charts['tickets_by_month']['labels'][ticket_spike['index']]
        insights.append(
            _insight(
                'warning',
                'fa-arrow-trend-up',
                'Pico de chamados detectado',
                (
                    f'{ticket_spike["value"]} chamado(s) em {period_label}, '
                    f'acima da media de {ticket_spike["baseline"]:.1f} nos demais meses.'
                ),
                ticket_spike['value'],
                links['tickets'],
            )
        )

    asset_spike = _series_spike(charts['assets_by_month'], minimum_value=10)
    if asset_spike:
        anomaly_count += 1
        period_label = charts['assets_by_month']['labels'][asset_spike['index']]
        insights.append(
            _insight(
                'info',
                'fa-boxes-stacked',
                'Entrada atipica de ativos',
                (
                    f'{asset_spike["value"]} ativos foram registrados em {period_label}, '
                    f'acima da media de {asset_spike["baseline"]:.1f} nos demais meses.'
                ),
                asset_spike['value'],
                links['assets'],
            )
        )

    site_values = charts['assets_by_site']['values']
    if site_values and sum(site_values) >= 5:
        concentration = round((site_values[0] / sum(site_values)) * 100)
        if concentration >= 45:
            insights.append(
                _insight(
                    'info',
                    'fa-location-dot',
                    'Concentracao por site',
                    f'{charts["assets_by_site"]["labels"][0]} concentra {concentration}% dos ativos filtrados.',
                    f'{concentration}%',
                    links['assets'],
                )
            )

    if forecasts['stock_gap']:
        anomaly_count += 1
        insights.append(
            _insight(
                'warning',
                'fa-box-open',
                'Demanda acima do estoque',
                f'Faltam {forecasts["stock_gap"]} unidade(s) em {forecasts["stock_types"]} tipo(s) solicitado(s).',
                forecasts['stock_gap'],
                reverse('estoque'),
            )
        )
    if forecasts['replacement_overdue'] or forecasts['replacement_90']:
        insights.append(
            _insight(
                'warning' if forecasts['replacement_overdue'] else 'info',
                'fa-arrows-rotate',
                'Renovacao do parque',
                (
                    f'{forecasts["replacement_overdue"]} ativo(s) vencidos e '
                    f'{forecasts["replacement_90"]} previstos para os proximos 90 dias.'
                ),
                forecasts['replacement_overdue'] + forecasts['replacement_90'],
                reverse('lifecycle_dashboard'),
            )
        )
    if forecasts['warranty_90']:
        insights.append(
            _insight(
                'info',
                'fa-shield-halved',
                'Garantias proximas do fim',
                f'{forecasts["warranty_90"]} garantia(s) vencem nos proximos 90 dias.',
                forecasts['warranty_90'],
                reverse('lifecycle_dashboard'),
            )
        )
    if not insights:
        insights.append(
            _insight(
                'healthy',
                'fa-circle-check',
                'Operacao estavel',
                'Nenhuma anomalia relevante foi encontrada no recorte atual.',
                'OK',
            )
        )
    return insights[:6], anomaly_count


def _query_urls(filters, start, end):
    asset_params = {}
    ticket_params = {}
    shared_mapping = {
        'site': 'site',
        'sector': 'setor',
        'asset_type': 'tipo',
    }
    for source, target in shared_mapping.items():
        if filters[source]:
            asset_params[target] = filters[source]
            ticket_params[target] = filters[source]
    if filters['asset_status']:
        asset_params['status'] = filters['asset_status']
    if filters['ticket_status']:
        ticket_params['status'] = filters['ticket_status']
    if filters['ticket_priority']:
        ticket_params['prioridade'] = filters['ticket_priority']
    if filters['sla']:
        ticket_params['sla'] = filters['sla']
    if start:
        asset_params['data_inicio'] = start.isoformat()
        ticket_params['data_inicio'] = start.isoformat()
    if end:
        asset_params['data_fim'] = end.isoformat()
        ticket_params['data_fim'] = end.isoformat()
    return {
        'assets': f'{reverse("equipamentos")}?{urlencode(asset_params)}' if asset_params else reverse('equipamentos'),
        'tickets': f'{reverse("chamados")}?{urlencode(ticket_params)}' if ticket_params else reverse('chamados'),
    }


def build_dashboard_payload(raw_filters):
    filters = normalize_dashboard_filters(raw_filters)
    start, end = _date_bounds(filters)
    previous_start, previous_end = _previous_bounds(start, end)
    assets, tickets = _filter_querysets(filters, start, end)
    previous_assets, previous_tickets = _filter_querysets(filters, previous_start, previous_end)

    open_statuses = [StatusChamado.FILA, StatusChamado.EM_ATENDIMENTO, StatusChamado.AGUARDANDO_ATENDIMENTO]
    open_tickets = tickets.filter(status__in=open_statuses)
    previous_open_tickets = previous_tickets.filter(status__in=open_statuses)
    sla_risk = open_tickets.filter(sla_nivel__in=[SLANivel.ALERTA, SLANivel.ESCALADO]).count()
    previous_sla_risk = previous_open_tickets.filter(sla_nivel__in=[SLANivel.ALERTA, SLANivel.ESCALADO]).count()

    metrics = {
        'assets_total': _metric(assets.count(), previous_assets.count() if previous_start else None),
        'assets_in_use': _metric(
            assets.filter(status=StatusEquipamento.EM_USO).count(),
            previous_assets.filter(status=StatusEquipamento.EM_USO).count() if previous_start else None,
        ),
        'tickets_open': _metric(open_tickets.count(), previous_open_tickets.count() if previous_start else None),
        'sla_risk': _metric(sla_risk, previous_sla_risk if previous_start else None),
    }
    charts = {
        'assets_by_status': _choice_chart(assets, 'status', StatusEquipamento.choices),
        'assets_by_type': _top_choice_chart(assets, 'tipo', TipoEquipamento.choices),
        'assets_by_site': _label_chart(assets, 'site'),
        'tickets_by_sla': _choice_chart(open_tickets, 'sla_nivel', SLANivel.choices),
        'tickets_by_priority': _choice_chart(open_tickets, 'prioridade', PrioridadeChamado.choices),
        'tickets_by_sector': _label_chart(tickets, 'destinatario__setor'),
        'tickets_by_month': _monthly_chart(tickets),
        'assets_by_month': _monthly_chart(assets),
    }
    links = _query_urls(filters, start, end)
    forecasts = _forecast_payload(assets, open_tickets)
    insights, anomaly_count = _build_insights(metrics, charts, forecasts, links)
    return {
        'filters': filters,
        'period': {
            'label': DASHBOARD_PERIODS[filters['period']] if not filters['month'] else filters['month'],
            'start': start.isoformat() if start else '',
            'end': end.isoformat() if end else '',
        },
        'metrics': metrics,
        'charts': charts,
        'forecasts': forecasts,
        'insights': insights,
        'anomaly_count': anomaly_count,
        'links': links,
        'generated_at': timezone.localtime().isoformat(),
    }

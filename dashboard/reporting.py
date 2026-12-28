from datetime import datetime, timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from chamados.models import STATUS_CHAMADO_EM_FLUXO, Chamado, SLANivel
from equipamentos.models import Equipamento, StatusEquipamento, StatusMonitoramento

from .models import ExecucaoRelatorioAgendado, RelatorioAgendado, StatusExecucaoRelatorio


def _fmt_date(value):
    return value.strftime('%d/%m/%Y') if value else '-'


def montar_payload_relatorio(relatorio, now=None):
    now = timezone.localtime(now or timezone.now())
    today = now.date()
    warranty_limit = today + timedelta(days=30)
    replacement_limit = today + timedelta(days=90)
    stale_cutoff = now - timedelta(minutes=getattr(settings, 'ITAM_HEARTBEAT_STALE_MINUTES', 10))

    payload = {'generated_at': now.isoformat(), 'sections': {}}

    if relatorio.incluir_estoque:
        payload['sections']['estoque'] = {
            'total': Equipamento.objects.count(),
            'em_estoque': Equipamento.objects.filter(status=StatusEquipamento.EM_ESTOQUE).count(),
            'em_uso': Equipamento.objects.filter(status=StatusEquipamento.EM_USO).count(),
            'em_manutencao': Equipamento.objects.filter(status=StatusEquipamento.EM_MANUTENCAO).count(),
            'reservados': Equipamento.objects.filter(status=StatusEquipamento.RESERVADO).count(),
        }

    if relatorio.incluir_sla:
        abertos = Chamado.objects.filter(status__in=STATUS_CHAMADO_EM_FLUXO)
        payload['sections']['sla'] = {
            'abertos': abertos.count(),
            'em_alerta': abertos.filter(sla_nivel=SLANivel.ALERTA).count(),
            'escalados': abertos.filter(sla_nivel=SLANivel.ESCALADO).count(),
        }

    if relatorio.incluir_garantias:
        proximas = Equipamento.objects.filter(garantia_ate__gte=today, garantia_ate__lte=warranty_limit).order_by('garantia_ate')[:10]
        payload['sections']['garantias'] = {
            'vencidas': Equipamento.objects.filter(garantia_ate__lt=today).count(),
            'proximas_30_dias': [
                {'patrimonio': item.id_patrimonio, 'garantia_ate': _fmt_date(item.garantia_ate)}
                for item in proximas
            ],
        }

    if relatorio.incluir_substituicoes:
        ativos = Equipamento.objects.exclude(status=StatusEquipamento.DESCARTADO)
        proximos = []
        vencidos = 0
        for equipamento in ativos:
            prevista = equipamento.data_prevista_substituicao
            if not prevista:
                continue
            if prevista < today:
                vencidos += 1
            elif prevista <= replacement_limit and len(proximos) < 10:
                proximos.append({'patrimonio': equipamento.id_patrimonio, 'prevista': _fmt_date(prevista)})
        payload['sections']['substituicoes'] = {
            'vencidas': vencidos,
            'proximas_90_dias': proximos,
        }

    if relatorio.incluir_ativos_offline:
        offline_qs = (
            Equipamento.objects.filter(monitoramento_ativo=True)
            .filter(Q(last_seen_at__isnull=True) | Q(last_seen_at__lt=stale_cutoff))
            .exclude(monitoramento_status=StatusMonitoramento.ONLINE)
            .order_by('last_seen_at')
        )
        payload['sections']['ativos_offline'] = {
            'total': offline_qs.count(),
            'itens': [
                {
                    'patrimonio': item.id_patrimonio,
                    'ultimo_sinal': timezone.localtime(item.last_seen_at).strftime('%d/%m/%Y %H:%M') if item.last_seen_at else 'Nunca',
                }
                for item in offline_qs[:10]
            ],
        }

    return payload


def renderizar_relatorio_texto(relatorio, payload):
    generated_at = datetime.fromisoformat(payload['generated_at'])
    if timezone.is_naive(generated_at):
        generated_at = timezone.make_aware(generated_at, timezone.get_current_timezone())

    lines = [
        f'Relatorio agendado: {relatorio.nome}',
        f'Gerado em: {timezone.localtime(generated_at).strftime("%d/%m/%Y %H:%M")}',
        '',
    ]
    sections = payload.get('sections', {})
    if 'estoque' in sections:
        estoque = sections['estoque']
        lines += [
            'Estoque',
            f'- Total de ativos: {estoque["total"]}',
            f'- Em estoque: {estoque["em_estoque"]}',
            f'- Em uso: {estoque["em_uso"]}',
            f'- Em manutencao: {estoque["em_manutencao"]}',
            f'- Reservados: {estoque["reservados"]}',
            '',
        ]
    if 'sla' in sections:
        sla = sections['sla']
        lines += ['SLA', f'- Chamados abertos: {sla["abertos"]}', f'- Em alerta: {sla["em_alerta"]}', f'- Escalados: {sla["escalados"]}', '']
    if 'garantias' in sections:
        garantias = sections['garantias']
        lines += ['Garantias', f'- Vencidas: {garantias["vencidas"]}', '- Proximas 30 dias:']
        lines += [f'  {item["patrimonio"]}: {item["garantia_ate"]}' for item in garantias['proximas_30_dias']] or ['  Nenhuma']
        lines.append('')
    if 'substituicoes' in sections:
        substituicoes = sections['substituicoes']
        lines += ['Substituicoes', f'- Vencidas: {substituicoes["vencidas"]}', '- Proximas 90 dias:']
        lines += [f'  {item["patrimonio"]}: {item["prevista"]}' for item in substituicoes['proximas_90_dias']] or ['  Nenhuma']
        lines.append('')
    if 'ativos_offline' in sections:
        offline = sections['ativos_offline']
        lines += ['Ativos offline', f'- Total: {offline["total"]}', '- Itens:']
        lines += [f'  {item["patrimonio"]}: {item["ultimo_sinal"]}' for item in offline['itens']] or ['  Nenhum']
    return '\n'.join(lines).strip()


@transaction.atomic
def enviar_relatorio_agendado(relatorio, now=None):
    payload = montar_payload_relatorio(relatorio, now=now)
    recipients = relatorio.destinatarios_lista
    subject = f'[ITAM] {relatorio.nome}'
    body = renderizar_relatorio_texto(relatorio, payload)
    execucao = ExecucaoRelatorioAgendado.objects.create(
        relatorio=relatorio,
        status=StatusExecucaoRelatorio.FALHA,
        assunto=subject,
        destinatarios=', '.join(recipients),
        payload=payload,
        started_at=timezone.now(),
    )
    try:
        if not recipients:
            raise ValueError('Nenhum destinatario configurado.')
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, recipients, fail_silently=False)
    except Exception as exc:
        execucao.erro = str(exc)
        execucao.finished_at = timezone.now()
        execucao.save(update_fields=['erro', 'finished_at'])
        return execucao

    execucao.status = StatusExecucaoRelatorio.SUCESSO
    execucao.resumo = body[:2000]
    execucao.finished_at = timezone.now()
    execucao.save(update_fields=['status', 'resumo', 'finished_at'])
    relatorio.ultimo_envio_em = execucao.finished_at
    relatorio.save(update_fields=['ultimo_envio_em', 'updated_at'])
    return execucao


def enviar_relatorios_vencidos(now=None):
    now = now or timezone.now()
    enviados = 0
    falhas = 0
    for relatorio in RelatorioAgendado.objects.filter(ativo=True):
        if not relatorio.esta_vencido(now=now):
            continue
        execucao = enviar_relatorio_agendado(relatorio, now=now)
        if execucao.status == StatusExecucaoRelatorio.SUCESSO:
            enviados += 1
        else:
            falhas += 1
    return {'enviados': enviados, 'falhas': falhas}

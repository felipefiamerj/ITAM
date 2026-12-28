from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from notifications.services import notificar_admins

from .endpoint_inventory import normalizar_texto
from .models import (
    AchadoLicencaSoftware,
    EventoLicencaSoftware,
    MetricaLicencaSoftware,
    ProdutoLicencaSoftware,
    SoftwareInstalado,
    StatusDireitoLicencaSoftware,
)

STATUS_LICENCA = {
    'critical': {'key': 'critical', 'label': 'Ação imediata', 'icon': 'fa-circle-exclamation'},
    'warning': {'key': 'warning', 'label': 'Atenção', 'icon': 'fa-triangle-exclamation'},
    'healthy': {'key': 'healthy', 'label': 'Em conformidade', 'icon': 'fa-circle-check'},
    'empty': {'key': 'empty', 'label': 'Sem consumo', 'icon': 'fa-circle-minus'},
    'inactive': {'key': 'inactive', 'label': 'Inativo', 'icon': 'fa-box-archive'},
}


def software_corresponde_produto(produto, software):
    detected = software.nome if produto.campo == 'nome' else software.fornecedor
    detected = normalizar_texto(detected)
    expected = normalizar_texto(produto.valor_correspondencia)
    if produto.modo == 'exato':
        return detected == expected
    return expected in detected


def softwares_correspondentes(produto):
    queryset = SoftwareInstalado.objects.filter(presente=True).select_related(
        'equipamento',
        'equipamento__responsavel',
    )
    lookup = 'nome' if produto.campo == 'nome' else 'fornecedor'
    suffix = 'iexact' if produto.modo == 'exato' else 'icontains'
    queryset = queryset.filter(**{f'{lookup}__{suffix}': produto.valor_correspondencia})
    return [software for software in queryset if software_corresponde_produto(produto, software)]


def direitos_validos(produto, *, reference_date=None):
    reference_date = reference_date or timezone.localdate()
    return produto.direitos.filter(status=StatusDireitoLicencaSoftware.ATIVO).filter(
        Q(inicio_em__isnull=True) | Q(inicio_em__lte=reference_date),
        Q(expira_em__isnull=True) | Q(expira_em__gte=reference_date),
    )


def _consumo(produto, softwares, atribuicoes):
    equipment_ids = {software.equipamento_id for software in softwares}
    user_ids = {
        software.equipamento.responsavel_id
        for software in softwares
        if software.equipamento.responsavel_id
    }
    sem_responsavel = {
        software.equipamento_id
        for software in softwares
        if not software.equipamento.responsavel_id
    }

    if produto.metrica == MetricaLicencaSoftware.USUARIO:
        user_ids.update(assignment.usuario_id for assignment in atribuicoes if assignment.usuario_id)
        return len(user_ids), user_ids, sem_responsavel

    equipment_ids.update(assignment.equipamento_id for assignment in atribuicoes if assignment.equipamento_id)
    return len(equipment_ids), equipment_ids, set()


def avaliar_produto_licenca(produto, *, reference_date=None):
    reference_date = reference_date or timezone.localdate()
    softwares = softwares_correspondentes(produto)
    atribuicoes = list(
        produto.atribuicoes.filter(ativa=True).select_related('usuario', 'equipamento', 'equipamento__responsavel')
    )
    direitos = list(direitos_validos(produto, reference_date=reference_date).order_by('expira_em', 'identificador'))
    direitos_vencidos = list(
        produto.direitos.filter(
            status=StatusDireitoLicencaSoftware.ATIVO,
            expira_em__lt=reference_date,
        ).order_by('expira_em', 'identificador')
    )
    adquiridas = sum(direito.quantidade for direito in direitos)
    consumo, consumidores, sem_responsavel = _consumo(produto, softwares, atribuicoes)
    saldo = adquiridas - consumo
    utilizacao = round((consumo / adquiridas) * 100) if adquiridas else (100 if consumo else 0)
    utilizacao = min(utilizacao, 999)
    proximo_vencimento = min((item.expira_em for item in direitos if item.expira_em), default=None)
    investimento = sum((item.valor_total or 0 for item in direitos), start=0)
    findings = []

    if consumo > adquiridas:
        deficit = consumo - adquiridas
        findings.append(
            {
                'key': 'deficit',
                'severity': 'critical',
                'title': f'{deficit} uso(s) sem cobertura',
                'reason': (
                    f'{produto.nome} possui {adquiridas} licença(s) válida(s), mas {consumo} '
                    f'{produto.get_metrica_display().lower()}(s) consome(m) o produto.'
                ),
                'action': f'Adquira ou libere {deficit} licença(s) e confirme a nova posição contratual.',
                'details': {'owned': adquiridas, 'used': consumo, 'deficit': deficit},
            }
        )

    if direitos_vencidos:
        quantidade_vencida = sum(item.quantidade for item in direitos_vencidos)
        findings.append(
            {
                'key': 'expired',
                'severity': 'critical' if consumo > adquiridas else 'warning',
                'title': f'{len(direitos_vencidos)} direito(s) vencido(s) ainda ativo(s)',
                'reason': (
                    f'{quantidade_vencida} licença(s) venceram e não entram na cobertura válida. '
                    f'O vencimento mais antigo foi em {direitos_vencidos[0].expira_em:%d/%m/%Y}.'
                ),
                'action': 'Registre a renovação ou encerre o direito vencido com uma justificativa.',
                'details': {
                    'entitlement_ids': [item.pk for item in direitos_vencidos],
                    'quantity': quantidade_vencida,
                },
            }
        )

    if proximo_vencimento:
        days_to_expiry = (proximo_vencimento - reference_date).days
        if days_to_expiry <= produto.aviso_renovacao_dias:
            findings.append(
                {
                    'key': 'renewal',
                    'severity': 'critical' if days_to_expiry <= 7 else 'warning',
                    'title': 'Renovação vencida' if days_to_expiry < 0 else f'Renovação em {days_to_expiry} dia(s)',
                    'reason': (
                        f'O direito válido mais próximo vence em {proximo_vencimento:%d/%m/%Y}. '
                        f'O aviso está configurado para {produto.aviso_renovacao_dias} dias.'
                    ),
                    'action': 'Valide a renovação com o fornecedor e anexe o novo contrato ou comprovante.',
                    'details': {'expires_on': proximo_vencimento.isoformat(), 'days': days_to_expiry},
                }
            )

    unused = max(0, saldo)
    if adquiridas >= 5 and unused >= 3 and utilizacao < produto.percentual_alerta_ociosidade:
        findings.append(
            {
                'key': 'waste',
                'severity': 'warning',
                'title': f'{unused} licença(s) sem utilização',
                'reason': (
                    f'A utilização está em {utilizacao}%: {consumo} de {adquiridas} licença(s). '
                    f'O alerta está configurado abaixo de {produto.percentual_alerta_ociosidade}%.'
                ),
                'action': 'Revise atribuições e reduza a próxima renovação se a sobra não for necessária.',
                'details': {'owned': adquiridas, 'used': consumo, 'unused': unused, 'utilization': utilizacao},
            }
        )

    if produto.metrica == MetricaLicencaSoftware.USUARIO and sem_responsavel:
        findings.append(
            {
                'key': 'owner_missing',
                'severity': 'warning',
                'title': f'{len(sem_responsavel)} instalação(ões) sem usuário identificado',
                'reason': 'Há equipamentos com o software, mas sem responsável no cadastro. Eles não entraram no consumo por usuário.',
                'action': 'Defina o responsável dos equipamentos ou crie atribuições manuais para os usuários corretos.',
                'details': {'equipment_ids': sorted(sem_responsavel)},
            }
        )

    status_key = 'healthy' if adquiridas or consumo else 'empty'
    if findings:
        status_key = 'critical' if any(item['severity'] == 'critical' for item in findings) else 'warning'

    return {
        'produto': produto,
        'direitos': direitos,
        'direitos_vencidos': direitos_vencidos,
        'softwares': softwares,
        'atribuicoes': atribuicoes,
        'adquiridas': adquiridas,
        'consumo': consumo,
        'consumidores': consumidores,
        'saldo': saldo,
        'deficit': max(0, -saldo),
        'disponiveis': max(0, saldo),
        'utilizacao': utilizacao,
        'proximo_vencimento': proximo_vencimento,
        'investimento': investimento,
        'sem_responsavel': sem_responsavel,
        'findings': findings,
        'status': STATUS_LICENCA[status_key],
    }


@transaction.atomic
def sincronizar_achados_licenca(produto, *, notify=True, reference_date=None):
    now = timezone.now()
    summary = avaliar_produto_licenca(produto, reference_date=reference_date)
    expected = {item['key']: item for item in summary['findings']} if produto.ativo else {}
    if not produto.ativo:
        summary['findings'] = []
        summary['status'] = STATUS_LICENCA['inactive']
    existing = {item.chave: item for item in produto.achados.select_for_update()}
    newly_active = []

    for key, data in expected.items():
        finding = existing.get(key)
        was_active = bool(finding and finding.ativo)
        if not finding:
            finding = AchadoLicencaSoftware(produto=produto, chave=key, detectado_em=now)
        finding.severidade = data['severity']
        finding.titulo = data['title']
        finding.motivo = data['reason']
        finding.acao_recomendada = data['action']
        finding.detalhes = data['details']
        finding.ativo = True
        finding.verificado_em = now
        finding.resolvido_em = None
        finding.save()
        if not was_active:
            newly_active.append(finding)

    for key, finding in existing.items():
        if key in expected or not finding.ativo:
            continue
        finding.ativo = False
        finding.verificado_em = now
        finding.resolvido_em = now
        finding.save(update_fields=['ativo', 'verificado_em', 'resolvido_em'])

    if notify:
        for finding in newly_active[:5]:
            notificar_admins(
                f'Licenças: {produto.nome}',
                f'{finding.titulo}. {finding.acao_recomendada}',
                reverse('detalhe_produto_licenca', args=[produto.pk]),
            )
    summary['new_findings'] = len(newly_active)
    return summary


def recalcular_achados_licencas(*, notify=True):
    result = {'processed': 0, 'active': 0, 'new': 0}
    for produto in ProdutoLicencaSoftware.objects.filter(ativo=True).iterator():
        summary = sincronizar_achados_licenca(produto, notify=notify)
        result['processed'] += 1
        result['active'] += len(summary['findings'])
        result['new'] += summary['new_findings']
    return result


def resumo_central_licencas(produtos):
    rows = [sincronizar_achados_licenca(produto, notify=False) for produto in produtos]
    return {
        'rows': rows,
        'products': len(rows),
        'owned': sum(row['adquiridas'] for row in rows),
        'used': sum(row['consumo'] for row in rows),
        'deficit': sum(row['deficit'] for row in rows),
        'investment': sum((row['investimento'] for row in rows), start=0),
        'critical': sum(row['status']['key'] == 'critical' for row in rows),
        'warning': sum(row['status']['key'] == 'warning' for row in rows),
        'renewals': sum(
            bool(row['proximo_vencimento'] and row['proximo_vencimento'] <= timezone.localdate() + timedelta(days=60))
            for row in rows
        ),
    }


def registrar_evento_licenca(produto, tipo, descricao, *, user=None, detalhes=None):
    return EventoLicencaSoftware.objects.create(
        produto=produto,
        tipo=tipo,
        descricao=descricao,
        detalhes=detalhes or {},
        realizado_por=user,
    )

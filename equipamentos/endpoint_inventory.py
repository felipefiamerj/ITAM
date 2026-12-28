"""Inventário de software e conformidade dos endpoints Windows."""

import re
import unicodedata
from datetime import datetime, timedelta
from hashlib import sha256

from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from notifications.services import notificar_time_operacional

from .models import (
    AchadoConformidadeEndpoint,
    CampoPoliticaSoftware,
    CategoriaAchadoEndpoint,
    ClassificacaoPoliticaSoftware,
    ConfiguracaoConformidadeEndpoint,
    Equipamento,
    EventoSoftwareEndpoint,
    ModoCorrespondenciaSoftware,
    PoliticaSoftware,
    PosturaEndpoint,
    SoftwareInstalado,
    StatusProtecaoEndpoint,
    TipoEquipamento,
    TipoEventoSoftware,
)

ENDPOINT_TYPES = {
    TipoEquipamento.NOTEBOOK_PADRAO,
    TipoEquipamento.NOTEBOOK_AVANCADO,
    TipoEquipamento.ULTRABOOK,
    TipoEquipamento.DESKTOP_PADRAO,
    TipoEquipamento.DESKTOP_PLUS,
    TipoEquipamento.DESKTOP_AVANCADO,
}


def normalizar_texto(value):
    text = unicodedata.normalize('NFKD', str(value or ''))
    text = ''.join(character for character in text if not unicodedata.combining(character))
    return ' '.join(text.casefold().split())[:255]


def _fingerprint_software(item):
    content = '|'.join(
        [
            normalizar_texto(item.get('name')),
            normalizar_texto(item.get('version')),
            normalizar_texto(item.get('publisher')),
        ]
    )
    return sha256(content.encode('utf-8')).hexdigest()


def _datetime_value(value, fallback):
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = parse_datetime(str(value or ''))
    if not parsed:
        return fallback
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def _date_value(value):
    raw = str(value or '').strip()
    if not raw:
        return None
    if re.fullmatch(r'\d{8}', raw):
        raw = f'{raw[:4]}-{raw[4:6]}-{raw[6:]}'
    return parse_date(raw)


def _int_or_none(value, minimum=0, maximum=None):
    if value in {None, ''}:
        return None
    try:
        parsed = int(float(value))
    except (TypeError, ValueError):
        return None
    parsed = max(minimum, parsed)
    if maximum is not None:
        parsed = min(maximum, parsed)
    return parsed


def _bool_or_none(value):
    if isinstance(value, bool):
        return value
    if value in {1, '1', 'true', 'True', 'sim', 'on'}:
        return True
    if value in {0, '0', 'false', 'False', 'nao', 'off'}:
        return False
    return None


def _protection_status(value):
    value = normalizar_texto(value).replace(' ', '_')
    aliases = {
        'protected': StatusProtecaoEndpoint.PROTEGIDO,
        'protegido': StatusProtecaoEndpoint.PROTEGIDO,
        'attention': StatusProtecaoEndpoint.ATENCAO,
        'atencao': StatusProtecaoEndpoint.ATENCAO,
        'partial': StatusProtecaoEndpoint.ATENCAO,
        'unprotected': StatusProtecaoEndpoint.DESPROTEGIDO,
        'desprotegido': StatusProtecaoEndpoint.DESPROTEGIDO,
        'not_applicable': StatusProtecaoEndpoint.NAO_APLICAVEL,
        'nao_aplicavel': StatusProtecaoEndpoint.NAO_APLICAVEL,
    }
    return aliases.get(value, StatusProtecaoEndpoint.DESCONHECIDO)


def sanitizar_telemetria_endpoint(item):
    """Evita duplicar centenas de softwares no payload do heartbeat."""
    sanitized = dict(item)
    inventory = sanitized.get('endpoint_inventory')
    if not isinstance(inventory, dict):
        return sanitized
    summary = dict(inventory)
    software = summary.pop('software', None)
    if isinstance(software, list):
        summary['software_count'] = len(software)
    sanitized['endpoint_inventory'] = summary
    return sanitized


def _sync_software(equipment, software_items, collected_at):
    normalized_items = {}
    for raw_item in software_items[:3000]:
        if not isinstance(raw_item, dict):
            continue
        name = ' '.join(str(raw_item.get('name') or '').split())[:255]
        if not name:
            continue
        item = {
            'name': name,
            'version': ' '.join(str(raw_item.get('version') or '').split())[:120],
            'publisher': ' '.join(str(raw_item.get('publisher') or '').split())[:180],
            'install_date': raw_item.get('install_date'),
            'source': ' '.join(str(raw_item.get('source') or 'registry').split())[:60],
        }
        item['normalized_name'] = normalizar_texto(name)
        item['fingerprint'] = _fingerprint_software(item)
        normalized_items[item['fingerprint']] = item

    existing = list(equipment.softwares_instalados.all())
    had_baseline = bool(existing)
    existing_by_fingerprint = {software.fingerprint: software for software in existing}
    present_before = [software for software in existing if software.presente]
    present_by_name = {}
    for software in present_before:
        present_by_name.setdefault(software.nome_normalizado, []).append(software)

    incoming_fingerprints = set(normalized_items)
    updated_previous_ids = set()
    installed_count = 0
    updated_count = 0

    for fingerprint, item in normalized_items.items():
        software = existing_by_fingerprint.get(fingerprint)
        if software:
            software.nome = item['name']
            software.versao = item['version']
            software.fornecedor = item['publisher']
            software.data_instalacao = _date_value(item['install_date'])
            software.origem = item['source']
            software.presente = True
            software.visto_ultimo_em = collected_at
            software.removido_em = None
            software.save(
                update_fields=[
                    'nome',
                    'versao',
                    'fornecedor',
                    'data_instalacao',
                    'origem',
                    'presente',
                    'visto_ultimo_em',
                    'removido_em',
                ]
            )
            continue

        software = SoftwareInstalado.objects.create(
            equipamento=equipment,
            nome=item['name'],
            nome_normalizado=item['normalized_name'],
            versao=item['version'],
            fornecedor=item['publisher'],
            data_instalacao=_date_value(item['install_date']),
            origem=item['source'],
            fingerprint=fingerprint,
            presente=True,
            visto_primeiro_em=collected_at,
            visto_ultimo_em=collected_at,
        )
        previous_versions = [
            previous
            for previous in present_by_name.get(item['normalized_name'], [])
            if previous.fingerprint not in incoming_fingerprints
        ]
        if had_baseline and previous_versions:
            updated_previous_ids.update(previous.pk for previous in previous_versions)
            EventoSoftwareEndpoint.objects.create(
                equipamento=equipment,
                software=software,
                tipo=TipoEventoSoftware.ATUALIZADO,
                nome=software.nome,
                versao_anterior=', '.join(sorted({item.versao or '-' for item in previous_versions}))[:120],
                versao_atual=software.versao,
                fornecedor=software.fornecedor,
                detectado_em=collected_at,
            )
            updated_count += 1
        elif had_baseline:
            EventoSoftwareEndpoint.objects.create(
                equipamento=equipment,
                software=software,
                tipo=TipoEventoSoftware.INSTALADO,
                nome=software.nome,
                versao_atual=software.versao,
                fornecedor=software.fornecedor,
                detectado_em=collected_at,
            )
            installed_count += 1

    removed_count = 0
    for software in present_before:
        if software.fingerprint in incoming_fingerprints:
            continue
        software.presente = False
        software.removido_em = collected_at
        software.save(update_fields=['presente', 'removido_em'])
        if software.pk not in updated_previous_ids:
            EventoSoftwareEndpoint.objects.create(
                equipamento=equipment,
                software=software,
                tipo=TipoEventoSoftware.REMOVIDO,
                nome=software.nome,
                versao_anterior=software.versao,
                fornecedor=software.fornecedor,
                detectado_em=collected_at,
            )
            removed_count += 1

    return {
        'total': len(normalized_items),
        'installed': installed_count,
        'updated': updated_count,
        'removed': removed_count,
        'baseline_created': not had_baseline,
    }


def _version_parts(value):
    parts = []
    for part in re.findall(r'\d+|[a-zA-Z]+', str(value or '')):
        parts.append((0, int(part)) if part.isdigit() else (1, part.casefold()))
    return tuple(parts)


def versao_inferior(current, minimum):
    if not current or not minimum:
        return False
    return _version_parts(current) < _version_parts(minimum)


def politica_corresponde(policy, software):
    source = software.nome if policy.campo == CampoPoliticaSoftware.NOME else software.fornecedor
    source = normalizar_texto(source)
    expected = normalizar_texto(policy.valor)
    if policy.modo == ModoCorrespondenciaSoftware.EXATO:
        return source == expected
    return expected in source


def classificar_software(software, policies):
    matches = [policy for policy in policies if politica_corresponde(policy, software)]
    priority = {
        ClassificacaoPoliticaSoftware.PROIBIDO: 0,
        ClassificacaoPoliticaSoftware.OBRIGATORIO: 1,
        ClassificacaoPoliticaSoftware.PERMITIDO: 2,
    }
    matches.sort(key=lambda policy: (priority[policy.classificacao], policy.pk))
    policy = matches[0] if matches else None
    if not policy:
        return {'key': 'unclassified', 'label': 'Sem classificação', 'status': 'unknown', 'policy': None}
    status = {
        ClassificacaoPoliticaSoftware.PROIBIDO: 'critical',
        ClassificacaoPoliticaSoftware.OBRIGATORIO: 'healthy',
        ClassificacaoPoliticaSoftware.PERMITIDO: 'healthy',
    }[policy.classificacao]
    if policy.versao_minima and versao_inferior(software.versao, policy.versao_minima):
        return {'key': 'outdated', 'label': 'Versão abaixo da política', 'status': 'warning', 'policy': policy}
    return {'key': policy.classificacao, 'label': policy.get_classificacao_display(), 'status': status, 'policy': policy}


def _finding(key, category, severity, title, reason, action, details=None):
    return {
        'key': key,
        'category': category,
        'severity': severity,
        'title': title,
        'reason': reason,
        'action': action,
        'details': details or {},
    }


def avaliar_endpoint(equipment, configuration=None, policies=None, now=None):
    now = now or timezone.now()
    configuration = configuration or ConfiguracaoConformidadeEndpoint.atual()
    policies = list(policies if policies is not None else PoliticaSoftware.objects.filter(ativa=True))
    try:
        posture = equipment.postura_endpoint
    except PosturaEndpoint.DoesNotExist:
        posture = None
    software = list(equipment.softwares_instalados.filter(presente=True))
    findings = []

    if not posture:
        if equipment.monitoramento_ativo:
            title = 'Inventário de segurança ainda não recebido'
            reason = 'O heartbeat funciona, mas esta versão do agente ainda não enviou Windows, antivírus, BitLocker e softwares.'
            action = 'Atualize o agente Windows e execute uma coleta completa neste equipamento.'
        else:
            title = 'Agente Windows não configurado'
            reason = 'Este notebook ou desktop ainda não envia heartbeat nem inventário automático.'
            action = 'Crie um agente vinculado ao patrimônio e instale-o no equipamento.'
        findings.append(
            _finding(
                'collection:missing',
                CategoriaAchadoEndpoint.COLETA,
                'warning',
                title,
                reason,
                action,
            )
        )
        return findings

    age = now - posture.coletado_em
    maximum_age = timedelta(hours=configuration.idade_maxima_coleta_horas)
    if age > maximum_age:
        hours = max(1, int(age.total_seconds() // 3600))
        findings.append(
            _finding(
                'collection:stale',
                CategoriaAchadoEndpoint.COLETA,
                'critical' if age > maximum_age * 2 else 'warning',
                'Inventário de segurança desatualizado',
                f'A última coleta completa ocorreu há {hours} hora(s); o limite configurado é {configuration.idade_maxima_coleta_horas}.',
                'Verifique a tarefa do agente e force uma nova coleta de inventário.',
            )
        )

    if configuration.exigir_antivirus:
        if posture.antivirus_status == StatusProtecaoEndpoint.DESPROTEGIDO:
            findings.append(
                _finding(
                    'antivirus:unprotected',
                    CategoriaAchadoEndpoint.ANTIVIRUS,
                    'critical',
                    'Antivírus sem proteção ativa',
                    'O Windows informou que não há um antivírus ativo e atualizado.',
                    'Ative ou corrija o antivírus e confirme a atualização das assinaturas.',
                )
            )
        elif posture.antivirus_status == StatusProtecaoEndpoint.ATENCAO:
            findings.append(
                _finding(
                    'antivirus:attention',
                    CategoriaAchadoEndpoint.ANTIVIRUS,
                    'warning',
                    'Antivírus precisa de atenção',
                    'Existe proteção instalada, mas ela está desatualizada ou parcialmente ativa.',
                    'Abra o antivírus no equipamento e conclua a atualização ou reativação indicada.',
                )
            )
        elif posture.antivirus_status == StatusProtecaoEndpoint.DESCONHECIDO:
            findings.append(
                _finding(
                    'antivirus:unknown',
                    CategoriaAchadoEndpoint.ANTIVIRUS,
                    'warning',
                    'Antivírus não verificado',
                    'O agente não conseguiu confirmar o estado do antivírus.',
                    'Confira o resultado do coletor e as permissões da tarefa do agente.',
                )
            )

    if configuration.exigir_bitlocker:
        if posture.bitlocker_status == StatusProtecaoEndpoint.DESPROTEGIDO:
            findings.append(
                _finding(
                    'bitlocker:unprotected',
                    CategoriaAchadoEndpoint.BITLOCKER,
                    'critical',
                    'Disco do Windows sem proteção BitLocker',
                    'A unidade do sistema foi identificada sem criptografia protegida.',
                    'Ative o BitLocker conforme a política da empresa e guarde a chave de recuperação.',
                )
            )
        elif posture.bitlocker_status == StatusProtecaoEndpoint.ATENCAO:
            findings.append(
                _finding(
                    'bitlocker:attention',
                    CategoriaAchadoEndpoint.BITLOCKER,
                    'warning',
                    'Criptografia BitLocker incompleta',
                    'A criptografia está parcial ou com a proteção suspensa.',
                    'Conclua a criptografia e confirme que a proteção da unidade está ativa.',
                )
            )
        elif posture.bitlocker_status == StatusProtecaoEndpoint.DESCONHECIDO:
            findings.append(
                _finding(
                    'bitlocker:unknown',
                    CategoriaAchadoEndpoint.BITLOCKER,
                    'warning',
                    'BitLocker não verificado',
                    'O agente não conseguiu consultar a criptografia da unidade do Windows.',
                    'Confira o resultado do coletor e execute o agente com privilégios de sistema.',
                )
            )

    if posture.atualizacoes_pendentes is None:
        findings.append(
            _finding(
                'windows:updates_unknown',
                CategoriaAchadoEndpoint.WINDOWS,
                'warning',
                'Atualizações do Windows não verificadas',
                'A quantidade de atualizações pendentes não pôde ser consultada.',
                'Verifique o serviço Windows Update e execute uma nova coleta completa.',
            )
        )
    elif posture.atualizacoes_pendentes > configuration.limite_atualizacoes_pendentes:
        findings.append(
            _finding(
                'windows:updates_pending',
                CategoriaAchadoEndpoint.WINDOWS,
                'critical'
                if posture.atualizacoes_pendentes > max(10, configuration.limite_atualizacoes_pendentes * 2)
                else 'warning',
                'Windows com atualizações pendentes',
                f'{posture.atualizacoes_pendentes} atualização(ões) aguardam instalação; o limite é {configuration.limite_atualizacoes_pendentes}.',
                'Agende a instalação das atualizações e reinicie o equipamento quando solicitado.',
                {'pending_count': posture.atualizacoes_pendentes},
            )
        )
    if posture.reinicializacao_pendente:
        findings.append(
            _finding(
                'windows:reboot_pending',
                CategoriaAchadoEndpoint.WINDOWS,
                'warning',
                'Windows aguardando reinicialização',
                'Uma atualização ou alteração do sistema só será concluída após reiniciar.',
                'Combine uma janela com o usuário e reinicie o equipamento.',
            )
        )
    if configuration.build_minimo_windows:
        if not posture.os_build:
            findings.append(
                _finding(
                    'windows:build_unknown',
                    CategoriaAchadoEndpoint.WINDOWS,
                    'warning',
                    'Build do Windows não identificado',
                    'Existe um build mínimo configurado, mas o agente não informou o build atual.',
                    'Execute uma nova coleta e confira o acesso ao Win32_OperatingSystem.',
                )
            )
        elif versao_inferior(posture.os_build, configuration.build_minimo_windows):
            findings.append(
                _finding(
                    'windows:build_outdated',
                    CategoriaAchadoEndpoint.WINDOWS,
                    'critical',
                    'Build do Windows abaixo do mínimo',
                    f'O equipamento está no build {posture.os_build}; o mínimo definido é {configuration.build_minimo_windows}.',
                    'Planeje a atualização de versão do Windows para este equipamento.',
                )
            )

    required_policies = [policy for policy in policies if policy.classificacao == ClassificacaoPoliticaSoftware.OBRIGATORIO]
    for policy in required_policies:
        matching = [item for item in software if politica_corresponde(policy, item)]
        if not matching:
            findings.append(
                _finding(
                    f'software:required:{policy.pk}',
                    CategoriaAchadoEndpoint.SOFTWARE,
                    policy.severidade,
                    f'Software obrigatório ausente: {policy.titulo}',
                    f'Nenhum software instalado corresponde à regra “{policy.valor}”.',
                    policy.acao_recomendada or 'Instale o software obrigatório e aguarde a próxima coleta do agente.',
                    {'policy_id': policy.pk},
                )
            )

    for item in software:
        classification = classificar_software(item, policies)
        policy = classification['policy']
        if policy and policy.classificacao == ClassificacaoPoliticaSoftware.PROIBIDO:
            findings.append(
                _finding(
                    f'software:prohibited:{item.fingerprint}',
                    CategoriaAchadoEndpoint.SOFTWARE,
                    policy.severidade,
                    f'Software proibido: {item.nome}',
                    f'{item.nome} {item.versao or "sem versão"} corresponde à política “{policy.titulo}”.',
                    policy.acao_recomendada or 'Valide a necessidade e remova o software do equipamento.',
                    {'software_id': item.pk, 'policy_id': policy.pk},
                )
            )
        elif policy and policy.versao_minima and versao_inferior(item.versao, policy.versao_minima):
            findings.append(
                _finding(
                    f'software:outdated:{item.fingerprint}:{policy.pk}',
                    CategoriaAchadoEndpoint.SOFTWARE,
                    policy.severidade,
                    f'Software abaixo da versão mínima: {item.nome}',
                    f'Versão detectada: {item.versao or "não informada"}. Versão mínima: {policy.versao_minima}.',
                    policy.acao_recomendada or f'Atualize {item.nome} para a versão {policy.versao_minima} ou superior.',
                    {'software_id': item.pk, 'policy_id': policy.pk},
                )
            )
        elif not policy and configuration.exigir_software_classificado:
            findings.append(
                _finding(
                    f'software:unclassified:{item.fingerprint}',
                    CategoriaAchadoEndpoint.SOFTWARE,
                    'warning',
                    f'Software sem classificação: {item.nome}',
                    'Nenhuma política ativa informa se este software é permitido, obrigatório ou proibido.',
                    'Revise o software e crie uma política para classificá-lo.',
                    {'software_id': item.pk},
                )
            )
    return findings


@transaction.atomic
def sincronizar_achados_endpoint(equipment, *, notify=True, now=None):
    now = now or timezone.now()
    expected = {finding['key']: finding for finding in avaliar_endpoint(equipment, now=now)}
    existing = {finding.chave: finding for finding in equipment.achados_endpoint.select_for_update()}
    newly_critical = []

    for key, data in expected.items():
        finding = existing.get(key)
        was_active = bool(finding and finding.ativo)
        if not finding:
            finding = AchadoConformidadeEndpoint(equipamento=equipment, chave=key, detectado_em=now)
        finding.categoria = data['category']
        finding.severidade = data['severity']
        finding.titulo = data['title']
        finding.motivo = data['reason']
        finding.acao_recomendada = data['action']
        finding.detalhes = data['details']
        finding.ativo = True
        finding.verificado_em = now
        finding.resolvido_em = None
        finding.save()
        if data['severity'] == 'critical' and not was_active:
            newly_critical.append(finding)

    for key, finding in existing.items():
        if key in expected or not finding.ativo:
            continue
        finding.ativo = False
        finding.verificado_em = now
        finding.resolvido_em = now
        finding.save(update_fields=['ativo', 'verificado_em', 'resolvido_em'])

    if notify:
        for finding in newly_critical[:5]:
            notificar_time_operacional(
                f'Endpoint crítico: {equipment.id_patrimonio}',
                f'{finding.titulo}. {finding.acao_recomendada}',
                reverse('detalhe_endpoint', args=[equipment.id_patrimonio]),
            )
    return {'active': len(expected), 'new_critical': len(newly_critical)}


def recalcular_achados_endpoints(*, notify=False):
    processed = 0
    active = 0
    queryset = Equipamento.objects.filter(tipo__in=ENDPOINT_TYPES).filter(
        models.Q(monitoramento_ativo=True) | models.Q(postura_endpoint__isnull=False)
    )
    for equipment in queryset.iterator():
        result = sincronizar_achados_endpoint(equipment, notify=notify)
        processed += 1
        active += result['active']
    return {'processed': processed, 'active': active}


@transaction.atomic
def sincronizar_inventario_endpoint(equipment, inventory):
    if not isinstance(inventory, dict):
        return None
    now = timezone.now()
    collected_at = _datetime_value(inventory.get('collected_at'), now)
    operating_system = inventory.get('operating_system') if isinstance(inventory.get('operating_system'), dict) else {}
    updates = inventory.get('windows_updates') if isinstance(inventory.get('windows_updates'), dict) else {}
    bitlocker = inventory.get('bitlocker') if isinstance(inventory.get('bitlocker'), dict) else {}
    antivirus = inventory.get('antivirus') if isinstance(inventory.get('antivirus'), dict) else {}
    collectors = inventory.get('collectors') if isinstance(inventory.get('collectors'), dict) else {}
    antivirus_products = antivirus.get('products') if isinstance(antivirus.get('products'), list) else []
    antivirus_products = sorted(
        antivirus_products,
        key=lambda product: (not bool(product.get('enabled')), not bool(product.get('up_to_date')))
        if isinstance(product, dict)
        else (True, True),
    )

    posture, _created = PosturaEndpoint.objects.update_or_create(
        equipamento=equipment,
        defaults={
            'os_nome': str(operating_system.get('caption') or '')[:180],
            'os_versao': str(operating_system.get('version') or '')[:80],
            'os_build': str(operating_system.get('build') or '')[:40],
            'arquitetura': str(operating_system.get('architecture') or '')[:40],
            'ultima_inicializacao_em': _datetime_value(operating_system.get('last_boot_at'), None),
            'atualizacoes_pendentes': _int_or_none(updates.get('pending_count')),
            'reinicializacao_pendente': _bool_or_none(updates.get('reboot_required')),
            'bitlocker_status': _protection_status(bitlocker.get('status')),
            'bitlocker_percentual': _int_or_none(bitlocker.get('encryption_percentage'), maximum=100),
            'antivirus_status': _protection_status(antivirus.get('status')),
            'antivirus_produtos': antivirus_products,
            'coletores': collectors,
            'coletado_em': collected_at,
        },
    )

    software_result = None
    software_items = inventory.get('software')
    software_collector = collectors.get('software')
    collector_ok = software_collector == 'ok' or (
        isinstance(software_collector, dict) and software_collector.get('status') == 'ok'
    )
    if isinstance(software_items, list) and (collector_ok or software_collector is None):
        software_result = _sync_software(equipment, software_items, collected_at)
        from .tasks import verificar_licencas_software_task

        transaction.on_commit(verificar_licencas_software_task.delay)

    findings_result = sincronizar_achados_endpoint(equipment, now=collected_at)
    return {
        'posture': posture,
        'software': software_result,
        'findings': findings_result,
    }

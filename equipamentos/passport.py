import hashlib
import json
from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from .models import (
    Equipamento,
    MotivoVersaoPassaporte,
    PlanoAcaoConformidade,
    TipoDocumentoEquipamento,
    VersaoPassaporteEquipamento,
)

PASSPORT_SCHEMA_VERSION = 3


def _iso(value):
    return value.isoformat() if value else None


def _decimal(value):
    return str(value.quantize(Decimal('0.01'))) if value is not None else None


def _user_payload(user):
    if not user:
        return None
    name = getattr(user, 'nome_completo', '') or getattr(user, 'get_full_name', lambda: '')()
    return {
        'id': user.pk,
        'matricula': getattr(user, 'matricula', '') or '',
        'nome': name or str(user),
    }


def _term_payload(chamado):
    try:
        aceite = chamado.aceite_digital
    except ObjectDoesNotExist:
        return None
    return {
        'status': aceite.status,
        'assinante': aceite.nome_assinante,
        'matricula': aceite.matricula_assinante,
        'documento_hash': aceite.documento_hash,
        'assinado_em': _iso(aceite.assinado_em),
    }


def build_asset_passport_payload(equipamento):
    documentos = [
        {
            'id': documento.pk,
            'tipo': documento.tipo,
            'nome': documento.nome_original,
            'hash_sha256': documento.hash_sha256,
            'tamanho_bytes': documento.tamanho_bytes,
            'emitido_por': _user_payload(documento.enviado_por),
            'emitido_em': _iso(documento.created_at),
        }
        for documento in equipamento.documentos.select_related('enviado_por').order_by('id')
    ]
    movimentacoes = [
        {
            'id': movimento.pk,
            'tipo': movimento.tipo,
            'descricao': movimento.descricao,
            'usuario_anterior': _user_payload(movimento.usuario_anterior),
            'usuario_novo': _user_payload(movimento.usuario_novo),
            'realizado_por': _user_payload(movimento.realizado_por),
            'chamado_id': movimento.chamado_id,
            'fornecedor_manutencao': movimento.fornecedor_manutencao,
            'custo_manutencao': _decimal(movimento.custo_manutencao),
            'realizado_em': _iso(movimento.created_at),
        }
        for movimento in equipamento.movimentacoes.select_related(
            'usuario_anterior',
            'usuario_novo',
            'realizado_por',
        ).order_by('id')
    ]
    inventarios = [
        {
            'id': leitura.pk,
            'campanha_id': leitura.campanha_id,
            'campanha': leitura.campanha.titulo,
            'resultado': leitura.resultado,
            'local': {
                'site': leitura.site_campanha,
                'setor': leitura.setor_campanha,
                'andar_sala': leitura.andar_sala_campanha,
            },
            'lido_por': _user_payload(leitura.lido_por),
            'lido_em': _iso(leitura.lido_em),
        }
        for leitura in equipamento.leituras_inventario_fisico.select_related('campanha', 'lido_por').order_by('id')
    ]
    divergencias = [
        {
            'id': divergencia.pk,
            'campo': divergencia.campo,
            'valor_cadastrado': divergencia.valor_cadastrado,
            'valor_detectado': divergencia.valor_detectado,
            'ativa': divergencia.ativa,
            'detectada_em': _iso(divergencia.detectada_em),
            'resolvida_em': _iso(divergencia.resolvida_em),
        }
        for divergencia in equipamento.divergencias_inventario.order_by('id')
    ]
    entregas = []
    for item in equipamento.itens_chamado_entregues.select_related(
        'chamado',
        'chamado__aceite_digital',
        'entregue_por',
    ).order_by('id'):
        entregas.append(
            {
                'item_id': item.pk,
                'chamado_id': item.chamado_id,
                'titulo': item.chamado.titulo,
                'entregue_por': _user_payload(item.entregue_por),
                'entregue_em': _iso(item.entregue_em),
                'termo': _term_payload(item.chamado),
            }
        )
    planos_conformidade = [
        {
            'id': plano.pk,
            'origem': plano.origem,
            'controle': plano.controle,
            'titulo': plano.titulo,
            'severidade': plano.severidade,
            'status': plano.status,
            'responsavel': _user_payload(plano.responsavel),
            'prazo': _iso(plano.prazo),
            'acao': plano.acao,
            'evidencia': plano.evidencia,
            'detectado_em': _iso(plano.detectado_em),
            'concluido_em': _iso(plano.concluido_em),
            'atualizado_em': _iso(plano.updated_at),
        }
        for plano in PlanoAcaoConformidade.objects.filter(equipamento=equipamento)
        .select_related('responsavel')
        .order_by('id')
    ]

    agente = equipamento.last_telemetria_agente
    return {
        'schema_version': PASSPORT_SCHEMA_VERSION,
        'identificacao': {
            'patrimonio': equipamento.id_patrimonio,
            'tipo': equipamento.tipo,
            'tipo_descricao': equipamento.tipo_display,
            'marca': equipamento.marca,
            'modelo': equipamento.modelo,
            'service_tag': equipamento.service_tag,
            'numero_serie': equipamento.numero_serie,
            'imei': equipamento.imei,
            'especificacoes': equipamento.especificacoes,
            'criado_em': _iso(equipamento.created_at),
            'criado_por': _user_payload(equipamento.criado_por),
        },
        'custodia': {
            'status': equipamento.status,
            'condicao': equipamento.condicao,
            'responsavel': _user_payload(equipamento.responsavel),
            'atribuido_em': _iso(equipamento.data_atribuicao),
            'site': equipamento.site,
            'setor': equipamento.setor,
            'andar_sala': equipamento.andar_sala,
        },
        'ciclo_vida': {
            'data_aquisicao': _iso(equipamento.data_aquisicao),
            'valor_aquisicao': _decimal(equipamento.valor_aquisicao),
            'fornecedor': equipamento.fornecedor,
            'garantia_ate': _iso(equipamento.garantia_ate),
            'vida_util_estimada_meses': equipamento.vida_util_estimada_meses,
            'substituicao_prevista': _iso(equipamento.data_prevista_substituicao),
            'custo_acumulado_manutencao': _decimal(equipamento.custo_acumulado_manutencao),
        },
        'monitoramento': {
            'monitoramento_ativo': equipamento.monitoramento_ativo,
            'agente': {
                'nome': agente.nome,
                'versao': agente.versao_agente,
                'assinatura_obrigatoria': agente.signature_required,
            }
            if agente
            else None,
        },
        'evidencias': {
            'documentos': documentos,
            'movimentacoes': movimentacoes,
            'inventarios': inventarios,
            'divergencias': divergencias,
            'entregas_e_termos': entregas,
            'planos_conformidade': planos_conformidade,
        },
    }


def passport_payload_hash(payload):
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def _registry_hash(*, payload_hash, previous_hash, version, issued_at, reason):
    record = {
        'emitido_em': issued_at.isoformat(),
        'hash_anterior': previous_hash,
        'motivo': reason,
        'payload_hash': payload_hash,
        'versao': version,
    }
    return passport_payload_hash(record)


@transaction.atomic
def issue_passport_version(equipamento, *, user=None, reason=MotivoVersaoPassaporte.MANUAL, summary=''):
    equipamento = Equipamento.objects.select_for_update().get(pk=equipamento.pk)
    payload = build_asset_passport_payload(equipamento)
    payload_hash = passport_payload_hash(payload)
    latest = equipamento.versoes_passaporte.select_for_update().order_by('-versao').first()
    if latest and latest.payload_hash == payload_hash:
        return latest, False

    version = (latest.versao if latest else 0) + 1
    previous_hash = latest.hash_registro if latest else ''
    issued_at = timezone.now()
    issuer = user if user and getattr(user, 'is_authenticated', False) else None
    snapshot = VersaoPassaporteEquipamento.objects.create(
        equipamento=equipamento,
        versao=version,
        motivo=reason,
        resumo=(summary or '')[:180],
        payload=payload,
        payload_hash=payload_hash,
        hash_anterior=previous_hash,
        hash_registro=_registry_hash(
            payload_hash=payload_hash,
            previous_hash=previous_hash,
            version=version,
            issued_at=issued_at,
            reason=reason,
        ),
        emitido_por=issuer,
        emitido_em=issued_at,
    )
    return snapshot, True


def verify_passport_chain(equipamento, *, current_payload=None):
    previous_hash = ''
    expected_version = 1
    snapshots = list(equipamento.versoes_passaporte.order_by('versao'))
    valid = True
    for snapshot in snapshots:
        stored_payload_hash = passport_payload_hash(snapshot.payload)
        expected_registry_hash = _registry_hash(
            payload_hash=snapshot.payload_hash,
            previous_hash=snapshot.hash_anterior,
            version=snapshot.versao,
            issued_at=snapshot.emitido_em,
            reason=snapshot.motivo,
        )
        if (
            snapshot.versao != expected_version
            or snapshot.hash_anterior != previous_hash
            or snapshot.payload_hash != stored_payload_hash
            or snapshot.hash_registro != expected_registry_hash
        ):
            valid = False
            break
        previous_hash = snapshot.hash_registro
        expected_version += 1

    current_payload = current_payload or build_asset_passport_payload(equipamento)
    current_hash = passport_payload_hash(current_payload)
    latest = snapshots[-1] if snapshots else None
    return {
        'valida': valid and bool(snapshots),
        'total_versoes': len(snapshots),
        'ultima_versao': latest,
        'dados_atualizados': bool(latest and latest.payload_hash == current_hash),
        'hash_atual': current_hash,
    }


def passport_completeness(equipamento):
    has_identifier = bool(equipamento.numero_serie or equipamento.service_tag or equipamento.imei)
    checks = [
        ('Marca', bool(equipamento.marca)),
        ('Modelo', bool(equipamento.modelo)),
        ('Identificador do fabricante', has_identifier),
        ('Site', bool(equipamento.site)),
        ('Setor', bool(equipamento.setor)),
        ('Data de aquisição', bool(equipamento.data_aquisicao)),
        ('Valor de aquisição', equipamento.valor_aquisicao is not None),
        ('Fornecedor', bool(equipamento.fornecedor)),
        ('Garantia', bool(equipamento.garantia_ate)),
        ('Movimentação de origem', equipamento.movimentacoes.exists()),
        (
            'Nota fiscal',
            equipamento.documentos.filter(tipo=TipoDocumentoEquipamento.NOTA_FISCAL).exists(),
        ),
    ]
    if equipamento.status == 'em_uso':
        checks.append(('Responsavel atual', bool(equipamento.responsavel_id)))
    completed = sum(1 for _, ok in checks if ok)
    percentage = round((completed / len(checks)) * 100) if checks else 100
    return {
        'percentual': percentage,
        'preenchidos': completed,
        'total': len(checks),
        'pendencias': [label for label, ok in checks if not ok],
    }


def build_passport_timeline(equipamento):
    events = [
        {
            'data': equipamento.created_at,
            'titulo': 'Ativo cadastrado',
            'descricao': f'{equipamento.tipo_display} registrado como {equipamento.id_patrimonio}.',
            'icone': 'fa-box-archive',
            'tom': 'info',
            'link': '',
        }
    ]
    for movimento in equipamento.movimentacoes.select_related('realizado_por', 'chamado').all():
        events.append(
            {
                'data': movimento.created_at,
                'titulo': movimento.get_tipo_display(),
                'descricao': movimento.descricao,
                'icone': 'fa-right-left',
                'tom': 'primary',
                'link': reverse('detalhe_chamado', args=[movimento.chamado_id]) if movimento.chamado_id else '',
            }
        )
    for documento in equipamento.documentos.select_related('enviado_por').all():
        events.append(
            {
                'data': documento.created_at,
                'titulo': documento.get_tipo_display(),
                'descricao': documento.nome_original,
                'icone': 'fa-file-lines',
                'tom': 'success',
                'link': documento.arquivo.url,
            }
        )
    for leitura in equipamento.leituras_inventario_fisico.select_related('campanha').all():
        events.append(
            {
                'data': leitura.lido_em,
                'titulo': f'Inventário: {leitura.get_resultado_display()}',
                'descricao': leitura.campanha.titulo,
                'icone': 'fa-qrcode',
                'tom': 'warning' if leitura.resultado == 'local_divergente' else 'success',
                'link': reverse('detalhe_campanha_inventario_fisico', args=[leitura.campanha_id]),
            }
        )
    for item in equipamento.itens_chamado_entregues.select_related('chamado').all():
        events.append(
            {
                'data': item.entregue_em or item.created_at,
                'titulo': f'Entrega vinculada ao chamado #{item.chamado_id}',
                'descricao': item.chamado.titulo,
                'icone': 'fa-box-open',
                'tom': 'primary',
                'link': reverse('detalhe_chamado', args=[item.chamado_id]),
            }
        )
    for plano in equipamento.planos_conformidade.select_related('responsavel').all():
        events.append(
            {
                'data': plano.updated_at,
                'titulo': f'Conformidade: {plano.get_status_display()}',
                'descricao': plano.titulo,
                'icone': 'fa-list-check',
                'tom': 'warning' if plano.atrasado else 'info',
                'link': reverse(
                    'plano_acao_conformidade',
                    args=[equipamento.id_patrimonio, plano.origem, plano.controle],
                ),
            }
        )
    if equipamento.last_seen_at:
        events.append(
            {
                'data': equipamento.last_seen_at,
                'titulo': 'Último heartbeat confirmado',
                'descricao': equipamento.get_monitoramento_status_display(),
                'icone': 'fa-heart-pulse',
                'tom': 'success' if equipamento.monitoramento_status == 'online' else 'warning',
                'link': '',
            }
        )
    return sorted(events, key=lambda item: item['data'] or timezone.now(), reverse=True)[:100]

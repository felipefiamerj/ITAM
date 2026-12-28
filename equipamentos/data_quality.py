import hashlib

from auditlog.context import disable_auditlog
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from dashboard.backup_service import create_verified_backup
from dashboard.models import BackupConfiguration

from .models import (
    AgenteMonitoramento,
    AlertaCicloVida,
    ClassificacaoLote,
    DivergenciaInventario,
    DocumentoEquipamento,
    Equipamento,
    LeituraInventarioFisico,
    MovimentacaoEquipamento,
    OperacaoHigieneDados,
    PlanoAcaoConformidade,
    StatusOperacaoHigiene,
    TelemetriaEvento,
    VersaoPassaporteEquipamento,
)

CLEANUP_BATCH_SIZE = 1000
ACTIVE_OPERATION_STATUSES = {
    StatusOperacaoHigiene.AGUARDANDO,
    StatusOperacaoHigiene.BACKUP,
    StatusOperacaoHigiene.LIMPANDO,
}
BLOCKING_IMPACT_KEYS = {
    'agentes',
    'telemetria',
    'leituras_fisicas',
    'documentos',
    'planos_conformidade',
    'passaportes',
}


class DataQualityError(RuntimeError):
    pass


def calculate_batch_file_hash(lote):
    if not lote.arquivo:
        raise DataQualityError('O arquivo original do lote nao esta disponivel.')
    digest = hashlib.sha256()
    try:
        with lote.arquivo.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
    except OSError as exc:
        raise DataQualityError('Nao foi possivel ler o arquivo original do lote.') from exc
    return digest.hexdigest()


def batch_file_integrity(lote):
    try:
        current_hash = calculate_batch_file_hash(lote)
    except DataQualityError as exc:
        return {'valid': False, 'current_hash': '', 'message': str(exc)}
    expected_hash = (lote.arquivo_sha256 or '').lower()
    if not expected_hash:
        return {
            'valid': False,
            'current_hash': current_hash,
            'message': 'O lote legado ainda nao possui uma assinatura registrada.',
        }
    if current_hash != expected_hash:
        return {
            'valid': False,
            'current_hash': current_hash,
            'message': 'O arquivo original foi alterado depois da importacao.',
        }
    return {'valid': True, 'current_hash': current_hash, 'message': 'Arquivo original integro.'}


def batch_assets(lote):
    return Equipamento.objects.filter(lote_origem=lote)


def batch_impact(lote):
    from chamados.models import Chamado, ChamadoItemSolicitado
    from estoque.models import ReservaEstoque

    assets = batch_assets(lote)
    impact = {
        'equipamentos': assets.count(),
        'movimentacoes': MovimentacaoEquipamento.objects.filter(equipamento__in=assets).count(),
        'alertas_ciclo_vida': AlertaCicloVida.objects.filter(equipamento__in=assets).count(),
        'divergencias': DivergenciaInventario.objects.filter(equipamento__in=assets).count(),
        'telemetria': TelemetriaEvento.objects.filter(equipamento__in=assets).count(),
        'agentes': AgenteMonitoramento.objects.filter(equipamento_vinculado__in=assets).count(),
        'leituras_fisicas': LeituraInventarioFisico.objects.filter(equipamento__in=assets).count(),
        'documentos': DocumentoEquipamento.objects.filter(equipamento__in=assets).count(),
        'planos_conformidade': PlanoAcaoConformidade.objects.filter(equipamento__in=assets).count(),
        'passaportes': VersaoPassaporteEquipamento.objects.filter(equipamento__in=assets).count(),
    }
    impact['chamados'] = Chamado.objects.filter(
        Q(equipamento__in=assets) | Q(itens_solicitados__equipamento_entregue__in=assets)
    ).distinct().count()
    impact['itens_entregues'] = ChamadoItemSolicitado.objects.filter(equipamento_entregue__in=assets).count()
    impact['reservas'] = ReservaEstoque.objects.filter(equipamento__in=assets).count()
    impact['bloqueios'] = sum(impact[key] for key in BLOCKING_IMPACT_KEYS)
    return impact


def batch_samples(lote, limit=8):
    return list(
        batch_assets(lote)
        .select_related('responsavel')
        .order_by('id_patrimonio')
        .values('id_patrimonio', 'tipo', 'marca', 'modelo', 'status', 'site')[:limit]
    )


def operation_payload(operation):
    return {
        'id': str(operation.pk),
        'status': operation.status,
        'status_label': operation.get_status_display(),
        'total': operation.total_previsto,
        'removed': operation.total_removido,
        'progress': operation.progresso_percentual,
        'backup_manifest': operation.manifesto_backup,
        'error': operation.erro,
        'complete': operation.status == StatusOperacaoHigiene.CONCLUIDA,
        'failed': operation.status == StatusOperacaoHigiene.FALHOU,
    }


def _update_operation(operation, **fields):
    for field, value in fields.items():
        setattr(operation, field, value)
    operation.save(update_fields=[*fields, 'updated_at'])


def _validate_operation(operation):
    operation.lote.refresh_from_db()
    if operation.lote.classificacao != ClassificacaoLote.ARTIFICIAL:
        raise DataQualityError('O lote deixou de estar classificado como dado artificial.')
    integrity = batch_file_integrity(operation.lote)
    if not integrity['valid'] or integrity['current_hash'] != operation.arquivo_sha256:
        raise DataQualityError(integrity['message'])
    current_impact = batch_impact(operation.lote)
    if current_impact['equipamentos'] != operation.total_previsto:
        raise DataQualityError('O lote mudou depois da confirmacao. Refaca a analise antes de excluir.')
    if current_impact['bloqueios']:
        raise DataQualityError(
            'A limpeza foi bloqueada porque existem agentes, telemetria ou evidencias imutaveis vinculadas.'
        )
    return current_impact


def execute_cleanup_operation(operation_id):
    operation = OperacaoHigieneDados.objects.select_related('lote').get(pk=operation_id)
    if operation.status != StatusOperacaoHigiene.AGUARDANDO:
        return operation_payload(operation)

    _update_operation(
        operation,
        status=StatusOperacaoHigiene.BACKUP,
        iniciado_em=timezone.now(),
        erro='',
    )
    try:
        _validate_operation(operation)
        configuration = BackupConfiguration.load()
        backup_set = create_verified_backup(retention_days=configuration.retention_days)
        _update_operation(operation, manifesto_backup=backup_set.manifest_file)

        _validate_operation(operation)
        _update_operation(operation, status=StatusOperacaoHigiene.LIMPANDO)
        qr_names = []
        removed = 0
        with transaction.atomic(), disable_auditlog():
            while True:
                rows = list(
                    batch_assets(operation.lote)
                    .order_by('pk')
                    .values_list('pk', 'qr_code')[:CLEANUP_BATCH_SIZE]
                )
                if not rows:
                    break
                ids = [row[0] for row in rows]
                qr_names.extend(row[1] for row in rows if row[1])
                Equipamento.objects.filter(pk__in=ids).delete()
                removed += len(ids)

        qr_storage = Equipamento._meta.get_field('qr_code').storage
        for qr_name in qr_names:
            try:
                qr_storage.delete(qr_name)
            except OSError:
                continue

        _update_operation(
            operation,
            status=StatusOperacaoHigiene.CONCLUIDA,
            total_removido=removed,
            concluido_em=timezone.now(),
        )
    except Exception as exc:
        _update_operation(
            operation,
            status=StatusOperacaoHigiene.FALHOU,
            erro=str(exc)[:4000],
            concluido_em=timezone.now(),
        )
    return operation_payload(operation)

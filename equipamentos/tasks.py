from celery import shared_task

from equipamentos.compliance import send_compliance_digest
from equipamentos.data_quality import execute_cleanup_operation
from equipamentos.endpoint_inventory import recalcular_achados_endpoints
from equipamentos.license_compliance import recalcular_achados_licencas
from equipamentos.lifecycle import sync_lifecycle_alerts
from equipamentos.telemetria import marcar_equipamentos_sem_sinal
from ia.monitoring import recalcular_scores


@shared_task(name='equipamentos.recalcular_scores')
def recalcular_scores_task():
    return recalcular_scores()


@shared_task(name='equipamentos.verificar_monitoramento')
def verificar_monitoramento_task():
    return marcar_equipamentos_sem_sinal()


@shared_task(name='equipamentos.verificar_ciclo_vida')
def verificar_ciclo_vida_task():
    return sync_lifecycle_alerts()


@shared_task(name='equipamentos.resumo_conformidade')
def resumo_conformidade_task():
    return send_compliance_digest()


@shared_task(name='equipamentos.verificar_conformidade_endpoints')
def verificar_conformidade_endpoints_task():
    return recalcular_achados_endpoints(notify=True)


@shared_task(name='equipamentos.verificar_licencas_software')
def verificar_licencas_software_task():
    return recalcular_achados_licencas(notify=True)


@shared_task(name='equipamentos.executar_limpeza_lote')
def executar_limpeza_lote_task(operation_id):
    return execute_cleanup_operation(operation_id)

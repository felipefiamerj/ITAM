from celery import shared_task

from .health_service import perform_system_health_checks
from .reporting import enviar_relatorios_vencidos


@shared_task(name='dashboard.verificar_saude_sistema')
def verificar_saude_sistema_task():
    components = perform_system_health_checks(source='scheduled')
    return {component.component_key: component.status for component in components}


@shared_task(name='dashboard.enviar_relatorios_agendados')
def enviar_relatorios_agendados_task():
    return enviar_relatorios_vencidos()

from celery import shared_task

from .services import verificar_jornadas_atrasadas


@shared_task(name="jornadas.verificar_atrasos")
def verificar_jornadas_atrasadas_task():
    return verificar_jornadas_atrasadas()

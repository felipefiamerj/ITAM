from django.urls import path

from .views import (
    alternar_relatorio_agendado_view,
    asset_health_view,
    backup_configuration_view,
    backup_status_view,
    busca_view,
    dashboard_data_view,
    dashboard_preference_view,
    dashboard_view,
    decision_center_view,
    executar_relatorio_agendado_view,
    primeiros_passos_view,
    relatorios_agendados_view,
    relatorios_view,
    restore_status_view,
    system_health_view,
)

urlpatterns = [
    path('', dashboard_view, name='dashboard'),
    path('dados/', dashboard_data_view, name='dashboard_data'),
    path('preferencia/', dashboard_preference_view, name='dashboard_preference'),
    path('decisao/', decision_center_view, name='decision_center'),
    path('busca/', busca_view, name='busca_global'),
    path('relatorios/', relatorios_view, name='relatorios'),
    path('relatorios/agendados/', relatorios_agendados_view, name='relatorios_agendados'),
    path(
        'relatorios/agendados/<int:pk>/executar/',
        executar_relatorio_agendado_view,
        name='executar_relatorio_agendado',
    ),
    path(
        'relatorios/agendados/<int:pk>/alternar/',
        alternar_relatorio_agendado_view,
        name='alternar_relatorio_agendado',
    ),
    path('administracao/backups/', backup_configuration_view, name='backup_configuration'),
    path('administracao/backups/status/', backup_status_view, name='backup_status'),
    path('administracao/backups/restauracao/<uuid:operation_id>/', restore_status_view, name='restore_status'),
    path('administracao/primeiros-passos/', primeiros_passos_view, name='primeiros_passos'),
    path('administracao/saude/', system_health_view, name='system_health'),
    path('ativos/saude/', asset_health_view, name='asset_health'),
]

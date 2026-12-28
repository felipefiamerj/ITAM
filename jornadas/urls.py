from django.urls import path

from .views import (
    atualizar_tarefa_view,
    cancelar_jornada_view,
    concluir_jornada_view,
    criar_jornada,
    detalhe_jornada,
    editar_kit,
    lista_jornadas,
    lista_kits,
    tratar_ativo_view,
)

urlpatterns = [
    path("", lista_jornadas, name="lista_jornadas"),
    path("nova/", criar_jornada, name="criar_jornada"),
    path("kits/", lista_kits, name="lista_kits_jornada"),
    path("kits/novo/", editar_kit, name="criar_kit_jornada"),
    path("kits/<int:pk>/editar/", editar_kit, name="editar_kit_jornada"),
    path("<uuid:pk>/", detalhe_jornada, name="detalhe_jornada"),
    path("<uuid:pk>/tarefas/<int:tarefa_id>/", atualizar_tarefa_view, name="atualizar_tarefa_jornada"),
    path("<uuid:pk>/ativos/<int:ativo_id>/", tratar_ativo_view, name="tratar_ativo_jornada"),
    path("<uuid:pk>/concluir/", concluir_jornada_view, name="concluir_jornada"),
    path("<uuid:pk>/cancelar/", cancelar_jornada_view, name="cancelar_jornada"),
]

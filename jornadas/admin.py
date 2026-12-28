from django.contrib import admin

from .models import (
    JornadaAtivo,
    JornadaColaborador,
    JornadaEvento,
    JornadaTarefa,
    KitEquipamento,
    KitEquipamentoItem,
)


class KitEquipamentoItemInline(admin.TabularInline):
    model = KitEquipamentoItem
    extra = 0


@admin.register(KitEquipamento)
class KitEquipamentoAdmin(admin.ModelAdmin):
    list_display = ["nome", "perfil", "site", "setor", "ativo", "updated_at"]
    list_filter = ["ativo", "site", "setor"]
    search_fields = ["nome", "perfil", "descricao"]
    inlines = [KitEquipamentoItemInline]


class JornadaTarefaInline(admin.TabularInline):
    model = JornadaTarefa
    extra = 0
    readonly_fields = ["codigo", "titulo", "status", "concluida_por", "concluida_em", "created_at"]
    can_delete = False


class JornadaAtivoInline(admin.TabularInline):
    model = JornadaAtivo
    extra = 0
    readonly_fields = ["equipamento", "acao", "status", "patrimonio_snapshot", "concluido_por", "concluido_em"]
    can_delete = False


@admin.register(JornadaColaborador)
class JornadaColaboradorAdmin(admin.ModelAdmin):
    list_display = ["colaborador", "tipo", "status", "data_efetiva", "responsavel", "updated_at"]
    list_filter = ["tipo", "status", "data_efetiva"]
    search_fields = ["colaborador__matricula", "colaborador__first_name", "colaborador__last_name", "motivo"]
    raw_id_fields = ["colaborador", "gestor", "responsavel", "chamado", "criado_por", "atualizado_por"]
    readonly_fields = ["id", "created_at", "updated_at", "iniciado_em", "concluido_em", "cancelado_em"]
    inlines = [JornadaTarefaInline, JornadaAtivoInline]


@admin.register(JornadaEvento)
class JornadaEventoAdmin(admin.ModelAdmin):
    list_display = ["jornada", "tipo", "titulo", "realizado_por", "created_at"]
    list_filter = ["tipo", "created_at"]
    search_fields = ["jornada__colaborador__matricula", "titulo", "descricao"]
    readonly_fields = ["jornada", "tipo", "titulo", "descricao", "dados", "realizado_por", "created_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

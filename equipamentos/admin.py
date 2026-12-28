from django.contrib import admin

from .models import (
    AchadoConformidadeEndpoint,
    AchadoLicencaSoftware,
    AgenteMonitoramento,
    AlertaCicloVida,
    AtribuicaoLicencaSoftware,
    CampanhaInventarioFisico,
    ConfiguracaoConformidadeEndpoint,
    DireitoLicencaSoftware,
    DivergenciaInventario,
    DocumentoEquipamento,
    DocumentoLicencaSoftware,
    EntradaLote,
    Equipamento,
    EventoLicencaSoftware,
    EventoSoftwareEndpoint,
    LeituraInventarioFisico,
    MovimentacaoEquipamento,
    OperacaoHigieneDados,
    PlanoAcaoConformidade,
    PoliticaSoftware,
    PosturaEndpoint,
    ProdutoLicencaSoftware,
    RelacionamentoEquipamento,
    SoftwareInstalado,
    TelemetriaEvento,
    VersaoPassaporteEquipamento,
)


class MovimentacaoInline(admin.TabularInline):
    model = MovimentacaoEquipamento
    extra = 0
    readonly_fields = ['created_at']


class LeituraInventarioFisicoInline(admin.TabularInline):
    model = LeituraInventarioFisico
    extra = 0
    readonly_fields = ['lido_em']
    raw_id_fields = ['equipamento', 'lido_por']


class RelacionamentoSaidaInline(admin.TabularInline):
    model = RelacionamentoEquipamento
    fk_name = 'origem'
    extra = 0
    raw_id_fields = ['destino', 'criado_por', 'encerrado_por']
    fields = ['tipo', 'destino', 'observacao', 'ativo', 'criado_por', 'created_at']
    readonly_fields = ['created_at']


@admin.register(Equipamento)
class EquipamentoAdmin(admin.ModelAdmin):
    list_display = [
        'id_patrimonio',
        'tipo',
        'status',
        'condicao',
        'monitoramento_status',
        'last_seen_at',
        'responsavel',
        'score_saude',
        'created_at',
    ]
    list_filter = ['tipo', 'status', 'condicao', 'monitoramento_status', 'monitoramento_ativo']
    search_fields = ['id_patrimonio', 'marca', 'modelo', 'service_tag', 'numero_serie']
    raw_id_fields = ['responsavel', 'criado_por']
    inlines = [RelacionamentoSaidaInline, MovimentacaoInline]


@admin.register(RelacionamentoEquipamento)
class RelacionamentoEquipamentoAdmin(admin.ModelAdmin):
    list_display = ['origem', 'tipo', 'destino', 'ativo', 'criado_por', 'created_at']
    list_filter = ['tipo', 'ativo', 'created_at']
    search_fields = ['origem__id_patrimonio', 'destino__id_patrimonio', 'observacao']
    raw_id_fields = ['origem', 'destino', 'criado_por', 'encerrado_por']


@admin.register(MovimentacaoEquipamento)
class MovimentacaoEquipamentoAdmin(admin.ModelAdmin):
    list_display = ['equipamento', 'tipo', 'realizado_por', 'usuario_novo', 'created_at']
    list_filter = ['tipo', 'created_at']
    search_fields = ['equipamento__id_patrimonio', 'descricao', 'observacoes']
    raw_id_fields = ['equipamento', 'usuario_anterior', 'usuario_novo', 'realizado_por', 'chamado']


@admin.register(CampanhaInventarioFisico)
class CampanhaInventarioFisicoAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'site', 'setor', 'andar_sala', 'status', 'criado_por', 'created_at']
    list_filter = ['status', 'site', 'setor', 'created_at']
    search_fields = ['titulo', 'site', 'setor', 'andar_sala']
    raw_id_fields = ['criado_por']
    inlines = [LeituraInventarioFisicoInline]


@admin.register(LeituraInventarioFisico)
class LeituraInventarioFisicoAdmin(admin.ModelAdmin):
    list_display = ['campanha', 'id_patrimonio_lido', 'resultado', 'equipamento', 'lido_por', 'lido_em']
    list_filter = ['resultado', 'lido_em']
    search_fields = ['campanha__titulo', 'id_patrimonio_lido', 'equipamento__id_patrimonio']
    raw_id_fields = ['campanha', 'equipamento', 'lido_por']


@admin.register(DocumentoEquipamento)
class DocumentoEquipamentoAdmin(admin.ModelAdmin):
    list_display = ['equipamento', 'tipo', 'nome_original', 'enviado_por', 'created_at']
    list_filter = ['tipo', 'created_at']
    search_fields = ['equipamento__id_patrimonio', 'nome_original', 'hash_sha256']
    raw_id_fields = ['equipamento', 'enviado_por']
    readonly_fields = [
        'equipamento',
        'tipo',
        'arquivo',
        'nome_original',
        'descricao',
        'hash_sha256',
        'tamanho_bytes',
        'content_type',
        'enviado_por',
        'created_at',
    ]

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        if obj:
            return False
        return super().has_change_permission(request, obj=obj)


@admin.register(VersaoPassaporteEquipamento)
class VersaoPassaporteEquipamentoAdmin(admin.ModelAdmin):
    list_display = ['equipamento', 'versao', 'motivo', 'emitido_por', 'emitido_em']
    list_filter = ['motivo', 'emitido_em']
    search_fields = ['equipamento__id_patrimonio', 'payload_hash', 'hash_registro']
    raw_id_fields = ['equipamento', 'emitido_por']
    readonly_fields = [
        'equipamento',
        'versao',
        'motivo',
        'resumo',
        'payload',
        'payload_hash',
        'hash_anterior',
        'hash_registro',
        'emitido_por',
        'emitido_em',
    ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        if obj:
            return False
        return super().has_change_permission(request, obj=obj)


@admin.register(PlanoAcaoConformidade)
class PlanoAcaoConformidadeAdmin(admin.ModelAdmin):
    list_display = ['equipamento', 'titulo', 'origem', 'severidade', 'status', 'responsavel', 'prazo', 'updated_at']
    list_filter = ['origem', 'severidade', 'status', 'prazo']
    search_fields = ['equipamento__id_patrimonio', 'titulo', 'acao', 'evidencia']
    raw_id_fields = ['equipamento', 'responsavel', 'criado_por', 'atualizado_por']
    readonly_fields = ['created_at', 'updated_at', 'concluido_em']

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EntradaLote)
class EntradaLoteAdmin(admin.ModelAdmin):
    list_display = [
        'descricao',
        'status',
        'classificacao',
        'itens_criados',
        'itens_atualizados',
        'itens_com_erro',
        'criado_por',
        'created_at',
    ]
    list_filter = ['status', 'classificacao', 'created_at']
    search_fields = ['descricao', 'log_erros']


@admin.register(OperacaoHigieneDados)
class OperacaoHigieneDadosAdmin(admin.ModelAdmin):
    list_display = [
        'id',
        'lote',
        'status',
        'total_previsto',
        'total_removido',
        'manifesto_backup',
        'solicitado_por',
        'created_at',
    ]
    list_filter = ['status', 'created_at']
    search_fields = ['lote__descricao', 'manifesto_backup', 'erro']
    raw_id_fields = ['lote', 'solicitado_por']
    readonly_fields = [
        'id',
        'lote',
        'status',
        'total_previsto',
        'total_removido',
        'impacto',
        'arquivo_sha256',
        'manifesto_backup',
        'erro',
        'solicitado_por',
        'iniciado_em',
        'concluido_em',
        'created_at',
        'updated_at',
    ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        if obj:
            return False
        return super().has_change_permission(request, obj=obj)


@admin.register(AgenteMonitoramento)
class AgenteMonitoramentoAdmin(admin.ModelAdmin):
    list_display = [
        'nome',
        'equipamento_vinculado',
        'host_name',
        'ativo',
        'versao_agente',
        'signature_required',
        'atualizacao_pendente',
        'last_seen_at',
        'last_ip',
        'criado_por',
    ]
    list_filter = ['ativo', 'signature_required', 'versao_agente', 'created_at', 'updated_at']
    search_fields = ['nome', 'host_name', 'last_ip', 'token_hint', 'equipamento_vinculado__id_patrimonio']
    raw_id_fields = ['equipamento_vinculado', 'criado_por']
    readonly_fields = [
        'token_hint',
        'signature_required',
        'last_signed_at',
        'token_rotated_at',
        'token_revoked_at',
        'last_seen_at',
        'last_ip',
        'created_at',
        'updated_at',
    ]


@admin.register(TelemetriaEvento)
class TelemetriaEventoAdmin(admin.ModelAdmin):
    list_display = ['equipamento', 'agente', 'tipo', 'severidade', 'created_at']
    list_filter = ['tipo', 'severidade', 'created_at']
    search_fields = ['equipamento__id_patrimonio', 'mensagem', 'agente__nome', 'agente__host_name']
    raw_id_fields = ['equipamento', 'agente']


@admin.register(AlertaCicloVida)
class AlertaCicloVidaAdmin(admin.ModelAdmin):
    list_display = ['equipamento', 'tipo', 'severidade', 'ativo', 'atualizado_em', 'resolvido_em']
    list_filter = ['ativo', 'severidade', 'tipo']
    search_fields = ['equipamento__id_patrimonio', 'titulo', 'descricao']
    raw_id_fields = ['equipamento']


@admin.register(DivergenciaInventario)
class DivergenciaInventarioAdmin(admin.ModelAdmin):
    list_display = ['equipamento', 'campo', 'valor_cadastrado', 'valor_detectado', 'ativa', 'ultima_verificacao_em']
    list_filter = ['ativa', 'campo']
    search_fields = ['equipamento__id_patrimonio', 'valor_cadastrado', 'valor_detectado']
    raw_id_fields = ['equipamento']


@admin.register(PosturaEndpoint)
class PosturaEndpointAdmin(admin.ModelAdmin):
    list_display = [
        'equipamento',
        'os_build',
        'antivirus_status',
        'bitlocker_status',
        'atualizacoes_pendentes',
        'coletado_em',
    ]
    list_filter = ['antivirus_status', 'bitlocker_status', 'coletado_em']
    search_fields = ['equipamento__id_patrimonio', 'os_nome', 'os_build']
    raw_id_fields = ['equipamento']
    readonly_fields = [field.name for field in PosturaEndpoint._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SoftwareInstalado)
class SoftwareInstaladoAdmin(admin.ModelAdmin):
    list_display = ['nome', 'versao', 'fornecedor', 'equipamento', 'presente', 'visto_ultimo_em']
    list_filter = ['presente', 'origem', 'visto_ultimo_em']
    search_fields = ['nome', 'versao', 'fornecedor', 'equipamento__id_patrimonio']
    raw_id_fields = ['equipamento']
    readonly_fields = [field.name for field in SoftwareInstalado._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EventoSoftwareEndpoint)
class EventoSoftwareEndpointAdmin(admin.ModelAdmin):
    list_display = ['equipamento', 'tipo', 'nome', 'versao_anterior', 'versao_atual', 'detectado_em']
    list_filter = ['tipo', 'detectado_em']
    search_fields = ['equipamento__id_patrimonio', 'nome', 'fornecedor']
    raw_id_fields = ['equipamento', 'software']
    readonly_fields = [field.name for field in EventoSoftwareEndpoint._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False if obj else super().has_change_permission(request, obj=obj)


@admin.register(PoliticaSoftware)
class PoliticaSoftwareAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'classificacao', 'campo', 'modo', 'valor', 'versao_minima', 'ativa', 'updated_at']
    list_filter = ['classificacao', 'campo', 'modo', 'severidade', 'ativa']
    search_fields = ['titulo', 'valor', 'acao_recomendada']
    raw_id_fields = ['criado_por', 'atualizado_por']


@admin.register(ConfiguracaoConformidadeEndpoint)
class ConfiguracaoConformidadeEndpointAdmin(admin.ModelAdmin):
    list_display = ['updated_at', 'exigir_antivirus', 'exigir_bitlocker', 'exigir_software_classificado']
    raw_id_fields = ['atualizado_por']

    def has_add_permission(self, request):
        return not ConfiguracaoConformidadeEndpoint.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AchadoConformidadeEndpoint)
class AchadoConformidadeEndpointAdmin(admin.ModelAdmin):
    list_display = ['equipamento', 'titulo', 'categoria', 'severidade', 'ativo', 'verificado_em']
    list_filter = ['ativo', 'severidade', 'categoria', 'verificado_em']
    search_fields = ['equipamento__id_patrimonio', 'titulo', 'motivo', 'acao_recomendada']
    raw_id_fields = ['equipamento']
    readonly_fields = [field.name for field in AchadoConformidadeEndpoint._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ProdutoLicencaSoftware)
class ProdutoLicencaSoftwareAdmin(admin.ModelAdmin):
    list_display = ['nome', 'fabricante', 'metrica', 'campo', 'modo', 'valor_correspondencia', 'ativo', 'updated_at']
    list_filter = ['ativo', 'metrica', 'campo', 'modo']
    search_fields = ['nome', 'fabricante', 'valor_correspondencia']
    raw_id_fields = ['criado_por', 'atualizado_por']

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DireitoLicencaSoftware)
class DireitoLicencaSoftwareAdmin(admin.ModelAdmin):
    list_display = ['produto', 'identificador', 'quantidade', 'tipo_contrato', 'status', 'expira_em', 'valor_total']
    list_filter = ['status', 'tipo_contrato', 'expira_em']
    search_fields = ['produto__nome', 'identificador', 'fornecedor']
    raw_id_fields = ['produto', 'criado_por', 'atualizado_por']

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AtribuicaoLicencaSoftware)
class AtribuicaoLicencaSoftwareAdmin(admin.ModelAdmin):
    list_display = ['produto', 'usuario', 'equipamento', 'ativa', 'atribuida_em', 'revogada_em']
    list_filter = ['ativa', 'atribuida_em']
    search_fields = ['produto__nome', 'usuario__matricula', 'equipamento__id_patrimonio']
    raw_id_fields = ['produto', 'usuario', 'equipamento', 'criado_por']

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DocumentoLicencaSoftware)
class DocumentoLicencaSoftwareAdmin(admin.ModelAdmin):
    list_display = ['direito', 'tipo', 'nome_original', 'enviado_por', 'created_at']
    list_filter = ['tipo', 'created_at']
    search_fields = ['direito__produto__nome', 'direito__identificador', 'nome_original', 'hash_sha256']
    raw_id_fields = ['direito', 'enviado_por']
    readonly_fields = [field.name for field in DocumentoLicencaSoftware._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False if obj else super().has_change_permission(request, obj=obj)


@admin.register(EventoLicencaSoftware)
class EventoLicencaSoftwareAdmin(admin.ModelAdmin):
    list_display = ['produto', 'tipo', 'realizado_por', 'registrado_em', 'hash_registro']
    list_filter = ['tipo', 'registrado_em']
    search_fields = ['produto__nome', 'descricao', 'hash_registro']
    raw_id_fields = ['produto', 'realizado_por']
    readonly_fields = [field.name for field in EventoLicencaSoftware._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AchadoLicencaSoftware)
class AchadoLicencaSoftwareAdmin(admin.ModelAdmin):
    list_display = ['produto', 'titulo', 'severidade', 'ativo', 'verificado_em']
    list_filter = ['ativo', 'severidade', 'verificado_em']
    search_fields = ['produto__nome', 'titulo', 'motivo', 'acao_recomendada']
    raw_id_fields = ['produto']
    readonly_fields = [field.name for field in AchadoLicencaSoftware._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

import uuid

from auditlog.registry import auditlog
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from equipamentos.models import TipoEquipamento


class TipoJornada(models.TextChoices):
    ADMISSAO = "admissao", "Admissao"
    TRANSFERENCIA = "transferencia", "Transferencia"
    DESLIGAMENTO = "desligamento", "Desligamento"


class StatusJornada(models.TextChoices):
    PLANEJAMENTO = "planejamento", "Planejamento"
    EM_ANDAMENTO = "em_andamento", "Em andamento"
    BLOQUEADA = "bloqueada", "Bloqueada"
    CONCLUIDA = "concluida", "Concluida"
    CANCELADA = "cancelada", "Cancelada"


class StatusTarefaJornada(models.TextChoices):
    PENDENTE = "pendente", "Pendente"
    EM_ANDAMENTO = "em_andamento", "Em andamento"
    BLOQUEADA = "bloqueada", "Bloqueada"
    CONCLUIDA = "concluida", "Concluida"
    DISPENSADA = "dispensada", "Dispensada"


class AcaoAtivoJornada(models.TextChoices):
    ENTREGAR = "entregar", "Entregar"
    DEVOLVER = "devolver", "Devolver"
    REVISAR = "revisar", "Revisar"


class StatusAtivoJornada(models.TextChoices):
    PENDENTE = "pendente", "Pendente"
    CONCLUIDO = "concluido", "Concluido"
    EXCECAO = "excecao", "Excecao registrada"


class KitEquipamento(models.Model):
    nome = models.CharField("Nome", max_length=120, unique=True)
    descricao = models.TextField("Descricao", blank=True)
    perfil = models.CharField("Perfil ou funcao", max_length=120, blank=True)
    site = models.CharField("Site", max_length=100, blank=True)
    setor = models.CharField("Setor", max_length=100, blank=True)
    ativo = models.BooleanField("Ativo", default=True, db_index=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="kits_jornada_criados",
    )
    created_at = models.DateTimeField("Criado em", auto_now_add=True)
    updated_at = models.DateTimeField("Atualizado em", auto_now=True)

    class Meta:
        verbose_name = "Kit de equipamentos"
        verbose_name_plural = "Kits de equipamentos"
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class KitEquipamentoItem(models.Model):
    kit = models.ForeignKey(KitEquipamento, on_delete=models.CASCADE, related_name="itens")
    tipo_equipamento = models.CharField("Tipo", max_length=30, choices=TipoEquipamento.choices)
    tipo_outro = models.CharField("Tipo (outro)", max_length=100, blank=True)
    quantidade = models.PositiveSmallIntegerField("Quantidade", default=1)
    obrigatorio = models.BooleanField("Obrigatorio", default=True)
    observacao = models.CharField("Observacao", max_length=200, blank=True)
    ordem = models.PositiveSmallIntegerField("Ordem", default=0)

    class Meta:
        verbose_name = "Item do kit"
        verbose_name_plural = "Itens do kit"
        ordering = ["ordem", "id"]

    def __str__(self):
        return f"{self.kit.nome} - {self.tipo_display} x{self.quantidade}"

    @property
    def tipo_display(self):
        if self.tipo_equipamento == TipoEquipamento.OUTRO:
            return self.tipo_outro or "Outro"
        return self.get_tipo_equipamento_display()

    def clean(self):
        if self.tipo_equipamento == TipoEquipamento.OUTRO and not self.tipo_outro.strip():
            raise ValidationError({"tipo_outro": "Informe o tipo do item."})


class JornadaColaborador(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tipo = models.CharField("Tipo", max_length=20, choices=TipoJornada.choices, db_index=True)
    status = models.CharField(
        "Status",
        max_length=20,
        choices=StatusJornada.choices,
        default=StatusJornada.PLANEJAMENTO,
        db_index=True,
    )
    colaborador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="jornadas",
    )
    gestor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="jornadas_como_gestor",
    )
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="jornadas_responsaveis",
    )
    kit = models.ForeignKey(
        KitEquipamento,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="jornadas",
    )
    chamado = models.OneToOneField(
        "chamados.Chamado",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="jornada_colaborador",
    )
    data_efetiva = models.DateField("Data efetiva", db_index=True)
    site_destino = models.CharField("Site de destino", max_length=100, blank=True)
    setor_destino = models.CharField("Setor de destino", max_length=100, blank=True)
    andar_sala_destino = models.CharField("Andar/Sala de destino", max_length=50, blank=True)
    motivo = models.CharField("Motivo", max_length=200, blank=True)
    observacoes = models.TextField("Observacoes", blank=True)
    bloqueio_atual = models.TextField("Bloqueio atual", blank=True)
    alerta_atraso_em = models.DateTimeField("Ultimo alerta de atraso", null=True, blank=True)
    iniciado_em = models.DateTimeField("Iniciado em", null=True, blank=True)
    concluido_em = models.DateTimeField("Concluido em", null=True, blank=True)
    cancelado_em = models.DateTimeField("Cancelado em", null=True, blank=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="jornadas_criadas",
    )
    atualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="jornadas_atualizadas",
    )
    created_at = models.DateTimeField("Criado em", auto_now_add=True)
    updated_at = models.DateTimeField("Atualizado em", auto_now=True)

    class Meta:
        verbose_name = "Jornada do colaborador"
        verbose_name_plural = "Jornadas dos colaboradores"
        ordering = ["-data_efetiva", "-created_at"]
        indexes = [
            models.Index(fields=["status", "data_efetiva"]),
            models.Index(fields=["colaborador", "status"]),
            models.Index(fields=["responsavel", "status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["colaborador"],
                condition=models.Q(status__in=["planejamento", "em_andamento", "bloqueada"]),
                name="unique_active_employee_journey",
            ),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.colaborador.nome_completo}"

    @property
    def ativa(self):
        return self.status in {
            StatusJornada.PLANEJAMENTO,
            StatusJornada.EM_ANDAMENTO,
            StatusJornada.BLOQUEADA,
        }

    @property
    def tipo_label(self):
        return {
            TipoJornada.ADMISSAO: "Admissão",
            TipoJornada.TRANSFERENCIA: "Transferência",
            TipoJornada.DESLIGAMENTO: "Desligamento",
        }.get(self.tipo, self.get_tipo_display())

    @property
    def status_label(self):
        return {
            StatusJornada.PLANEJAMENTO: "Planejamento",
            StatusJornada.EM_ANDAMENTO: "Em andamento",
            StatusJornada.BLOQUEADA: "Bloqueada",
            StatusJornada.CONCLUIDA: "Concluída",
            StatusJornada.CANCELADA: "Cancelada",
        }.get(self.status, self.get_status_display())

    @property
    def atrasada(self):
        return bool(self.ativa and self.data_efetiva < timezone.localdate())

    @property
    def progresso(self):
        total = self.tarefas.filter(obrigatoria=True).count()
        if not total:
            return 0
        concluidas = self.tarefas.filter(
            obrigatoria=True,
            status__in=[StatusTarefaJornada.CONCLUIDA, StatusTarefaJornada.DISPENSADA],
        ).count()
        return round((concluidas / total) * 100)

    def delete(self, *args, **kwargs):
        raise ValidationError("Jornadas sao registros auditaveis e nao podem ser excluidas.")


class JornadaTarefa(models.Model):
    jornada = models.ForeignKey(JornadaColaborador, on_delete=models.PROTECT, related_name="tarefas")
    codigo = models.SlugField("Codigo", max_length=60)
    titulo = models.CharField("Titulo", max_length=160)
    descricao = models.TextField("Descricao", blank=True)
    area = models.CharField("Area responsavel", max_length=80, blank=True)
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tarefas_jornada",
    )
    status = models.CharField(
        "Status",
        max_length=20,
        choices=StatusTarefaJornada.choices,
        default=StatusTarefaJornada.PENDENTE,
        db_index=True,
    )
    obrigatoria = models.BooleanField("Obrigatoria", default=True)
    automatica = models.BooleanField("Atualizacao automatica", default=False)
    exige_evidencia = models.BooleanField("Exige evidencia", default=False)
    prazo = models.DateTimeField("Prazo", null=True, blank=True, db_index=True)
    evidencia = models.TextField("Evidencia ou observacao", blank=True)
    concluida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tarefas_jornada_concluidas",
    )
    concluida_em = models.DateTimeField("Concluida em", null=True, blank=True)
    ordem = models.PositiveSmallIntegerField("Ordem", default=0)
    created_at = models.DateTimeField("Criada em", auto_now_add=True)
    updated_at = models.DateTimeField("Atualizada em", auto_now=True)

    class Meta:
        verbose_name = "Tarefa da jornada"
        verbose_name_plural = "Tarefas da jornada"
        ordering = ["ordem", "id"]
        constraints = [
            models.UniqueConstraint(fields=["jornada", "codigo"], name="unique_task_code_per_journey"),
        ]
        indexes = [models.Index(fields=["status", "prazo"])]

    def __str__(self):
        return f"{self.jornada} - {self.titulo}"

    @property
    def atrasada(self):
        return bool(
            self.prazo
            and self.prazo < timezone.now()
            and self.status not in {StatusTarefaJornada.CONCLUIDA, StatusTarefaJornada.DISPENSADA}
        )

    @property
    def status_label(self):
        return {
            StatusTarefaJornada.PENDENTE: "Pendente",
            StatusTarefaJornada.EM_ANDAMENTO: "Em andamento",
            StatusTarefaJornada.BLOQUEADA: "Bloqueada",
            StatusTarefaJornada.CONCLUIDA: "Concluída",
            StatusTarefaJornada.DISPENSADA: "Dispensada",
        }.get(self.status, self.get_status_display())

    def delete(self, *args, **kwargs):
        raise ValidationError("Tarefas de jornada nao podem ser excluidas.")


class JornadaAtivo(models.Model):
    jornada = models.ForeignKey(JornadaColaborador, on_delete=models.PROTECT, related_name="ativos")
    equipamento = models.ForeignKey(
        "equipamentos.Equipamento",
        on_delete=models.PROTECT,
        related_name="jornadas",
    )
    acao = models.CharField("Acao esperada", max_length=20, choices=AcaoAtivoJornada.choices)
    status = models.CharField(
        "Status",
        max_length=20,
        choices=StatusAtivoJornada.choices,
        default=StatusAtivoJornada.PENDENTE,
        db_index=True,
    )
    patrimonio_snapshot = models.CharField("Patrimonio no inicio", max_length=50)
    responsavel_snapshot = models.CharField("Responsavel no inicio", max_length=150, blank=True)
    localizacao_snapshot = models.CharField("Localizacao no inicio", max_length=250, blank=True)
    observacao = models.TextField("Observacao ou justificativa", blank=True)
    concluido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ativos_jornada_concluidos",
    )
    concluido_em = models.DateTimeField("Concluido em", null=True, blank=True)
    created_at = models.DateTimeField("Criado em", auto_now_add=True)
    updated_at = models.DateTimeField("Atualizado em", auto_now=True)

    class Meta:
        verbose_name = "Ativo da jornada"
        verbose_name_plural = "Ativos da jornada"
        ordering = ["patrimonio_snapshot"]
        constraints = [
            models.UniqueConstraint(fields=["jornada", "equipamento", "acao"], name="unique_asset_action_per_journey"),
        ]

    def __str__(self):
        return f"{self.patrimonio_snapshot} - {self.get_acao_display()}"

    @property
    def status_label(self):
        return {
            StatusAtivoJornada.PENDENTE: "Pendente",
            StatusAtivoJornada.CONCLUIDO: "Concluído",
            StatusAtivoJornada.EXCECAO: "Exceção registrada",
        }.get(self.status, self.get_status_display())

    def delete(self, *args, **kwargs):
        raise ValidationError("Ativos vinculados a jornadas nao podem ser excluidos.")


class JornadaEvento(models.Model):
    jornada = models.ForeignKey(JornadaColaborador, on_delete=models.PROTECT, related_name="eventos")
    tipo = models.CharField("Tipo", max_length=40, db_index=True)
    titulo = models.CharField("Titulo", max_length=160)
    descricao = models.TextField("Descricao", blank=True)
    dados = models.JSONField("Dados de auditoria", default=dict, blank=True)
    realizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="eventos_jornada",
    )
    created_at = models.DateTimeField("Registrado em", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Evento da jornada"
        verbose_name_plural = "Eventos da jornada"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.jornada} - {self.titulo}"

    def save(self, *args, **kwargs):
        if self.pk and JornadaEvento.objects.filter(pk=self.pk).exists():
            raise ValidationError("Eventos de jornada sao imutaveis.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Eventos de jornada sao imutaveis e nao podem ser excluidos.")


for model in (KitEquipamento, KitEquipamentoItem, JornadaColaborador, JornadaTarefa, JornadaAtivo):
    auditlog.register(model)

from datetime import datetime

from auditlog.registry import auditlog
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


def default_backup_schedule():
    return ['19:00']


class BackupConfiguration(models.Model):
    retention_days = models.PositiveSmallIntegerField(
        'Retencao em dias',
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
    )
    schedule_times = models.JSONField('Horarios diarios', default=default_backup_schedule)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='backup_configurations_updated',
        verbose_name='Atualizado por',
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Configuracao de backup'
        verbose_name_plural = 'Configuracoes de backup'

    def __str__(self):
        return f'Backups por {self.retention_days} dias em {", ".join(self.schedule_times)}'

    def clean(self):
        super().clean()
        if not isinstance(self.schedule_times, list) or not self.schedule_times:
            raise ValidationError({'schedule_times': 'Informe pelo menos um horario.'})

        normalized = []
        for value in self.schedule_times:
            try:
                normalized.append(datetime.strptime(str(value), '%H:%M').strftime('%H:%M'))
            except ValueError as exc:
                raise ValidationError({'schedule_times': f'Horario invalido: {value}.'}) from exc
        if len(normalized) != len(set(normalized)):
            raise ValidationError({'schedule_times': 'Nao repita o mesmo horario.'})

    @classmethod
    def load(cls):
        configuration, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                'retention_days': 3,
                'schedule_times': default_backup_schedule(),
            },
        )
        return configuration


auditlog.register(BackupConfiguration)


class SystemHealthStatus(models.TextChoices):
    HEALTHY = 'healthy', 'Saudavel'
    WARNING = 'warning', 'Atencao'
    CRITICAL = 'critical', 'Critico'
    UNKNOWN = 'unknown', 'Sem dados'


class SystemHealthComponent(models.Model):
    component_key = models.CharField('Componente', max_length=50, unique=True)
    name = models.CharField('Nome', max_length=100)
    status = models.CharField(
        'Status',
        max_length=20,
        choices=SystemHealthStatus.choices,
        default=SystemHealthStatus.UNKNOWN,
        db_index=True,
    )
    summary = models.CharField('Resumo', max_length=255, blank=True)
    details = models.JSONField('Detalhes', default=dict, blank=True)
    source = models.CharField('Origem', max_length=20, default='scheduled')
    checked_at = models.DateTimeField('Verificado em')
    status_changed_at = models.DateTimeField('Status alterado em')
    last_notified_status = models.CharField(max_length=20, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Componente de saude'
        verbose_name_plural = 'Componentes de saude'
        ordering = ['name']

    def __str__(self):
        return f'{self.name}: {self.get_status_display()}'


class SystemHealthEvent(models.Model):
    component_key = models.CharField('Componente', max_length=50, db_index=True)
    component_name = models.CharField('Nome', max_length=100)
    previous_status = models.CharField('Status anterior', max_length=20, blank=True)
    status = models.CharField('Status', max_length=20, choices=SystemHealthStatus.choices, db_index=True)
    summary = models.CharField('Resumo', max_length=255)
    details = models.JSONField('Detalhes', default=dict, blank=True)
    occurred_at = models.DateTimeField('Ocorrido em', auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Evento de saude'
        verbose_name_plural = 'Eventos de saude'
        ordering = ['-occurred_at']

    def __str__(self):
        return f'{self.component_name}: {self.get_status_display()}'


class RestoreTestResult(models.TextChoices):
    SUCCESS = 'success', 'Aprovado'
    FAILED = 'failed', 'Falhou'


class RestoreValidation(models.Model):
    tested_at = models.DateTimeField('Testado em')
    result = models.CharField('Resultado', max_length=20, choices=RestoreTestResult.choices)
    backup_manifest = models.CharField('Ponto utilizado', max_length=255)
    notes = models.TextField('Observacoes', blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='restore_validations_recorded',
        verbose_name='Registrado por',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField('Registrado em', auto_now_add=True)

    class Meta:
        verbose_name = 'Validacao de restauracao'
        verbose_name_plural = 'Validacoes de restauracao'
        ordering = ['-tested_at', '-created_at']

    def __str__(self):
        return f'{self.get_result_display()} em {self.tested_at:%d/%m/%Y %H:%M}'


auditlog.register(RestoreValidation)


class FrequenciaRelatorioAgendado(models.TextChoices):
    SEMANAL = 'semanal', 'Semanal'
    MENSAL = 'mensal', 'Mensal'


class StatusExecucaoRelatorio(models.TextChoices):
    SUCESSO = 'sucesso', 'Sucesso'
    FALHA = 'falha', 'Falha'


class RelatorioAgendado(models.Model):
    nome = models.CharField('Nome', max_length=160)
    frequencia = models.CharField('Frequencia', max_length=20, choices=FrequenciaRelatorioAgendado.choices)
    horario = models.TimeField('Horario')
    dia_semana = models.PositiveSmallIntegerField(
        'Dia da semana',
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(6)],
        help_text='0=segunda, 6=domingo.',
    )
    dia_mes = models.PositiveSmallIntegerField(
        'Dia do mes',
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(28)],
    )
    destinatarios = models.TextField('Destinatarios')
    incluir_estoque = models.BooleanField('Estoque', default=True)
    incluir_sla = models.BooleanField('SLA', default=True)
    incluir_garantias = models.BooleanField('Garantias', default=True)
    incluir_substituicoes = models.BooleanField('Substituicoes', default=True)
    incluir_ativos_offline = models.BooleanField('Ativos offline', default=True)
    ativo = models.BooleanField('Ativo', default=True, db_index=True)
    ultimo_envio_em = models.DateTimeField('Ultimo envio em', null=True, blank=True)
    atualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='relatorios_agendados_atualizados',
        verbose_name='Atualizado por',
    )
    created_at = models.DateTimeField('Criado em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Relatorio agendado'
        verbose_name_plural = 'Relatorios agendados'
        ordering = ['-ativo', 'nome']
        indexes = [models.Index(fields=['ativo', 'frequencia'])]

    def __str__(self):
        return self.nome

    @property
    def destinatarios_lista(self):
        raw = self.destinatarios.replace(';', ',').replace('\n', ',')
        return [item.strip() for item in raw.split(',') if item.strip()]

    @property
    def agenda_resumo(self):
        horario = self.horario.strftime('%H:%M') if self.horario else '--:--'
        if self.frequencia == FrequenciaRelatorioAgendado.SEMANAL:
            dias = [
                'Toda segunda-feira',
                'Toda terca-feira',
                'Toda quarta-feira',
                'Toda quinta-feira',
                'Toda sexta-feira',
                'Todo sabado',
                'Todo domingo',
            ]
            return f'{dias[self.dia_semana]} as {horario}'
        return f'Todo dia {self.dia_mes} as {horario}'

    def esta_vencido(self, now=None):
        if not self.ativo:
            return False
        now = timezone.localtime(now or timezone.now())
        if self.ultimo_envio_em and timezone.localtime(self.ultimo_envio_em).date() == now.date():
            return False
        if now.time().replace(second=0, microsecond=0) < self.horario:
            return False
        if self.frequencia == FrequenciaRelatorioAgendado.SEMANAL:
            return now.weekday() == self.dia_semana
        return now.day == self.dia_mes


class ExecucaoRelatorioAgendado(models.Model):
    relatorio = models.ForeignKey(RelatorioAgendado, on_delete=models.CASCADE, related_name='execucoes')
    status = models.CharField('Status', max_length=20, choices=StatusExecucaoRelatorio.choices)
    assunto = models.CharField('Assunto', max_length=255)
    destinatarios = models.TextField('Destinatarios')
    resumo = models.TextField('Resumo', blank=True)
    erro = models.TextField('Erro', blank=True)
    payload = models.JSONField('Payload', default=dict, blank=True)
    started_at = models.DateTimeField('Iniciado em', default=timezone.now)
    finished_at = models.DateTimeField('Finalizado em', null=True, blank=True)

    class Meta:
        verbose_name = 'Execucao de relatorio agendado'
        verbose_name_plural = 'Execucoes de relatorios agendados'
        ordering = ['-started_at']
        indexes = [models.Index(fields=['status', '-started_at'])]

    def __str__(self):
        return f'{self.relatorio} - {self.get_status_display()}'


auditlog.register(RelatorioAgendado)
auditlog.register(ExecucaoRelatorioAgendado)


class DashboardPreference(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='dashboard_preference',
        verbose_name='Administrador',
    )
    filters = models.JSONField('Filtros salvos', default=dict, blank=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Preferencia do dashboard'
        verbose_name_plural = 'Preferencias do dashboard'

    def __str__(self):
        return f'Visao de {self.user}'


auditlog.register(DashboardPreference)

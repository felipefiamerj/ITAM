import uuid
from datetime import timedelta

from auditlog.registry import auditlog
from django.conf import settings
from django.db import models
from django.db.models.signals import post_save, pre_save
from django.utils import timezone

from equipamentos.models import TipoEquipamento


class PrioridadeChamado(models.TextChoices):
    BAIXA = 'baixa', 'Baixa'
    MEDIA = 'media', 'Média'
    ALTA = 'alta', 'Alta'
    CRITICA = 'critica', 'Crítica'


class StatusChamado(models.TextChoices):
    FILA = 'fila', 'Fila'
    EM_ATENDIMENTO = 'em_atendimento', 'Em atendimento'
    AGUARDANDO_ATENDIMENTO = 'aguardando_atendimento', 'Aguardando atendimento'
    ENCERRADO = 'encerrado', 'Encerrado'
    CANCELADO = 'cancelado', 'Cancelado'


STATUS_CHAMADO_EM_FLUXO = {
    StatusChamado.FILA,
    StatusChamado.EM_ATENDIMENTO,
    StatusChamado.AGUARDANDO_ATENDIMENTO,
}


class EtapaFluxoChamado(models.TextChoices):
    SOLICITADO = 'solicitado', 'Solicitado'
    TRIAGEM = 'triagem', 'Em triagem'
    AGUARDANDO_ESTOQUE = 'aguardando_estoque', 'Aguardando estoque'
    AGUARDANDO_APROVACAO = 'aguardando_aprovacao', 'Aguardando aprovação'
    APROVADO_PARA_RETIRADA = 'aprovado_para_retirada', 'Aprovado para retirada'
    EM_SEPARACAO = 'em_separacao', 'Em separação'
    PRONTO_PARA_ENTREGA = 'pronto_para_entrega', 'Pronto para entrega'
    ENCERRADO = 'encerrado', 'Encerrado'


FLUXO_CHAMADO_ETAPAS = [
    {
        'key': EtapaFluxoChamado.SOLICITADO,
        'label': 'Solicitado',
        'description': 'O chamado foi aberto pelo solicitante e aguarda triagem do time.',
        'icon': 'fa-inbox',
    },
    {
        'key': EtapaFluxoChamado.TRIAGEM,
        'label': 'Em triagem',
        'description': 'O analista ou estoquista assumiu o chamado e está conferindo a demanda.',
        'icon': 'fa-user-check',
    },
    {
        'key': EtapaFluxoChamado.AGUARDANDO_ESTOQUE,
        'label': 'Aguardando estoque',
        'description': 'O time está aguardando reposição ou confirmação de disponibilidade.',
        'icon': 'fa-warehouse',
    },
    {
        'key': EtapaFluxoChamado.AGUARDANDO_APROVACAO,
        'label': 'Aguardando aprovação',
        'description': 'O colaborador precisa aprovar a retirada antes da separação final.',
        'icon': 'fa-user-shield',
    },
    {
        'key': EtapaFluxoChamado.APROVADO_PARA_RETIRADA,
        'label': 'Aprovado para retirada',
        'description': 'A solicitação foi liberada e pode seguir para a separação do equipamento.',
        'icon': 'fa-circle-check',
    },
    {
        'key': EtapaFluxoChamado.EM_SEPARACAO,
        'label': 'Em separação',
        'description': 'O técnico está preparando os equipamentos para entrega.',
        'icon': 'fa-screwdriver-wrench',
    },
    {
        'key': EtapaFluxoChamado.PRONTO_PARA_ENTREGA,
        'label': 'Pronto para entrega',
        'description': 'Os equipamentos estão separados e prontos para o registro da entrega.',
        'icon': 'fa-box-open',
    },
    {
        'key': EtapaFluxoChamado.ENCERRADO,
        'label': 'Encerrado',
        'description': 'O chamado foi concluído e arquivado com a entrega registrada.',
        'icon': 'fa-circle-check',
    },
]

FLUXO_CHAMADO_ETAPAS_MAP = {etapa['key']: etapa for etapa in FLUXO_CHAMADO_ETAPAS}


class ServicoChamado(models.TextChoices):
    ENTREGA = 'entrega', 'Entrega de equipamento'
    RECOLHIMENTO = 'recolhimento', 'Recolhimento de equipamento'
    TROCA = 'troca', 'Troca de equipamento'
    MANUTENCAO = 'manutencao', 'Manutenção'
    INSTALACAO = 'instalacao', 'Instalação / configuração'
    ORIENTACAO = 'orientacao', 'Orientação'
    OUTRO = 'outro', 'Outro'


class SLANivel(models.TextChoices):
    NORMAL = 'normal', 'Dentro do prazo'
    ALERTA = 'alerta', 'Em alerta'
    ESCALADO = 'escalado', 'Escalonado'


class StatusTermoAceite(models.TextChoices):
    PENDENTE = 'pendente', 'Pendente'
    ASSINADO = 'assinado', 'Assinado'


def termo_aceite_expires_at():
    dias = max(1, int(getattr(settings, 'ITAM_TERMO_ASSINATURA_VALIDADE_DIAS', 7) or 7))
    return timezone.now() + timedelta(days=dias)


SLA_PRAZOS_MINUTOS = {
    PrioridadeChamado.BAIXA: 48 * 60,
    PrioridadeChamado.MEDIA: 24 * 60,
    PrioridadeChamado.ALTA: 8 * 60,
    PrioridadeChamado.CRITICA: 4 * 60,
}


class Chamado(models.Model):
    titulo = models.CharField(max_length=150)
    descricao = models.TextField()
    servico_realizado = models.CharField(
        max_length=30,
        choices=ServicoChamado.choices,
        blank=True,
        default='',
        db_index=True,
    )
    tipo_equipamento_solicitado = models.CharField(
        max_length=30,
        choices=TipoEquipamento.choices,
        blank=True,
        default='',
        db_index=True,
    )
    equipamento = models.ForeignKey(
        'equipamentos.Equipamento',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='chamados',
    )
    solicitante = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='chamados_usuario',
    )
    destinatario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='chamados_destinatario',
        verbose_name='Colaborador',
    )
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='chamados_responsavel',
    )
    prioridade = models.CharField(
        max_length=20,
        choices=PrioridadeChamado.choices,
        default=PrioridadeChamado.MEDIA,
    )
    status = models.CharField(
        max_length=30,
        choices=StatusChamado.choices,
        default=StatusChamado.FILA,
    )
    fluxo_etapa = models.CharField(
        max_length=40,
        choices=EtapaFluxoChamado.choices,
        default=EtapaFluxoChamado.SOLICITADO,
        db_index=True,
    )
    aprovado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='chamados_aprovados',
    )
    aprovado_em = models.DateTimeField(null=True, blank=True)
    solucao = models.TextField(blank=True)
    data_fechamento = models.DateTimeField(null=True, blank=True)
    cancelado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='chamados_cancelados',
    )
    cancelado_em = models.DateTimeField(null=True, blank=True)
    motivo_cancelamento = models.TextField(blank=True)
    sla_nivel = models.CharField(max_length=20, choices=SLANivel.choices, default=SLANivel.NORMAL, db_index=True)
    sla_alertado_em = models.DateTimeField(null=True, blank=True)
    sla_escalado_em = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'#{self.pk or "novo"} - {self.titulo}'

    def save(self, *args, **kwargs):
        if self.status in {StatusChamado.ENCERRADO, StatusChamado.CANCELADO}:
            self.fluxo_etapa = EtapaFluxoChamado.ENCERRADO
            if not self.data_fechamento:
                self.data_fechamento = timezone.now()
        else:
            if self.fluxo_etapa == EtapaFluxoChamado.ENCERRADO:
                self.fluxo_etapa = EtapaFluxoChamado.SOLICITADO
            self.data_fechamento = None
        super().save(*args, **kwargs)

    @property
    def tempo_aberto(self):
        referencia = self.data_fechamento or timezone.now()
        return referencia - self.created_at

    @property
    def sla_duracao_minutos(self):
        return SLA_PRAZOS_MINUTOS.get(self.prioridade, 24 * 60)

    @property
    def sla_prazo_em(self):
        base = self.created_at or timezone.now()
        return base + timedelta(minutes=self.sla_duracao_minutos)

    @property
    def sla_momento_alerta(self):
        janela = max(30, int(self.sla_duracao_minutos * 0.25))
        return self.sla_prazo_em - timedelta(minutes=janela)

    @property
    def sla_estado_atual(self):
        if self.status == StatusChamado.CANCELADO:
            return 'cancelado'
        if self.status == StatusChamado.ENCERRADO:
            return 'encerrado'

        agora = timezone.now()
        if self.sla_nivel == SLANivel.ESCALADO or agora >= self.sla_prazo_em:
            return SLANivel.ESCALADO
        if self.sla_nivel == SLANivel.ALERTA or agora >= self.sla_momento_alerta:
            return SLANivel.ALERTA
        return SLANivel.NORMAL

    @property
    def sla_status_label(self):
        mapa = {
            'encerrado': 'Encerrado',
            'cancelado': 'Cancelado',
            SLANivel.NORMAL: 'Dentro do prazo',
            SLANivel.ALERTA: 'Em alerta',
            SLANivel.ESCALADO: 'Escalonado',
        }
        return mapa.get(self.sla_estado_atual, 'Dentro do prazo')

    @property
    def sla_status_tone(self):
        mapa = {
            'encerrado': 'success',
            'cancelado': 'secondary',
            SLANivel.NORMAL: 'success',
            SLANivel.ALERTA: 'warning',
            SLANivel.ESCALADO: 'danger',
        }
        return mapa.get(self.sla_estado_atual, 'secondary')

    @property
    def sla_restante_label(self):
        if self.status == StatusChamado.CANCELADO:
            return 'Chamado cancelado'
        if self.status == StatusChamado.ENCERRADO:
            return 'Chamado encerrado'

        delta = self.sla_prazo_em - timezone.now()
        total_minutos = int(delta.total_seconds() // 60)
        horas = abs(total_minutos) // 60
        minutos = abs(total_minutos) % 60

        if total_minutos >= 0:
            if horas:
                return f'{horas}h {minutos:02d}m restantes'
            return f'{minutos}m restantes'

        if horas:
            return f'Atrasado há {horas}h {minutos:02d}m'
        return f'Atrasado há {minutos}m'

    @property
    def sla_em_atraso(self):
        return self.status != StatusChamado.ENCERRADO and timezone.now() >= self.sla_prazo_em

    @property
    def itens_solicitados_resumo(self):
        grupos = self._itens_solicitados_agrupados()
        if not grupos:
            if self.tipo_equipamento_solicitado:
                return self.get_tipo_equipamento_solicitado_display()
            return '-'

        labels = [
            f"{grupo['label']} x{grupo['quantidade']}" if grupo['quantidade'] != 1 else grupo['label']
            for grupo in grupos
        ]
        if len(labels) <= 3:
            return ', '.join(labels)
        return f'{", ".join(labels[:3])} +{len(labels) - 3}'

    def _itens_solicitados_agrupados(self):
        grupos = {}
        for item in self.itens_solicitados.all().order_by('id'):
            key = (item.tipo_equipamento, item.tipo_outro, item.observacao)
            if key not in grupos:
                grupos[key] = {
                    'label': item.tipo_display,
                    'quantidade': 0,
                    'observacao': item.observacao,
                }
            grupos[key]['quantidade'] += item.quantidade or 1
        return list(grupos.values())

    def fechar(self):
        return self.encerrar()

    def encerrar(self):
        self.status = StatusChamado.ENCERRADO
        self.fluxo_etapa = EtapaFluxoChamado.ENCERRADO
        self.data_fechamento = timezone.now()
        return self

    def cancelar(self, *, usuario=None, motivo=''):
        agora = timezone.now()
        self.status = StatusChamado.CANCELADO
        self.fluxo_etapa = EtapaFluxoChamado.ENCERRADO
        self.data_fechamento = agora
        self.cancelado_em = agora
        self.cancelado_por = usuario
        self.motivo_cancelamento = motivo
        return self

    def marcar_fluxo(self, etapa, *, aprovado_por=None, aprovado_em=None):
        self.fluxo_etapa = etapa
        if etapa == EtapaFluxoChamado.ENCERRADO:
            self.status = StatusChamado.ENCERRADO
            self.data_fechamento = aprovado_em or timezone.now()
        else:
            if self.status == StatusChamado.ENCERRADO:
                self.status = StatusChamado.FILA
            self.data_fechamento = None

        if aprovado_por is not None:
            self.aprovado_por = aprovado_por
            self.aprovado_em = aprovado_em or timezone.now()

        return self

    def itens_solicitados_texto_formatado(self):
        linhas = []
        for grupo in self._itens_solicitados_agrupados():
            linha = f"{grupo['label']}; {grupo['quantidade']}"
            if grupo['observacao']:
                linha = f"{linha}; {grupo['observacao']}"
            linhas.append(linha)
        return '\n'.join(linhas)

    @property
    def usuario_destinatario(self):
        return self.destinatario or self.solicitante

    @property
    def destinatario_nome_completo(self):
        pessoa = self.usuario_destinatario
        return pessoa.nome_completo if pessoa else '-'

    @property
    def destinatario_matricula(self):
        pessoa = self.usuario_destinatario
        return pessoa.matricula if pessoa else '-'

    @property
    def solicitacao_origem_label(self):
        if self.solicitante_id and self.destinatario_id and self.solicitante_id == self.destinatario_id:
            return 'Solicitacao feita pelo proprio solicitante'
        if self.solicitante:
            if self.destinatario:
                return f"Solicitacao feita pelo gestor {self.solicitante.nome_completo} em nome de {self.destinatario.nome_completo}"
            return f"Solicitacao registrada por {self.solicitante.nome_completo}"
        return '-'

    @property
    def fluxo_etapa_atual(self):
        return self.fluxo_etapa or EtapaFluxoChamado.SOLICITADO

    @property
    def fluxo_etapa_label(self):
        etapa = FLUXO_CHAMADO_ETAPAS_MAP.get(self.fluxo_etapa_atual)
        return etapa['label'] if etapa else self.get_fluxo_etapa_display()

    @property
    def fluxo_etapa_descricao(self):
        etapa = FLUXO_CHAMADO_ETAPAS_MAP.get(self.fluxo_etapa_atual)
        return etapa['description'] if etapa else ''

    @property
    def fluxo_etapas(self):
        chave_atual = self.fluxo_etapa_atual
        ordem_atual = next((index for index, etapa in enumerate(FLUXO_CHAMADO_ETAPAS) if etapa['key'] == chave_atual), 0)

        etapas = []
        for index, etapa in enumerate(FLUXO_CHAMADO_ETAPAS):
            etapas.append(
                {
                    **etapa,
                    'done': index < ordem_atual,
                    'active': index == ordem_atual,
                }
            )
        return etapas

    @property
    def aprovado_por_label(self):
        if not self.aprovado_por:
            return '-'
        if self.aprovado_em:
            return f'{self.aprovado_por.nome_completo} em {timezone.localtime(self.aprovado_em).strftime("%d/%m/%Y %H:%M")}'
        return self.aprovado_por.nome_completo


class ChamadoFluxoEvento(models.Model):
    chamado = models.ForeignKey(
        Chamado,
        on_delete=models.CASCADE,
        related_name='fluxo_eventos',
        verbose_name='Chamado',
    )
    etapa_anterior = models.CharField('Etapa anterior', max_length=40, choices=EtapaFluxoChamado.choices, blank=True, default='')
    etapa_nova = models.CharField('Nova etapa', max_length=40, choices=EtapaFluxoChamado.choices)
    status_anterior = models.CharField('Status anterior', max_length=30, choices=StatusChamado.choices, blank=True, default='')
    status_novo = models.CharField('Novo status', max_length=30, choices=StatusChamado.choices)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='eventos_fluxo_chamados',
        verbose_name='Usuario da acao',
    )
    observacao = models.CharField('Observacao', max_length=160, blank=True)
    sla_alertado_em = models.DateTimeField('SLA da etapa alertado em', null=True, blank=True)
    sla_escalado_em = models.DateTimeField('SLA da etapa escalado em', null=True, blank=True)
    criado_em = models.DateTimeField('Criado em', default=timezone.now, db_index=True)

    class Meta:
        verbose_name = 'Evento de fluxo do chamado'
        verbose_name_plural = 'Eventos de fluxo dos chamados'
        ordering = ['criado_em', 'id']
        indexes = [
            models.Index(fields=['chamado', 'criado_em']),
            models.Index(fields=['etapa_nova', 'criado_em']),
        ]

    def __str__(self):
        return f'Chamado #{self.chamado_id}: {self.etapa_anterior_label} -> {self.etapa_nova_label}'

    @property
    def etapa_anterior_label(self):
        if not self.etapa_anterior:
            return 'Inicio'
        return dict(EtapaFluxoChamado.choices).get(self.etapa_anterior, self.etapa_anterior)

    @property
    def etapa_nova_label(self):
        return dict(EtapaFluxoChamado.choices).get(self.etapa_nova, self.etapa_nova)

    @property
    def status_anterior_label(self):
        if not self.status_anterior:
            return '-'
        return dict(StatusChamado.choices).get(self.status_anterior, self.status_anterior)

    @property
    def status_novo_label(self):
        return dict(StatusChamado.choices).get(self.status_novo, self.status_novo)


def _usuario_evento_fluxo(instance):
    usuario = getattr(instance, '_fluxo_evento_usuario', None)
    if usuario and getattr(usuario, 'is_authenticated', True):
        return usuario
    return None


def _observacao_evento_fluxo(instance):
    return (getattr(instance, '_fluxo_evento_observacao', '') or '')[:160]


def _limpar_contexto_evento_fluxo(instance):
    for attr in ('_fluxo_estado_anterior', '_fluxo_evento_usuario', '_fluxo_evento_observacao'):
        if hasattr(instance, attr):
            delattr(instance, attr)


def _snapshot_fluxo(instance):
    return {
        'status': instance.status or '',
        'fluxo_etapa': instance.fluxo_etapa or '',
    }


def _criar_evento_fluxo_chamado(instance, anterior):
    atual = _snapshot_fluxo(instance)
    if anterior and anterior == atual:
        return
    ChamadoFluxoEvento.objects.create(
        chamado=instance,
        etapa_anterior=(anterior or {}).get('fluxo_etapa', ''),
        etapa_nova=atual['fluxo_etapa'],
        status_anterior=(anterior or {}).get('status', ''),
        status_novo=atual['status'],
        usuario=_usuario_evento_fluxo(instance),
        observacao=_observacao_evento_fluxo(instance),
    )


def _preparar_snapshot_fluxo(sender, instance, **kwargs):
    if not instance.pk:
        instance._fluxo_estado_anterior = None
        return
    anterior = sender.objects.filter(pk=instance.pk).values('status', 'fluxo_etapa').first()
    instance._fluxo_estado_anterior = {
        'status': (anterior or {}).get('status', ''),
        'fluxo_etapa': (anterior or {}).get('fluxo_etapa', ''),
    }


def _registrar_evento_fluxo(sender, instance, created, **kwargs):
    try:
        anterior = None if created else getattr(instance, '_fluxo_estado_anterior', None)
        if created or anterior:
            _criar_evento_fluxo_chamado(instance, anterior)
    finally:
        _limpar_contexto_evento_fluxo(instance)


pre_save.connect(_preparar_snapshot_fluxo, sender=Chamado, dispatch_uid='chamados_preparar_snapshot_fluxo')
post_save.connect(_registrar_evento_fluxo, sender=Chamado, dispatch_uid='chamados_registrar_evento_fluxo')


class ChamadoItemSolicitado(models.Model):
    chamado = models.ForeignKey(Chamado, on_delete=models.CASCADE, related_name='itens_solicitados')
    tipo_equipamento = models.CharField(max_length=30, choices=TipoEquipamento.choices)
    tipo_outro = models.CharField(max_length=100, blank=True)
    quantidade = models.PositiveIntegerField(default=1)
    observacao = models.CharField(max_length=200, blank=True)
    equipamento_entregue = models.ForeignKey(
        'equipamentos.Equipamento',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='itens_chamado_entregues',
        verbose_name='Equipamento entregue',
    )
    entregue_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='itens_chamado_entregues',
        verbose_name='Entregue por',
    )
    entregue_em = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Item solicitado'
        verbose_name_plural = 'Itens solicitados'
        ordering = ['id']

    def __str__(self):
        return f'{self.tipo_display} x{self.quantidade}'

    @property
    def tipo_display(self):
        if self.tipo_equipamento == TipoEquipamento.OUTRO:
            return self.tipo_outro or 'Outro'
        return self.get_tipo_equipamento_display()

    @property
    def icone_visual(self):
        icons = {
            'accesspoint': 'fa-wifi',
            'adaptador': 'fa-plug',
            'biometria': 'fa-fingerprint',
            'cabo': 'fa-grip-lines',
            'cadeado_trava': 'fa-lock',
            'caixa_som': 'fa-volume-high',
            'camera_seguranca': 'fa-video',
            'carregador': 'fa-charging-station',
            'celular': 'fa-mobile-screen-button',
            'certificado_digital': 'fa-certificate',
            'chip_linha_movel': 'fa-sim-card',
            'cofre_senha': 'fa-vault',
            'coletor_dados': 'fa-barcode',
            'conta_privilegiada': 'fa-user-shield',
            'controle_acesso': 'fa-id-card',
            'controle_apresentador': 'fa-person-chalkboard',
            'desktop_avancado': 'fa-computer',
            'desktop_padrao': 'fa-computer',
            'desktop_plus': 'fa-computer',
            'dockstation': 'fa-diagram-project',
            'estabilizador': 'fa-bolt',
            'fibra_optica': 'fa-network-wired',
            'firewall': 'fa-shield-halved',
            'fone': 'fa-headphones',
            'fonte': 'fa-plug-circle-bolt',
            'hd_externo': 'fa-hard-drive',
            'headset': 'fa-headset',
            'hub_usb': 'fa-diagram-project',
            'impressora': 'fa-print',
            'impressora_termica': 'fa-receipt',
            'ipad_tablet': 'fa-tablet-screen-button',
            'leitor_codigo_barras': 'fa-barcode',
            'leitor_rfid': 'fa-tower-broadcast',
            'macbook': 'fa-laptop',
            'maquina_virtual': 'fa-cube',
            'microfone': 'fa-microphone',
            'modem_4g': 'fa-signal',
            'mochila': 'fa-briefcase',
            'monitor': 'fa-display',
            'mouse': 'fa-computer-mouse',
            'nobreak': 'fa-car-battery',
            'notebook_avancado': 'fa-laptop',
            'notebook_padrao': 'fa-laptop',
            'nvr_dvr': 'fa-server',
            'patch_panel': 'fa-ethernet',
            'pendrive': 'fa-hard-drive',
            'plotter': 'fa-scroll',
            'projetor': 'fa-video',
            'qsfp': 'fa-plug',
            'ramal_telefone_ip': 'fa-phone-volume',
            'relogio_ponto': 'fa-clock',
            'roteador': 'fa-route',
            'roteador_wifi': 'fa-wifi',
            'scanner': 'fa-qrcode',
            'servidor_fisico': 'fa-server',
            'servidor_virtual': 'fa-cloud',
            'sfp': 'fa-plug',
            'smartcard': 'fa-id-card-clip',
            'storage_nas': 'fa-database',
            'switch': 'fa-network-wired',
            'tablet_android': 'fa-tablet-screen-button',
            'teclado': 'fa-keyboard',
            'token_fisico': 'fa-key',
            'tv_corporativa': 'fa-tv',
            'ultrabook': 'fa-laptop',
            'webcam': 'fa-camera',
        }
        return icons.get(self.tipo_equipamento, 'fa-box-open')

    @property
    def tom_visual(self):
        groups = {
            'endpoint': {
                'desktop_avancado',
                'desktop_padrao',
                'desktop_plus',
                'macbook',
                'notebook_avancado',
                'notebook_padrao',
                'ultrabook',
            },
            'peripheral': {
                'adaptador',
                'cabo',
                'carregador',
                'dockstation',
                'fone',
                'fonte',
                'headset',
                'hub_usb',
                'microfone',
                'mochila',
                'monitor',
                'mouse',
                'pendrive',
                'projetor',
                'teclado',
                'tv_corporativa',
                'webcam',
            },
            'network': {
                'accesspoint',
                'fibra_optica',
                'firewall',
                'modem_4g',
                'nvr_dvr',
                'patch_panel',
                'qsfp',
                'roteador',
                'roteador_wifi',
                'sfp',
                'storage_nas',
                'switch',
            },
            'security': {
                'biometria',
                'cadeado_trava',
                'camera_seguranca',
                'certificado_digital',
                'cofre_senha',
                'conta_privilegiada',
                'controle_acesso',
                'smartcard',
                'token_fisico',
            },
            'service': {
                'caixa_som',
                'chip_linha_movel',
                'coletor_dados',
                'controle_apresentador',
                'impressora',
                'impressora_termica',
                'ipad_tablet',
                'leitor_codigo_barras',
                'leitor_rfid',
                'plotter',
                'ramal_telefone_ip',
                'relogio_ponto',
                'scanner',
                'tablet_android',
            },
            'compute': {
                'hd_externo',
                'maquina_virtual',
                'servidor_fisico',
                'servidor_virtual',
            },
            'energy': {
                'estabilizador',
                'nobreak',
            },
        }
        for tone, values in groups.items():
            if self.tipo_equipamento in values:
                return tone
        return 'default'

    @property
    def foi_entregue(self):
        return self.equipamento_entregue_id is not None

    @property
    def equipamento_entregue_label(self):
        if not self.equipamento_entregue:
            return '-'
        return self.equipamento_entregue.id_patrimonio


class TermoAceiteDigital(models.Model):
    chamado = models.OneToOneField(
        Chamado,
        on_delete=models.CASCADE,
        related_name='aceite_digital',
        verbose_name='Chamado',
    )
    token = models.UUIDField('Token publico', default=uuid.uuid4, unique=True, db_index=True, editable=False)
    status = models.CharField(
        'Status',
        max_length=20,
        choices=StatusTermoAceite.choices,
        default=StatusTermoAceite.PENDENTE,
        db_index=True,
    )
    nome_assinante = models.CharField('Nome do assinante', max_length=150, blank=True)
    matricula_assinante = models.CharField('Matricula do assinante', max_length=20, blank=True)
    assinatura_data_url = models.TextField('Assinatura capturada', blank=True)
    documento_hash = models.CharField('Hash SHA-256 do termo', max_length=64, blank=True, db_index=True)
    expires_at = models.DateTimeField('Expira em', default=termo_aceite_expires_at, db_index=True)
    enviado_em = models.DateTimeField('Enviado em', null=True, blank=True)
    enviado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='termos_enviados',
        verbose_name='Enviado por',
    )
    envio_total = models.PositiveIntegerField('Total de envios', default=0)
    email_enviado = models.BooleanField('E-mail enviado', default=False)
    email_destino = models.EmailField('E-mail de destino', blank=True, default='')
    ip_assinatura = models.GenericIPAddressField('IP da assinatura', null=True, blank=True)
    user_agent = models.CharField('User agent', max_length=255, blank=True)
    assinado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='termos_assinados',
        verbose_name='Assinado por',
    )
    assinado_em = models.DateTimeField('Assinado em', null=True, blank=True)
    created_at = models.DateTimeField('Criado em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Aceite digital de termo'
        verbose_name_plural = 'Aceites digitais de termos'
        ordering = ['-created_at']

    def __str__(self):
        return f'Termo #{self.chamado_id} - {self.get_status_display()}'

    def save(self, *args, **kwargs):
        if not self.expires_at and not self.is_assinado:
            self.expires_at = termo_aceite_expires_at()
        super().save(*args, **kwargs)

    @property
    def is_assinado(self):
        return self.status == StatusTermoAceite.ASSINADO

    @property
    def is_expirado(self):
        return not self.is_assinado and bool(self.expires_at and timezone.now() > self.expires_at)

    @property
    def pode_assinar(self):
        return not self.is_assinado and not self.is_expirado

    @property
    def status_operacional_label(self):
        if self.is_assinado:
            return 'Assinado'
        if self.is_expirado:
            return 'Expirado'
        return 'Pendente'

    @property
    def documento_hash_curto(self):
        if not self.documento_hash:
            return '-'
        return self.documento_hash[:12]

    @property
    def assinado_em_label(self):
        if not self.assinado_em:
            return '-'
        return timezone.localtime(self.assinado_em).strftime('%d/%m/%Y %H:%M')

    @property
    def expires_at_label(self):
        if not self.expires_at:
            return '-'
        return timezone.localtime(self.expires_at).strftime('%d/%m/%Y %H:%M')

    @property
    def enviado_em_label(self):
        if not self.enviado_em:
            return '-'
        return timezone.localtime(self.enviado_em).strftime('%d/%m/%Y %H:%M')

auditlog.register(Chamado, exclude_fields=['solucao'])
auditlog.register(ChamadoItemSolicitado)
auditlog.register(TermoAceiteDigital, exclude_fields=['assinatura_data_url'])

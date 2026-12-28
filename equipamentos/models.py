import io
import json
import secrets
import uuid
from calendar import monthrange
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from urllib.parse import urljoin

import qrcode
from auditlog.registry import auditlog
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class TipoEquipamento(models.TextChoices):
    ADAPTADOR = 'adaptador', 'Adaptador'
    ACCESSPOINT = 'accesspoint', 'Access Point'
    BIOMETRIA = 'biometria', 'Biometria'
    CABO = 'cabo', 'Cabo'
    CADEADO_TRAVA = 'cadeado_trava', 'Cadeado/Trava'
    CAIXA_SOM = 'caixa_som', 'Caixa de Som'
    CAMERA_SEGURANCA = 'camera_seguranca', 'Camera de Seguranca'
    CARREGADOR = 'carregador', 'Carregador'
    CELULAR = 'celular', 'Celular'
    CERTIFICADO_DIGITAL = 'certificado_digital', 'Certificado Digital'
    CHIP_LINHA_MOVEL = 'chip_linha_movel', 'Chip/Linha Movel'
    COFRE_SENHA = 'cofre_senha', 'Cofre de Senha'
    COLETOR_DADOS = 'coletor_dados', 'Coletor de Dados'
    CONTA_PRIVILEGIADA = 'conta_privilegiada', 'Conta Privilegiada'
    CONTROLE_ACESSO = 'controle_acesso', 'Controle de Acesso'
    CONTROLE_APRESENTADOR = 'controle_apresentador', 'Controle Apresentador'
    DESKTOP_AVANCADO = 'desktop_avancado', 'Desktop Avançado'
    DESKTOP_PADRAO = 'desktop_padrao', 'Desktop Padrão'
    DESKTOP_PLUS = 'desktop_plus', 'Desktop Plus'
    DOCKSTATION = 'dockstation', 'Dockstation'
    ESTABILIZADOR = 'estabilizador', 'Estabilizador'
    FIBRA_OPTICA = 'fibra_optica', 'Fibra Óptica'
    FIREWALL = 'firewall', 'Firewall'
    FONE = 'fone', 'Fone'
    FONTE = 'fonte', 'Fonte'
    HD_EXTERNO = 'hd_externo', 'HD Externo'
    HEADSET = 'headset', 'Headset'
    HUB_USB = 'hub_usb', 'Hub USB'
    IMPRESSORA = 'impressora', 'Impressora'
    IMPRESSORA_TERMICA = 'impressora_termica', 'Impressora Termica'
    IPAD_TABLET = 'ipad_tablet', 'iPad/Tablet'
    LEITOR_CODIGO_BARRAS = 'leitor_codigo_barras', 'Leitor de Codigo de Barras'
    LEITOR_RFID = 'leitor_rfid', 'Leitor RFID'
    MACBOOK = 'macbook', 'MacBook'
    MAQUINA_VIRTUAL = 'maquina_virtual', 'Maquina Virtual'
    MICROFONE = 'microfone', 'Microfone'
    MODEM_4G = 'modem_4g', 'Modem 4G/5G'
    MOCHILA = 'mochila', 'Mochila'
    MONITOR = 'monitor', 'Monitor'
    MOUSE = 'mouse', 'Mouse'
    NOBREAK = 'nobreak', 'Nobreak'
    NOTEBOOK_AVANCADO = 'notebook_avancado', 'Notebook Avançado'
    NOTEBOOK_PADRAO = 'notebook_padrao', 'Notebook Padrão'
    NVR_DVR = 'nvr_dvr', 'NVR/DVR'
    PATCH_PANEL = 'patch_panel', 'Patch Panel'
    PENDRIVE = 'pendrive', 'Pendrive'
    PLOTTER = 'plotter', 'Plotter'
    PROJETOR = 'projetor', 'Projetor'
    QSF = 'qsfp', 'QSFP'
    RAMAL_TELEFONE_IP = 'ramal_telefone_ip', 'Ramal/Telefone IP'
    RELOGIO_PONTO = 'relogio_ponto', 'Relogio de Ponto'
    ROTEADOR = 'roteador', 'Roteador'
    ROTEADOR_WIFI = 'roteador_wifi', 'Roteador Wi-Fi'
    SCANNER = 'scanner', 'Scanner'
    SERVIDOR_FISICO = 'servidor_fisico', 'Servidor Fisico'
    SERVIDOR_VIRTUAL = 'servidor_virtual', 'Servidor Virtual'
    SFP = 'sfp', 'SFP'
    SMARTCARD = 'smartcard', 'Smartcard'
    STORAGE_NAS = 'storage_nas', 'Storage/NAS'
    SWITCH = 'switch', 'Switch'
    TABLET_ANDROID = 'tablet_android', 'Tablet Android'
    TECLADO = 'teclado', 'Teclado'
    TOKEN_FISICO = 'token_fisico', 'Token Fisico'
    TV_CORPORATIVA = 'tv_corporativa', 'TV Corporativa'
    ULTRABOOK = 'ultrabook', 'Ultrabook'
    WEBCAM = 'webcam', 'Webcam'
    OUTRO = 'outro', 'Outro'


class StatusEquipamento(models.TextChoices):
    EM_ESTOQUE = 'em_estoque', 'Em estoque'
    EM_USO = 'em_uso', 'Em uso'
    EM_MANUTENCAO = 'em_manutencao', 'Em manutenção'
    RESERVADO = 'reservado', 'Reservado'
    DESCARTADO = 'descartado', 'Descartado'
    AGUARDANDO_APROVACAO = 'aguardando', 'Aguardando aprovação'


class CondicaoEquipamento(models.TextChoices):
    OTIMO = 'otimo', 'Ótimo'
    BOM = 'bom', 'Bom'
    REGULAR = 'regular', 'Regular'
    RUIM = 'ruim', 'Ruim'
    INUTIL = 'inutil', 'Inútil'


class StatusMonitoramento(models.TextChoices):
    DESCONHECIDO = 'desconhecido', 'Desconhecido'
    ONLINE = 'online', 'Online'
    ALERTA = 'alerta', 'Alerta'
    OFFLINE = 'offline', 'Offline'


class TipoRelacionamentoEquipamento(models.TextChoices):
    USA = 'usa', 'Usa'
    CONECTADO_A = 'conectado_a', 'Conectado a'
    DEPENDE_DE = 'depende_de', 'Depende de'
    ATENDE = 'atende', 'Atende'
    PROTEGE = 'protege', 'Protege'
    HOSPEDA = 'hospeda', 'Hospeda'
    SUBSTITUI = 'substitui', 'Substitui'
    PARTE_DE = 'parte_de', 'Parte de'
    OUTRO = 'outro', 'Outro'


class ClassificacaoLote(models.TextChoices):
    NAO_CLASSIFICADO = 'nao_classificado', 'Nao classificado'
    PRODUCAO = 'producao', 'Dados de producao'
    ARTIFICIAL = 'artificial', 'Dados artificiais ou de homologacao'


class StatusOperacaoHigiene(models.TextChoices):
    AGUARDANDO = 'aguardando', 'Aguardando execucao'
    BACKUP = 'backup', 'Criando backup'
    LIMPANDO = 'limpando', 'Removendo dados'
    CONCLUIDA = 'concluida', 'Concluida'
    FALHOU = 'falhou', 'Falhou'


class AgenteMonitoramento(models.Model):
    nome = models.CharField('Nome do agente', max_length=120)
    token_hash = models.CharField('Hash do token', max_length=64, unique=True, db_index=True, editable=False)
    token_hint = models.CharField('Final do token', max_length=8, blank=True, editable=False)
    equipamento_vinculado = models.ForeignKey(
        'Equipamento',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='agentes_monitoramento',
        verbose_name='Equipamento vinculado',
    )
    host_name = models.CharField('Host principal', max_length=120, blank=True)
    ativo = models.BooleanField('Ativo', default=True)
    versao_agente = models.CharField('Versao do agente', max_length=40, blank=True)
    last_seen_at = models.DateTimeField('Último heartbeat', null=True, blank=True)
    last_ip = models.GenericIPAddressField('Último IP', null=True, blank=True)
    metadata = models.JSONField('Metadata', default=dict, blank=True)
    token_rotated_at = models.DateTimeField('Token rotacionado em', null=True, blank=True)
    token_revoked_at = models.DateTimeField('Token revogado em', null=True, blank=True)
    signature_required = models.BooleanField('Assinatura de requisicao obrigatoria', default=True)
    last_request_timestamp = models.BigIntegerField('Timestamp da ultima requisicao', default=0, editable=False)
    last_signed_at = models.DateTimeField('Ultima requisicao assinada', null=True, blank=True, editable=False)
    criado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='agentes_monitoramento',
        verbose_name='Criado por',
    )
    created_at = models.DateTimeField('Criado em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Agente de monitoramento'
        verbose_name_plural = 'Agentes de monitoramento'
        ordering = ['nome']
        indexes = [
            models.Index(fields=['ativo', 'equipamento_vinculado']),
            models.Index(fields=['versao_agente']),
        ]

    def __str__(self):
        return self.nome or f'Agente {self.pk}'

    @staticmethod
    def digest_token(raw_token):
        return sha256(str(raw_token or '').encode('utf-8')).hexdigest()

    def _definir_novo_token(self):
        raw_token = secrets.token_urlsafe(32)
        self.token_hash = self.digest_token(raw_token)
        self.token_hint = raw_token[-8:]
        self._issued_token = raw_token
        return raw_token

    def save(self, *args, **kwargs):
        if not self.token_hash:
            self._definir_novo_token()
        super().save(*args, **kwargs)

    @property
    def token_emitido(self):
        return getattr(self, '_issued_token', '')

    @property
    def token(self):
        """Compatibilidade interna: o segredo existe somente no momento da emissao."""
        return self.token_emitido

    @property
    def token_resumo(self):
        if not self.token_hint:
            return '-'
        return f'...{self.token_hint}'

    @property
    def versao_esperada(self):
        return (getattr(settings, 'ITAM_WINDOWS_AGENT_EXPECTED_VERSION', '') or '').strip()

    @property
    def atualizacao_pendente(self):
        versao_esperada = self.versao_esperada
        if not versao_esperada:
            return False
        return (self.versao_agente or '').strip() != versao_esperada

    def rotacionar_token(self):
        raw_token = self._definir_novo_token()
        self.ativo = True
        self.signature_required = True
        self.last_request_timestamp = 0
        self.last_signed_at = None
        self.token_rotated_at = timezone.now()
        self.token_revoked_at = None
        self.save(
            update_fields=[
                'token_hash',
                'token_hint',
                'ativo',
                'signature_required',
                'last_request_timestamp',
                'last_signed_at',
                'token_rotated_at',
                'token_revoked_at',
                'updated_at',
            ]
        )
        return raw_token

    def revogar_token(self):
        self.ativo = False
        self.token_revoked_at = timezone.now()
        self.save(update_fields=['ativo', 'token_revoked_at', 'updated_at'])

    def pode_reportar_equipamento(self, equipamento):
        if not self.equipamento_vinculado_id:
            return not getattr(settings, 'ITAM_AGENT_REQUIRE_ASSET_BINDING', True)
        return bool(equipamento and equipamento.pk == self.equipamento_vinculado_id)


class Equipamento(models.Model):
    id_patrimonio = models.CharField('Patrimônio (Ativo)', max_length=50, unique=True, db_index=True)
    tipo = models.CharField('Tipo', max_length=30, choices=TipoEquipamento.choices)
    tipo_outro = models.CharField('Tipo (outro)', max_length=100, blank=True)
    marca = models.CharField('Marca', max_length=50, blank=True)
    modelo = models.CharField('Modelo', max_length=100, blank=True)
    service_tag = models.CharField('Service Tag', max_length=100, blank=True, db_index=True)
    imei = models.CharField('IMEI', max_length=20, blank=True)
    numero_serie = models.CharField('Número de série', max_length=100, blank=True)
    usuario_windows_esperado = models.CharField('Usuário Windows esperado', max_length=150, blank=True)
    monitor_patrimonio = models.CharField('Monitor (patrimônio)', max_length=50, blank=True)

    status = models.CharField(
        'Status',
        max_length=20,
        choices=StatusEquipamento.choices,
        default=StatusEquipamento.EM_ESTOQUE,
        db_index=True,
    )
    condicao = models.CharField(
        'Condição',
        max_length=20,
        choices=CondicaoEquipamento.choices,
        default=CondicaoEquipamento.BOM,
    )

    responsavel = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='patrimonios',
        verbose_name='Responsável atual',
    )
    data_atribuicao = models.DateTimeField('Data de atribuição', null=True, blank=True)

    site = models.CharField('Site', max_length=100, blank=True)
    setor = models.CharField('Setor', max_length=100, blank=True)
    andar_sala = models.CharField('Andar/Sala', max_length=50, blank=True)

    descricao = models.TextField('Descrição/Observações', blank=True)
    especificacoes = models.JSONField(
        'Especificações',
        default=dict,
        blank=True,
        help_text='Dados específicos do equipamento (CPU, RAM, GPU, etc.)',
    )
    data_aquisicao = models.DateField('Data de aquisição', null=True, blank=True)
    valor_aquisicao = models.DecimalField(
        'Valor de aquisição (R$)',
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )
    fornecedor = models.CharField('Fornecedor', max_length=150, blank=True)
    garantia_ate = models.DateField('Garantia até', null=True, blank=True)
    vida_util_estimada_meses = models.PositiveIntegerField('Vida útil estimada (meses)', default=36)

    qr_code = models.ImageField('QR Code', upload_to='qrcodes/', blank=True, null=True)
    score_saude = models.FloatField('Score de saúde', default=100.0)

    monitoramento_ativo = models.BooleanField('Monitoramento ativo', default=False)
    monitoramento_status = models.CharField(
        'Status de monitoramento',
        max_length=20,
        choices=StatusMonitoramento.choices,
        default=StatusMonitoramento.DESCONHECIDO,
        db_index=True,
    )
    last_seen_at = models.DateTimeField('Último heartbeat', null=True, blank=True, db_index=True)
    last_telemetria_agente = models.ForeignKey(
        AgenteMonitoramento,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='equipamentos_vistos',
        verbose_name='Último agente',
    )
    last_telemetria_payload = models.JSONField('Último payload de telemetria', default=dict, blank=True)

    criado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='equipamentos_criados',
        verbose_name='Criado por',
    )
    lote_origem = models.ForeignKey(
        'EntradaLote',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='equipamentos_criados',
        verbose_name='Lote de origem',
        editable=False,
    )
    created_at = models.DateTimeField('Criado em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Equipamento'
        verbose_name_plural = 'Equipamentos'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['monitoramento_status', 'last_seen_at']),
        ]

    def __str__(self):
        return f'{self.get_tipo_display()} - {self.id_patrimonio}'

    @property
    def tipo_display(self):
        if self.tipo == TipoEquipamento.OUTRO:
            return self.tipo_outro or 'Outro'
        return self.get_tipo_display()

    @property
    def em_garantia(self):
        return bool(self.garantia_ate and self.garantia_ate >= timezone.now().date())

    @property
    def total_manutencoes(self):
        return self.movimentacoes.filter(tipo='manutencao').count()

    @property
    def custo_acumulado_manutencao(self):
        total = self.movimentacoes.aggregate(total=Sum('custo_manutencao'))['total']
        return total or Decimal('0.00')

    @property
    def percentual_custo_manutencao(self):
        if not self.valor_aquisicao:
            return None
        return (self.custo_acumulado_manutencao / self.valor_aquisicao) * Decimal('100')

    @property
    def idade_meses(self):
        if not self.data_aquisicao:
            return None
        hoje = timezone.localdate()
        meses = (hoje.year - self.data_aquisicao.year) * 12 + hoje.month - self.data_aquisicao.month
        if hoje.day < self.data_aquisicao.day:
            meses -= 1
        return max(0, meses)

    @property
    def data_prevista_substituicao(self):
        if not self.data_aquisicao or not self.vida_util_estimada_meses:
            return None
        total_months = self.data_aquisicao.month - 1 + self.vida_util_estimada_meses
        year = self.data_aquisicao.year + total_months // 12
        month = total_months % 12 + 1
        day = min(self.data_aquisicao.day, monthrange(year, month)[1])
        return self.data_aquisicao.replace(year=year, month=month, day=day)

    @property
    def localizacao_resumida(self):
        partes = [parte.strip() for parte in [self.site, self.setor, self.andar_sala] if parte and str(parte).strip()]
        return ' · '.join(partes) if partes else 'Sem localização'

    @property
    def monitoramento_em_atraso(self):
        if not self.monitoramento_ativo or not self.last_seen_at:
            return False
        limite_minutos = getattr(settings, 'ITAM_HEARTBEAT_STALE_MINUTES', 10)
        return self.last_seen_at < timezone.now() - timedelta(minutes=limite_minutos)

    def save(self, *args, **kwargs):
        if self.id_patrimonio and not self.qrcode_atualizado:
            self._gerar_qrcode()
        super().save(*args, **kwargs)

    @property
    def qr_payload(self):
        return '\n'.join(
            [
                f'Patrimônio: {self.id_patrimonio or "-"}',
                f'Marca: {self.marca or "-"}',
                f'Modelo: {self.modelo or "-"}',
                f'Service tag: {self.service_tag or "-"}',
                f'Responsável: {self.responsavel.nome_completo if self.responsavel else "-"}',
                f'Condição: {self.condicao_display_limpa}',
                f'Saúde: {self.score_saude_formatado}',
                f'Site: {self.site or "-"}',
                f'Setor: {self.setor or "-"}',
            ]
        )

    @property
    def qr_public_url(self):
        path = reverse('qr_equipamento_publico_curto', kwargs={'id_patrimonio': self.id_patrimonio})
        base_url = (getattr(settings, 'ITAM_QR_BASE_URL', '') or getattr(settings, 'SITE_URL', '') or '').strip()
        if not base_url:
            return path
        return urljoin(base_url.rstrip('/') + '/', path.lstrip('/'))

    @property
    def qr_code_payload(self):
        return self.qr_public_url

    @property
    def condicao_display_limpa(self):
        labels = {
            CondicaoEquipamento.OTIMO: 'Ótimo',
            CondicaoEquipamento.BOM: 'Bom',
            CondicaoEquipamento.REGULAR: 'Regular',
            CondicaoEquipamento.RUIM: 'Ruim',
            CondicaoEquipamento.INUTIL: 'Inútil',
        }
        return labels.get(self.condicao, self.get_condicao_display() or '-')

    @property
    def score_saude_formatado(self):
        if self.score_saude is None:
            return '-'
        if float(self.score_saude).is_integer():
            return str(int(self.score_saude))
        return f'{self.score_saude:.1f}'

    @property
    def qrcode_atualizado(self):
        return bool(self.qr_code and self.qr_code.name == self.qrcode_expected_name)

    @property
    def qrcode_expected_name(self):
        return f'qrcodes/{self.qrcode_file_name}'

    @property
    def qrcode_file_name(self):
        payload_hash = sha256(self.qr_code_payload.encode('utf-8')).hexdigest()[:12]
        patrimonio = slugify(self.id_patrimonio) or 'equipamento'
        return f'qr_{patrimonio}_{payload_hash}.png'

    def _gerar_qrcode(self):
        qr = qrcode.QRCode(box_size=10, border=4)
        qr.add_data(self.qr_code_payload)
        qr.make(fit=True)
        image = qr.make_image(fill_color='black', back_color='white')
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')

        storage = self.qr_code.storage
        for file_name in {self.qr_code.name, self.qrcode_expected_name}:
            if file_name and storage.exists(file_name):
                storage.delete(file_name)
        self.qr_code.save(self.qrcode_file_name, ContentFile(buffer.getvalue()), save=False)

    def get_historico(self):
        return [
            {
                'tipo': movimento.get_tipo_display(),
                'descricao': movimento.descricao,
                'usuario': str(movimento.realizado_por) if movimento.realizado_por else '-',
                'data': movimento.created_at,
                'icon': movimento.get_icon(),
            }
            for movimento in self.movimentacoes.select_related('realizado_por').order_by('-created_at')
        ]


class RelacionamentoEquipamento(models.Model):
    origem = models.ForeignKey(
        Equipamento,
        on_delete=models.CASCADE,
        related_name='relacionamentos_saida',
        verbose_name='Ativo principal',
    )
    destino = models.ForeignKey(
        Equipamento,
        on_delete=models.CASCADE,
        related_name='relacionamentos_entrada',
        verbose_name='Ativo relacionado',
    )
    tipo = models.CharField(
        'Tipo de vinculo',
        max_length=30,
        choices=TipoRelacionamentoEquipamento.choices,
        default=TipoRelacionamentoEquipamento.CONECTADO_A,
        db_index=True,
    )
    observacao = models.CharField('Observacao', max_length=220, blank=True)
    ativo = models.BooleanField('Ativo', default=True, db_index=True)
    criado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='relacionamentos_equipamento_criados',
        verbose_name='Criado por',
    )
    encerrado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='relacionamentos_equipamento_encerrados',
        verbose_name='Encerrado por',
    )
    encerrado_em = models.DateTimeField('Encerrado em', null=True, blank=True)
    motivo_encerramento = models.CharField('Motivo do encerramento', max_length=220, blank=True)
    created_at = models.DateTimeField('Criado em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Relacionamento de equipamento'
        verbose_name_plural = 'Relacionamentos de equipamentos'
        ordering = ['-ativo', 'tipo', 'destino__id_patrimonio']
        constraints = [
            models.CheckConstraint(
                check=~models.Q(origem=models.F('destino')),
                name='equipment_relationship_distinct_assets',
            ),
            models.UniqueConstraint(
                fields=['origem', 'destino', 'tipo'],
                condition=models.Q(ativo=True),
                name='unique_active_equipment_relationship',
            ),
        ]
        indexes = [
            models.Index(fields=['origem', 'ativo']),
            models.Index(fields=['destino', 'ativo']),
            models.Index(fields=['tipo', 'ativo']),
        ]

    def __str__(self):
        return f'{self.origem_id} {self.get_tipo_display()} {self.destino_id}'

    def clean(self):
        super().clean()
        if self.origem_id and self.destino_id and self.origem_id == self.destino_id:
            raise ValidationError({'destino': 'O ativo nao pode ser relacionado com ele mesmo.'})

    def encerrar(self, *, usuario=None, motivo=''):
        self.ativo = False
        self.encerrado_por = usuario
        self.encerrado_em = timezone.now()
        self.motivo_encerramento = motivo[:220]
        self.save(update_fields=['ativo', 'encerrado_por', 'encerrado_em', 'motivo_encerramento', 'updated_at'])


class MovimentacaoEquipamento(models.Model):
    TIPOS = [
        ('entrada', 'Entrada em estoque'),
        ('reserva', 'Reserva de estoque'),
        ('liberacao_reserva', 'Liberação de reserva'),
        ('saida', 'Saída para usuário'),
        ('devolucao', 'Devolução ao estoque'),
        ('manutencao', 'Envio para manutenção'),
        ('retorno_manutencao', 'Retorno da manutenção'),
        ('descarte', 'Descarte'),
        ('transferencia', 'Transferência'),
        ('troca', 'Troca de equipamento'),
    ]

    equipamento = models.ForeignKey(Equipamento, on_delete=models.CASCADE, related_name='movimentacoes')
    tipo = models.CharField('Tipo', max_length=30, choices=TIPOS)
    descricao = models.TextField('Descrição')
    usuario_anterior = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='movimentacoes_saiu',
        verbose_name='Usuário anterior',
    )
    usuario_novo = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='movimentacoes_entrou',
        verbose_name='Novo usuário',
    )
    realizado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='movimentacoes_realizadas',
        verbose_name='Realizado por (técnico)',
    )
    chamado = models.ForeignKey(
        'chamados.Chamado',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='movimentacoes',
        verbose_name='Chamado vinculado',
    )
    observacoes = models.TextField('Observações', blank=True)
    fornecedor_manutencao = models.CharField('Fornecedor da manutenção', max_length=150, blank=True)
    custo_manutencao = models.DecimalField(
        'Custo da manutenção (R$)',
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField('Data/Hora', auto_now_add=True)

    class Meta:
        verbose_name = 'Movimentação'
        verbose_name_plural = 'Movimentações'
        ordering = ['-created_at']

    def __str__(self):
        timestamp = self.created_at.strftime('%d/%m/%Y %H:%M') if self.created_at else 'sem data'
        return f'{self.get_tipo_display()} - {self.equipamento.id_patrimonio} - {timestamp}'

    def get_icon(self):
        icons = {
            'entrada': 'fa-arrow-down text-success',
            'saida': 'fa-arrow-up text-primary',
            'devolucao': 'fa-undo text-warning',
            'manutencao': 'fa-wrench text-danger',
            'retorno_manutencao': 'fa-check-circle text-info',
            'descarte': 'fa-trash text-danger',
            'transferencia': 'fa-exchange-alt text-secondary',
            'troca': 'fa-sync text-warning',
        }
        return icons.get(self.tipo, 'fa-circle')


class TelemetriaEvento(models.Model):
    TIPOS = [
        ('heartbeat', 'Heartbeat'),
        ('conectado', 'Conectado'),
        ('desconectado', 'Desconectado'),
        ('bateria_baixa', 'Bateria baixa'),
        ('erro_driver', 'Erro de driver'),
        ('health_warning', 'Alerta de saude'),
    ]

    SEVERIDADES = [
        ('info', 'Info'),
        ('warning', 'Warning'),
        ('critical', 'Critical'),
    ]

    equipamento = models.ForeignKey(Equipamento, on_delete=models.CASCADE, related_name='telemetria_eventos')
    agente = models.ForeignKey(
        AgenteMonitoramento,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='eventos',
    )
    tipo = models.CharField('Tipo', max_length=30, choices=TIPOS)
    severidade = models.CharField('Severidade', max_length=20, choices=SEVERIDADES, default='info')
    mensagem = models.TextField('Mensagem', blank=True)
    payload = models.JSONField('Payload', default=dict, blank=True)
    created_at = models.DateTimeField('Criado em', auto_now_add=True)

    class Meta:
        verbose_name = 'Evento de telemetria'
        verbose_name_plural = 'Eventos de telemetria'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['equipamento', '-created_at']),
            models.Index(fields=['agente', '-created_at']),
        ]

    def __str__(self):
        return f'{self.get_tipo_display()} - {self.equipamento.id_patrimonio}'


class StatusProtecaoEndpoint(models.TextChoices):
    PROTEGIDO = 'protegido', 'Protegido'
    ATENCAO = 'atencao', 'Atenção'
    DESPROTEGIDO = 'desprotegido', 'Desprotegido'
    NAO_APLICAVEL = 'nao_aplicavel', 'Não aplicável'
    DESCONHECIDO = 'desconhecido', 'Não verificado'


class PosturaEndpoint(models.Model):
    equipamento = models.OneToOneField(
        Equipamento,
        on_delete=models.CASCADE,
        related_name='postura_endpoint',
    )
    os_nome = models.CharField('Sistema operacional', max_length=180, blank=True)
    os_versao = models.CharField('Versão do sistema', max_length=80, blank=True)
    os_build = models.CharField('Build do sistema', max_length=40, blank=True, db_index=True)
    arquitetura = models.CharField('Arquitetura', max_length=40, blank=True)
    ultima_inicializacao_em = models.DateTimeField('Última inicialização', null=True, blank=True)
    atualizacoes_pendentes = models.PositiveIntegerField('Atualizações pendentes', null=True, blank=True)
    reinicializacao_pendente = models.BooleanField('Reinicialização pendente', null=True, blank=True)
    bitlocker_status = models.CharField(
        'BitLocker',
        max_length=25,
        choices=StatusProtecaoEndpoint.choices,
        default=StatusProtecaoEndpoint.DESCONHECIDO,
        db_index=True,
    )
    bitlocker_percentual = models.PositiveSmallIntegerField('Criptografia concluída (%)', null=True, blank=True)
    antivirus_status = models.CharField(
        'Antivírus',
        max_length=25,
        choices=StatusProtecaoEndpoint.choices,
        default=StatusProtecaoEndpoint.DESCONHECIDO,
        db_index=True,
    )
    antivirus_produtos = models.JSONField('Produtos de antivírus', default=list, blank=True)
    coletores = models.JSONField('Resultado dos coletores', default=dict, blank=True)
    coletado_em = models.DateTimeField('Inventário coletado em', db_index=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Postura de segurança do endpoint'
        verbose_name_plural = 'Posturas de segurança dos endpoints'
        ordering = ['-coletado_em']
        indexes = [models.Index(fields=['antivirus_status', 'bitlocker_status'])]

    def __str__(self):
        return f'Postura - {self.equipamento.id_patrimonio}'


class SoftwareInstalado(models.Model):
    equipamento = models.ForeignKey(Equipamento, on_delete=models.CASCADE, related_name='softwares_instalados')
    nome = models.CharField('Software', max_length=255)
    nome_normalizado = models.CharField('Nome normalizado', max_length=255, db_index=True, editable=False)
    versao = models.CharField('Versão', max_length=120, blank=True)
    fornecedor = models.CharField('Fornecedor', max_length=180, blank=True, db_index=True)
    data_instalacao = models.DateField('Instalado em', null=True, blank=True)
    origem = models.CharField('Origem da coleta', max_length=60, blank=True)
    fingerprint = models.CharField('Identificador da instalação', max_length=64, editable=False)
    presente = models.BooleanField('Instalado atualmente', default=True, db_index=True)
    visto_primeiro_em = models.DateTimeField('Detectado pela primeira vez')
    visto_ultimo_em = models.DateTimeField('Detectado pela última vez', db_index=True)
    removido_em = models.DateTimeField('Removido em', null=True, blank=True)

    class Meta:
        verbose_name = 'Software instalado'
        verbose_name_plural = 'Softwares instalados'
        ordering = ['nome', 'versao']
        constraints = [
            models.UniqueConstraint(
                fields=['equipamento', 'fingerprint'],
                name='unique_software_installation_fingerprint',
            ),
        ]
        indexes = [
            models.Index(fields=['equipamento', 'presente', 'nome_normalizado']),
            models.Index(fields=['presente', 'fornecedor']),
        ]

    def __str__(self):
        return f'{self.nome} {self.versao}'.strip()


class TipoEventoSoftware(models.TextChoices):
    INSTALADO = 'instalado', 'Instalado'
    ATUALIZADO = 'atualizado', 'Atualizado'
    REMOVIDO = 'removido', 'Removido'


class EventoSoftwareEndpoint(models.Model):
    equipamento = models.ForeignKey(Equipamento, on_delete=models.PROTECT, related_name='eventos_software')
    software = models.ForeignKey(
        SoftwareInstalado,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='eventos',
    )
    tipo = models.CharField('Evento', max_length=20, choices=TipoEventoSoftware.choices, db_index=True)
    nome = models.CharField('Software', max_length=255)
    versao_anterior = models.CharField('Versão anterior', max_length=120, blank=True)
    versao_atual = models.CharField('Versão atual', max_length=120, blank=True)
    fornecedor = models.CharField('Fornecedor', max_length=180, blank=True)
    detectado_em = models.DateTimeField('Detectado em', db_index=True)
    detalhes = models.JSONField('Detalhes', default=dict, blank=True)

    class Meta:
        verbose_name = 'Evento de software do endpoint'
        verbose_name_plural = 'Eventos de software dos endpoints'
        ordering = ['-detectado_em', '-pk']
        indexes = [models.Index(fields=['equipamento', '-detectado_em'])]

    def __str__(self):
        return f'{self.get_tipo_display()} - {self.nome}'

    def save(self, *args, **kwargs):
        if self.pk and EventoSoftwareEndpoint.objects.filter(pk=self.pk).exists():
            raise ValidationError('O histórico de software é imutável.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('O histórico de software é imutável e não pode ser excluído.')


class ClassificacaoPoliticaSoftware(models.TextChoices):
    PERMITIDO = 'permitido', 'Permitido'
    OBRIGATORIO = 'obrigatorio', 'Obrigatório'
    PROIBIDO = 'proibido', 'Proibido'


class CampoPoliticaSoftware(models.TextChoices):
    NOME = 'nome', 'Nome do software'
    FORNECEDOR = 'fornecedor', 'Fornecedor'


class ModoCorrespondenciaSoftware(models.TextChoices):
    EXATO = 'exato', 'Igual a'
    CONTEM = 'contem', 'Contém'


class PoliticaSoftware(models.Model):
    titulo = models.CharField('Nome da política', max_length=160)
    classificacao = models.CharField(
        'Classificação',
        max_length=20,
        choices=ClassificacaoPoliticaSoftware.choices,
        db_index=True,
    )
    campo = models.CharField('Comparar pelo', max_length=20, choices=CampoPoliticaSoftware.choices)
    modo = models.CharField('Regra de comparação', max_length=20, choices=ModoCorrespondenciaSoftware.choices)
    valor = models.CharField('Valor procurado', max_length=255)
    versao_minima = models.CharField('Versão mínima', max_length=120, blank=True)
    severidade = models.CharField(
        'Severidade',
        max_length=20,
        choices=[('warning', 'Atenção'), ('critical', 'Crítico')],
        default='warning',
    )
    acao_recomendada = models.TextField('Ação recomendada', blank=True)
    ativa = models.BooleanField('Ativa', default=True, db_index=True)
    criado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='politicas_software_criadas',
    )
    atualizado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='politicas_software_atualizadas',
    )
    created_at = models.DateTimeField('Criada em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizada em', auto_now=True)

    class Meta:
        verbose_name = 'Política de software'
        verbose_name_plural = 'Políticas de software'
        ordering = ['classificacao', 'titulo']
        constraints = [
            models.UniqueConstraint(
                fields=['classificacao', 'campo', 'modo', 'valor'],
                name='unique_software_policy_rule',
            ),
        ]

    def __str__(self):
        return self.titulo


class ConfiguracaoConformidadeEndpoint(models.Model):
    exigir_antivirus = models.BooleanField('Exigir antivírus ativo e atualizado', default=True)
    exigir_bitlocker = models.BooleanField('Exigir BitLocker protegido', default=True)
    limite_atualizacoes_pendentes = models.PositiveSmallIntegerField('Limite de atualizações pendentes', default=5)
    idade_maxima_coleta_horas = models.PositiveSmallIntegerField('Coleta válida por até (horas)', default=24)
    build_minimo_windows = models.CharField('Build mínimo do Windows', max_length=40, blank=True)
    exigir_software_classificado = models.BooleanField(
        'Alertar software sem classificação',
        default=False,
        help_text='Quando ativo, todo software sem uma política correspondente gera atenção.',
    )
    atualizado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='configuracoes_endpoint_atualizadas',
    )
    updated_at = models.DateTimeField('Atualizada em', auto_now=True)

    class Meta:
        verbose_name = 'Configuração de conformidade dos endpoints'
        verbose_name_plural = 'Configuração de conformidade dos endpoints'

    def __str__(self):
        return 'Configuração de conformidade dos endpoints'

    @classmethod
    def atual(cls):
        configuracao, _created = cls.objects.get_or_create(pk=1)
        return configuracao

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)


class CategoriaAchadoEndpoint(models.TextChoices):
    COLETA = 'coleta', 'Coleta'
    WINDOWS = 'windows', 'Windows'
    ANTIVIRUS = 'antivirus', 'Antivírus'
    BITLOCKER = 'bitlocker', 'BitLocker'
    SOFTWARE = 'software', 'Software'


class AchadoConformidadeEndpoint(models.Model):
    equipamento = models.ForeignKey(Equipamento, on_delete=models.CASCADE, related_name='achados_endpoint')
    chave = models.CharField('Identificador do controle', max_length=180)
    categoria = models.CharField('Categoria', max_length=30, choices=CategoriaAchadoEndpoint.choices, db_index=True)
    severidade = models.CharField(
        'Severidade',
        max_length=20,
        choices=[('warning', 'Atenção'), ('critical', 'Crítico')],
        db_index=True,
    )
    titulo = models.CharField('Título', max_length=180)
    motivo = models.TextField('Motivo')
    acao_recomendada = models.TextField('Próxima ação')
    ativo = models.BooleanField('Ativo', default=True, db_index=True)
    detectado_em = models.DateTimeField('Detectado em')
    verificado_em = models.DateTimeField('Verificado em')
    resolvido_em = models.DateTimeField('Resolvido em', null=True, blank=True)
    detalhes = models.JSONField('Detalhes', default=dict, blank=True)

    class Meta:
        verbose_name = 'Achado de conformidade do endpoint'
        verbose_name_plural = 'Achados de conformidade dos endpoints'
        ordering = ['severidade', '-verificado_em']
        constraints = [
            models.UniqueConstraint(
                fields=['equipamento', 'chave'],
                name='unique_endpoint_compliance_finding',
            ),
        ]
        indexes = [
            models.Index(fields=['ativo', 'severidade', '-verificado_em']),
            models.Index(fields=['equipamento', 'ativo']),
        ]

    def __str__(self):
        return f'{self.equipamento.id_patrimonio} - {self.titulo}'


class MetricaLicencaSoftware(models.TextChoices):
    DISPOSITIVO = 'dispositivo', 'Por dispositivo'
    USUARIO = 'usuario', 'Por usuário'


class TipoContratoLicencaSoftware(models.TextChoices):
    PERPETUA = 'perpetua', 'Licença perpétua'
    ASSINATURA = 'assinatura', 'Assinatura'


class StatusDireitoLicencaSoftware(models.TextChoices):
    ATIVO = 'ativo', 'Ativo'
    ENCERRADO = 'encerrado', 'Encerrado'


class ProdutoLicencaSoftware(models.Model):
    nome = models.CharField('Produto licenciado', max_length=180)
    fabricante = models.CharField('Fabricante', max_length=180, blank=True)
    metrica = models.CharField(
        'Como a licença é consumida',
        max_length=20,
        choices=MetricaLicencaSoftware.choices,
        default=MetricaLicencaSoftware.DISPOSITIVO,
    )
    campo = models.CharField('Comparar pelo', max_length=20, choices=CampoPoliticaSoftware.choices)
    modo = models.CharField('Regra de comparação', max_length=20, choices=ModoCorrespondenciaSoftware.choices)
    valor_correspondencia = models.CharField('Valor procurado no inventário', max_length=255)
    aviso_renovacao_dias = models.PositiveSmallIntegerField('Avisar antes do vencimento (dias)', default=60)
    percentual_alerta_ociosidade = models.PositiveSmallIntegerField(
        'Alertar abaixo desta utilização (%)',
        default=50,
    )
    observacoes = models.TextField('Observações', blank=True)
    ativo = models.BooleanField('Ativo', default=True, db_index=True)
    criado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='produtos_licenca_criados',
    )
    atualizado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='produtos_licenca_atualizados',
    )
    created_at = models.DateTimeField('Criado em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Produto licenciado'
        verbose_name_plural = 'Produtos licenciados'
        ordering = ['nome']
        constraints = [
            models.UniqueConstraint(
                fields=['campo', 'modo', 'valor_correspondencia'],
                name='unique_license_product_match_rule',
            ),
        ]
        indexes = [models.Index(fields=['ativo', 'nome'])]

    def __str__(self):
        return self.nome

    def delete(self, *args, **kwargs):
        raise ValidationError('Produtos licenciados não podem ser excluídos. Desative o produto para preservar o histórico.')


class DireitoLicencaSoftware(models.Model):
    produto = models.ForeignKey(
        ProdutoLicencaSoftware,
        on_delete=models.PROTECT,
        related_name='direitos',
    )
    identificador = models.CharField('Contrato, pedido ou identificação', max_length=180)
    tipo_contrato = models.CharField(
        'Tipo de direito',
        max_length=20,
        choices=TipoContratoLicencaSoftware.choices,
        default=TipoContratoLicencaSoftware.ASSINATURA,
    )
    quantidade = models.PositiveIntegerField('Quantidade de licenças')
    inicio_em = models.DateField('Início da validade', null=True, blank=True)
    expira_em = models.DateField('Vencimento', null=True, blank=True, db_index=True)
    valor_total = models.DecimalField('Valor total (R$)', max_digits=14, decimal_places=2, null=True, blank=True)
    fornecedor = models.CharField('Fornecedor ou revenda', max_length=180, blank=True)
    observacoes = models.TextField('Observações', blank=True)
    status = models.CharField(
        'Status',
        max_length=20,
        choices=StatusDireitoLicencaSoftware.choices,
        default=StatusDireitoLicencaSoftware.ATIVO,
        db_index=True,
    )
    encerrado_em = models.DateTimeField('Encerrado em', null=True, blank=True)
    motivo_encerramento = models.TextField('Motivo do encerramento', blank=True)
    criado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='direitos_licenca_criados',
    )
    atualizado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='direitos_licenca_atualizados',
    )
    created_at = models.DateTimeField('Criado em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Direito de licença'
        verbose_name_plural = 'Direitos de licença'
        ordering = ['expira_em', 'identificador']
        constraints = [
            models.UniqueConstraint(fields=['produto', 'identificador'], name='unique_license_entitlement_identifier'),
            models.CheckConstraint(condition=models.Q(quantidade__gt=0), name='license_entitlement_quantity_gt_zero'),
        ]
        indexes = [models.Index(fields=['status', 'expira_em'])]

    def __str__(self):
        return f'{self.produto.nome} - {self.identificador}'

    def clean(self):
        super().clean()
        if self.inicio_em and self.expira_em and self.expira_em < self.inicio_em:
            raise ValidationError({'expira_em': 'O vencimento não pode ser anterior ao início da validade.'})
        if self.tipo_contrato == TipoContratoLicencaSoftware.ASSINATURA and not self.expira_em:
            raise ValidationError({'expira_em': 'Informe o vencimento da assinatura.'})
        if self.status == StatusDireitoLicencaSoftware.ENCERRADO and not self.motivo_encerramento.strip():
            raise ValidationError({'motivo_encerramento': 'Informe por que este direito foi encerrado.'})

    def delete(self, *args, **kwargs):
        raise ValidationError('Direitos de licença não podem ser excluídos. Encerre o direito com uma justificativa.')


class AtribuicaoLicencaSoftware(models.Model):
    produto = models.ForeignKey(
        ProdutoLicencaSoftware,
        on_delete=models.PROTECT,
        related_name='atribuicoes',
    )
    usuario = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='licencas_software_atribuidas',
    )
    equipamento = models.ForeignKey(
        Equipamento,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='licencas_software_atribuidas',
    )
    observacoes = models.TextField('Observações', blank=True)
    ativa = models.BooleanField('Ativa', default=True, db_index=True)
    atribuida_em = models.DateTimeField('Atribuída em', default=timezone.now)
    revogada_em = models.DateTimeField('Revogada em', null=True, blank=True)
    motivo_revogacao = models.TextField('Motivo da revogação', blank=True)
    criado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='atribuicoes_licenca_criadas',
    )

    class Meta:
        verbose_name = 'Atribuição de licença'
        verbose_name_plural = 'Atribuições de licença'
        ordering = ['-ativa', '-atribuida_em']
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(usuario__isnull=False, equipamento__isnull=True)
                    | models.Q(usuario__isnull=True, equipamento__isnull=False)
                ),
                name='license_assignment_exactly_one_target',
            ),
            models.UniqueConstraint(
                fields=['produto', 'usuario'],
                condition=models.Q(ativa=True, usuario__isnull=False),
                name='unique_active_license_user_assignment',
            ),
            models.UniqueConstraint(
                fields=['produto', 'equipamento'],
                condition=models.Q(ativa=True, equipamento__isnull=False),
                name='unique_active_license_device_assignment',
            ),
        ]

    def __str__(self):
        alvo = self.usuario or self.equipamento
        return f'{self.produto.nome} - {alvo}'

    def clean(self):
        super().clean()
        if bool(self.usuario_id) == bool(self.equipamento_id):
            raise ValidationError('Escolha somente um usuário ou um equipamento para a atribuição.')
        if self.produto_id:
            if self.produto.metrica == MetricaLicencaSoftware.USUARIO and not self.usuario_id:
                raise ValidationError({'usuario': 'Este produto é licenciado por usuário.'})
            if self.produto.metrica == MetricaLicencaSoftware.DISPOSITIVO and not self.equipamento_id:
                raise ValidationError({'equipamento': 'Este produto é licenciado por dispositivo.'})

    def delete(self, *args, **kwargs):
        raise ValidationError('Atribuições não podem ser excluídas. Revogue a atribuição para preservar o histórico.')


class TipoDocumentoLicencaSoftware(models.TextChoices):
    NOTA_FISCAL = 'nota_fiscal', 'Nota fiscal'
    CONTRATO = 'contrato', 'Contrato'
    COMPROVANTE = 'comprovante', 'Comprovante de licenciamento'
    RENOVACAO = 'renovacao', 'Comprovante de renovação'
    OUTRO = 'outro', 'Outro'


class DocumentoLicencaSoftware(models.Model):
    direito = models.ForeignKey(DireitoLicencaSoftware, on_delete=models.PROTECT, related_name='documentos')
    tipo = models.CharField('Tipo', max_length=30, choices=TipoDocumentoLicencaSoftware.choices, db_index=True)
    arquivo = models.FileField('Arquivo', upload_to='licencas/documentos/%Y/%m/')
    nome_original = models.CharField('Nome original', max_length=255)
    descricao = models.TextField('Descrição', blank=True)
    hash_sha256 = models.CharField('Hash SHA-256', max_length=64, db_index=True)
    tamanho_bytes = models.PositiveBigIntegerField('Tamanho em bytes', default=0)
    content_type = models.CharField('Content-Type', max_length=120, blank=True)
    enviado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='documentos_licenca_enviados',
    )
    created_at = models.DateTimeField('Criado em', auto_now_add=True)

    class Meta:
        verbose_name = 'Documento de licença'
        verbose_name_plural = 'Documentos de licença'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['direito', 'tipo'])]

    def __str__(self):
        return f'{self.direito} - {self.get_tipo_display()}'

    def save(self, *args, **kwargs):
        if self.pk and DocumentoLicencaSoftware.objects.filter(pk=self.pk).exists():
            raise ValidationError('Documentos de licença são imutáveis. Anexe uma nova versão.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Documentos de licença são imutáveis e não podem ser excluídos.')


class TipoEventoLicencaSoftware(models.TextChoices):
    PRODUTO_CRIADO = 'produto_criado', 'Produto criado'
    PRODUTO_ATUALIZADO = 'produto_atualizado', 'Produto atualizado'
    DIREITO_CRIADO = 'direito_criado', 'Direito adicionado'
    DIREITO_ATUALIZADO = 'direito_atualizado', 'Direito atualizado'
    DIREITO_ENCERRADO = 'direito_encerrado', 'Direito encerrado'
    ATRIBUICAO_CRIADA = 'atribuicao_criada', 'Atribuição criada'
    ATRIBUICAO_REVOGADA = 'atribuicao_revogada', 'Atribuição revogada'
    DOCUMENTO_ANEXADO = 'documento_anexado', 'Documento anexado'


class EventoLicencaSoftware(models.Model):
    produto = models.ForeignKey(ProdutoLicencaSoftware, on_delete=models.PROTECT, related_name='eventos')
    tipo = models.CharField('Evento', max_length=30, choices=TipoEventoLicencaSoftware.choices, db_index=True)
    descricao = models.TextField('Descrição')
    detalhes = models.JSONField('Detalhes', default=dict, blank=True)
    realizado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='eventos_licenca_realizados',
    )
    registrado_em = models.DateTimeField('Registrado em', default=timezone.now, db_index=True)
    hash_anterior = models.CharField('Hash anterior', max_length=64, blank=True, editable=False)
    hash_registro = models.CharField('Hash do registro', max_length=64, unique=True, editable=False)

    class Meta:
        verbose_name = 'Evento de licença'
        verbose_name_plural = 'Eventos de licença'
        ordering = ['-registrado_em', '-pk']
        indexes = [models.Index(fields=['produto', '-registrado_em'])]

    def __str__(self):
        return f'{self.get_tipo_display()} - {self.produto.nome}'

    def save(self, *args, **kwargs):
        if self.pk and EventoLicencaSoftware.objects.filter(pk=self.pk).exists():
            raise ValidationError('O histórico de licenças é imutável.')
        previous = EventoLicencaSoftware.objects.order_by('-pk').first()
        self.hash_anterior = previous.hash_registro if previous else ''
        payload = '|'.join(
            [
                self.hash_anterior,
                str(self.produto_id),
                self.tipo,
                self.descricao,
                json.dumps(self.detalhes or {}, sort_keys=True, ensure_ascii=True, default=str),
                str(self.realizado_por_id or ''),
                self.registrado_em.isoformat(),
            ]
        )
        self.hash_registro = sha256(payload.encode('utf-8')).hexdigest()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('O histórico de licenças é imutável e não pode ser excluído.')


class AchadoLicencaSoftware(models.Model):
    produto = models.ForeignKey(ProdutoLicencaSoftware, on_delete=models.CASCADE, related_name='achados')
    chave = models.CharField('Identificador do achado', max_length=80)
    severidade = models.CharField(
        'Severidade',
        max_length=20,
        choices=[('warning', 'Atenção'), ('critical', 'Crítico')],
        db_index=True,
    )
    titulo = models.CharField('Título', max_length=180)
    motivo = models.TextField('Motivo')
    acao_recomendada = models.TextField('Próxima ação')
    ativo = models.BooleanField('Ativo', default=True, db_index=True)
    detectado_em = models.DateTimeField('Detectado em')
    verificado_em = models.DateTimeField('Verificado em')
    resolvido_em = models.DateTimeField('Resolvido em', null=True, blank=True)
    detalhes = models.JSONField('Detalhes', default=dict, blank=True)

    class Meta:
        verbose_name = 'Achado de licença'
        verbose_name_plural = 'Achados de licença'
        ordering = ['severidade', '-verificado_em']
        constraints = [
            models.UniqueConstraint(fields=['produto', 'chave'], name='unique_license_compliance_finding'),
        ]
        indexes = [models.Index(fields=['ativo', 'severidade', '-verificado_em'])]

    def __str__(self):
        return f'{self.produto.nome} - {self.titulo}'


class TipoAlertaCicloVida(models.TextChoices):
    GARANTIA = 'garantia', 'Garantia'
    SUBSTITUICAO = 'substituicao', 'Substituição'
    MANUTENCAO_RECORRENTE = 'manutencao_recorrente', 'Manutenção recorrente'
    CUSTO_MANUTENCAO = 'custo_manutencao', 'Custo de manutenção'
    CONDICAO = 'condicao', 'Condição'


class AlertaCicloVida(models.Model):
    SEVERIDADES = [
        ('warning', 'Atenção'),
        ('critical', 'Crítico'),
    ]

    equipamento = models.ForeignKey(Equipamento, on_delete=models.CASCADE, related_name='alertas_ciclo_vida')
    tipo = models.CharField('Tipo', max_length=40, choices=TipoAlertaCicloVida.choices)
    severidade = models.CharField('Severidade', max_length=20, choices=SEVERIDADES)
    titulo = models.CharField('Título', max_length=160)
    descricao = models.TextField('Descrição')
    ativo = models.BooleanField('Ativo', default=True, db_index=True)
    detectado_em = models.DateTimeField('Detectado em', auto_now_add=True)
    atualizado_em = models.DateTimeField('Atualizado em', auto_now=True)
    resolvido_em = models.DateTimeField('Resolvido em', null=True, blank=True)

    class Meta:
        verbose_name = 'Alerta de ciclo de vida'
        verbose_name_plural = 'Alertas de ciclo de vida'
        ordering = ['-ativo', '-atualizado_em']
        constraints = [
            models.UniqueConstraint(fields=['equipamento', 'tipo'], name='unique_lifecycle_alert_per_asset'),
        ]
        indexes = [models.Index(fields=['ativo', 'severidade'])]

    def __str__(self):
        return f'{self.equipamento.id_patrimonio} - {self.get_tipo_display()}'


class CampoDivergenciaInventario(models.TextChoices):
    MEMORIA = 'memoria', 'Memória'
    ARMAZENAMENTO = 'armazenamento', 'Armazenamento'
    SERIAL = 'serial', 'Serial'
    USUARIO = 'usuario', 'Usuário atual'


class DivergenciaInventario(models.Model):
    equipamento = models.ForeignKey(Equipamento, on_delete=models.CASCADE, related_name='divergencias_inventario')
    campo = models.CharField('Campo', max_length=30, choices=CampoDivergenciaInventario.choices)
    valor_cadastrado = models.CharField('Valor cadastrado', max_length=255)
    valor_detectado = models.CharField('Valor detectado', max_length=255)
    ativa = models.BooleanField('Ativa', default=True, db_index=True)
    detectada_em = models.DateTimeField('Detectada em', auto_now_add=True)
    ultima_verificacao_em = models.DateTimeField('Última verificação', auto_now=True)
    resolvida_em = models.DateTimeField('Resolvida em', null=True, blank=True)

    class Meta:
        verbose_name = 'Divergência de inventário'
        verbose_name_plural = 'Divergências de inventário'
        ordering = ['-ativa', '-ultima_verificacao_em']
        constraints = [
            models.UniqueConstraint(fields=['equipamento', 'campo'], name='unique_inventory_divergence_per_field'),
        ]
        indexes = [models.Index(fields=['ativa', 'campo'])]

    def __str__(self):
        return f'{self.equipamento.id_patrimonio} - {self.get_campo_display()}'


class StatusCampanhaInventarioFisico(models.TextChoices):
    EM_ANDAMENTO = 'em_andamento', 'Em andamento'
    CONCLUIDA = 'concluida', 'Concluida'
    CANCELADA = 'cancelada', 'Cancelada'


class ResultadoLeituraInventarioFisico(models.TextChoices):
    ENCONTRADO = 'encontrado', 'Encontrado'
    LOCAL_DIVERGENTE = 'local_divergente', 'Local divergente'
    DESCONHECIDO = 'desconhecido', 'Desconhecido'


class CampanhaInventarioFisico(models.Model):
    titulo = models.CharField('Titulo', max_length=160)
    site = models.CharField('Site', max_length=100, blank=True)
    setor = models.CharField('Setor', max_length=100, blank=True)
    andar_sala = models.CharField('Andar/Sala', max_length=50, blank=True)
    descricao = models.TextField('Descricao', blank=True)
    status = models.CharField(
        'Status',
        max_length=20,
        choices=StatusCampanhaInventarioFisico.choices,
        default=StatusCampanhaInventarioFisico.EM_ANDAMENTO,
        db_index=True,
    )
    criado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='campanhas_inventario_fisico',
        verbose_name='Criado por',
    )
    iniciada_em = models.DateTimeField('Iniciada em', default=timezone.now)
    encerrada_em = models.DateTimeField('Encerrada em', null=True, blank=True)
    created_at = models.DateTimeField('Criada em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizada em', auto_now=True)

    class Meta:
        verbose_name = 'Campanha de inventario fisico'
        verbose_name_plural = 'Campanhas de inventario fisico'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', '-created_at']),
            models.Index(fields=['site', 'setor']),
        ]

    def __str__(self):
        return self.titulo

    @property
    def escopo_label(self):
        partes = [parte for parte in [self.site, self.setor, self.andar_sala] if parte]
        return ' / '.join(partes) if partes else 'Todos os ativos'

    @property
    def ativa(self):
        return self.status == StatusCampanhaInventarioFisico.EM_ANDAMENTO

    def equipamentos_esperados(self):
        qs = Equipamento.objects.select_related('responsavel').order_by('id_patrimonio')
        if self.site:
            qs = qs.filter(site__iexact=self.site)
        if self.setor:
            qs = qs.filter(setor__iexact=self.setor)
        if self.andar_sala:
            qs = qs.filter(andar_sala__iexact=self.andar_sala)
        return qs

    def equipamento_pertence_ao_escopo(self, equipamento):
        if self.site and (equipamento.site or '').casefold() != self.site.casefold():
            return False
        if self.setor and (equipamento.setor or '').casefold() != self.setor.casefold():
            return False
        if self.andar_sala and (equipamento.andar_sala or '').casefold() != self.andar_sala.casefold():
            return False
        return True


class LeituraInventarioFisico(models.Model):
    campanha = models.ForeignKey(CampanhaInventarioFisico, on_delete=models.CASCADE, related_name='leituras')
    equipamento = models.ForeignKey(
        Equipamento,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='leituras_inventario_fisico',
    )
    id_patrimonio_lido = models.CharField('Patrimonio lido', max_length=80, db_index=True)
    resultado = models.CharField(
        'Resultado',
        max_length=30,
        choices=ResultadoLeituraInventarioFisico.choices,
        default=ResultadoLeituraInventarioFisico.DESCONHECIDO,
        db_index=True,
    )
    site_campanha = models.CharField('Site da leitura', max_length=100, blank=True)
    setor_campanha = models.CharField('Setor da leitura', max_length=100, blank=True)
    andar_sala_campanha = models.CharField('Andar/Sala da leitura', max_length=50, blank=True)
    observacao = models.TextField('Observacao', blank=True)
    lido_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='leituras_inventario_fisico',
        verbose_name='Lido por',
    )
    lido_em = models.DateTimeField('Lido em', default=timezone.now)

    class Meta:
        verbose_name = 'Leitura de inventario fisico'
        verbose_name_plural = 'Leituras de inventario fisico'
        ordering = ['-lido_em']
        constraints = [
            models.UniqueConstraint(fields=['campanha', 'id_patrimonio_lido'], name='unique_physical_inventory_scan'),
        ]
        indexes = [
            models.Index(fields=['campanha', 'resultado']),
            models.Index(fields=['equipamento', '-lido_em']),
        ]

    def __str__(self):
        return f'{self.campanha} - {self.id_patrimonio_lido}'


class TipoDocumentoEquipamento(models.TextChoices):
    NOTA_FISCAL = 'nota_fiscal', 'Nota fiscal'
    GARANTIA = 'garantia', 'Garantia'
    ORCAMENTO_MANUTENCAO = 'orcamento_manutencao', 'Orcamento de manutencao'
    COMPROVANTE_DESCARTE = 'comprovante_descarte', 'Comprovante de descarte'
    CERTIFICADO_LIMPEZA_DADOS = 'certificado_limpeza_dados', 'Certificado de limpeza dos dados'
    OUTRO = 'outro', 'Outro'


class DocumentoEquipamento(models.Model):
    equipamento = models.ForeignKey(Equipamento, on_delete=models.PROTECT, related_name='documentos')
    tipo = models.CharField('Tipo', max_length=40, choices=TipoDocumentoEquipamento.choices, db_index=True)
    arquivo = models.FileField('Arquivo', upload_to='equipamentos/documentos/%Y/%m/')
    nome_original = models.CharField('Nome original', max_length=255)
    descricao = models.TextField('Descricao', blank=True)
    hash_sha256 = models.CharField('Hash SHA-256', max_length=64, db_index=True)
    tamanho_bytes = models.PositiveBigIntegerField('Tamanho em bytes', default=0)
    content_type = models.CharField('Content-Type', max_length=120, blank=True)
    enviado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='documentos_equipamento_enviados',
        verbose_name='Enviado por',
    )
    created_at = models.DateTimeField('Criado em', auto_now_add=True)

    class Meta:
        verbose_name = 'Documento do equipamento'
        verbose_name_plural = 'Documentos do equipamento'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['equipamento', 'tipo']),
            models.Index(fields=['tipo', '-created_at']),
        ]

    def __str__(self):
        return f'{self.equipamento.id_patrimonio} - {self.get_tipo_display()}'

    def save(self, *args, **kwargs):
        if self.pk and DocumentoEquipamento.objects.filter(pk=self.pk).exists():
            raise ValidationError('Documentos de equipamento sao imutaveis. Anexe uma nova versao.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Documentos de equipamento sao imutaveis e nao podem ser excluidos.')


class OrigemConformidade(models.TextChoices):
    CICLO_VIDA = 'ciclo_vida', 'Ciclo de vida'
    DOCUMENTOS = 'documentos', 'Documentos'
    TELEMETRIA = 'telemetria', 'Telemetria'
    INVENTARIO = 'inventario', 'Inventário'


class StatusPlanoConformidade(models.TextChoices):
    ABERTO = 'aberto', 'Aberto'
    EM_ANDAMENTO = 'em_andamento', 'Em andamento'
    AGUARDANDO = 'aguardando', 'Aguardando terceiro'
    RISCO_ACEITO = 'risco_aceito', 'Risco aceito'
    CONCLUIDO = 'concluido', 'Concluído'


class PlanoAcaoConformidade(models.Model):
    SEVERIDADES = [
        ('warning', 'Atenção'),
        ('critical', 'Crítico'),
    ]

    equipamento = models.ForeignKey(Equipamento, on_delete=models.PROTECT, related_name='planos_conformidade')
    origem = models.CharField('Origem', max_length=30, choices=OrigemConformidade.choices)
    controle = models.CharField('Controle', max_length=80)
    titulo = models.CharField('Título do achado', max_length=160)
    severidade = models.CharField('Severidade', max_length=20, choices=SEVERIDADES)
    status = models.CharField(
        'Status',
        max_length=30,
        choices=StatusPlanoConformidade.choices,
        default=StatusPlanoConformidade.ABERTO,
        db_index=True,
    )
    responsavel = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='planos_conformidade_responsavel',
        verbose_name='Responsável',
    )
    prazo = models.DateField('Prazo', null=True, blank=True, db_index=True)
    acao = models.TextField('Plano de ação')
    evidencia = models.TextField('Evidência ou conclusão', blank=True)
    detectado_em = models.DateTimeField('Detectado em', default=timezone.now)
    concluido_em = models.DateTimeField('Concluído em', null=True, blank=True)
    criado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='planos_conformidade_criados',
        verbose_name='Criado por',
    )
    atualizado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='planos_conformidade_atualizados',
        verbose_name='Atualizado por',
    )
    created_at = models.DateTimeField('Criado em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Plano de ação de conformidade'
        verbose_name_plural = 'Planos de ação de conformidade'
        ordering = ['status', 'prazo', '-updated_at']
        constraints = [
            models.UniqueConstraint(
                fields=['equipamento', 'origem', 'controle'],
                name='unique_compliance_action_per_control',
            ),
        ]
        indexes = [
            models.Index(fields=['origem', 'status']),
            models.Index(fields=['responsavel', 'status']),
        ]

    def __str__(self):
        return f'{self.equipamento.id_patrimonio} - {self.titulo}'

    @property
    def atrasado(self):
        return bool(
            self.prazo
            and self.prazo < timezone.localdate()
            and self.status not in {StatusPlanoConformidade.CONCLUIDO, StatusPlanoConformidade.RISCO_ACEITO}
        )

    def delete(self, *args, **kwargs):
        raise ValidationError('Planos de conformidade são registros auditáveis e não podem ser excluídos.')


class MotivoVersaoPassaporte(models.TextChoices):
    PRIMEIRA_EMISSAO = 'primeira_emissao', 'Primeira emissão'
    CADASTRO = 'cadastro', 'Atualização cadastral'
    MOVIMENTACAO = 'movimentacao', 'Movimentação'
    DOCUMENTO = 'documento', 'Documento'
    TERMO = 'termo', 'Termo assinado'
    INVENTARIO = 'inventario', 'Inventário'
    CONFORMIDADE = 'conformidade', 'Conformidade'
    MANUAL = 'manual', 'Registro manual'


class VersaoPassaporteEquipamento(models.Model):
    equipamento = models.ForeignKey(Equipamento, on_delete=models.PROTECT, related_name='versoes_passaporte')
    versao = models.PositiveIntegerField('Versão')
    motivo = models.CharField(
        'Motivo',
        max_length=30,
        choices=MotivoVersaoPassaporte.choices,
        default=MotivoVersaoPassaporte.MANUAL,
    )
    resumo = models.CharField('Resumo', max_length=180, blank=True)
    payload = models.JSONField('Retrato digital')
    payload_hash = models.CharField('Hash SHA-256 do retrato', max_length=64, db_index=True)
    hash_anterior = models.CharField('Hash do registro anterior', max_length=64, blank=True)
    hash_registro = models.CharField('Hash SHA-256 do registro', max_length=64, unique=True, db_index=True)
    emitido_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='versoes_passaporte_emitidas',
        verbose_name='Emitido por',
    )
    emitido_em = models.DateTimeField('Emitido em', default=timezone.now, db_index=True)

    class Meta:
        verbose_name = 'Versão do passaporte digital'
        verbose_name_plural = 'Versões do passaporte digital'
        ordering = ['-versao']
        constraints = [
            models.UniqueConstraint(fields=['equipamento', 'versao'], name='unique_asset_passport_version'),
        ]
        indexes = [models.Index(fields=['equipamento', '-emitido_em'])]

    def __str__(self):
        return f'{self.equipamento.id_patrimonio} - versao {self.versao}'

    def save(self, *args, **kwargs):
        if self.pk and VersaoPassaporteEquipamento.objects.filter(pk=self.pk).exists():
            raise ValidationError('Versões do passaporte digital são imutáveis.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Versões do passaporte digital são imutáveis e não podem ser excluídas.')


class EntradaLote(models.Model):
    """Registro de entrada em lote de equipamentos via Excel."""

    arquivo = models.FileField('Arquivo Excel', upload_to='lotes/')
    descricao = models.CharField('Descrição do lote', max_length=200, blank=True)
    total_itens = models.PositiveIntegerField('Total de itens', default=0)
    itens_importados = models.PositiveIntegerField('Itens importados', default=0)
    itens_criados = models.PositiveIntegerField('Itens criados', default=0)
    itens_atualizados = models.PositiveIntegerField('Itens atualizados', default=0)
    itens_com_erro = models.PositiveIntegerField('Itens com erro', default=0)
    arquivo_sha256 = models.CharField('SHA-256 do arquivo', max_length=64, blank=True, editable=False)
    status = models.CharField(
        'Status',
        max_length=20,
        default='pendente',
        choices=[
            ('pendente', 'Pendente'),
            ('processando', 'Processando'),
            ('concluido', 'Concluído'),
            ('erro', 'Erro'),
        ],
    )
    log_erros = models.TextField('Log de erros', blank=True)
    criado_por = models.ForeignKey('accounts.Usuario', on_delete=models.SET_NULL, null=True)
    classificacao = models.CharField(
        'Classificacao dos dados',
        max_length=20,
        choices=ClassificacaoLote.choices,
        default=ClassificacaoLote.NAO_CLASSIFICADO,
        db_index=True,
    )
    classificacao_justificativa = models.TextField('Justificativa da classificacao', blank=True)
    classificado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='lotes_classificados',
    )
    classificado_em = models.DateTimeField('Classificado em', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Entrada em lote'
        verbose_name_plural = 'Entradas em lote'
        ordering = ['-created_at']

    def __str__(self):
        return self.descricao or self.arquivo.name or 'Entrada em lote'


class OperacaoHigieneDados(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lote = models.ForeignKey(EntradaLote, on_delete=models.PROTECT, related_name='operacoes_higiene')
    status = models.CharField(
        'Status',
        max_length=20,
        choices=StatusOperacaoHigiene.choices,
        default=StatusOperacaoHigiene.AGUARDANDO,
        db_index=True,
    )
    total_previsto = models.PositiveIntegerField('Total previsto', default=0)
    total_removido = models.PositiveIntegerField('Total removido', default=0)
    impacto = models.JSONField('Impacto calculado', default=dict, blank=True)
    arquivo_sha256 = models.CharField('SHA-256 confirmado', max_length=64, blank=True)
    manifesto_backup = models.CharField('Manifesto do backup', max_length=255, blank=True)
    erro = models.TextField('Erro', blank=True)
    solicitado_por = models.ForeignKey(
        'accounts.Usuario',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='operacoes_higiene_solicitadas',
    )
    iniciado_em = models.DateTimeField('Iniciado em', null=True, blank=True)
    concluido_em = models.DateTimeField('Concluido em', null=True, blank=True)
    created_at = models.DateTimeField('Criado em', auto_now_add=True)
    updated_at = models.DateTimeField('Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Operacao de higiene de dados'
        verbose_name_plural = 'Operacoes de higiene de dados'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['status', '-created_at'])]

    def __str__(self):
        return f'Lote #{self.lote_id} - {self.get_status_display()}'

    @property
    def progresso_percentual(self):
        if not self.total_previsto:
            return 0
        return min(100, round((self.total_removido / self.total_previsto) * 100))


auditlog.register(Equipamento, exclude_fields=['qr_code', 'score_saude'])
auditlog.register(
    AgenteMonitoramento,
    exclude_fields=['token_hash', 'last_request_timestamp', 'last_signed_at', 'last_seen_at', 'last_ip', 'metadata'],
)
auditlog.register(MovimentacaoEquipamento)
auditlog.register(CampanhaInventarioFisico)
auditlog.register(LeituraInventarioFisico)
auditlog.register(DocumentoEquipamento)
auditlog.register(RelacionamentoEquipamento)
auditlog.register(PoliticaSoftware)
auditlog.register(ConfiguracaoConformidadeEndpoint)
auditlog.register(ProdutoLicencaSoftware)
auditlog.register(DireitoLicencaSoftware)
auditlog.register(AtribuicaoLicencaSoftware)
auditlog.register(DocumentoLicencaSoftware)
auditlog.register(EventoLicencaSoftware)
auditlog.register(PlanoAcaoConformidade)
auditlog.register(VersaoPassaporteEquipamento)
auditlog.register(EntradaLote)
auditlog.register(OperacaoHigieneDados)

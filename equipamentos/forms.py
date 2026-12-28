from decimal import Decimal

from django import forms
from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db.models import Q

from accounts.forms import SensitiveActionConfirmationForm
from accounts.models import NivelAcesso, Usuario
from chamados.models import Chamado

from .models import (
    AgenteMonitoramento,
    AtribuicaoLicencaSoftware,
    CampanhaInventarioFisico,
    ClassificacaoLote,
    ConfiguracaoConformidadeEndpoint,
    DireitoLicencaSoftware,
    DocumentoEquipamento,
    DocumentoLicencaSoftware,
    EntradaLote,
    Equipamento,
    MetricaLicencaSoftware,
    MovimentacaoEquipamento,
    PlanoAcaoConformidade,
    PoliticaSoftware,
    ProdutoLicencaSoftware,
    RelacionamentoEquipamento,
    StatusDireitoLicencaSoftware,
    StatusPlanoConformidade,
    TipoEquipamento,
)

# Definir especificações por tipo de equipamento
ESPECIFICACOES_POR_TIPO = {
    TipoEquipamento.NOTEBOOK_PADRAO: [
        {'nome': 'processador', 'label': 'Processador', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'memoria_gb', 'label': 'Memória (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'armazenamento_gb', 'label': 'Armazenamento (GB)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'gpu', 'label': 'GPU', 'tipo': 'text', 'obrigatorio': False},
        {'nome': 'tela_polegadas', 'label': 'Tela (polegadas)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'so', 'label': 'Sistema Operacional', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.NOTEBOOK_AVANCADO: [
        {'nome': 'processador', 'label': 'Processador', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'memoria_gb', 'label': 'Memória (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'armazenamento_gb', 'label': 'Armazenamento (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'gpu', 'label': 'GPU', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'tela_polegadas', 'label': 'Tela (polegadas)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'teclado_retroiluminado', 'label': 'Teclado Retroiluminado', 'tipo': 'checkbox', 'obrigatorio': False},
        {'nome': 'so', 'label': 'Sistema Operacional', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.ULTRABOOK: [
        {'nome': 'processador', 'label': 'Processador', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'memoria_gb', 'label': 'Memória (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'armazenamento_gb', 'label': 'Armazenamento (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'gpu', 'label': 'GPU', 'tipo': 'text', 'obrigatorio': False},
        {'nome': 'peso_kg', 'label': 'Peso (kg)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'bateria_horas', 'label': 'Duração Bateria (horas)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'tela_polegadas', 'label': 'Tela (polegadas)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'so', 'label': 'Sistema Operacional', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.DESKTOP_PADRAO: [
        {'nome': 'processador', 'label': 'Processador', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'memoria_gb', 'label': 'Memória (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'armazenamento_gb', 'label': 'Armazenamento (GB)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'gpu', 'label': 'GPU', 'tipo': 'text', 'obrigatorio': False},
        {'nome': 'fonte_watts', 'label': 'Fonte (Watts)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'so', 'label': 'Sistema Operacional', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.DESKTOP_PLUS: [
        {'nome': 'processador', 'label': 'Processador', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'memoria_gb', 'label': 'Memória (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'armazenamento_gb', 'label': 'Armazenamento (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'gpu', 'label': 'GPU', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'fonte_watts', 'label': 'Fonte (Watts)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'so', 'label': 'Sistema Operacional', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.DESKTOP_AVANCADO: [
        {'nome': 'processador', 'label': 'Processador', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'memoria_gb', 'label': 'Memória (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'armazenamento_gb', 'label': 'Armazenamento (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'gpu', 'label': 'GPU', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'fonte_watts', 'label': 'Fonte (Watts)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'refrigeracao', 'label': 'Refrigeração', 'tipo': 'text', 'obrigatorio': False},
        {'nome': 'so', 'label': 'Sistema Operacional', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.MACBOOK: [
        {'nome': 'processador', 'label': 'Processador', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'memoria_gb', 'label': 'Memória (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'armazenamento_gb', 'label': 'Armazenamento (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'tela_polegadas', 'label': 'Tela (polegadas)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'geracao', 'label': 'Geração', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.SWITCH: [
        {'nome': 'portas', 'label': 'Número de Portas', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'velocidade_gbps', 'label': 'Velocidade (Gbps)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'gerenciavel', 'label': 'Gerenciável', 'tipo': 'checkbox', 'obrigatorio': False},
        {'nome': 'poe', 'label': 'PoE (Power over Ethernet)', 'tipo': 'checkbox', 'obrigatorio': False},
        {'nome': 'stack', 'label': 'Suporta Stack', 'tipo': 'checkbox', 'obrigatorio': False},
    ],
    TipoEquipamento.ACCESSPOINT: [
        {'nome': 'padrao_wifi', 'label': 'Padrão WiFi', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'frequencia', 'label': 'Frequência (GHz)', 'tipo': 'text', 'obrigatorio': False},
        {'nome': 'velocidade_mbps', 'label': 'Velocidade (Mbps)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'antenas', 'label': 'Número de Antenas', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'poe', 'label': 'PoE', 'tipo': 'checkbox', 'obrigatorio': False},
    ],
    TipoEquipamento.FIBRA_OPTICA: [
        {'nome': 'tipo_fibra', 'label': 'Tipo de Fibra', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'velocidade_gbps', 'label': 'Velocidade (Gbps)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'alcance_metros', 'label': 'Alcance (metros)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'comprimento_onda_nm', 'label': 'Comprimento de Onda (nm)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'numero_filamentos', 'label': 'Número de Filamentos', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'revestimento', 'label': 'Revestimento', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.SFP: [
        {'nome': 'velocidade_gbps', 'label': 'Velocidade (Gbps)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'tipo_transceiver', 'label': 'Tipo de Transceiver', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'alcance', 'label': 'Alcance', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.QSF: [
        {'nome': 'velocidade_gbps', 'label': 'Velocidade (Gbps)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'tipo_transceiver', 'label': 'Tipo de Transceiver', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'alcance', 'label': 'Alcance', 'tipo': 'text', 'obrigatorio': False},
        {'nome': 'modos_operacao', 'label': 'Modos de Operação', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.MONITOR: [
        {'nome': 'tamanho_polegadas', 'label': 'Tamanho (polegadas)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'resolucao', 'label': 'Resolução', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'taxa_atualizacao_hz', 'label': 'Taxa de Atualização (Hz)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'painel_tipo', 'label': 'Tipo de Painel', 'tipo': 'text', 'obrigatorio': False},
    ],
    TipoEquipamento.CELULAR: [
        {'nome': 'processador', 'label': 'Processador', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'memoria_gb', 'label': 'Memória (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'armazenamento_gb', 'label': 'Armazenamento (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'tela_polegadas', 'label': 'Tela (polegadas)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'so', 'label': 'Sistema Operacional', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'camera_mp', 'label': 'Câmera (MP)', 'tipo': 'number', 'obrigatorio': False},
    ],
    TipoEquipamento.IPAD_TABLET: [
        {'nome': 'processador', 'label': 'Processador', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'memoria_gb', 'label': 'Memória (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'armazenamento_gb', 'label': 'Armazenamento (GB)', 'tipo': 'number', 'obrigatorio': True},
        {'nome': 'tela_polegadas', 'label': 'Tela (polegadas)', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'so', 'label': 'Sistema Operacional', 'tipo': 'text', 'obrigatorio': True},
    ],
}


ESPECIFICACOES_REDE = [
    {'nome': 'ip_gerenciamento', 'label': 'IP de gerenciamento', 'tipo': 'text', 'obrigatorio': False},
    {'nome': 'mac_address', 'label': 'MAC address', 'tipo': 'text', 'obrigatorio': False},
    {'nome': 'firmware', 'label': 'Firmware', 'tipo': 'text', 'obrigatorio': False},
    {'nome': 'snmp', 'label': 'SNMP habilitado', 'tipo': 'checkbox', 'obrigatorio': False},
]

ESPECIFICACOES_PERIFERICO = [
    {'nome': 'conexao', 'label': 'Conexao', 'tipo': 'text', 'obrigatorio': False},
    {'nome': 'cor', 'label': 'Cor', 'tipo': 'text', 'obrigatorio': False},
    {'nome': 'layout', 'label': 'Layout/Padrao', 'tipo': 'text', 'obrigatorio': False},
]

ESPECIFICACOES_ATIVO_LOGICO = [
    {'nome': 'ambiente', 'label': 'Ambiente', 'tipo': 'text', 'obrigatorio': False},
    {'nome': 'owner', 'label': 'Owner tecnico', 'tipo': 'text', 'obrigatorio': False},
    {'nome': 'criticidade', 'label': 'Criticidade', 'tipo': 'text', 'obrigatorio': False},
    {'nome': 'validade', 'label': 'Validade', 'tipo': 'date', 'obrigatorio': False},
]

ESPECIFICACOES_POR_TIPO.update(
    {
        TipoEquipamento.BIOMETRIA: ESPECIFICACOES_REDE,
        TipoEquipamento.CABO: [
            {'nome': 'tipo_cabo', 'label': 'Tipo de cabo', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'comprimento_metros', 'label': 'Comprimento (m)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'conector', 'label': 'Conector', 'tipo': 'text', 'obrigatorio': False},
        ],
        TipoEquipamento.CAIXA_SOM: ESPECIFICACOES_PERIFERICO,
        TipoEquipamento.CAMERA_SEGURANCA: ESPECIFICACOES_REDE
        + [
            {'nome': 'resolucao', 'label': 'Resolucao', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'nvr_vinculado', 'label': 'NVR/DVR vinculado', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'local_instalacao', 'label': 'Local de instalacao', 'tipo': 'text', 'obrigatorio': False},
        ],
        TipoEquipamento.CARREGADOR: ESPECIFICACOES_PERIFERICO,
        TipoEquipamento.CERTIFICADO_DIGITAL: ESPECIFICACOES_ATIVO_LOGICO,
        TipoEquipamento.CHIP_LINHA_MOVEL: [
            {'nome': 'numero_linha', 'label': 'Numero da linha', 'tipo': 'text', 'obrigatorio': True},
            {'nome': 'iccid', 'label': 'ICCID', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'operadora', 'label': 'Operadora', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'plano', 'label': 'Plano', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'custo_mensal', 'label': 'Custo mensal', 'tipo': 'number', 'obrigatorio': False},
        ],
        TipoEquipamento.COFRE_SENHA: ESPECIFICACOES_ATIVO_LOGICO,
        TipoEquipamento.COLETOR_DADOS: [
            {'nome': 'so', 'label': 'Sistema Operacional', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'scanner_integrado', 'label': 'Scanner integrado', 'tipo': 'checkbox', 'obrigatorio': False},
            {'nome': 'conexao', 'label': 'Conexao', 'tipo': 'text', 'obrigatorio': False},
        ],
        TipoEquipamento.CONTA_PRIVILEGIADA: ESPECIFICACOES_ATIVO_LOGICO,
        TipoEquipamento.CONTROLE_ACESSO: ESPECIFICACOES_REDE,
        TipoEquipamento.CONTROLE_APRESENTADOR: ESPECIFICACOES_PERIFERICO,
        TipoEquipamento.ESTABILIZADOR: [
            {'nome': 'potencia_va', 'label': 'Potencia (VA)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'tomadas', 'label': 'Tomadas', 'tipo': 'number', 'obrigatorio': False},
        ],
        TipoEquipamento.FIREWALL: ESPECIFICACOES_REDE
        + [
            {'nome': 'throughput_gbps', 'label': 'Throughput (Gbps)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'licenca_expira_em', 'label': 'Licenca expira em', 'tipo': 'date', 'obrigatorio': False},
        ],
        TipoEquipamento.FONTE: [
            {'nome': 'potencia_watts', 'label': 'Potencia (Watts)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'conector', 'label': 'Conector', 'tipo': 'text', 'obrigatorio': False},
        ],
        TipoEquipamento.HD_EXTERNO: [
            {'nome': 'capacidade_gb', 'label': 'Capacidade (GB)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'criptografado', 'label': 'Criptografado', 'tipo': 'checkbox', 'obrigatorio': False},
        ],
        TipoEquipamento.HEADSET: ESPECIFICACOES_PERIFERICO,
        TipoEquipamento.HUB_USB: ESPECIFICACOES_PERIFERICO,
        TipoEquipamento.IMPRESSORA: ESPECIFICACOES_REDE
        + [
            {'nome': 'tipo_impressao', 'label': 'Tipo de impressao', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'contador_paginas', 'label': 'Contador de paginas', 'tipo': 'number', 'obrigatorio': False},
        ],
        TipoEquipamento.IMPRESSORA_TERMICA: ESPECIFICACOES_PERIFERICO
        + [{'nome': 'largura_etiqueta_mm', 'label': 'Largura da etiqueta (mm)', 'tipo': 'number', 'obrigatorio': False}],
        TipoEquipamento.LEITOR_CODIGO_BARRAS: ESPECIFICACOES_PERIFERICO,
        TipoEquipamento.LEITOR_RFID: ESPECIFICACOES_PERIFERICO,
        TipoEquipamento.MAQUINA_VIRTUAL: ESPECIFICACOES_ATIVO_LOGICO
        + [
            {'nome': 'cpu_vcpu', 'label': 'vCPU', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'memoria_gb', 'label': 'Memoria (GB)', 'tipo': 'number', 'obrigatorio': False},
        ],
        TipoEquipamento.MICROFONE: ESPECIFICACOES_PERIFERICO,
        TipoEquipamento.MODEM_4G: ESPECIFICACOES_REDE
        + [
            {'nome': 'imei', 'label': 'IMEI', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'operadora', 'label': 'Operadora', 'tipo': 'text', 'obrigatorio': False},
        ],
        TipoEquipamento.NOBREAK: [
            {'nome': 'potencia_va', 'label': 'Potencia (VA)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'autonomia_minutos', 'label': 'Autonomia (min)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'bateria_trocada_em', 'label': 'Bateria trocada em', 'tipo': 'date', 'obrigatorio': False},
            {'nome': 'snmp', 'label': 'SNMP habilitado', 'tipo': 'checkbox', 'obrigatorio': False},
        ],
        TipoEquipamento.NVR_DVR: ESPECIFICACOES_REDE
        + [
            {'nome': 'canais', 'label': 'Canais', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'armazenamento_tb', 'label': 'Armazenamento (TB)', 'tipo': 'number', 'obrigatorio': False},
        ],
        TipoEquipamento.PATCH_PANEL: [
            {'nome': 'portas', 'label': 'Portas', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'rack', 'label': 'Rack', 'tipo': 'text', 'obrigatorio': False},
        ],
        TipoEquipamento.PENDRIVE: [
            {'nome': 'capacidade_gb', 'label': 'Capacidade (GB)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'criptografado', 'label': 'Criptografado', 'tipo': 'checkbox', 'obrigatorio': False},
        ],
        TipoEquipamento.PLOTTER: ESPECIFICACOES_REDE,
        TipoEquipamento.PROJETOR: [
            {'nome': 'resolucao', 'label': 'Resolucao', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'lumens', 'label': 'Lumens', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'horas_lampada', 'label': 'Horas da lampada', 'tipo': 'number', 'obrigatorio': False},
        ],
        TipoEquipamento.RAMAL_TELEFONE_IP: ESPECIFICACOES_REDE
        + [{'nome': 'ramal', 'label': 'Ramal', 'tipo': 'text', 'obrigatorio': False}],
        TipoEquipamento.RELOGIO_PONTO: ESPECIFICACOES_REDE,
        TipoEquipamento.ROTEADOR: ESPECIFICACOES_REDE,
        TipoEquipamento.ROTEADOR_WIFI: ESPECIFICACOES_REDE,
        TipoEquipamento.SCANNER: ESPECIFICACOES_PERIFERICO,
        TipoEquipamento.SERVIDOR_FISICO: [
            {'nome': 'processador', 'label': 'Processador', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'memoria_gb', 'label': 'Memoria (GB)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'armazenamento_tb', 'label': 'Armazenamento (TB)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'ip_gerenciamento', 'label': 'IP de gerenciamento', 'tipo': 'text', 'obrigatorio': False},
        ],
        TipoEquipamento.SERVIDOR_VIRTUAL: ESPECIFICACOES_ATIVO_LOGICO
        + [
            {'nome': 'cpu_vcpu', 'label': 'vCPU', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'memoria_gb', 'label': 'Memoria (GB)', 'tipo': 'number', 'obrigatorio': False},
        ],
        TipoEquipamento.SMARTCARD: ESPECIFICACOES_ATIVO_LOGICO,
        TipoEquipamento.STORAGE_NAS: ESPECIFICACOES_REDE
        + [
            {'nome': 'capacidade_tb', 'label': 'Capacidade (TB)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'raid', 'label': 'RAID', 'tipo': 'text', 'obrigatorio': False},
        ],
        TipoEquipamento.TABLET_ANDROID: ESPECIFICACOES_POR_TIPO[TipoEquipamento.IPAD_TABLET],
        TipoEquipamento.TOKEN_FISICO: [
            {'nome': 'serial_token', 'label': 'Serial do token', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'validade', 'label': 'Validade', 'tipo': 'date', 'obrigatorio': False},
            {'nome': 'fornecedor_token', 'label': 'Fornecedor', 'tipo': 'text', 'obrigatorio': False},
        ],
        TipoEquipamento.TV_CORPORATIVA: [
            {'nome': 'tamanho_polegadas', 'label': 'Tamanho (polegadas)', 'tipo': 'number', 'obrigatorio': False},
            {'nome': 'resolucao', 'label': 'Resolucao', 'tipo': 'text', 'obrigatorio': False},
            {'nome': 'sala', 'label': 'Sala', 'tipo': 'text', 'obrigatorio': False},
        ],
        TipoEquipamento.WEBCAM: ESPECIFICACOES_PERIFERICO,
    }
)


def _aplicar_estilo_campos(form):
    for field in form.fields.values():
        if isinstance(field.widget, forms.Select):
            field.widget.attrs['class'] = 'form-select'
        elif isinstance(field.widget, forms.Textarea):
            field.widget.attrs['class'] = 'form-control'
        else:
            field.widget.attrs.setdefault('class', 'form-control')


class EquipamentoForm(forms.ModelForm):
    class Meta:
        model = Equipamento
        fields = [
            'id_patrimonio',
            'tipo',
            'tipo_outro',
            'marca',
            'modelo',
            'service_tag',
            'imei',
            'numero_serie',
            'usuario_windows_esperado',
            'monitor_patrimonio',
            'status',
            'condicao',
            'responsavel',
            'site',
            'setor',
            'andar_sala',
            'descricao',
            'data_aquisicao',
            'valor_aquisicao',
            'fornecedor',
            'garantia_ate',
            'vida_util_estimada_meses',
        ]
        widgets = {
            'descricao': forms.Textarea(attrs={'rows': 4}),
            'data_aquisicao': forms.DateInput(attrs={'type': 'date'}),
            'garantia_ate': forms.DateInput(attrs={'type': 'date'}),
            'valor_aquisicao': forms.NumberInput(attrs={'step': '0.01'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['responsavel'].queryset = Usuario.objects.filter(ativo=True).order_by('first_name', 'last_name')

        # Adicionar campos dinâmicos de especificações
        tipo_selecionado = self.data.get('tipo') if self.data else (self.instance.tipo if self.instance else None)
        if tipo_selecionado and tipo_selecionado in ESPECIFICACOES_POR_TIPO:
            self._adicionar_campos_especificacoes(tipo_selecionado)

        self.specification_fields = [self[field_name] for field_name in self.fields if field_name.startswith('spec_')]
        _aplicar_estilo_campos(self)

    def _adicionar_campos_especificacoes(self, tipo):
        """Adiciona campos dinâmicos baseado no tipo de equipamento"""
        especificacoes = ESPECIFICACOES_POR_TIPO.get(tipo, [])
        valores_atuais = self.instance.especificacoes if self.instance and self.instance.pk else {}

        for spec in especificacoes:
            nome = spec['nome']
            label = spec['label']
            tipo_campo = spec['tipo']
            valor = valores_atuais.get(nome, '')

            if tipo_campo == 'checkbox':
                field = forms.BooleanField(
                    label=label,
                    required=spec['obrigatorio'],
                    initial=bool(valor),
                    widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
                )
            elif tipo_campo == 'number':
                field = forms.DecimalField(
                    label=label,
                    required=spec['obrigatorio'],
                    initial=valor if valor else None,
                    widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'})
                )
            else:  # text
                field = forms.CharField(
                    label=label,
                    required=spec['obrigatorio'],
                    initial=valor if valor else '',
                    widget=forms.TextInput(attrs={'class': 'form-control'})
                )

            # Adicionar o campo ao formulário com prefixo 'spec_' para identificação
            self.fields[f'spec_{nome}'] = field

    def clean(self):
        cleaned_data = super().clean()
        tipo = cleaned_data.get('tipo')

        if tipo == TipoEquipamento.OUTRO and not cleaned_data.get('tipo_outro'):
            self.add_error('tipo_outro', 'Informe o tipo do equipamento.')

        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)

        # Salvar campos de especificações no JSON
        especificacoes = {}
        for field_name in self.fields:
            if field_name.startswith('spec_'):
                spec_name = field_name.replace('spec_', '')
                valor = self.cleaned_data.get(field_name)
                if valor is not None and valor != '':
                    if isinstance(valor, Decimal):
                        valor = int(valor) if valor == valor.to_integral_value() else float(valor)
                    especificacoes[spec_name] = valor

        instance.especificacoes = especificacoes

        if commit:
            instance.save()
        return instance


class RelacionamentoEquipamentoForm(forms.ModelForm):
    destino_patrimonio = forms.CharField(
        label='Patrimonio relacionado',
        max_length=50,
        help_text='Digite o patrimonio exato do ativo relacionado.',
    )

    class Meta:
        model = RelacionamentoEquipamento
        fields = ['tipo', 'destino_patrimonio', 'observacao']
        widgets = {
            'observacao': forms.TextInput(attrs={'placeholder': 'Ex.: monitor da estacao, switch da sala, dock principal'}),
        }

    def __init__(self, *args, origem=None, **kwargs):
        self.origem = origem
        self.destino_obj = None
        super().__init__(*args, **kwargs)
        self.fields['destino_patrimonio'].widget.attrs.setdefault('placeholder', 'Ex.: C055469, HML-20260811-001')
        _aplicar_estilo_campos(self)

    def clean_destino_patrimonio(self):
        patrimonio = (self.cleaned_data.get('destino_patrimonio') or '').strip()
        destino = Equipamento.objects.filter(id_patrimonio__iexact=patrimonio).first()
        if not destino:
            raise forms.ValidationError('Patrimonio relacionado nao encontrado.')
        if self.origem and destino and self.origem.pk == destino.pk:
            raise forms.ValidationError('O ativo nao pode ser relacionado com ele mesmo.')
        self.destino_obj = destino
        return patrimonio

    def clean(self):
        cleaned_data = super().clean()
        destino = self.destino_obj
        tipo = cleaned_data.get('tipo')
        if self.origem and destino and tipo:
            exists = RelacionamentoEquipamento.objects.filter(
                origem=self.origem,
                destino=destino,
                tipo=tipo,
                ativo=True,
            ).exists()
            if exists:
                raise forms.ValidationError('Esse relacionamento ja esta ativo no mapa.')
        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.destino = self.destino_obj
        if commit:
            instance.save()
        return instance


class MovimentacaoEquipamentoForm(forms.ModelForm):
    class Meta:
        model = MovimentacaoEquipamento
        fields = [
            'tipo',
            'descricao',
            'usuario_anterior',
            'usuario_novo',
            'chamado',
            'observacoes',
            'fornecedor_manutencao',
            'custo_manutencao',
        ]
        widgets = {
            'descricao': forms.Textarea(attrs={'rows': 3}),
            'observacoes': forms.Textarea(attrs={'rows': 3}),
            'custo_manutencao': forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['usuario_anterior'].queryset = Usuario.objects.filter(ativo=True).order_by('first_name', 'last_name')
        self.fields['usuario_novo'].queryset = Usuario.objects.filter(ativo=True).order_by('first_name', 'last_name')
        self.fields['chamado'].queryset = Chamado.objects.select_related('equipamento').order_by('-created_at')
        self.fields['custo_manutencao'].min_value = Decimal('0')
        _aplicar_estilo_campos(self)

    def clean(self):
        cleaned_data = super().clean()
        tipo = cleaned_data.get('tipo')
        usuario_novo = cleaned_data.get('usuario_novo')
        custo_manutencao = cleaned_data.get('custo_manutencao')
        fornecedor_manutencao = cleaned_data.get('fornecedor_manutencao')

        if tipo in {'saida', 'transferencia', 'troca'} and not usuario_novo:
            self.add_error('usuario_novo', 'Informe o novo usuário para este tipo de movimentação.')
        if tipo not in {'manutencao', 'retorno_manutencao'} and (custo_manutencao or fornecedor_manutencao):
            self.add_error('custo_manutencao', 'Custos e fornecedor so podem ser informados em manutencoes.')
        return cleaned_data


class DocumentoEquipamentoForm(forms.ModelForm):
    class Meta:
        model = DocumentoEquipamento
        fields = ['tipo', 'arquivo', 'descricao']
        widgets = {
            'descricao': forms.Textarea(attrs={'rows': 2}),
        }
        help_texts = {
            'arquivo': 'PDF, imagem ou documento relacionado ao ativo.',
            'tipo': 'Use certificado de limpeza dos dados antes de descarte ou transferencia.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _aplicar_estilo_campos(self)


class PlanoAcaoConformidadeForm(forms.ModelForm):
    class Meta:
        model = PlanoAcaoConformidade
        fields = ['status', 'responsavel', 'prazo', 'acao', 'evidencia']
        widgets = {
            'prazo': forms.DateInput(attrs={'type': 'date'}),
            'acao': forms.Textarea(attrs={'rows': 4}),
            'evidencia': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['responsavel'].queryset = Usuario.objects.filter(ativo=True).exclude(
            nivel_acesso=NivelAcesso.VIEWER
        ).order_by('first_name', 'last_name', 'matricula')
        self.fields['acao'].widget.attrs.setdefault('placeholder', 'Descreva a ação corretiva e o resultado esperado')
        self.fields['evidencia'].widget.attrs.setdefault('placeholder', 'Protocolo, documento ou justificativa')
        _aplicar_estilo_campos(self)

    def clean(self):
        cleaned_data = super().clean()
        status = cleaned_data.get('status')
        responsavel = cleaned_data.get('responsavel')
        prazo = cleaned_data.get('prazo')
        acao = (cleaned_data.get('acao') or '').strip()
        evidencia = (cleaned_data.get('evidencia') or '').strip()

        if len(acao) < 10:
            self.add_error('acao', 'Descreva a ação em pelo menos 10 caracteres.')
        if status not in {StatusPlanoConformidade.CONCLUIDO, StatusPlanoConformidade.RISCO_ACEITO}:
            if not responsavel:
                self.add_error('responsavel', 'Defina quem será responsável pelo plano.')
            if not prazo:
                self.add_error('prazo', 'Defina um prazo para acompanhamento.')
        if status in {StatusPlanoConformidade.CONCLUIDO, StatusPlanoConformidade.RISCO_ACEITO} and not evidencia:
            self.add_error('evidencia', 'Registre a evidência ou justificativa para encerrar o plano.')
        return cleaned_data


class PoliticaSoftwareForm(forms.ModelForm):
    class Meta:
        model = PoliticaSoftware
        fields = [
            'titulo',
            'classificacao',
            'campo',
            'modo',
            'valor',
            'versao_minima',
            'severidade',
            'acao_recomendada',
            'ativa',
        ]
        widgets = {
            'acao_recomendada': forms.Textarea(attrs={'rows': 3}),
            'ativa': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        help_texts = {
            'valor': 'Exemplo: Google Chrome. A comparação ignora maiúsculas e acentos.',
            'versao_minima': 'Opcional. Quando preenchida, versões inferiores geram alerta.',
            'acao_recomendada': 'Texto exibido para o técnico quando a política gerar um alerta.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['titulo'].widget.attrs.setdefault('placeholder', 'Navegador corporativo')
        self.fields['valor'].widget.attrs.setdefault('placeholder', 'Google Chrome')
        self.fields['versao_minima'].widget.attrs.setdefault('placeholder', 'Ex.: 140.0')
        _aplicar_estilo_campos(self)
        self.fields['ativa'].widget.attrs['class'] = 'form-check-input'

    def clean_valor(self):
        value = ' '.join((self.cleaned_data.get('valor') or '').split())
        if len(value) < 2:
            raise forms.ValidationError('Informe pelo menos 2 caracteres para evitar correspondências imprecisas.')
        return value

    def clean_versao_minima(self):
        return ' '.join((self.cleaned_data.get('versao_minima') or '').split())


class ConfiguracaoConformidadeEndpointForm(forms.ModelForm):
    class Meta:
        model = ConfiguracaoConformidadeEndpoint
        fields = [
            'exigir_antivirus',
            'exigir_bitlocker',
            'limite_atualizacoes_pendentes',
            'idade_maxima_coleta_horas',
            'build_minimo_windows',
            'exigir_software_classificado',
        ]
        widgets = {
            'exigir_antivirus': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'exigir_bitlocker': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'exigir_software_classificado': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'limite_atualizacoes_pendentes': forms.NumberInput(attrs={'min': 0, 'max': 200}),
            'idade_maxima_coleta_horas': forms.NumberInput(attrs={'min': 1, 'max': 720}),
        }
        help_texts = {
            'build_minimo_windows': 'Opcional. Deixe vazio para apenas informar o build detectado.',
            'exigir_software_classificado': 'Ative depois de classificar o catálogo; caso contrário, todo software conhecido vira alerta.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _aplicar_estilo_campos(self)
        for name in ('exigir_antivirus', 'exigir_bitlocker', 'exigir_software_classificado'):
            self.fields[name].widget.attrs['class'] = 'form-check-input'

    def clean_limite_atualizacoes_pendentes(self):
        value = self.cleaned_data['limite_atualizacoes_pendentes']
        if value > 200:
            raise forms.ValidationError('Use um limite entre 0 e 200 atualizações.')
        return value

    def clean_idade_maxima_coleta_horas(self):
        value = self.cleaned_data['idade_maxima_coleta_horas']
        if not 1 <= value <= 720:
            raise forms.ValidationError('Use um período entre 1 e 720 horas.')
        return value


class ProdutoLicencaSoftwareForm(forms.ModelForm):
    class Meta:
        model = ProdutoLicencaSoftware
        fields = [
            'nome',
            'fabricante',
            'metrica',
            'campo',
            'modo',
            'valor_correspondencia',
            'aviso_renovacao_dias',
            'percentual_alerta_ociosidade',
            'observacoes',
            'ativo',
        ]
        widgets = {
            'observacoes': forms.Textarea(attrs={'rows': 3}),
            'ativo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'aviso_renovacao_dias': forms.NumberInput(attrs={'min': 1, 'max': 365}),
            'percentual_alerta_ociosidade': forms.NumberInput(attrs={'min': 0, 'max': 100}),
        }
        help_texts = {
            'metrica': 'Por dispositivo conta computadores distintos. Por usuário conta responsáveis distintos.',
            'valor_correspondencia': 'Use exatamente um nome ou fabricante que o agente encontrou no inventário.',
            'aviso_renovacao_dias': 'A Central começa a alertar quando o contrato entra neste prazo.',
            'percentual_alerta_ociosidade': 'Só alerta quando também existem ao menos 3 licenças livres.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['nome'].widget.attrs.setdefault('placeholder', 'Microsoft 365 Apps')
        self.fields['fabricante'].widget.attrs.setdefault('placeholder', 'Microsoft')
        self.fields['valor_correspondencia'].widget.attrs.setdefault('placeholder', 'Microsoft 365 Apps')
        _aplicar_estilo_campos(self)
        self.fields['ativo'].widget.attrs['class'] = 'form-check-input'

    def clean_valor_correspondencia(self):
        value = ' '.join((self.cleaned_data.get('valor_correspondencia') or '').split())
        if len(value) < 2:
            raise forms.ValidationError('Informe pelo menos 2 caracteres para evitar correspondências imprecisas.')
        return value

    def clean_aviso_renovacao_dias(self):
        value = self.cleaned_data['aviso_renovacao_dias']
        if not 1 <= value <= 365:
            raise forms.ValidationError('Use um prazo entre 1 e 365 dias.')
        return value

    def clean_percentual_alerta_ociosidade(self):
        value = self.cleaned_data['percentual_alerta_ociosidade']
        if not 0 <= value <= 100:
            raise forms.ValidationError('Use um percentual entre 0 e 100.')
        return value


class DireitoLicencaSoftwareForm(forms.ModelForm):
    class Meta:
        model = DireitoLicencaSoftware
        fields = [
            'identificador',
            'tipo_contrato',
            'quantidade',
            'inicio_em',
            'expira_em',
            'valor_total',
            'fornecedor',
            'observacoes',
            'status',
            'motivo_encerramento',
        ]
        widgets = {
            'inicio_em': forms.DateInput(attrs={'type': 'date'}),
            'expira_em': forms.DateInput(attrs={'type': 'date'}),
            'quantidade': forms.NumberInput(attrs={'min': 1}),
            'valor_total': forms.NumberInput(attrs={'min': 0, 'step': '0.01'}),
            'observacoes': forms.Textarea(attrs={'rows': 3}),
            'motivo_encerramento': forms.Textarea(attrs={'rows': 2}),
        }
        help_texts = {
            'identificador': 'Número do contrato, pedido, nota ou outro código que permita localizar a compra.',
            'valor_total': 'Valor deste direito. Não informe estimativas; use somente o custo comprovado.',
            'status': 'Para preservar a auditoria, direitos antigos são encerrados em vez de excluídos.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['identificador'].widget.attrs.setdefault('placeholder', 'Contrato 2026-001')
        _aplicar_estilo_campos(self)

    def clean_quantidade(self):
        value = self.cleaned_data['quantidade']
        if value < 1:
            raise forms.ValidationError('Informe ao menos uma licença.')
        return value

    def clean(self):
        cleaned_data = super().clean()
        status = cleaned_data.get('status')
        reason = (cleaned_data.get('motivo_encerramento') or '').strip()
        if status == StatusDireitoLicencaSoftware.ENCERRADO and len(reason) < 10:
            self.add_error('motivo_encerramento', 'Explique o encerramento em pelo menos 10 caracteres.')
        return cleaned_data


class DocumentoLicencaSoftwareForm(forms.ModelForm):
    ALLOWED_EXTENSIONS = {'pdf', 'png', 'jpg', 'jpeg', 'doc', 'docx', 'xls', 'xlsx'}
    MAX_FILE_SIZE = 20 * 1024 * 1024

    class Meta:
        model = DocumentoLicencaSoftware
        fields = ['tipo', 'arquivo', 'descricao']
        widgets = {'descricao': forms.Textarea(attrs={'rows': 2})}
        help_texts = {
            'arquivo': 'Anexe a evidência contratual. O sistema calcula o hash e preserva o arquivo sem edição.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _aplicar_estilo_campos(self)

    def clean_arquivo(self):
        uploaded_file = self.cleaned_data['arquivo']
        extension = uploaded_file.name.rsplit('.', 1)[-1].casefold() if '.' in uploaded_file.name else ''
        if extension not in self.ALLOWED_EXTENSIONS:
            raise forms.ValidationError('Use PDF, imagem, Word ou Excel.')
        if uploaded_file.size > self.MAX_FILE_SIZE:
            raise forms.ValidationError('O arquivo deve ter no máximo 20 MB.')
        return uploaded_file


class AtribuicaoLicencaSoftwareForm(forms.Form):
    alvo = forms.CharField(max_length=150)
    observacoes = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, produto, **kwargs):
        super().__init__(*args, **kwargs)
        self.produto = produto
        if produto.metrica == MetricaLicencaSoftware.USUARIO:
            self.fields['alvo'].label = 'Matrícula ou e-mail do usuário'
            self.fields['alvo'].help_text = 'Use a matrícula ou o e-mail exato de um usuário ativo.'
            self.fields['alvo'].widget.attrs['placeholder'] = 'admin ou usuario@empresa.com'
        else:
            self.fields['alvo'].label = 'Patrimônio do equipamento'
            self.fields['alvo'].help_text = 'Use o patrimônio exato de um equipamento cadastrado.'
            self.fields['alvo'].widget.attrs['placeholder'] = 'C055469'
        _aplicar_estilo_campos(self)

    def clean_alvo(self):
        value = (self.cleaned_data.get('alvo') or '').strip()
        if self.produto.metrica == MetricaLicencaSoftware.USUARIO:
            target = Usuario.objects.filter(ativo=True).filter(
                Q(matricula__iexact=value) | Q(email__iexact=value)
            ).first()
            if not target:
                raise forms.ValidationError('Nenhum usuário ativo corresponde à matrícula ou ao e-mail informado.')
            self.cleaned_data['usuario'] = target
        else:
            target = Equipamento.objects.filter(id_patrimonio__iexact=value).first()
            if not target:
                raise forms.ValidationError('Nenhum equipamento corresponde ao patrimônio informado.')
            self.cleaned_data['equipamento'] = target
        return value

    def save(self, *, user):
        return AtribuicaoLicencaSoftware.objects.create(
            produto=self.produto,
            usuario=self.cleaned_data.get('usuario'),
            equipamento=self.cleaned_data.get('equipamento'),
            observacoes=self.cleaned_data.get('observacoes', ''),
            criado_por=user,
        )


class CampanhaInventarioFisicoForm(forms.ModelForm):
    class Meta:
        model = CampanhaInventarioFisico
        fields = ['titulo', 'site', 'setor', 'andar_sala', 'descricao']
        widgets = {
            'descricao': forms.Textarea(attrs={'rows': 3}),
        }
        help_texts = {
            'site': 'Opcional. Preencha apenas o site para inventariar o site inteiro.',
            'setor': 'Opcional. Combine com site para inventariar um setor especifico.',
            'andar_sala': 'Opcional. Use quando a conferencia for por sala ou andar.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['titulo'].widget.attrs.setdefault('placeholder', 'Inventario fisico ION - TI')
        self.fields['site'].widget.attrs.setdefault('placeholder', 'ION')
        self.fields['setor'].widget.attrs.setdefault('placeholder', 'TI')
        self.fields['andar_sala'].widget.attrs.setdefault('placeholder', '1 / Sala 101')
        _aplicar_estilo_campos(self)


class AgenteMonitoramentoForm(forms.ModelForm):
    patrimonio_vinculado = forms.CharField(
        label='Patrimonio vinculado',
        max_length=50,
        required=False,
        help_text='Informe exatamente o patrimonio que este token podera reportar.',
    )

    class Meta:
        model = AgenteMonitoramento
        fields = ['nome', 'patrimonio_vinculado', 'host_name', 'ativo']
        help_texts = {
            'host_name': 'Opcional. Use para comparar o nome da maquina esperado.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['nome'].widget.attrs.setdefault('placeholder', 'Agente Notebook Felipe C055469')
        self.fields['patrimonio_vinculado'].widget.attrs.setdefault('placeholder', 'C055469')
        self.fields['host_name'].widget.attrs.setdefault('placeholder', 'NOTE-C055469')
        if self.instance and self.instance.equipamento_vinculado_id:
            self.fields['patrimonio_vinculado'].initial = self.instance.equipamento_vinculado.id_patrimonio
        _aplicar_estilo_campos(self)

    def clean_patrimonio_vinculado(self):
        patrimonio = (self.cleaned_data.get('patrimonio_vinculado') or '').strip()
        equipamento = None
        if patrimonio:
            equipamento = Equipamento.objects.filter(id_patrimonio__iexact=patrimonio).first()
            if not equipamento:
                raise forms.ValidationError('Patrimonio nao encontrado no cadastro de equipamentos.')
        if getattr(settings, 'ITAM_AGENT_REQUIRE_ASSET_BINDING', True) and not equipamento:
            raise forms.ValidationError('Vincule um patrimonio para criar um token de agente seguro.')
        self.equipamento_vinculado = equipamento
        return patrimonio

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.equipamento_vinculado = getattr(self, 'equipamento_vinculado', None)
        if commit:
            instance.save()
        return instance


class LeituraInventarioFisicoForm(forms.Form):
    codigo = forms.CharField(
        label='QR Code ou patrimonio',
        max_length=500,
        widget=forms.TextInput(
            attrs={
                'autofocus': 'autofocus',
                'autocomplete': 'off',
                'placeholder': 'Escaneie o QR Code ou cole o link publico',
            }
        ),
    )
    observacao = forms.CharField(
        label='Observacao',
        required=False,
        widget=forms.Textarea(attrs={'rows': 2, 'placeholder': 'Opcional'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _aplicar_estilo_campos(self)


class ImportacaoEquipamentosCSVForm(forms.Form):
    arquivo = forms.FileField(
        label='Arquivo CSV',
        validators=[FileExtensionValidator(allowed_extensions=['csv'])],
        help_text='Envie o CSV com a estrutura esperada para importar ou atualizar equipamentos em lote.',
    )
    descricao = forms.CharField(
        label='Descrição do lote',
        max_length=200,
        required=False,
        help_text='Opcional. Use para identificar a origem do arquivo importado.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['arquivo'].widget.attrs.setdefault('class', 'form-control')
        self.fields['descricao'].widget.attrs.setdefault('class', 'form-control')


class ClassificarLoteForm(forms.ModelForm):
    classificacao = forms.ChoiceField(
        label='Classificacao',
        choices=[
            (ClassificacaoLote.PRODUCAO, 'Dados de producao'),
            (ClassificacaoLote.ARTIFICIAL, 'Dados artificiais ou de homologacao'),
        ],
    )

    class Meta:
        model = EntradaLote
        fields = ['classificacao', 'classificacao_justificativa']
        widgets = {
            'classificacao_justificativa': forms.Textarea(
                attrs={'rows': 3, 'placeholder': 'Registre como a origem dos dados foi confirmada'}
            ),
        }
        labels = {'classificacao_justificativa': 'Justificativa'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _aplicar_estilo_campos(self)

    def clean_classificacao_justificativa(self):
        value = (self.cleaned_data.get('classificacao_justificativa') or '').strip()
        if len(value) < 10:
            raise forms.ValidationError('Descreva a origem dos dados em pelo menos 10 caracteres.')
        return value


class ConfirmarLimpezaLoteForm(SensitiveActionConfirmationForm):
    confirmacao = forms.CharField(
        label='Frase de confirmacao',
        max_length=80,
        widget=forms.TextInput(attrs={'autocomplete': 'off', 'class': 'form-control'}),
    )
    ciente = forms.BooleanField(
        label='Confirmo que este lote contem dados artificiais e revisei o impacto apresentado.',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    def __init__(self, *args, lote, user, **kwargs):
        self.lote = lote
        super().__init__(*args, user=user, **kwargs)
        self.fields['confirmacao'].widget.attrs['placeholder'] = self.frase_esperada

    @property
    def frase_esperada(self):
        return f'EXCLUIR LOTE {self.lote.pk}'

    def clean_confirmacao(self):
        value = (self.cleaned_data.get('confirmacao') or '').strip()
        if value != self.frase_esperada:
            raise forms.ValidationError(f'Digite exatamente: {self.frase_esperada}')
        return value

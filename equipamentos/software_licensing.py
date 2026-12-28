from .license_compliance import software_corresponde_produto
from .models import (
    CampoPoliticaSoftware,
    MetricaLicencaSoftware,
    ModoCorrespondenciaSoftware,
    ProdutoLicencaSoftware,
)

TECHNICAL_TERMS = (
    'redistributable',
    'runtime',
    'driver',
    'graphics software',
    'audio driver',
    'ethernet controller',
    'supportassist',
    'os recovery',
    'core services',
    'command | update',
    'update for windows',
    'intune management extension',
    'meeting add-in',
    'device inventory agent',
    'local administrator password solution',
    'installer',
    'updater utility',
)

RISK_TERMS = (
    'steam',
    'gta',
    'vampire survivors',
    'albion online',
    'punkbuster',
    'driver booster',
    'torrent',
    'crack',
)

FREE_OR_OPEN_SOURCE_TERMS = (
    'google chrome',
    'microsoft edge',
    'libreoffice',
    'git',
    'node.js',
    'python launcher',
    'postgresql',
    'mysql',
    'putty',
    'npcap',
)

LICENSE_CANDIDATE_TERMS = (
    'adobe',
    'anydesk',
    'autocad',
    'autodesk',
    'bitdefender',
    'citrix',
    'copilot',
    'docker desktop',
    'globalprotect',
    'kaspersky',
    'microsoft 365',
    'microsoft office',
    'microsoft purview',
    'office',
    'palo alto',
    'teamviewer',
    'thousandeyes',
    'vmware',
    'windows 11 pro',
    'windows 10 pro',
    'xerox workplace',
)

DEVICE_METRIC_TERMS = (
    'anydesk',
    'autocad',
    'autodesk',
    'bitdefender',
    'docker desktop',
    'kaspersky',
    'teamviewer',
    'thousandeyes',
    'vmware',
    'windows',
    'xerox workplace',
)


def _text(*values):
    return ' '.join(str(value or '') for value in values).casefold()


def _has_any(haystack, terms):
    return any(term in haystack for term in terms)


def produto_controla_software(software, produtos=None):
    produtos = produtos if produtos is not None else ProdutoLicencaSoftware.objects.filter(ativo=True)
    for produto in produtos:
        if software_corresponde_produto(produto, software):
            return produto
    return None


def sugestao_produto_para_software(software):
    combined = _text(software.nome, software.fornecedor)
    metric = MetricaLicencaSoftware.DISPOSITIVO if _has_any(combined, DEVICE_METRIC_TERMS) else MetricaLicencaSoftware.USUARIO
    vendor = (software.fornecedor or '').strip()
    name = (software.nome or '').strip()
    match_value = name
    match_field = CampoPoliticaSoftware.NOME

    if vendor and _has_any(combined, ('kaspersky', 'palo alto', 'thousandeyes', 'xerox')):
        match_value = vendor
        match_field = CampoPoliticaSoftware.FORNECEDOR

    return {
        'nome': name[:180],
        'fabricante': vendor[:180],
        'metrica': metric,
        'campo': match_field,
        'modo': ModoCorrespondenciaSoftware.CONTEM,
        'valor_correspondencia': match_value[:255],
        'aviso_renovacao_dias': 60,
        'percentual_alerta_ociosidade': 50,
    }


def classificar_software_licenciamento(software, produtos=None):
    produto = produto_controla_software(software, produtos)
    if produto:
        return {
            'key': 'controlled',
            'label': 'Ja controlado',
            'status': 'healthy',
            'icon': 'fa-circle-check',
            'reason': f'Correspondencia ativa com {produto.nome}.',
            'action': 'Acompanhe consumo, saldo e vencimento na Central de Licencas.',
            'produto': produto,
            'suggestion': sugestao_produto_para_software(software),
        }

    combined = _text(software.nome, software.fornecedor)
    suggestion = sugestao_produto_para_software(software)

    if _has_any(combined, RISK_TERMS):
        return {
            'key': 'compliance_risk',
            'label': 'Risco de conformidade',
            'status': 'critical',
            'icon': 'fa-triangle-exclamation',
            'reason': 'Perfil tipico de jogo, utilitario sensivel ou software fora do padrao corporativo.',
            'action': 'Validar necessidade, remover se nao houver aprovacao e criar politica de bloqueio quando fizer sentido.',
            'produto': None,
            'suggestion': suggestion,
        }

    if _has_any(combined, TECHNICAL_TERMS):
        return {
            'key': 'technical_component',
            'label': 'Componente tecnico',
            'status': 'unknown',
            'icon': 'fa-gears',
            'reason': 'Driver, runtime, agente, atualizador ou componente de suporte detectado pelo Windows.',
            'action': 'Nao precisa virar produto licenciado; acompanhe apenas se gerar risco operacional.',
            'produto': None,
            'suggestion': suggestion,
        }

    if _has_any(combined, FREE_OR_OPEN_SOURCE_TERMS):
        return {
            'key': 'free_or_open',
            'label': 'Gratuito/open source',
            'status': 'healthy',
            'icon': 'fa-unlock-keyhole',
            'reason': 'Normalmente nao exige controle de licenca comprada por equipamento.',
            'action': 'Manter no inventario; criar produto somente se sua empresa tiver contrato pago desse software.',
            'produto': None,
            'suggestion': suggestion,
        }

    if _has_any(combined, LICENSE_CANDIDATE_TERMS):
        return {
            'key': 'license_candidate',
            'label': 'Candidato a licenca',
            'status': 'warning',
            'icon': 'fa-file-contract',
            'reason': 'Software com perfil pago, assinatura, contrato corporativo ou controle por usuario/dispositivo.',
            'action': 'Criar produto licenciado e depois informar quantidade, validade, custo e fornecedor.',
            'produto': None,
            'suggestion': suggestion,
        }

    return {
        'key': 'review_needed',
        'label': 'Revisar',
        'status': 'warning',
        'icon': 'fa-circle-question',
        'reason': 'O agente encontrou o software, mas ainda nao ha regra suficiente para decidir sozinho.',
        'action': 'Classificar uma vez; depois o sistema passa a reconhecer o mesmo padrao.',
        'produto': None,
        'suggestion': suggestion,
    }


def resumo_licenciamento_endpoint(softwares, produtos=None):
    rows = []
    counters = {
        'controlled': 0,
        'license_candidate': 0,
        'compliance_risk': 0,
        'technical_component': 0,
        'free_or_open': 0,
        'review_needed': 0,
    }
    for software in softwares:
        licensing = classificar_software_licenciamento(software, produtos)
        counters[licensing['key']] = counters.get(licensing['key'], 0) + 1
        rows.append({'software': software, 'licensing': licensing})
    return {'rows': rows, 'counters': counters}

import hashlib
import hmac
import json
import shutil
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Usuario
from accounts.two_factor import generate_recovery_codes, recovery_code_hashes

from .compliance import compliance_finding_for, compliance_summary
from .data_quality import batch_impact, execute_cleanup_operation
from .forms import EquipamentoForm
from .health import build_telemetry_health
from .inventory import sync_inventory_divergences
from .license_compliance import avaliar_produto_licenca, sincronizar_achados_licenca
from .lifecycle import sync_lifecycle_for_equipment
from .models import (
    AchadoConformidadeEndpoint,
    AchadoLicencaSoftware,
    AgenteMonitoramento,
    AlertaCicloVida,
    AtribuicaoLicencaSoftware,
    CampanhaInventarioFisico,
    CampoDivergenciaInventario,
    ClassificacaoLote,
    ClassificacaoPoliticaSoftware,
    CondicaoEquipamento,
    DireitoLicencaSoftware,
    DivergenciaInventario,
    DocumentoEquipamento,
    DocumentoLicencaSoftware,
    EntradaLote,
    Equipamento,
    EventoLicencaSoftware,
    EventoSoftwareEndpoint,
    LeituraInventarioFisico,
    MetricaLicencaSoftware,
    MotivoVersaoPassaporte,
    MovimentacaoEquipamento,
    OperacaoHigieneDados,
    OrigemConformidade,
    PlanoAcaoConformidade,
    PoliticaSoftware,
    PosturaEndpoint,
    ProdutoLicencaSoftware,
    ResultadoLeituraInventarioFisico,
    StatusEquipamento,
    StatusMonitoramento,
    StatusOperacaoHigiene,
    StatusPlanoConformidade,
    TelemetriaEvento,
    TipoAlertaCicloVida,
    TipoDocumentoEquipamento,
    TipoDocumentoLicencaSoftware,
    TipoEventoSoftware,
    VersaoPassaporteEquipamento,
)
from .passport import issue_passport_version, verify_passport_chain
from .services import aplicar_movimentacao_equipamento, importar_equipamentos_csv
from .software_licensing import classificar_software_licenciamento
from .telemetria import marcar_equipamentos_sem_sinal

CSV_FIXTURE = """id_patrimonio,tipo,tipo_outro,marca,modelo,service_tag,imei,numero_serie,monitor_patrimonio,status,condicao,responsavel,site,setor,andar_sala,descricao,data_aquisicao,valor_aquisicao,garantia_ate,vida_util_estimada_meses,score_saude
PAT-100001,notebook_padrao,,Dell,Latitude 7420,ST123,,SN123,,ativo,novo,,RJ-Matriz,TI,12º Andar - Sala 1,Notebook principal,2024-01-01,5000.00,2026-01-01,36,88
PAT-100002,outro,Scanner Zebra,Zebra,ZT410,,123456,ABC,,estoque,bom,,SP-Filial,Logística,3º Andar - Sala 10,Impressora de etiquetas,2023-05-10,1500.50,2025-05-10,24,74
"""


class ImportacaoEquipamentosCSVTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.media_dir)
        self.media_override.enable()
        self.user = Usuario.objects.create_superuser(matricula='admin', password='test12345', first_name='Admin', last_name='ITAM')

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.media_dir, ignore_errors=True)

    def _post_telemetria_assinada(self, agente, payload, timestamp=None, signature=None):
        raw_body = json.dumps(payload).encode('utf-8')
        timestamp = timestamp or max(int(timezone.now().timestamp()), agente.last_request_timestamp + 1)
        token = agente.token_emitido
        calculated_signature = hmac.new(
            token.encode('utf-8'),
            str(timestamp).encode('ascii') + b'\n' + raw_body,
            hashlib.sha256,
        ).hexdigest()
        response = self.client.post(
            reverse('api_telemetria_ingestao'),
            data=raw_body,
            content_type='application/json',
            HTTP_X_ITAM_AGENT_TOKEN=token,
            HTTP_X_ITAM_AGENT_TIMESTAMP=str(timestamp),
            HTTP_X_ITAM_AGENT_SIGNATURE=f'sha256={signature or calculated_signature}',
        )
        if response.status_code == 200:
            agente.last_request_timestamp = timestamp
        return response

    def test_importa_csv_e_normaliza_campos(self):
        arquivo = SimpleUploadedFile('equipamentos.csv', CSV_FIXTURE.encode('utf-8'), content_type='text/csv')

        resultado = importar_equipamentos_csv(arquivo, criado_por=self.user, descricao='Lote teste')

        self.assertEqual(resultado['total_linhas'], 2)
        self.assertEqual(resultado['criados'], 2)
        self.assertEqual(resultado['atualizados'], 0)
        self.assertEqual(resultado['erros'], 0)
        self.assertEqual(Equipamento.objects.count(), 2)
        lote = resultado['lote']
        self.assertEqual(lote.itens_criados, 2)
        self.assertEqual(lote.itens_atualizados, 0)
        self.assertEqual(lote.arquivo_sha256, hashlib.sha256(CSV_FIXTURE.encode('utf-8')).hexdigest())

        notebook = Equipamento.objects.get(id_patrimonio='PAT-100001')
        self.assertEqual(notebook.lote_origem, lote)
        self.assertEqual(notebook.status, StatusEquipamento.EM_USO)
        self.assertEqual(notebook.condicao, CondicaoEquipamento.OTIMO)
        self.assertIn('RJ-Matriz', notebook.localizacao_resumida)
        self.assertIn('TI', notebook.localizacao_resumida)

        outro = Equipamento.objects.get(id_patrimonio='PAT-100002')
        self.assertEqual(outro.tipo, 'outro')
        self.assertEqual(outro.tipo_outro, 'Scanner Zebra')
        self.assertEqual(outro.status, StatusEquipamento.EM_ESTOQUE)
        self.assertEqual(outro.condicao, CondicaoEquipamento.BOM)

    def test_formulario_nao_permite_edicao_manual_do_score_saude(self):
        form = EquipamentoForm()

        self.assertNotIn('score_saude', form.fields)

    @override_settings(ITAM_QR_BASE_URL='https://itam.example.com')
    def test_qrcode_usa_link_publico_do_equipamento(self):
        equipamento = Equipamento.objects.create(
            id_patrimonio='PAT-QR-001',
            tipo='monitor',
            marca='Cisco',
            modelo='9300',
            service_tag='021',
            responsavel=self.user,
            condicao=CondicaoEquipamento.OTIMO,
            score_saude=100,
            site='EG',
            setor='CCR',
        )

        self.assertEqual(equipamento.qr_code_payload, 'https://itam.example.com/q/PAT-QR-001/')
        self.assertEqual(equipamento.qr_public_url, equipamento.qr_code_payload)
        self.assertIn('Patrimônio: PAT-QR-001', equipamento.qr_payload)
        self.assertIn('Marca: Cisco', equipamento.qr_payload)
        self.assertIn('Modelo: 9300', equipamento.qr_payload)
        self.assertIn('Service tag: 021', equipamento.qr_payload)
        self.assertIn('Responsável: Admin ITAM', equipamento.qr_payload)
        self.assertIn('Condição: Ótimo', equipamento.qr_payload)
        self.assertIn('Saúde: 100', equipamento.qr_payload)
        self.assertIn('Site: EG', equipamento.qr_payload)
        self.assertIn('Setor: CCR', equipamento.qr_payload)
        self.assertTrue(equipamento.qr_code.name.startswith('qrcodes/qr_pat-qr-001_'))
        self.assertTrue(equipamento.qrcode_atualizado)
        self.assertNotIn('PATRIMONIO:', equipamento.qr_payload)

    def test_ficha_publica_do_qrcode_exibe_dados_minimos_sem_login(self):
        equipamento = Equipamento.objects.create(
            id_patrimonio='PAT-QR-003',
            tipo='monitor',
            marca='Cisco',
            modelo='9300',
            service_tag='021',
            responsavel=self.user,
            condicao=CondicaoEquipamento.OTIMO,
            score_saude=100,
            site='EG',
            setor='CCR',
        )

        response = self.client.get(reverse('qr_equipamento_publico', args=[equipamento.id_patrimonio]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'PAT-QR-003')
        self.assertContains(response, 'Cisco')
        self.assertContains(response, '9300')
        self.assertContains(response, '021')
        self.assertContains(response, 'Admin ITAM')
        self.assertContains(response, 'Ótimo')
        self.assertContains(response, '100')
        self.assertContains(response, 'EG')
        self.assertContains(response, 'CCR')
        self.assertNotContains(response, 'Historico')

    def test_detalhe_exibe_registro_no_singular(self):
        equipamento = Equipamento.objects.create(
            id_patrimonio='PAT-HIST-001',
            tipo='monitor',
            status=StatusEquipamento.EM_ESTOQUE,
            condicao=CondicaoEquipamento.BOM,
        )
        MovimentacaoEquipamento.objects.create(
            equipamento=equipamento,
            tipo='entrada',
            descricao='Entrada de teste.',
            realizado_por=self.user,
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse('detalhe_equipamento', args=[equipamento.id_patrimonio]))

        self.assertContains(response, '1 registro')
        self.assertNotContains(response, '1 registros')

    def test_anexa_documento_do_equipamento_com_hash_e_historico(self):
        equipamento = Equipamento.objects.create(id_patrimonio='PAT-DOC-001', tipo='notebook_padrao')
        conteudo = b'nota fiscal teste'
        arquivo = SimpleUploadedFile('nota-fiscal.pdf', conteudo, content_type='application/pdf')
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('adicionar_documento_equipamento', args=[equipamento.id_patrimonio]),
            data={
                'tipo': TipoDocumentoEquipamento.NOTA_FISCAL,
                'descricao': 'NF de compra',
                'arquivo': arquivo,
            },
            follow=True,
        )

        documento = DocumentoEquipamento.objects.get(equipamento=equipamento)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(documento.nome_original, 'nota-fiscal.pdf')
        self.assertEqual(documento.hash_sha256, hashlib.sha256(conteudo).hexdigest())
        self.assertEqual(documento.tamanho_bytes, len(conteudo))
        self.assertEqual(documento.content_type, 'application/pdf')
        self.assertEqual(documento.enviado_por, self.user)
        self.assertContains(response, 'Nota fiscal')
        self.assertContains(response, documento.hash_sha256[:12])

    def test_documento_do_equipamento_e_imutavel(self):
        equipamento = Equipamento.objects.create(id_patrimonio='PAT-DOC-002', tipo='notebook_padrao')
        documento = DocumentoEquipamento.objects.create(
            equipamento=equipamento,
            tipo=TipoDocumentoEquipamento.GARANTIA,
            arquivo=SimpleUploadedFile('garantia.pdf', b'garantia', content_type='application/pdf'),
            nome_original='garantia.pdf',
            hash_sha256=hashlib.sha256(b'garantia').hexdigest(),
            tamanho_bytes=8,
            content_type='application/pdf',
            enviado_por=self.user,
        )

        documento.descricao = 'Tentativa de alteracao'
        with self.assertRaisesMessage(ValidationError, 'imutaveis'):
            documento.save()
        with self.assertRaisesMessage(ValidationError, 'imutaveis'):
            documento.delete()

    def test_transferencia_exige_certificado_de_limpeza_dos_dados(self):
        equipamento = Equipamento.objects.create(
            id_patrimonio='PAT-DOC-003',
            tipo='notebook_padrao',
            status=StatusEquipamento.EM_USO,
            responsavel=self.user,
        )
        novo_usuario = Usuario.objects.create_user(
            matricula='user-doc-003',
            password='test12345',
            first_name='Novo',
            last_name='Usuario',
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('registrar_movimentacao', args=[equipamento.id_patrimonio]),
            data={
                'tipo': 'transferencia',
                'descricao': 'Transferencia sem certificado.',
                'usuario_novo': novo_usuario.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'certificado de limpeza dos dados')
        self.assertFalse(MovimentacaoEquipamento.objects.filter(equipamento=equipamento).exists())

    def test_transferencia_com_certificado_de_limpeza_e_registrada(self):
        equipamento = Equipamento.objects.create(
            id_patrimonio='PAT-DOC-004',
            tipo='notebook_padrao',
            status=StatusEquipamento.EM_USO,
            responsavel=self.user,
        )
        novo_usuario = Usuario.objects.create_user(
            matricula='user-doc-004',
            password='test12345',
            first_name='Novo',
            last_name='Destino',
        )
        DocumentoEquipamento.objects.create(
            equipamento=equipamento,
            tipo=TipoDocumentoEquipamento.CERTIFICADO_LIMPEZA_DADOS,
            arquivo=SimpleUploadedFile('limpeza.pdf', b'limpeza', content_type='application/pdf'),
            nome_original='limpeza.pdf',
            hash_sha256=hashlib.sha256(b'limpeza').hexdigest(),
            tamanho_bytes=7,
            content_type='application/pdf',
            enviado_por=self.user,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('registrar_movimentacao', args=[equipamento.id_patrimonio]),
            data={
                'tipo': 'transferencia',
                'descricao': 'Transferencia com certificado.',
                'usuario_novo': novo_usuario.pk,
            },
        )

        self.assertRedirects(response, reverse('detalhe_equipamento', args=[equipamento.id_patrimonio]))
        equipamento.refresh_from_db()
        self.assertEqual(equipamento.responsavel, novo_usuario)
        self.assertTrue(MovimentacaoEquipamento.objects.filter(equipamento=equipamento, tipo='transferencia').exists())

    @override_settings(ITAM_QR_BASE_URL='https://itam.example.com')
    def test_detalhe_mantem_link_publico_mesmo_com_imagem_qrcode_ausente(self):
        equipamento = Equipamento.objects.create(
            id_patrimonio='PAT-QR-LINK',
            tipo='monitor',
            marca='Dell',
        )
        Equipamento.objects.filter(pk=equipamento.pk).update(qr_code='')
        self.client.force_login(self.user)

        response = self.client.get(reverse('detalhe_equipamento', args=[equipamento.id_patrimonio]))

        self.assertContains(response, 'https://itam.example.com/q/PAT-QR-LINK/')
        self.assertContains(response, 'Abrir ficha')

    def test_campanha_inventario_fisico_cria_escopo_por_site_e_setor(self):
        Equipamento.objects.create(id_patrimonio='NOTE-ION-001', tipo='notebook_padrao', site='ION', setor='TI')
        Equipamento.objects.create(id_patrimonio='MOUSE-ION-001', tipo='mouse', site='ION', setor='TI')
        Equipamento.objects.create(id_patrimonio='MON-RJ-001', tipo='monitor', site='RJ', setor='TI')
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('criar_campanha_inventario_fisico'),
            data={'titulo': 'Inventario ION TI', 'site': 'ION', 'setor': 'TI', 'andar_sala': '', 'descricao': ''},
            follow=True,
        )

        campanha = CampanhaInventarioFisico.objects.get(titulo='Inventario ION TI')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'NOTE-ION-001')
        self.assertContains(response, 'MOUSE-ION-001')
        self.assertNotContains(response, 'MON-RJ-001')
        self.assertEqual(campanha.equipamentos_esperados().count(), 2)

    def test_campanha_inventario_fisico_classifica_leituras(self):
        esperado = Equipamento.objects.create(id_patrimonio='NOTE-ION-002', tipo='notebook_padrao', site='ION', setor='TI')
        divergente = Equipamento.objects.create(id_patrimonio='MON-RJ-002', tipo='monitor', site='RJ', setor='TI')
        campanha = CampanhaInventarioFisico.objects.create(titulo='Inventario ION', site='ION', setor='TI', criado_por=self.user)
        self.client.force_login(self.user)

        self.client.post(
            reverse('detalhe_campanha_inventario_fisico', args=[campanha.pk]),
            data={'action': 'scan', 'codigo': esperado.qr_public_url, 'observacao': ''},
        )
        self.client.post(
            reverse('detalhe_campanha_inventario_fisico', args=[campanha.pk]),
            data={'action': 'scan', 'codigo': divergente.id_patrimonio, 'observacao': 'Achado na bancada'},
        )
        self.client.post(
            reverse('detalhe_campanha_inventario_fisico', args=[campanha.pk]),
            data={'action': 'scan', 'codigo': 'SEM-CADASTRO-001', 'observacao': 'Etiqueta antiga'},
        )

        self.assertEqual(
            LeituraInventarioFisico.objects.get(id_patrimonio_lido='NOTE-ION-002').resultado,
            ResultadoLeituraInventarioFisico.ENCONTRADO,
        )
        self.assertEqual(
            LeituraInventarioFisico.objects.get(id_patrimonio_lido='MON-RJ-002').resultado,
            ResultadoLeituraInventarioFisico.LOCAL_DIVERGENTE,
        )
        self.assertEqual(
            LeituraInventarioFisico.objects.get(id_patrimonio_lido='SEM-CADASTRO-001').resultado,
            ResultadoLeituraInventarioFisico.DESCONHECIDO,
        )

        response = self.client.get(reverse('detalhe_campanha_inventario_fisico', args=[campanha.pk]))
        self.assertContains(response, 'NOTE-ION-002')
        self.assertContains(response, 'MON-RJ-002')
        self.assertContains(response, 'SEM-CADASTRO-001')
        self.assertContains(response, 'Local divergente')
        self.assertContains(response, 'Desconhecidos')

    def test_campanha_inventario_fisico_atualiza_leitura_repetida(self):
        equipamento = Equipamento.objects.create(id_patrimonio='KEY-ION-001', tipo='teclado', site='ION', setor='TI')
        campanha = CampanhaInventarioFisico.objects.create(titulo='Inventario repetido', site='ION', setor='TI')
        self.client.force_login(self.user)
        url = reverse('detalhe_campanha_inventario_fisico', args=[campanha.pk])

        self.client.post(url, data={'action': 'scan', 'codigo': equipamento.id_patrimonio, 'observacao': 'Primeira'})
        self.client.post(url, data={'action': 'scan', 'codigo': equipamento.id_patrimonio, 'observacao': 'Segunda'})

        self.assertEqual(LeituraInventarioFisico.objects.filter(campanha=campanha).count(), 1)
        leitura = LeituraInventarioFisico.objects.get(campanha=campanha)
        self.assertEqual(leitura.observacao, 'Segunda')

    @override_settings(ITAM_QR_BASE_URL='https://itam.example.com')
    def test_regenerar_qrcodes_atualiza_link_publico_antigo(self):
        equipamento = Equipamento.objects.create(
            id_patrimonio='PAT-QR-002',
            tipo='monitor',
            marca='Cisco',
            modelo='9300',
        )
        nome_original = equipamento.qr_code.name

        saida = StringIO()
        with override_settings(ITAM_QR_BASE_URL='https://itam-novo.example.com'):
            call_command('regenerar_qrcodes', patrimonio='PAT-QR-002', stdout=saida)

            equipamento.refresh_from_db()
            self.assertIn('1 de 1 QR Code(s) regenerado(s).', saida.getvalue())
            self.assertNotEqual(equipamento.qr_code.name, nome_original)
            self.assertEqual(equipamento.qr_code_payload, 'https://itam-novo.example.com/q/PAT-QR-002/')
            self.assertTrue(equipamento.qrcode_atualizado)

    def test_criar_agente_monitoramento_command_imprime_token(self):
        saida = StringIO()
        Equipamento.objects.create(id_patrimonio='PAT-CMD-001', tipo='notebook_padrao')

        call_command('criar_agente_monitoramento', 'Agente teste', '--host', 'NOTE-01', '--patrimonio', 'PAT-CMD-001', stdout=saida)

        agente = AgenteMonitoramento.objects.get(nome='Agente teste')
        self.assertEqual(agente.host_name, 'NOTE-01')
        self.assertEqual(agente.equipamento_vinculado.id_patrimonio, 'PAT-CMD-001')
        self.assertTrue(agente.ativo)
        output = saida.getvalue()
        token_emitido = output.split('Token do agente:', 1)[1].strip().splitlines()[0]
        self.assertEqual(agente.token_hash, AgenteMonitoramento.digest_token(token_emitido))
        self.assertNotIn(agente.token_hash, output)

    def test_telemetria_ingestao_atualiza_equipamento_por_header_do_agente(self):
        equipamento = Equipamento.objects.create(
            id_patrimonio='PAT-MON-001',
            tipo='notebook_padrao',
            marca='Dell',
            modelo='Latitude',
            service_tag='ST-MON-001',
            status=StatusEquipamento.EM_USO,
            condicao=CondicaoEquipamento.BOM,
        )
        agente = AgenteMonitoramento.objects.create(nome='Agente endpoint', equipamento_vinculado=equipamento)

        payload = {
            'host_name': 'NOTE-MON-001',
            'metadata': {
                'agent_name': 'itam-windows-agent',
                'agent_version': '2026.1',
            },
            'devices': [
                {
                    'id_patrimonio': 'PAT-MON-001',
                    'service_tag': 'ST-MON-001',
                    'event_type': 'heartbeat',
                    'severity': 'info',
                    'battery_level': 88,
                    'disk_free_percent': 42,
                    'message': 'Heartbeat de teste.',
                }
            ],
        }

        response = self._post_telemetria_assinada(agente, payload)

        self.assertEqual(response.status_code, 200)
        equipamento.refresh_from_db()
        agente.refresh_from_db()
        self.assertTrue(equipamento.monitoramento_ativo)
        self.assertEqual(equipamento.last_telemetria_agente, agente)
        self.assertIsNotNone(equipamento.last_seen_at)
        self.assertEqual(agente.host_name, 'NOTE-MON-001')
        self.assertEqual(agente.versao_agente, '2026.1')
        self.assertEqual(agente.metadata['agent_name'], 'itam-windows-agent')
        self.assertEqual(TelemetriaEvento.objects.filter(equipamento=equipamento, agente=agente).count(), 1)

    def test_token_do_agente_nao_pode_ser_recuperado_do_banco(self):
        equipamento = Equipamento.objects.create(id_patrimonio='PAT-SEC-HASH', tipo='notebook_padrao')
        agente = AgenteMonitoramento.objects.create(nome='Agente hash', equipamento_vinculado=equipamento)
        token_emitido = agente.token_emitido

        persistido = AgenteMonitoramento.objects.get(pk=agente.pk)

        self.assertTrue(token_emitido)
        self.assertEqual(persistido.token_emitido, '')
        self.assertEqual(persistido.token_hash, AgenteMonitoramento.digest_token(token_emitido))
        self.assertEqual(persistido.token_hint, token_emitido[-8:])

    def test_telemetria_recusa_requisicao_sem_assinatura(self):
        equipamento = Equipamento.objects.create(id_patrimonio='PAT-SEC-SIGN', tipo='notebook_padrao')
        agente = AgenteMonitoramento.objects.create(nome='Agente assinatura', equipamento_vinculado=equipamento)
        payload = {'devices': [{'id_patrimonio': equipamento.id_patrimonio, 'event_type': 'heartbeat'}]}

        response = self.client.post(
            reverse('api_telemetria_ingestao'),
            data=json.dumps(payload),
            content_type='application/json',
            HTTP_X_ITAM_AGENT_TOKEN=agente.token_emitido,
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(TelemetriaEvento.objects.count(), 0)

    def test_telemetria_recusa_assinatura_invalida_e_repeticao(self):
        equipamento = Equipamento.objects.create(id_patrimonio='PAT-SEC-REPLAY', tipo='notebook_padrao')
        agente = AgenteMonitoramento.objects.create(nome='Agente replay', equipamento_vinculado=equipamento)
        payload = {'devices': [{'id_patrimonio': equipamento.id_patrimonio, 'event_type': 'heartbeat'}]}
        timestamp = int(timezone.now().timestamp())

        invalid = self._post_telemetria_assinada(agente, payload, timestamp=timestamp, signature='0' * 64)
        accepted = self._post_telemetria_assinada(agente, payload, timestamp=timestamp)
        repeated = self._post_telemetria_assinada(agente, payload, timestamp=timestamp)

        self.assertEqual(invalid.status_code, 403)
        self.assertEqual(accepted.status_code, 200)
        self.assertTrue(accepted.json()['signed_request'])
        self.assertEqual(repeated.status_code, 403)
        self.assertEqual(TelemetriaEvento.objects.count(), 1)

    def test_agente_legado_migra_automaticamente_para_assinatura(self):
        equipamento = Equipamento.objects.create(id_patrimonio='PAT-SEC-LEGACY', tipo='notebook_padrao')
        agente = AgenteMonitoramento.objects.create(
            nome='Agente legado',
            equipamento_vinculado=equipamento,
            signature_required=False,
        )
        payload = {'devices': [{'id_patrimonio': equipamento.id_patrimonio, 'event_type': 'heartbeat'}]}
        raw_body = json.dumps(payload)

        legacy = self.client.post(
            reverse('api_telemetria_ingestao'),
            data=raw_body,
            content_type='application/json',
            HTTP_X_ITAM_AGENT_TOKEN=agente.token_emitido,
        )
        signed = self._post_telemetria_assinada(agente, payload)
        agente.refresh_from_db()
        downgraded = self.client.post(
            reverse('api_telemetria_ingestao'),
            data=raw_body,
            content_type='application/json',
            HTTP_X_ITAM_AGENT_TOKEN=agente.token_emitido,
        )

        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(signed.status_code, 200)
        self.assertTrue(agente.signature_required)
        self.assertIsNotNone(agente.last_signed_at)
        self.assertEqual(downgraded.status_code, 403)

    def test_telemetria_recusa_token_sem_patrimonio_vinculado(self):
        agente = AgenteMonitoramento.objects.create(nome='Agente sem vinculo')
        equipamento = Equipamento.objects.create(id_patrimonio='PAT-SEC-001', tipo='notebook_padrao')
        payload = {'devices': [{'id_patrimonio': equipamento.id_patrimonio, 'event_type': 'heartbeat'}]}

        response = self._post_telemetria_assinada(agente, payload)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(TelemetriaEvento.objects.count(), 0)

    def test_telemetria_recusa_patrimonio_diferente_do_token(self):
        permitido = Equipamento.objects.create(id_patrimonio='PAT-SEC-OK', tipo='notebook_padrao')
        proibido = Equipamento.objects.create(id_patrimonio='PAT-SEC-BAD', tipo='notebook_padrao')
        agente = AgenteMonitoramento.objects.create(nome='Agente seguro', equipamento_vinculado=permitido)
        payload = {'devices': [{'id_patrimonio': proibido.id_patrimonio, 'event_type': 'heartbeat'}]}

        response = self._post_telemetria_assinada(agente, payload)

        self.assertEqual(response.status_code, 403)
        permitido.refresh_from_db()
        proibido.refresh_from_db()
        self.assertFalse(permitido.monitoramento_ativo)
        self.assertFalse(proibido.monitoramento_ativo)
        self.assertEqual(TelemetriaEvento.objects.count(), 0)

    def test_telemetria_usa_patrimonio_vinculado_quando_payload_nao_tem_identificador(self):
        equipamento = Equipamento.objects.create(id_patrimonio='PAT-SEC-FALLBACK', tipo='notebook_padrao')
        agente = AgenteMonitoramento.objects.create(nome='Agente fallback', equipamento_vinculado=equipamento)
        payload = {'host_name': 'NOTE-FALLBACK', 'devices': [{'event_type': 'heartbeat'}]}

        response = self._post_telemetria_assinada(agente, payload)

        self.assertEqual(response.status_code, 200)
        equipamento.refresh_from_db()
        self.assertTrue(equipamento.monitoramento_ativo)
        self.assertEqual(equipamento.last_telemetria_agente, agente)

    @override_settings(ITAM_WINDOWS_AGENT_EXPECTED_VERSION='2026.2')
    def test_telemetria_informa_atualizacao_pendente_do_agente(self):
        equipamento = Equipamento.objects.create(id_patrimonio='PAT-SEC-VERSION', tipo='notebook_padrao')
        agente = AgenteMonitoramento.objects.create(nome='Agente versao', equipamento_vinculado=equipamento)
        payload = {
            'metadata': {'agent_name': 'itam-windows-agent', 'agent_version': '2026.1'},
            'devices': [{'id_patrimonio': equipamento.id_patrimonio, 'event_type': 'heartbeat'}],
        }

        response = self._post_telemetria_assinada(agente, payload)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['update_pending'])
        agente.refresh_from_db()
        self.assertEqual(agente.versao_agente, '2026.1')
        self.assertTrue(agente.atualizacao_pendente)

    def test_rotacionar_e_revogar_token_do_agente(self):
        equipamento = Equipamento.objects.create(id_patrimonio='PAT-SEC-ROTATE', tipo='notebook_padrao')
        agente = AgenteMonitoramento.objects.create(nome='Agente rotacao', equipamento_vinculado=equipamento)
        token_antigo = agente.token_emitido

        novo_token = agente.rotacionar_token()
        agente.refresh_from_db()

        self.assertNotEqual(novo_token, token_antigo)
        self.assertEqual(agente.token_emitido, novo_token)
        self.assertEqual(agente.token_hash, AgenteMonitoramento.digest_token(novo_token))
        self.assertTrue(agente.ativo)
        self.assertIsNotNone(agente.token_rotated_at)

        agente.revogar_token()
        agente.refresh_from_db()
        self.assertFalse(agente.ativo)
        self.assertIsNotNone(agente.token_revoked_at)

    @patch('equipamentos.telemetria.notificar_time_operacional')
    def test_monitoramento_marca_offline_sem_agente_associado(self, notificar):
        equipamento = Equipamento.objects.create(
            id_patrimonio='PAT-MON-SEM-AGENTE',
            tipo='notebook_padrao',
            status=StatusEquipamento.EM_USO,
            condicao=CondicaoEquipamento.BOM,
            monitoramento_ativo=True,
            monitoramento_status='online',
            last_seen_at=timezone.now() - timedelta(minutes=30),
        )

        atualizados = marcar_equipamentos_sem_sinal()
        equipamento.refresh_from_db()

        self.assertEqual(atualizados, 1)
        self.assertEqual(equipamento.monitoramento_status, 'offline')
        evento = TelemetriaEvento.objects.get(equipamento=equipamento, tipo='desconectado')
        self.assertIsNone(evento.agente)
        notificar.assert_called_once()

    @patch('equipamentos.telemetria.notificar_time_operacional')
    def test_alerta_telemetria_respeita_intervalo_de_notificacao(self, notificar):
        equipamento = Equipamento.objects.create(
            id_patrimonio='PAT-MON-ALERTA',
            tipo='notebook_padrao',
            status=StatusEquipamento.EM_USO,
            condicao=CondicaoEquipamento.BOM,
        )
        agente = AgenteMonitoramento.objects.create(nome='Agente de alerta', equipamento_vinculado=equipamento)
        payload = {
            'host_name': 'NOTE-ALERTA',
            'devices': [
                {
                    'id_patrimonio': equipamento.id_patrimonio,
                    'event_type': 'erro_driver',
                    'message': 'Falha de driver.',
                }
            ],
        }

        for _ in range(2):
            response = self._post_telemetria_assinada(agente, payload)
            self.assertEqual(response.status_code, 200)

        self.assertEqual(TelemetriaEvento.objects.filter(equipamento=equipamento, tipo='erro_driver').count(), 2)
        notificar.assert_called_once()


class EndpointInventoryTests(TestCase):
    def setUp(self):
        self.user = Usuario.objects.create_superuser(
            matricula='endpoint-admin',
            password='test12345',
            first_name='Admin',
            last_name='Endpoint',
        )
        self.equipment = Equipamento.objects.create(
            id_patrimonio='ENDPOINT-001',
            tipo='notebook_padrao',
            status=StatusEquipamento.EM_USO,
        )
        self.agent = AgenteMonitoramento.objects.create(
            nome='Agente endpoint seguro',
            equipamento_vinculado=self.equipment,
        )
        self.token = self.agent.token_emitido

    def _post(self, inventory, timestamp=None):
        payload = {
            'host_name': 'NOTE-ENDPOINT-001',
            'metadata': {'agent_name': 'itam-windows-agent', 'agent_version': '2026.3'},
            'devices': [
                {
                    'id_patrimonio': self.equipment.id_patrimonio,
                    'event_type': 'heartbeat',
                    'endpoint_inventory': inventory,
                }
            ],
        }
        raw_body = json.dumps(payload).encode('utf-8')
        timestamp = timestamp or max(int(timezone.now().timestamp()), self.agent.last_request_timestamp + 1)
        signature = hmac.new(
            self.token.encode('utf-8'),
            str(timestamp).encode('ascii') + b'\n' + raw_body,
            hashlib.sha256,
        ).hexdigest()
        response = self.client.post(
            reverse('api_telemetria_ingestao'),
            data=raw_body,
            content_type='application/json',
            HTTP_X_ITAM_AGENT_TOKEN=self.token,
            HTTP_X_ITAM_AGENT_TIMESTAMP=str(timestamp),
            HTTP_X_ITAM_AGENT_SIGNATURE=f'sha256={signature}',
        )
        if response.status_code == 200:
            self.agent.last_request_timestamp = timestamp
        return response

    def _inventory(self, *, software=None, collected_at=None):
        return {
            'schema_version': 1,
            'collected_at': (collected_at or timezone.now()).isoformat(),
            'operating_system': {
                'caption': 'Microsoft Windows 11 Enterprise',
                'version': '10.0.26100',
                'build': '26100',
                'architecture': '64 bits',
                'last_boot_at': timezone.now().isoformat(),
            },
            'windows_updates': {'status': 'ok', 'pending_count': 0, 'reboot_required': False},
            'bitlocker': {'status': 'protected', 'encryption_percentage': 100},
            'antivirus': {
                'status': 'protected',
                'products': [{'name': 'Microsoft Defender Antivirus', 'enabled': True, 'up_to_date': True}],
            },
            'software': software
            if software is not None
            else [{'name': 'Google Chrome', 'version': '140.0', 'publisher': 'Google LLC', 'source': 'registry-64'}],
            'collectors': {
                'software': {'status': 'ok'},
                'windows_updates': {'status': 'ok'},
                'bitlocker': {'status': 'ok'},
                'antivirus': {'status': 'ok'},
            },
        }

    def test_ingestao_salva_postura_e_catalogo_sem_duplicar_lista_no_heartbeat(self):
        response = self._post(self._inventory())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['inventarios_endpoint'], 1)
        posture = PosturaEndpoint.objects.get(equipamento=self.equipment)
        self.assertEqual(posture.os_build, '26100')
        self.assertEqual(posture.antivirus_status, 'protegido')
        self.assertEqual(posture.bitlocker_status, 'protegido')
        software = self.equipment.softwares_instalados.get()
        self.assertEqual(software.nome, 'Google Chrome')
        self.assertTrue(software.presente)
        event_payload = TelemetriaEvento.objects.get(equipamento=self.equipment).payload
        self.assertNotIn('software', event_payload['endpoint_inventory'])
        self.assertEqual(event_payload['endpoint_inventory']['software_count'], 1)
        self.assertEqual(EventoSoftwareEndpoint.objects.count(), 0)

    def test_segunda_coleta_registra_atualizacao_e_remocao(self):
        first = timezone.now() - timedelta(minutes=5)
        self.assertEqual(self._post(self._inventory(collected_at=first)).status_code, 200)
        second_software = [
            {'name': 'Google Chrome', 'version': '141.0', 'publisher': 'Google LLC', 'source': 'registry-64'},
            {'name': '7-Zip', 'version': '25.0', 'publisher': 'Igor Pavlov', 'source': 'registry-64'},
        ]

        response = self._post(
            self._inventory(software=second_software, collected_at=timezone.now()),
            timestamp=self.agent.last_request_timestamp + 1,
        )

        self.assertEqual(response.status_code, 200)
        chrome_event = EventoSoftwareEndpoint.objects.get(tipo=TipoEventoSoftware.ATUALIZADO)
        self.assertEqual(chrome_event.versao_anterior, '140.0')
        self.assertEqual(chrome_event.versao_atual, '141.0')
        self.assertTrue(EventoSoftwareEndpoint.objects.filter(tipo=TipoEventoSoftware.INSTALADO, nome='7-Zip').exists())
        self.assertFalse(self.equipment.softwares_instalados.get(versao='140.0').presente)

    def test_politica_proibida_gera_achado_com_motivo_e_acao(self):
        PoliticaSoftware.objects.create(
            titulo='Bloquear software remoto não autorizado',
            classificacao=ClassificacaoPoliticaSoftware.PROIBIDO,
            campo='nome',
            modo='contem',
            valor='AnyDesk',
            severidade='critical',
            acao_recomendada='Validar autorização e remover o software.',
        )
        inventory = self._inventory(
            software=[{'name': 'AnyDesk', 'version': '9.0', 'publisher': 'AnyDesk Software', 'source': 'registry-64'}]
        )

        response = self._post(inventory)

        self.assertEqual(response.status_code, 200)
        finding = AchadoConformidadeEndpoint.objects.get(equipamento=self.equipment, categoria='software')
        self.assertTrue(finding.ativo)
        self.assertEqual(finding.severidade, 'critical')
        self.assertIn('AnyDesk', finding.titulo)
        self.assertIn('remover', finding.acao_recomendada)

    def test_central_e_detalhe_explicam_estado_do_endpoint(self):
        self.assertEqual(self._post(self._inventory()).status_code, 200)
        self.client.force_login(self.user)

        central = self.client.get(reverse('central_seguranca_endpoints'))
        detail = self.client.get(reverse('detalhe_endpoint', args=[self.equipment.id_patrimonio]))
        policies = self.client.get(reverse('politicas_seguranca_endpoints'))

        self.assertEqual(central.status_code, 200)
        self.assertContains(central, 'Segurança dos endpoints')
        self.assertContains(central, self.equipment.id_patrimonio)
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, 'Microsoft Windows 11 Enterprise')
        self.assertContains(detail, 'Google Chrome')
        self.assertContains(detail, 'O que o agente conseguiu verificar')
        self.assertEqual(policies.status_code, 200)
        self.assertContains(policies, 'Quando o sistema deve alertar')

    def test_central_pagina_parque_grande_em_cinquenta_equipamentos(self):
        Equipamento.objects.bulk_create(
            [
                Equipamento(id_patrimonio=f'ENDPOINT-PAGE-{index:03d}', tipo='desktop_padrao')
                for index in range(60)
            ]
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse('central_seguranca_endpoints'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['rows']), 50)
        self.assertEqual(response.context['page'].paginator.count, 61)
        self.assertEqual(response.context['page'].paginator.num_pages, 2)


class SoftwareLicenseManagementTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.media_dir)
        self.media_override.enable()
        self.admin = Usuario.objects.create_superuser(
            matricula='license-admin',
            password='test12345',
            first_name='Admin',
            last_name='Licencas',
        )
        self.user = Usuario.objects.create_user(
            matricula='license-user',
            password='test12345',
            first_name='Usuario',
            last_name='Licenciado',
            email='license-user@example.com',
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.media_dir, ignore_errors=True)

    def _product(self, **overrides):
        data = {
            'nome': 'Microsoft 365 Apps',
            'fabricante': 'Microsoft',
            'metrica': MetricaLicencaSoftware.DISPOSITIVO,
            'campo': 'nome',
            'modo': 'contem',
            'valor_correspondencia': 'Microsoft 365 Apps',
            'aviso_renovacao_dias': 60,
            'percentual_alerta_ociosidade': 50,
            'criado_por': self.admin,
            'atualizado_por': self.admin,
        }
        data.update(overrides)
        return ProdutoLicencaSoftware.objects.create(**data)

    def _software(self, equipment, *, fingerprint, version='1.0'):
        now = timezone.now()
        return equipment.softwares_instalados.create(
            nome='Microsoft 365 Apps for enterprise',
            nome_normalizado='microsoft 365 apps for enterprise',
            versao=version,
            fornecedor='Microsoft Corporation',
            origem='registry-64',
            fingerprint=fingerprint,
            presente=True,
            visto_primeiro_em=now,
            visto_ultimo_em=now,
        )

    def _installed_software(self, equipment, *, name, vendor='', fingerprint='f' * 64, version='1.0'):
        now = timezone.now()
        return equipment.softwares_instalados.create(
            nome=name,
            nome_normalizado=name.casefold(),
            versao=version,
            fornecedor=vendor,
            origem='registry-64',
            fingerprint=fingerprint,
            presente=True,
            visto_primeiro_em=now,
            visto_ultimo_em=now,
        )

    def test_reconciliacao_por_dispositivo_elimina_duplicidade_e_expoe_deficit(self):
        product = self._product()
        DireitoLicencaSoftware.objects.create(
            produto=product,
            identificador='CONTRATO-001',
            quantidade=1,
            tipo_contrato='perpetua',
        )
        equipment_one = Equipamento.objects.create(id_patrimonio='LIC-001', tipo='notebook_padrao')
        equipment_two = Equipamento.objects.create(id_patrimonio='LIC-002', tipo='desktop_padrao')
        self._software(equipment_one, fingerprint='a' * 64, version='1.0')
        self._software(equipment_one, fingerprint='b' * 64, version='2.0')
        self._software(equipment_two, fingerprint='c' * 64)

        summary = sincronizar_achados_licenca(product, notify=False)

        self.assertEqual(summary['adquiridas'], 1)
        self.assertEqual(summary['consumo'], 2)
        self.assertEqual(summary['deficit'], 1)
        finding = AchadoLicencaSoftware.objects.get(produto=product, chave='deficit')
        self.assertEqual(finding.severidade, 'critical')
        self.assertIn('1 uso(s) sem cobertura', finding.titulo)
        self.assertIn('1 licença(s) válida(s)', finding.motivo)

    def test_licenca_por_usuario_conta_o_mesmo_responsavel_uma_vez(self):
        product = self._product(nome='Aplicativo por usuário', metrica=MetricaLicencaSoftware.USUARIO)
        DireitoLicencaSoftware.objects.create(
            produto=product,
            identificador='USER-001',
            quantidade=1,
            tipo_contrato='perpetua',
        )
        for index in range(2):
            equipment = Equipamento.objects.create(
                id_patrimonio=f'LIC-USR-{index}',
                tipo='notebook_padrao',
                responsavel=self.user,
            )
            self._software(equipment, fingerprint=str(index + 1) * 64)

        summary = avaliar_produto_licenca(product)

        self.assertEqual(summary['consumo'], 1)
        self.assertEqual(summary['disponiveis'], 0)

    def test_atribuicao_manual_entra_no_consumo_sem_duplicar_instalacao(self):
        product = self._product(nome='SaaS por usuário', metrica=MetricaLicencaSoftware.USUARIO)
        DireitoLicencaSoftware.objects.create(
            produto=product,
            identificador='SAAS-001',
            quantidade=2,
            tipo_contrato='perpetua',
        )
        equipment = Equipamento.objects.create(
            id_patrimonio='LIC-SAAS-001',
            tipo='notebook_padrao',
            responsavel=self.user,
        )
        self._software(equipment, fingerprint='d' * 64)
        AtribuicaoLicencaSoftware.objects.create(produto=product, usuario=self.user, criado_por=self.admin)

        summary = avaliar_produto_licenca(product)

        self.assertEqual(summary['consumo'], 1)
        self.assertEqual(summary['disponiveis'], 1)

    def test_vencimento_proximo_gera_alerta_com_data_e_acao(self):
        product = self._product(aviso_renovacao_dias=30)
        expiry = timezone.localdate() + timedelta(days=10)
        DireitoLicencaSoftware.objects.create(
            produto=product,
            identificador='RENOVA-001',
            quantidade=5,
            tipo_contrato='assinatura',
            expira_em=expiry,
        )

        summary = sincronizar_achados_licenca(product, notify=False)

        renewal = next(item for item in summary['findings'] if item['key'] == 'renewal')
        self.assertIn('10 dia(s)', renewal['title'])
        self.assertIn(expiry.strftime('%d/%m/%Y'), renewal['reason'])
        self.assertIn('fornecedor', renewal['action'])

    def test_direito_vencido_nao_entra_na_cobertura_e_exige_decisao(self):
        product = self._product()
        DireitoLicencaSoftware.objects.create(
            produto=product,
            identificador='VENCIDO-001',
            quantidade=4,
            tipo_contrato='assinatura',
            expira_em=timezone.localdate() - timedelta(days=1),
        )

        summary = sincronizar_achados_licenca(product, notify=False)

        self.assertEqual(summary['adquiridas'], 0)
        expired = AchadoLicencaSoftware.objects.get(produto=product, chave='expired')
        self.assertIn('4 licença(s)', expired.motivo)
        self.assertIn('encerre', expired.acao_recomendada)

    def test_documento_e_evento_de_licenca_sao_imutaveis(self):
        product = self._product()
        entitlement = DireitoLicencaSoftware.objects.create(
            produto=product,
            identificador='DOC-001',
            quantidade=1,
            tipo_contrato='perpetua',
        )
        content = b'contrato comprovado'
        document = DocumentoLicencaSoftware.objects.create(
            direito=entitlement,
            tipo=TipoDocumentoLicencaSoftware.CONTRATO,
            arquivo=SimpleUploadedFile('contrato.pdf', content, content_type='application/pdf'),
            nome_original='contrato.pdf',
            hash_sha256=hashlib.sha256(content).hexdigest(),
            tamanho_bytes=len(content),
        )
        event = EventoLicencaSoftware.objects.create(
            produto=product,
            tipo='documento_anexado',
            descricao='Contrato anexado.',
        )

        document.descricao = 'tentativa de alteração'
        event.descricao = 'tentativa de alteração'

        with self.assertRaises(ValidationError):
            document.save()
        with self.assertRaises(ValidationError):
            event.save()
        with self.assertRaises(ValidationError):
            document.delete()
        with self.assertRaises(ValidationError):
            event.delete()

    def test_download_de_contrato_exige_autenticacao(self):
        product = self._product()
        entitlement = DireitoLicencaSoftware.objects.create(
            produto=product,
            identificador='DOWNLOAD-001',
            quantidade=1,
            tipo_contrato='perpetua',
        )
        content = b'conteudo contratual reservado'
        document = DocumentoLicencaSoftware.objects.create(
            direito=entitlement,
            tipo=TipoDocumentoLicencaSoftware.CONTRATO,
            arquivo=SimpleUploadedFile('reservado.pdf', content, content_type='application/pdf'),
            nome_original='reservado.pdf',
            hash_sha256=hashlib.sha256(content).hexdigest(),
            tamanho_bytes=len(content),
            content_type='application/pdf',
        )
        url = reverse('baixar_documento_licenca', args=[document.pk])

        anonymous = self.client.get(url)
        self.client.force_login(self.admin)
        authenticated = self.client.get(url)

        self.assertEqual(anonymous.status_code, 302)
        self.assertEqual(authenticated.status_code, 200)
        self.assertEqual(b''.join(authenticated.streaming_content), content)
        self.assertIn('attachment;', authenticated.headers['Content-Disposition'])

    def test_central_vazia_nao_cria_dados_ficticios(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse('central_licencas_software'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Nenhum produto licenciado cadastrado')
        self.assertEqual(ProdutoLicencaSoftware.objects.count(), 0)
        self.assertEqual(DireitoLicencaSoftware.objects.count(), 0)

    def test_admin_cria_produto_e_historico_pela_interface(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse('criar_produto_licenca'),
            {
                'nome': 'Adobe Acrobat Pro',
                'fabricante': 'Adobe',
                'metrica': 'usuario',
                'campo': 'nome',
                'modo': 'contem',
                'valor_correspondencia': 'Adobe Acrobat',
                'aviso_renovacao_dias': 45,
                'percentual_alerta_ociosidade': 40,
                'observacoes': '',
                'ativo': 'on',
            },
        )

        product = ProdutoLicencaSoftware.objects.get()
        self.assertRedirects(response, reverse('detalhe_produto_licenca', args=[product.pk]))
        event = EventoLicencaSoftware.objects.get(produto=product)
        self.assertEqual(event.tipo, 'produto_criado')
        self.assertEqual(event.realizado_por, self.admin)
        self.assertEqual(len(event.hash_registro), 64)

    def test_usuario_comum_nao_altera_catalogo(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse('criar_produto_licenca'), {'nome': 'Não autorizado'})

        self.assertRedirects(response, reverse('dashboard'))
        self.assertEqual(ProdutoLicencaSoftware.objects.count(), 0)

    def test_produto_inativo_fica_consultavel_e_resolve_alertas(self):
        product = self._product()
        equipment = Equipamento.objects.create(id_patrimonio='LIC-INATIVO', tipo='notebook_padrao')
        self._software(equipment, fingerprint='e' * 64)
        sincronizar_achados_licenca(product, notify=False)
        self.assertTrue(AchadoLicencaSoftware.objects.get(produto=product, chave='deficit').ativo)
        product.ativo = False
        product.save(update_fields=['ativo', 'updated_at'])

        summary = sincronizar_achados_licenca(product, notify=False)
        self.client.force_login(self.admin)
        response = self.client.get(reverse('central_licencas_software'), {'status': 'inactive'})

        self.assertEqual(summary['status']['key'], 'inactive')
        self.assertFalse(AchadoLicencaSoftware.objects.get(produto=product, chave='deficit').ativo)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, product.nome)

    def test_classificacao_automatica_separa_licenca_risco_e_componente(self):
        equipment = Equipamento.objects.create(id_patrimonio='LIC-CLASS-001', tipo='notebook_padrao')
        anydesk = self._installed_software(
            equipment,
            name='AnyDesk Client',
            vendor='Anydesk Software GmbH',
            fingerprint='1' * 64,
        )
        steam = self._installed_software(equipment, name='Steam', vendor='Valve Corporation', fingerprint='2' * 64)
        runtime = self._installed_software(
            equipment,
            name='Microsoft Windows Desktop Runtime - 9.0.18 (x64)',
            vendor='Microsoft Corporation',
            fingerprint='3' * 64,
        )
        libreoffice = self._installed_software(
            equipment,
            name='LibreOffice 25.8.1.1',
            vendor='The Document Foundation',
            fingerprint='7' * 64,
        )
        docker = self._installed_software(
            equipment,
            name='Docker Desktop',
            vendor='Docker Inc.',
            fingerprint='8' * 64,
        )

        self.assertEqual(classificar_software_licenciamento(anydesk)['key'], 'license_candidate')
        self.assertEqual(classificar_software_licenciamento(steam)['key'], 'compliance_risk')
        self.assertEqual(classificar_software_licenciamento(runtime)['key'], 'technical_component')
        self.assertEqual(classificar_software_licenciamento(libreoffice)['key'], 'free_or_open')
        self.assertEqual(classificar_software_licenciamento(docker)['key'], 'license_candidate')

    def test_endpoint_exibe_leitura_de_licenciamento_do_inventario_real(self):
        self.client.force_login(self.admin)
        equipment = Equipamento.objects.create(id_patrimonio='LIC-ENDPOINT-001', tipo='notebook_padrao')
        self._installed_software(
            equipment,
            name='AnyDesk Client',
            vendor='Anydesk Software GmbH',
            fingerprint='4' * 64,
        )
        self._installed_software(equipment, name='Steam', vendor='Valve Corporation', fingerprint='5' * 64)

        response = self.client.get(reverse('detalhe_endpoint', args=[equipment.id_patrimonio]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Candidato a licenca')
        self.assertContains(response, 'Risco de conformidade')
        self.assertContains(response, 'Controlar licenca')
        self.assertEqual(response.context['license_inventory_counters']['license_candidate'], 1)
        self.assertEqual(response.context['license_inventory_counters']['compliance_risk'], 1)

    def test_admin_cria_produto_licenciado_a_partir_de_software_detectado(self):
        self.client.force_login(self.admin)
        equipment = Equipamento.objects.create(id_patrimonio='LIC-AUTO-001', tipo='notebook_padrao')
        software = self._installed_software(
            equipment,
            name='AnyDesk Client',
            vendor='Anydesk Software GmbH',
            fingerprint='6' * 64,
            version='9.0.5',
        )

        response = self.client.post(reverse('criar_produto_licenca_por_software', args=[software.pk]))

        product = ProdutoLicencaSoftware.objects.get(nome='AnyDesk Client')
        self.assertRedirects(response, reverse('detalhe_produto_licenca', args=[product.pk]))
        self.assertEqual(product.fabricante, 'Anydesk Software GmbH')
        self.assertEqual(product.valor_correspondencia, 'AnyDesk Client')
        self.assertEqual(product.criado_por, self.admin)
        event = EventoLicencaSoftware.objects.get(produto=product)
        self.assertEqual(event.tipo, 'produto_criado')
        self.assertEqual(event.detalhes['software_id'], software.pk)


class EquipmentTelemetryHealthTests(TestCase):
    def setUp(self):
        self.user = Usuario.objects.create_superuser(
            matricula='telemetry-admin',
            password='test12345',
            first_name='Admin',
            last_name='Telemetry',
        )
        self.agent = AgenteMonitoramento.objects.create(
            nome='Agente Windows teste',
            host_name='NOTE-HEALTH-01',
            metadata={'manufacturer': 'Dell', 'model': 'Latitude'},
        )

    def _equipment(self, **overrides):
        values = {
            'id_patrimonio': 'HEALTH-001',
            'tipo': 'notebook_padrao',
            'monitoramento_ativo': True,
            'monitoramento_status': StatusMonitoramento.ONLINE,
            'last_seen_at': timezone.now(),
            'last_telemetria_agente': self.agent,
            'last_telemetria_payload': {
                'cpu_load_percent': 24,
                'memory_total_mb': 16384,
                'memory_free_mb': 8192,
                'disk_free_percent': 42,
                'disks': [{'name': 'C:', 'free_gb': 107.5, 'size_gb': 256, 'free_percent': 42}],
                'battery_level': 88,
                'os_caption': 'Windows 11 Enterprise',
                'logged_user': 'CORP\\usuario',
                'last_boot_at': '2026-08-17T08:00:00-03:00',
                'severity': 'info',
            },
        }
        values.update(overrides)
        return Equipamento.objects.create(**values)

    def test_diagnostico_saudavel_quando_indicadores_estao_dentro_dos_limites(self):
        equipment = self._equipment()

        diagnostic = build_telemetry_health(equipment)

        self.assertEqual(diagnostic['status'], 'healthy')
        self.assertEqual(diagnostic['connection_label'], 'Online')
        self.assertTrue(all(metric['status'] == 'healthy' for metric in diagnostic['metrics']))

    def test_diagnostico_aponta_memoria_livre_baixa(self):
        equipment = self._equipment(
            id_patrimonio='HEALTH-002',
            last_telemetria_payload={
                'cpu_load_percent': 20,
                'memory_total_mb': 16384,
                'memory_free_mb': 1024,
                'disk_free_percent': 40,
                'battery_level': 80,
            },
        )

        diagnostic = build_telemetry_health(equipment)
        memory = next(metric for metric in diagnostic['metrics'] if metric['key'] == 'memory')

        self.assertEqual(diagnostic['status'], 'warning')
        self.assertEqual(memory['status'], 'warning')
        self.assertIn('6% livre', memory['value'])

    @override_settings(ITAM_HEARTBEAT_STALE_MINUTES=10)
    def test_diagnostico_critico_quando_heartbeat_esta_atrasado(self):
        equipment = self._equipment(
            id_patrimonio='HEALTH-003',
            last_seen_at=timezone.now() - timedelta(minutes=11),
        )

        diagnostic = build_telemetry_health(equipment)

        self.assertEqual(diagnostic['status'], 'critical')
        self.assertEqual(diagnostic['connection_label'], 'Sem sinal')

    def test_detalhe_exibe_metricas_e_historico_do_agente(self):
        equipment = self._equipment(id_patrimonio='HEALTH-004')
        TelemetriaEvento.objects.create(
            equipamento=equipment,
            agente=self.agent,
            tipo='heartbeat',
            severidade='info',
            mensagem='Heartbeat de validacao.',
            payload=equipment.last_telemetria_payload,
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse('detalhe_equipamento', args=[equipment.id_patrimonio]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Diagnóstico do agente Windows')
        self.assertContains(response, '24%')
        self.assertContains(response, '8.0 GB livres de 16.0 GB')
        self.assertContains(response, 'Windows 11 Enterprise')
        self.assertContains(response, 'Heartbeat de validacao.')


class EquipmentLifecycleTests(TestCase):
    def setUp(self):
        self.user = Usuario.objects.create_superuser(
            matricula='lifecycle-admin',
            password='test12345',
            first_name='Admin',
            last_name='Lifecycle',
        )

    def test_calcula_substituicao_e_custo_acumulado(self):
        equipment = Equipamento.objects.create(
            id_patrimonio='LIFE-001',
            tipo='notebook_padrao',
            data_aquisicao=date(2024, 2, 29),
            vida_util_estimada_meses=12,
        )
        MovimentacaoEquipamento.objects.create(
            equipamento=equipment,
            tipo='manutencao',
            descricao='Troca de bateria',
            custo_manutencao=Decimal('250.00'),
        )
        MovimentacaoEquipamento.objects.create(
            equipamento=equipment,
            tipo='retorno_manutencao',
            descricao='Servico concluido',
            custo_manutencao=Decimal('100.00'),
        )

        self.assertEqual(equipment.data_prevista_substituicao, date(2025, 2, 28))
        self.assertEqual(equipment.custo_acumulado_manutencao, Decimal('350.00'))

    def test_formulario_preserva_especificacoes_existentes(self):
        equipment = Equipamento.objects.create(
            id_patrimonio='SPEC-001',
            tipo='notebook_padrao',
            especificacoes={'processador': 'Intel Core i7', 'memoria_gb': 16, 'armazenamento_gb': 512},
        )

        form = EquipamentoForm(instance=equipment)

        self.assertEqual(form['spec_processador'].value(), 'Intel Core i7')
        self.assertEqual(form['spec_memoria_gb'].value(), 16)
        self.assertEqual(form['spec_armazenamento_gb'].value(), 512)
        self.assertEqual(len(form.specification_fields), 6)

    def test_sincroniza_alertas_de_garantia_substituicao_e_condicao(self):
        today = timezone.localdate()
        equipment = Equipamento.objects.create(
            id_patrimonio='LIFE-002',
            tipo='notebook_padrao',
            data_aquisicao=date(today.year - 4, today.month, min(today.day, 28)),
            vida_util_estimada_meses=36,
            garantia_ate=today + timedelta(days=30),
            condicao=CondicaoEquipamento.RUIM,
        )

        activated, resolved = sync_lifecycle_for_equipment(equipment, notify=False)

        self.assertEqual(activated, 3)
        self.assertEqual(resolved, 0)
        self.assertSetEqual(
            set(AlertaCicloVida.objects.filter(equipamento=equipment, ativo=True).values_list('tipo', flat=True)),
            {
                TipoAlertaCicloVida.GARANTIA,
                TipoAlertaCicloVida.SUBSTITUICAO,
                TipoAlertaCicloVida.CONDICAO,
            },
        )

    def test_compara_inventario_com_tolerancia_e_resolve_divergencias(self):
        equipment = Equipamento.objects.create(
            id_patrimonio='INV-001',
            tipo='notebook_padrao',
            numero_serie='SERIAL-CERTO',
            usuario_windows_esperado='ffiame',
            especificacoes={'memoria_gb': 16, 'armazenamento_gb': 256},
        )
        divergent_payload = {
            'memory_total_mb': 8192,
            'disks': [{'size_gb': 237.5}],
            'serial': 'SERIAL-ERRADO',
            'logged_user': 'CORP\\ffiame',
        }

        active_count = sync_inventory_divergences(equipment, divergent_payload, notify=False)

        self.assertEqual(active_count, 2)
        self.assertSetEqual(
            set(DivergenciaInventario.objects.filter(equipamento=equipment, ativa=True).values_list('campo', flat=True)),
            {CampoDivergenciaInventario.MEMORIA, CampoDivergenciaInventario.SERIAL},
        )

        matching_payload = {
            **divergent_payload,
            'memory_total_mb': 16384,
            'serial': 'SERIAL-CERTO',
        }
        active_count = sync_inventory_divergences(equipment, matching_payload, notify=False)

        self.assertEqual(active_count, 0)
        self.assertFalse(DivergenciaInventario.objects.filter(equipamento=equipment, ativa=True).exists())

    def test_dashboard_exibe_alerta_prioritario(self):
        equipment = Equipamento.objects.create(
            id_patrimonio='LIFE-003',
            tipo='notebook_padrao',
            condicao=CondicaoEquipamento.RUIM,
        )
        sync_lifecycle_for_equipment(equipment, notify=False)
        self.client.force_login(self.user)

        response = self.client.get(reverse('lifecycle_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'LIFE-003')
        self.assertContains(response, 'Condição física crítica')


class PassaporteDigitalEquipamentoTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.media_dir)
        self.media_override.enable()
        self.user = Usuario.objects.create_superuser(
            matricula='passport-admin',
            password='test12345',
            first_name='Responsavel',
            last_name='ITAM',
        )
        self.equipamento = Equipamento.objects.create(
            id_patrimonio='PASS-001',
            tipo='notebook_padrao',
            marca='Dell',
            modelo='Latitude',
            numero_serie='SERIAL-PASS-001',
            site='Matriz',
            setor='TI',
            criado_por=self.user,
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.media_dir, ignore_errors=True)

    def test_versoes_sao_encadeadas_idempotentes_e_imutaveis(self):
        primeira, criada = issue_passport_version(
            self.equipamento,
            user=self.user,
            reason=MotivoVersaoPassaporte.PRIMEIRA_EMISSAO,
        )
        repetida, criada_novamente = issue_passport_version(self.equipamento, user=self.user)

        self.assertTrue(criada)
        self.assertFalse(criada_novamente)
        self.assertEqual(primeira.pk, repetida.pk)

        self.equipamento.modelo = 'Latitude 7450'
        self.equipamento.save(update_fields=['modelo', 'updated_at'])
        segunda, criada = issue_passport_version(
            self.equipamento,
            user=self.user,
            reason=MotivoVersaoPassaporte.CADASTRO,
        )

        self.assertTrue(criada)
        self.assertEqual(segunda.versao, 2)
        self.assertEqual(segunda.hash_anterior, primeira.hash_registro)
        self.assertTrue(verify_passport_chain(self.equipamento)['valida'])

        segunda.resumo = 'Tentativa de alteracao'
        with self.assertRaisesMessage(ValidationError, 'imutáveis'):
            segunda.save()
        with self.assertRaisesMessage(ValidationError, 'imutáveis'):
            segunda.delete()

    def test_pagina_emite_primeira_versao_e_exporta_json_verificavel(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('passaporte_equipamento', args=[self.equipamento.id_patrimonio]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Passaporte digital do ativo')
        self.assertContains(response, 'Cadeia de evidências verificada')
        self.assertEqual(VersaoPassaporteEquipamento.objects.filter(equipamento=self.equipamento).count(), 1)

        json_response = self.client.get(reverse('exportar_passaporte_json', args=[self.equipamento.id_patrimonio]))
        payload = json_response.json()

        self.assertEqual(json_response.status_code, 200)
        self.assertIn('attachment;', json_response['Content-Disposition'])
        self.assertTrue(payload['passaporte']['cadeia_valida'])
        self.assertEqual(payload['dados']['identificacao']['patrimonio'], 'PASS-001')
        self.assertEqual(len(payload['passaporte']['hash_registro']), 64)

    def test_movimentacao_registra_nova_versao_automaticamente(self):
        issue_passport_version(self.equipamento, user=self.user)
        movimento = MovimentacaoEquipamento.objects.create(
            equipamento=self.equipamento,
            tipo='entrada',
            descricao='Entrada operacional.',
            realizado_por=self.user,
        )

        aplicar_movimentacao_equipamento(self.equipamento, movimento)

        versoes = VersaoPassaporteEquipamento.objects.filter(equipamento=self.equipamento).order_by('versao')
        self.assertEqual(versoes.count(), 2)
        self.assertEqual(versoes.last().motivo, MotivoVersaoPassaporte.MOVIMENTACAO)


class CentralConformidadeTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.media_dir)
        self.media_override.enable()
        self.user = Usuario.objects.create_superuser(
            matricula='compliance-admin',
            password='test12345',
            first_name='Gestor',
            last_name='Conformidade',
        )
        self.equipamento = Equipamento.objects.create(
            id_patrimonio='COMP-001',
            tipo='notebook_padrao',
            marca='Dell',
            modelo='Latitude',
            numero_serie='SERIAL-COMP-001',
            site='Matriz',
            setor='TI',
            criado_por=self.user,
        )
        self.alerta = AlertaCicloVida.objects.create(
            equipamento=self.equipamento,
            tipo=TipoAlertaCicloVida.SUBSTITUICAO,
            severidade='critical',
            titulo='Substituição atrasada',
            descricao='Previsão de substituição ultrapassada.',
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.media_dir, ignore_errors=True)

    def test_central_lista_achado_critico_sem_criar_plano(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('central_conformidade'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Central de conformidade')
        self.assertContains(response, 'COMP-001')
        self.assertContains(response, 'Substituição atrasada')
        self.assertFalse(PlanoAcaoConformidade.objects.exists())

    def test_cria_plano_e_registra_no_passaporte(self):
        self.client.force_login(self.user)
        url = reverse(
            'plano_acao_conformidade',
            args=[self.equipamento.id_patrimonio, OrigemConformidade.CICLO_VIDA, TipoAlertaCicloVida.SUBSTITUICAO],
        )

        response = self.client.post(
            url,
            {
                'status': StatusPlanoConformidade.EM_ANDAMENTO,
                'responsavel': self.user.pk,
                'prazo': (timezone.localdate() + timedelta(days=7)).isoformat(),
                'acao': 'Planejar a substituição e reservar o equipamento sucessor.',
                'evidencia': '',
            },
        )

        plano = PlanoAcaoConformidade.objects.get(equipamento=self.equipamento)
        self.assertRedirects(response, f"{reverse('central_conformidade')}?categoria=plans")
        self.assertEqual(plano.responsavel, self.user)
        self.assertEqual(plano.status, StatusPlanoConformidade.EM_ANDAMENTO)
        self.assertEqual(self.equipamento.versoes_passaporte.count(), 1)
        self.assertEqual(
            self.equipamento.versoes_passaporte.get().motivo,
            MotivoVersaoPassaporte.CONFORMIDADE,
        )

    def test_conclusao_exige_evidencia(self):
        self.client.force_login(self.user)
        url = reverse(
            'plano_acao_conformidade',
            args=[self.equipamento.id_patrimonio, OrigemConformidade.CICLO_VIDA, TipoAlertaCicloVida.SUBSTITUICAO],
        )

        response = self.client.post(
            url,
            {
                'status': StatusPlanoConformidade.CONCLUIDO,
                'responsavel': '',
                'prazo': '',
                'acao': 'Substituir o equipamento conforme a política vigente.',
                'evidencia': '',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Registre a evidência ou justificativa')
        self.assertFalse(PlanoAcaoConformidade.objects.exists())

    def test_regularizacao_remove_achado_documental(self):
        finding = compliance_finding_for(
            self.equipamento,
            OrigemConformidade.DOCUMENTOS,
            'dossie_aquisicao',
        )
        self.assertIsNotNone(finding)

        self.equipamento.data_aquisicao = date(2026, 1, 10)
        self.equipamento.valor_aquisicao = Decimal('5000.00')
        self.equipamento.fornecedor = 'Fornecedor homologado'
        self.equipamento.garantia_ate = date(2029, 1, 10)
        self.equipamento.save()
        DocumentoEquipamento.objects.create(
            equipamento=self.equipamento,
            tipo=TipoDocumentoEquipamento.NOTA_FISCAL,
            arquivo=SimpleUploadedFile('nota.pdf', b'nota fiscal', content_type='application/pdf'),
            nome_original='nota.pdf',
            hash_sha256=hashlib.sha256(b'nota fiscal').hexdigest(),
            tamanho_bytes=11,
            content_type='application/pdf',
            enviado_por=self.user,
        )

        self.assertIsNone(
            compliance_finding_for(
                self.equipamento,
                OrigemConformidade.DOCUMENTOS,
                'dossie_aquisicao',
            )
        )

    def test_resumo_identifica_plano_vencido_e_registro_nao_pode_ser_excluido(self):
        plano = PlanoAcaoConformidade.objects.create(
            equipamento=self.equipamento,
            origem=OrigemConformidade.CICLO_VIDA,
            controle=TipoAlertaCicloVida.SUBSTITUICAO,
            titulo=self.alerta.titulo,
            severidade='critical',
            status=StatusPlanoConformidade.EM_ANDAMENTO,
            responsavel=self.user,
            prazo=timezone.localdate() - timedelta(days=1),
            acao='Substituir o equipamento com prioridade operacional.',
            criado_por=self.user,
            atualizado_por=self.user,
        )

        self.assertTrue(plano.atrasado)
        self.assertEqual(compliance_summary()['overdue_plans'], 1)
        with self.assertRaisesMessage(ValidationError, 'não podem ser excluídos'):
            plano.delete()


class DataHygieneTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.media_dir)
        self.media_override.enable()
        self.user = Usuario.objects.create_superuser(
            matricula='hygiene-admin',
            password='test12345',
            first_name='Admin',
            last_name='Qualidade',
        )
        content = b'id_patrimonio,tipo\nART-001,mouse\nART-002,teclado\n'
        self.lote = EntradaLote.objects.create(
            arquivo=SimpleUploadedFile('lote-artificial.csv', content, content_type='text/csv'),
            descricao='Carga de homologacao',
            total_itens=2,
            itens_importados=2,
            itens_criados=2,
            arquivo_sha256=hashlib.sha256(content).hexdigest(),
            status='concluido',
            classificacao=ClassificacaoLote.ARTIFICIAL,
            classificacao_justificativa='Massa artificial criada para homologacao controlada.',
            classificado_por=self.user,
            classificado_em=timezone.now(),
            criado_por=self.user,
        )
        self.asset = Equipamento.objects.create(
            id_patrimonio='ART-001',
            tipo='mouse',
            lote_origem=self.lote,
            criado_por=self.user,
        )
        MovimentacaoEquipamento.objects.create(
            equipamento=self.asset,
            tipo='entrada',
            descricao='Movimentacao artificial.',
            realizado_por=self.user,
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.media_dir, ignore_errors=True)

    def test_central_exibe_origem_integridade_e_impacto(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('higiene_dados'), {'lote': self.lote.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Qualidade dos dados')
        self.assertContains(response, 'Carga de homologacao')
        self.assertContains(response, 'Arquivo original integro')
        self.assertEqual(batch_impact(self.lote)['movimentacoes'], 1)

    def test_confirmacao_sem_2fa_nao_prepara_operacao(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('confirmar_limpeza_lote', args=[self.lote.pk]),
            {
                'current_password': 'test12345',
                'two_factor_code': '000000',
                'confirmacao': f'EXCLUIR LOTE {self.lote.pk}',
                'ciente': 'on',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Ative a autenticação em dois fatores')
        self.assertFalse(OperacaoHigieneDados.objects.exists())

    @patch('equipamentos.tasks.executar_limpeza_lote_task.delay')
    def test_confirmacao_forte_prepara_operacao_assincrona(self, delay_mock):
        recovery_code = generate_recovery_codes()[0]
        self.user.two_factor_enabled = True
        self.user.two_factor_recovery_hashes = recovery_code_hashes([recovery_code])
        self.user.save(update_fields=['two_factor_enabled', 'two_factor_recovery_hashes'])
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('confirmar_limpeza_lote', args=[self.lote.pk]),
            {
                'current_password': 'test12345',
                'two_factor_code': recovery_code,
                'confirmacao': f'EXCLUIR LOTE {self.lote.pk}',
                'ciente': 'on',
            },
        )

        operacao = OperacaoHigieneDados.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(operacao.status, StatusOperacaoHigiene.AGUARDANDO)
        self.assertEqual(operacao.total_previsto, 1)
        delay_mock.assert_called_once_with(str(operacao.pk))

    @patch(
        'equipamentos.data_quality.create_verified_backup',
        return_value=SimpleNamespace(manifest_file='itam-backup-20260824-120000.manifest.txt'),
    )
    def test_operacao_cria_backup_e_remove_apenas_o_lote(self, backup_mock):
        preservado = Equipamento.objects.create(id_patrimonio='REAL-001', tipo='notebook_padrao')
        impacto = batch_impact(self.lote)
        operacao = OperacaoHigieneDados.objects.create(
            lote=self.lote,
            total_previsto=impacto['equipamentos'],
            impacto=impacto,
            arquivo_sha256=self.lote.arquivo_sha256,
            solicitado_por=self.user,
        )

        result = execute_cleanup_operation(operacao.pk)

        operacao.refresh_from_db()
        self.assertTrue(result['complete'])
        self.assertEqual(operacao.status, StatusOperacaoHigiene.CONCLUIDA)
        self.assertEqual(operacao.total_removido, 1)
        self.assertEqual(operacao.manifesto_backup, 'itam-backup-20260824-120000.manifest.txt')
        self.assertFalse(Equipamento.objects.filter(pk=self.asset.pk).exists())
        self.assertTrue(Equipamento.objects.filter(pk=preservado.pk).exists())
        self.assertFalse(MovimentacaoEquipamento.objects.filter(equipamento_id=self.asset.pk).exists())
        backup_mock.assert_called_once()

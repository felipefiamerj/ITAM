import shutil
import tempfile
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import NivelAcesso, Usuario
from chamados.models import StatusChamado
from equipamentos.models import DocumentoEquipamento, Equipamento, TipoDocumentoEquipamento

from .models import (
    JornadaColaborador,
    KitEquipamento,
    KitEquipamentoItem,
    StatusJornada,
    StatusTarefaJornada,
    TipoJornada,
)
from .services import (
    atualizar_tarefa,
    bloqueios_conclusao,
    cancelar_jornada,
    concluir_jornada,
    iniciar_jornada,
    sincronizar_jornada,
    tratar_ativo_jornada,
)


class JornadaColaboradorTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.media_dir)
        self.media_override.enable()
        self.admin = Usuario.objects.create_superuser(
            matricula="admin-jornada",
            password="senha-forte-123",
            first_name="Admin",
            last_name="Jornada",
        )
        self.tecnico = Usuario.objects.create_user(
            matricula="tec-jornada",
            password="senha-forte-123",
            first_name="Tecnico",
            nivel_acesso=NivelAcesso.TECNICO,
        )
        self.gestor = Usuario.objects.create_user(
            matricula="gestor-jornada",
            password="senha-forte-123",
            first_name="Gestor",
            nivel_acesso=NivelAcesso.ANALISTA,
        )
        self.colaborador = Usuario.objects.create_user(
            matricula="colaborador-jornada",
            password="senha-forte-123",
            first_name="Colaborador",
            last_name="Real",
            gestor=self.gestor,
            site="Matriz",
            setor="Financeiro",
        )
        self.kit = KitEquipamento.objects.create(nome="Kit financeiro", criado_por=self.admin)
        KitEquipamentoItem.objects.create(
            kit=self.kit,
            tipo_equipamento="notebook_padrao",
            quantidade=1,
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.media_dir, ignore_errors=True)

    def _jornada(self, tipo, **kwargs):
        defaults = {
            "tipo": tipo,
            "colaborador": self.colaborador,
            "gestor": self.gestor,
            "responsavel": self.tecnico,
            "data_efetiva": timezone.localdate() + timedelta(days=2),
            "criado_por": self.admin,
            "atualizado_por": self.admin,
        }
        defaults.update(kwargs)
        return JornadaColaborador.objects.create(**defaults)

    def test_admissao_cria_chamado_itens_tarefas_e_evento(self):
        jornada = self._jornada(TipoJornada.ADMISSAO, kit=self.kit)

        iniciar_jornada(jornada, usuario=self.admin)
        jornada.refresh_from_db()

        self.assertEqual(jornada.status, StatusJornada.EM_ANDAMENTO)
        self.assertIsNotNone(jornada.chamado_id)
        self.assertEqual(jornada.chamado.itens_solicitados.count(), 1)
        self.assertEqual(jornada.tarefas.count(), 5)
        self.assertTrue(jornada.eventos.filter(tipo="inicio").exists())

        self.client.force_login(self.admin)
        response = self.client.get(reverse("detalhe_jornada", kwargs={"pk": jornada.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tarefas da jornada")
        self.assertContains(response, f"Chamado #{jornada.chamado_id}")

    def test_impede_duas_jornadas_ativas_para_mesmo_colaborador(self):
        self._jornada(TipoJornada.ADMISSAO, kit=self.kit)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._jornada(TipoJornada.TRANSFERENCIA, site_destino="Filial")

    def test_cancelamento_encerra_chamado_e_libera_nova_jornada(self):
        jornada = self._jornada(TipoJornada.ADMISSAO, kit=self.kit)
        iniciar_jornada(jornada, usuario=self.admin)

        cancelar_jornada(jornada, usuario=self.admin, motivo="Solicitação aberta com dados incorretos.")
        jornada.refresh_from_db()
        jornada.chamado.refresh_from_db()

        self.assertEqual(jornada.status, StatusJornada.CANCELADA)
        self.assertEqual(jornada.chamado.status, StatusChamado.CANCELADO)
        self.assertTrue(jornada.eventos.filter(tipo="cancelamento").exists())
        nova = self._jornada(TipoJornada.ADMISSAO, kit=self.kit)
        self.assertEqual(nova.status, StatusJornada.PLANEJAMENTO)

    def test_desligamento_exige_devolucao_certificado_e_evidencias(self):
        equipamento = Equipamento.objects.create(
            id_patrimonio="JRN-001",
            tipo="notebook_padrao",
            status="em_uso",
            responsavel=self.colaborador,
            site="Matriz",
            setor="Financeiro",
            criado_por=self.admin,
        )
        jornada = self._jornada(TipoJornada.DESLIGAMENTO)
        iniciar_jornada(jornada, usuario=self.admin)
        jornada.refresh_from_db()

        self.assertIn("Ativo pendente: JRN-001", " ".join(bloqueios_conclusao(jornada)))
        ativo = jornada.ativos.get(equipamento=equipamento)
        with self.assertRaises(ValidationError):
            tratar_ativo_jornada(ativo, acao="excecao", observacao="Ativo nao localizado.", usuario=self.tecnico)
        tratar_ativo_jornada(ativo, acao="devolver", observacao="Recebido no suporte.", usuario=self.tecnico)
        equipamento.refresh_from_db()
        self.assertIsNone(equipamento.responsavel_id)

        confirmacao = jornada.tarefas.get(codigo="confirmacao_gestor")
        atualizar_tarefa(
            confirmacao,
            status=StatusTarefaJornada.CONCLUIDA,
            evidencia="Gestor confirmou a data.",
            usuario=self.gestor,
        )
        revogacao = jornada.tarefas.get(codigo="revogacao_acessos")
        atualizar_tarefa(
            revogacao,
            status=StatusTarefaJornada.CONCLUIDA,
            evidencia="Conta corporativa bloqueada.",
            usuario=self.admin,
        )
        self.assertIn("Certificado de limpeza pendente: JRN-001.", bloqueios_conclusao(jornada))

        DocumentoEquipamento.objects.create(
            equipamento=equipamento,
            tipo=TipoDocumentoEquipamento.CERTIFICADO_LIMPEZA_DADOS,
            arquivo=SimpleUploadedFile("certificado.txt", b"limpeza concluida"),
            nome_original="certificado.txt",
            hash_sha256="a" * 64,
            tamanho_bytes=17,
            content_type="text/plain",
            enviado_por=self.admin,
        )
        jornada = sincronizar_jornada(jornada, usuario=self.admin)
        self.assertEqual(bloqueios_conclusao(jornada), [])

        concluir_jornada(jornada, usuario=self.admin)
        jornada.refresh_from_db()
        self.colaborador.refresh_from_db()
        jornada.chamado.refresh_from_db()
        self.assertEqual(jornada.status, StatusJornada.CONCLUIDA)
        self.assertFalse(self.colaborador.ativo)
        self.assertEqual(jornada.chamado.status, StatusChamado.ENCERRADO)

    def test_solicitante_nao_acessa_painel_operacional(self):
        self.client.force_login(self.colaborador)
        response = self.client.get(reverse("lista_jornadas"))
        self.assertRedirects(response, reverse("dashboard"))

    def test_admin_acessa_painel_e_formulario(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("lista_jornadas")).status_code, 200)
        self.assertEqual(self.client.get(reverse("criar_jornada")).status_code, 200)

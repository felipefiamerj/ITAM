import hashlib

from django.db import migrations, models


def proteger_tokens_existentes(apps, schema_editor):
    agente_model = apps.get_model('equipamentos', 'AgenteMonitoramento')
    for agente in agente_model.objects.all().iterator():
        raw_token = str(agente.token or '')
        if not raw_token:
            continue
        agente.token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        agente.token_hint = raw_token[-8:]
        agente.signature_required = False
        agente.save(update_fields=['token_hash', 'token_hint', 'signature_required'])


class Migration(migrations.Migration):

    dependencies = [
        ('equipamentos', '0010_alter_equipamento_score_saude'),
    ]

    operations = [
        migrations.AddField(
            model_name='agentemonitoramento',
            name='token_hash',
            field=models.CharField(blank=True, editable=False, max_length=64),
        ),
        migrations.AddField(
            model_name='agentemonitoramento',
            name='token_hint',
            field=models.CharField(blank=True, editable=False, max_length=8, verbose_name='Final do token'),
        ),
        migrations.AddField(
            model_name='agentemonitoramento',
            name='signature_required',
            field=models.BooleanField(default=True, verbose_name='Assinatura de requisicao obrigatoria'),
        ),
        migrations.AddField(
            model_name='agentemonitoramento',
            name='last_request_timestamp',
            field=models.BigIntegerField(default=0, editable=False, verbose_name='Timestamp da ultima requisicao'),
        ),
        migrations.AddField(
            model_name='agentemonitoramento',
            name='last_signed_at',
            field=models.DateTimeField(blank=True, editable=False, null=True, verbose_name='Ultima requisicao assinada'),
        ),
        migrations.RunPython(proteger_tokens_existentes, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='agentemonitoramento',
            name='token_hash',
            field=models.CharField(db_index=True, editable=False, max_length=64, unique=True, verbose_name='Hash do token'),
        ),
        migrations.RemoveField(
            model_name='agentemonitoramento',
            name='token',
        ),
    ]

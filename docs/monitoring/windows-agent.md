# Agente Windows de monitoramento e inventario

O backend recebe telemetria em `/api/telemetria/ingestao/`. O agente envia heartbeat frequente e realiza uma coleta completa de seguranca e softwares em intervalo configuravel.

## 1. Criar token do agente

No servidor do FIAME:

```powershell
python manage.py criar_agente_monitoramento "Unidade SP"
```

Com usuario responsavel:

```powershell
python manage.py criar_agente_monitoramento "Unidade SP" --criado-por 9000
```

Guarde o token impresso. Ele sera usado no endpoint Windows.

O segredo aparece uma unica vez. O servidor armazena apenas o hash e o final do token para identificacao.

## 2. Preparar identificador do equipamento

O agente so atualiza um ativo se o backend conseguir encontrar o equipamento por pelo menos um destes campos:

- `AssetId`, enviado como `id_patrimonio`
- `ServiceTag`
- `SerialNumber`

O caminho mais simples e preencher `AssetId` com o patrimonio cadastrado no sistema.

## 3. Teste manual no endpoint Windows

Copie a pasta `agents/windows` para a maquina monitorada e crie um arquivo `itam-agent.config.json` baseado em `itam-agent.config.example.json`.

Execute:

```powershell
.\itam-agent.ps1 -ConfigPath .\itam-agent.config.json -PrintPayload
```

O retorno esperado contem:

```text
Telemetria enviada: processados=1
```

Se `processados=0`, confira se o patrimonio, service tag ou serial existem em Equipamentos.

## 4. Instalar como tarefa agendada

Execute PowerShell como administrador:

```powershell
.\install-scheduled-task.ps1 `
  -BaseUrl https://itam.seu-dominio.com `
  -AgentToken TOKEN_DO_AGENTE `
  -AssetId PATRIMONIO-001 `
  -RunNow
```

Por padrao a tarefa roda a cada 5 minutos como `SYSTEM`.

O heartbeat continua a cada 5 minutos. A coleta completa roda a cada 12 horas para nao consultar o Windows Update a cada heartbeat. Para alterar esse intervalo:

```powershell
.\install-scheduled-task.ps1 -BaseUrl https://itam.seu-dominio.com -AgentToken TOKEN -AssetId PATRIMONIO-001 -InventoryIntervalHours 6 -Force
```

O instalador restringe o arquivo de configuracao ao `SYSTEM` e aos administradores locais.

Para trocar a periodicidade:

```powershell
.\install-scheduled-task.ps1 -BaseUrl https://itam.seu-dominio.com -AgentToken TOKEN -AssetId PATRIMONIO-001 -IntervalMinutes 10 -Force
```

### Execucao junto com o runtime local

Quando o agente monitora o mesmo Windows que executa o ITAM FIAME, mantenha o arquivo
`agents/windows/itam-agent.config.json` configurado com `http://127.0.0.1:8000`. O script
`scripts/start-runtime.ps1` inicia um supervisor oculto que envia o heartbeat a cada 5 minutos,
sem depender de uma segunda tarefa agendada.

Os registros ficam em:

```text
logs/agent.out.log
logs/agent.err.log
logs/pids/agent.pid
```

## 5. Dados coletados

- Hostname e IP principal
- Fabricante, modelo e dominio da maquina
- Serial/Service Tag via WMI/CIM
- Usuario logado
- Sistema operacional e ultimo boot
- CPU, memoria livre e total
- Discos locais e menor percentual livre
- Bateria, quando existir
- Build e arquitetura do Windows
- Quantidade de atualizacoes pendentes e reinicializacao necessaria
- Estado do BitLocker na unidade do Windows
- Antivirus ativo e atualizacao das assinaturas
- Softwares instalados, versoes, fornecedores e data de instalacao disponivel

A primeira coleta cria o retrato inicial. Depois disso, instalacoes, atualizacoes e remocoes sao registradas em historico imutavel.

Para forcar uma coleta completa durante um diagnostico manual:

```powershell
.\itam-agent.ps1 -ConfigPath .\itam-agent.config.json -ForceInventory
```

Alertas sao enviados como `warning` ou `critical` quando bateria ou disco passam dos limites configurados.

Cada envio usa HMAC-SHA256 sobre o horario e o corpo da requisicao. O servidor rejeita assinatura invalida,
requisicao expirada e repeticao de um heartbeat ja processado. Agentes antigos permanecem em compatibilidade
somente ate o primeiro envio assinado pela versao nova; depois disso, nao podem voltar ao protocolo antigo.

## 6. Verificacao no FIAME

No sistema, abra:

```text
/equipamentos/endpoints/
```

A pagina `/dashboard/ativos/saude/` continua dedicada a heartbeat, CPU, memoria, disco e bateria. A nova central separa Windows, antivirus, BitLocker, atualizacoes e catalogo de software.

Ou consulte o ativo em:

```text
/api/telemetria/equipamentos/PATRIMONIO-001/
```

O Celery beat tambem executa a verificacao de maquinas sem sinal e muda ativos atrasados para offline.

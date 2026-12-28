# 🎓 EXEMPLOS PRÁTICOS - Sistema de Especificações Dinâmicas

## 📚 Cenários de Uso Reais

### Cenário 1: Cadastrar um Notebook Corporativo

**Situação:** Sua empresa comprou 10 novos notebooks Dell XPS para a equipe de desenvolvimento.

**Passo a Passo:**

```
1. Acesse: Sistema ITAM → Equipamentos → Novo

2. Preencha os dados básicos:
   ├─ ID Patrimônio: NB-2024-DEV-001
   ├─ Tipo: Notebook Avançado ← SELECIONE AQUI
   ├─ Marca: DELL
   ├─ Modelo: XPS 15 9530
   ├─ Service Tag: 1A2B3C4D5E
   └─ Status: Em Estoque

3. Campos específicos aparecem automaticamente:
   
   Especificações
   ├─ Processador *: Intel Core i9-13900HX
   ├─ Memória (GB) *: 32
   ├─ Armazenamento (GB): 1024
   ├─ GPU: NVIDIA RTX 4080
   ├─ Teclado Retroiluminado: ☑
   ├─ Tela (polegadas): 15.6
   └─ Sistema Operacional: Windows 11 Professional

4. Preencha também:
   ├─ Data de Aquisição: 2024-08-14
   ├─ Valor de Aquisição: R$ 12.500,00
   ├─ Garantia até: 2026-08-14
   └─ Responsável: João da Silva

5. Clique em SALVAR ✓
```

**Dados Armazenados:**
```python
{
    "id_patrimonio": "NB-2024-DEV-001",
    "tipo": "notebook_avancado",
    "marca": "DELL",
    "modelo": "XPS 15 9530",
    "especificacoes": {
        "processador": "Intel Core i9-13900HX",
        "memoria_gb": "32",
        "armazenamento_gb": "1024",
        "gpu": "NVIDIA RTX 4080",
        "teclado_retroiluminado": "true",
        "tela_polegadas": "15.6",
        "so": "Windows 11 Professional"
    },
    "data_aquisicao": "2024-08-14",
    "valor_aquisicao": "12500.00",
    "garantia_ate": "2026-08-14"
}
```

---

### Cenário 2: Cadastrar um Switch de Rede

**Situação:** O departamento de TI comprou um novo switch gerenciável com PoE para a sala de servidores.

**Passo a Passo:**

```
1. Equipamentos → Novo

2. Dados básicos:
   ├─ ID Patrimônio: SWITCH-CORE-001
   ├─ Tipo: Switch ← NOVO TIPO!
   ├─ Marca: Cisco
   ├─ Modelo: Catalyst 2960X
   └─ Status: Em Estoque

3. Campos específicos para Switch:
   
   Especificações
   ├─ Número de Portas *: 48
   ├─ Velocidade (Gbps) *: 10
   ├─ Gerenciável: ☑ Sim
   ├─ PoE (Power over Ethernet): ☑ Sim
   └─ Suporta Stack: ☐ Não

4. Localização:
   ├─ Site: DataCenter Principal
   ├─ Setor: TI - Rede
   ├─ Andar/Sala: Sala de Servidores

5. Informações financeiras:
   ├─ Data de Aquisição: 2024-08-10
   ├─ Valor de Aquisição: R$ 45.000,00
   └─ Garantia até: 2027-08-10

6. SALVAR ✓
```

**Resultado:**
```python
{
    "id_patrimonio": "SWITCH-CORE-001",
    "tipo": "switch",
    "marca": "Cisco",
    "modelo": "Catalyst 2960X",
    "especificacoes": {
        "portas": "48",
        "velocidade_gbps": "10",
        "gerenciavel": "true",
        "poe": "true",
        "stack": "false"
    },
    "site": "DataCenter Principal",
    "setor": "TI - Rede",
    "andar_sala": "Sala de Servidores"
}
```

---

### Cenário 3: Cadastrar um Access Point

**Situação:** Expandindo a cobertura Wi-Fi do escritório com novos access points.

```
1. Equipamentos → Novo

2. Informações básicas:
   ├─ ID Patrimônio: AP-ESCRITORIO-03
   ├─ Tipo: Access Point ← NOVO!
   ├─ Marca: TP-Link
   ├─ Modelo: Omada EAP653
   └─ Status: Em Estoque

3. Especificações automáticas:
   
   Especificações
   ├─ Padrão WiFi *: Wi-Fi 6 (802.11ax)
   ├─ Velocidade (Mbps) *: 2402
   ├─ Frequência (GHz): 2.4GHz / 5GHz
   ├─ Número de Antenas: 4
   └─ PoE: ☑ Sim

4. Localização:
   ├─ Site: Escritório Central
   ├─ Setor: Administrativo
   ├─ Andar/Sala: Andar 3

5. SALVAR ✓
```

---

### Cenário 4: Desktop Corporativo vs. Desktop Gamer

#### Desktop Padrão (Para Escritório)
```
├─ Processador: Intel Core i5-13400
├─ Memória (GB): 8
├─ Armazenamento (GB): 256
├─ GPU: Integrada
├─ Fonte (Watts): 300
└─ SO: Windows 11 Professional
```

#### Desktop Avançado (Para Design/CAD)
```
├─ Processador: Intel Core i7-13700K ✓
├─ Memória (GB): 32 ✓
├─ Armazenamento (GB): 1024 ✓
├─ GPU: NVIDIA RTX 4070 ✓
├─ Fonte (Watts): 850 ✓
├─ Refrigeração: Líquida (AIO 360mm)
└─ SO: Windows 11 Professional Workstation
```

---

## 🔄 Editando Equipamentos

### Exemplo: Atualizar especificações de um Notebook

```
1. Equipamentos → Procure por "NB-2024-DEV-001"
2. Clique no equipamento
3. Clique em "Editar"
4. Os campos específicos aparecem pré-preenchidos:
   
   ├─ Processador: Intel Core i9-13900HX
   ├─ Memória (GB): 32 ← MUDAR PARA 64
   ├─ GPU: NVIDIA RTX 4080 ← MUDAR PARA RTX 4090
   └─ SO: Windows 11 Professional

5. Realize as alterações
6. SALVAR ✓
7. Histórico é registrado automaticamente
```

---

## 🔍 Consultando Dados

### Via Django Shell

```python
from equipamentos.models import Equipamento

# Obter todos os notebooks
notebooks = Equipamento.objects.filter(tipo__startswith='notebook')

for nb in notebooks:
    print(f"{nb.id_patrimonio} - {nb.marca} {nb.modelo}")
    print(f"  Processador: {nb.especificacoes.get('processador')}")
    print(f"  Memória: {nb.especificacoes.get('memoria_gb')}GB")
    print(f"  GPU: {nb.especificacoes.get('gpu')}")
    print()

# Obter equipamento específico
eq = Equipamento.objects.get(id_patrimonio='SWITCH-CORE-001')
print(f"Switch: {eq.modelo}")
print(f"Portas: {eq.especificacoes['portas']}")
print(f"Gerenciável: {eq.especificacoes['gerenciavel']}")
print(f"PoE: {eq.especificacoes['poe']}")

# Filtrar por especificações
from django.db.models import Q
notebooks_16gb = Equipamento.objects.filter(
    tipo__startswith='notebook',
    especificacoes__memoria_gb__gte='16'
)
```

---

## 📊 Estrutura Completa de um Equipamento

```python
{
    # Campos básicos
    "id_patrimonio": "NB-2024-DEV-001",
    "tipo": "notebook_avancado",
    "tipo_outro": null,
    "marca": "DELL",
    "modelo": "XPS 15 9530",
    "service_tag": "1A2B3C4D5E",
    "imei": null,
    "numero_serie": "ABC123DEF456",
    "monitor_patrimonio": null,
    
    # Status e condição
    "status": "em_estoque",
    "condicao": "otimo",
    "responsavel": "João da Silva",
    "data_atribuicao": null,
    
    # Localização
    "site": "São Paulo - Escritório",
    "setor": "Desenvolvimento",
    "andar_sala": "Andar 4 - Sala 401",
    
    # Descrição
    "descricao": "Notebook novo, ainda não utilizado",
    
    # ⭐ ESPECIFICAÇÕES (JSON)
    "especificacoes": {
        "processador": "Intel Core i9-13900HX",
        "memoria_gb": "32",
        "armazenamento_gb": "1024",
        "gpu": "NVIDIA RTX 4080",
        "teclado_retroiluminado": "true",
        "tela_polegadas": "15.6",
        "so": "Windows 11 Professional"
    },
    
    # Informações financeiras
    "data_aquisicao": "2024-08-14",
    "valor_aquisicao": "12500.00",
    "garantia_ate": "2026-08-14",
    "vida_util_estimada_meses": 36,
    
    # Monitoramento
    "monitoramento_ativo": false,
    "monitoramento_status": "desconhecido",
    "score_saude": 100.0,
    
    # Auditoria
    "criado_por": "Admin User",
    "created_at": "2024-08-14T10:30:00Z",
    "updated_at": "2024-08-14T10:30:00Z"
}
```

---

## ✅ Checklist de Uso

### Ao Cadastrar um Novo Equipamento

- [ ] Informou o Patrimônio (ID) único
- [ ] Selecionou o tipo correto
- [ ] Preencheu Marca e Modelo
- [ ] Preencheu os campos específicos (obrigatórios marcados com *)
- [ ] Atribuiu um responsável
- [ ] Definiu a localização (Site, Setor)
- [ ] Informou data de aquisição
- [ ] Informou valor de aquisição
- [ ] Informou data de garantia
- [ ] Clicou em SALVAR
- [ ] Verificou se os dados foram salvos corretamente

### Ao Editar um Equipamento

- [ ] Abriu o equipamento correto
- [ ] Verificou se os campos específicos aparecem
- [ ] Atualizou apenas os campos necessários
- [ ] Validou se os dados estão corretos
- [ ] Clicou em SALVAR
- [ ] Conferiu o histórico de alterações

---

## 🎯 Dicas e Truques

### 1. Preencher Dados Rapidamente
- Pressione **TAB** para navegar entre campos
- Use **ENTER** para submeter o formulário
- Selecione o tipo primeiro para aparecerem os campos específicos

### 2. Bulk Edit (Edição em Lote)
```bash
# Em futuras versões, você poderá atualizar múltiplos
# equipamentos de uma vez
python manage.py atualizar_especificacoes --tipo notebook_padrao
```

### 3. Exportar Especificações
```bash
# Gerar relatório com especificações
python manage.py exportar_especificacoes --formato csv
```

### 4. Validar Dados
```python
# Verificar se há equipamentos sem especificações obrigatórias
from equipamentos.models import Equipamento
for eq in Equipamento.objects.all():
    if not eq.especificacoes.get('processador'):
        print(f"⚠️ {eq.id_patrimonio} sem processador!")
```

---

## 🚨 Erros Comuns e Soluções

### Erro: "Campos não aparecem"
**Solução:**
- Abra o DevTools (F12)
- Verifique a aba Console
- Procure por mensagens de erro de AJAX
- Verifique se a URL `/equipamentos/api/campos-especificacoes/` está respondendo

### Erro: "Dados não salvam"
**Solução:**
- Verifique se preencheu os campos obrigatórios (*)
- Valide o tipo de dado (número em campo numérico)
- Confira os logs do Django
- Tente em outro navegador

### Erro: "Page not found 404"
**Solução:**
- Reinicie o servidor Django
- Verifique se a migration foi aplicada: `python manage.py migrate`
- Confirme que as URLs estão registradas

---

## 📱 Compatibilidade

✅ **Desktop** - Chrome, Firefox, Safari, Edge  
✅ **Tablet** - iPad, Android tablets  
✅ **Mobile** - Funciona, mas otimizado para desktop  

---

**Versão:** 1.0  
**Última atualização:** Agosto 2026  
**Dúvidas?** Consulte a documentação no arquivo `ESPECIFICACOES_DINAMICAS.md`

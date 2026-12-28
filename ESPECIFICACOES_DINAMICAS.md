# 📋 Sistema de Especificações Dinâmicas - ITAM

## ✨ O que mudou?

Expandimos o sistema de equipamentos para suportar **campos específicos para cada tipo** de equipamento. Agora você pode cadastrar informações detalhadas como CPU, GPU, Memória, Fonte, etc. baseado no tipo de equipamento.

## 🚀 Novos Tipos de Equipamento

Adicionados 4 novos tipos:
- **🔌 SWITCH** - Equipamentos de rede com campos: portas, velocidade, PoE, etc.
- **📡 ACCESS POINT** - Equipamentos Wi-Fi com campos: padrão WiFi, velocidade, PoE, etc.
- **🌐 SFP** - Transceptor óptico com campos: velocidade, tipo de transceiver, alcance
- **⚡ QSFP** - Transceptor de alta velocidade com campos adicionais

## 💾 Tipos com Especificações Expandidas

### Computadores & Notebooks
Agora você pode especificar:
- ✅ **Processador** (obrigatório)
- ✅ **Memória RAM em GB** (obrigatório)
- 📀 Armazenamento (GB)
- 🎮 GPU / Placa de Vídeo
- 🖥️ Tela (polegadas)
- 💾 Sistema Operacional
- 🔌 Fonte (Watts) - apenas para Desktops
- 🌡️ Refrigeração - apenas para Desktop Avançado

### Outros Equipamentos
- **MacBooks**: Processador, Memória, Armazenamento, Tela, Geração
- **Celulares/Tablets**: Processador, Memória, Armazenamento, SO, Câmera
- **Monitores**: Tamanho, Resolução, Taxa de Atualização, Painel

## 🎯 Como Usar

### 1️⃣ Adicionar Novo Equipamento
1. Vá para **Equipamentos** → **Novo**
2. Selecione o **Tipo** de equipamento
3. Os campos específicos aparecem automaticamente! 
4. Preencha as informações relevantes
5. Clique em **Salvar**

**Exemplo:** Se você selecionar "Notebook Padrão", verá campos para:
- Processador
- Memória (GB)
- Armazenamento (GB)
- GPU
- Tela (polegadas)
- Sistema Operacional

### 2️⃣ Editar Equipamento Existente
1. Abra o equipamento
2. Clique em **Editar**
3. Os campos específicos do tipo aparecem pré-preenchidos
4. Atualize as informações
5. Salve as alterações

## 🔧 Arquitetura Técnica

### Backend
- **Models**: Campo `especificacoes` (JSONField) armazena dados estruturados
- **Forms**: Formulário dinâmico que gera campos baseado no tipo
- **Views**: Endpoint `/equipamentos/api/campos-especificacoes/` retorna campos

### Frontend
- **JavaScript**: `static/js/form-dinamico-equipamento.js`
- Escuta mudanças no tipo de equipamento
- Carrega campos via AJAX
- Renderiza dinamicamente os campos

## 📊 Estrutura de Dados

Os dados são armazenados em JSON:
```python
equipamento.especificacoes = {
    "processador": "Intel Core i7-12700",
    "memoria_gb": 16,
    "armazenamento_gb": 512,
    "gpu": "RTX 3060",
    "so": "Windows 11 Pro"
}
```

## 🛠️ Adicionar Novo Tipo/Campo

Se precisar adicionar um novo tipo ou campo:

### Em `equipamentos/forms.py`:
```python
ESPECIFICACOES_POR_TIPO = {
    TipoEquipamento.MEUNOVOIPO: [
        {'nome': 'campo1', 'label': 'Rótulo do Campo', 'tipo': 'text', 'obrigatorio': True},
        {'nome': 'campo2', 'label': 'Campo Numérico', 'tipo': 'number', 'obrigatorio': False},
        {'nome': 'campo3', 'label': 'Ativo?', 'tipo': 'checkbox', 'obrigatorio': False},
    ],
}
```

**Tipos de campo suportados:**
- `text` - Texto livre
- `number` - Números decimais
- `checkbox` - Sim/Não (booleano)

## 📈 Próximas Melhorias

- [ ] Exibir especificações na página de detalhe do equipamento
- [ ] Filtrar equipamentos por especificações (ex: "todos com 16GB RAM")
- [ ] Relatórios com especificações
- [ ] Exportar especificações em CSV/Excel
- [ ] Validações customizadas por tipo
- [ ] Bulk import com especificações

## 📝 Exemplo de Cadastro

**Cadastrando um Notebook Avançado:**
```
ID Patrimônio: NB-2024-001
Tipo: Notebook Avançado
Marca: DELL
Modelo: XPS 15 9530

Especificações (carregadas automaticamente):
├─ Processador: Intel Core i9-13900HX ✓
├─ Memória (GB): 32 ✓
├─ Armazenamento (GB): 1024
├─ GPU: NVIDIA RTX 4080
├─ Teclado Retroiluminado: ☑ Sim
├─ Tela (polegadas): 15.6
└─ Sistema Operacional: Windows 11 Professional
```

## 🐛 Troubleshooting

**Campos não aparecem ao selecionar tipo?**
- Verifique se o JavaScript está sendo carregado (`form-dinamico-equipamento.js`)
- Abra o console do navegador (F12) e procure por erros

**Dados não são salvos?**
- Verifique se o formulário está sendo submetido corretamente
- Confira os logs do Django

**Erro 404 ao carregar campos?**
- Verifique se a URL `/equipamentos/api/campos-especificacoes/` está registrada
- Reinicie o servidor Django

---

**Versão**: 1.0  
**Data**: Agosto 2026  
**Desenvolvido por**: GitHub Copilot

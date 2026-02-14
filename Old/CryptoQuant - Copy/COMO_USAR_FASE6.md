# Como Usar a Fase 6 - Interface Visual

## Instalação

### 1. Instalar Dependências

```bash
cd CryptoQuant
pip install streamlit plotly
# Ou
pip install -r requirements.txt
```

### 2. Executar Interface

```bash
# Do diretório CryptoQuant
streamlit run app.py

# Ou do diretório pai
streamlit run CryptoQuant/app.py
```

A interface abrirá automaticamente no navegador em `http://localhost:8501`.

## Fluxo de Trabalho

### Passo 1: Configuração

1. **Carregar Dados:**
   - Opção 1: Upload CSV com colunas: `timestamp`, `open`, `high`, `low`, `close`, `volume`
   - Opção 2: Gerar dados sintéticos (para teste)

2. **Configurar Filtros:**
   - Mínimo de trades: 10
   - Mínimo trades/semana: 1.0 (seu requisito)
   - Sharpe mínimo: 0.5
   - Drawdown máximo: 50%
   - Filtros de física: ON/OFF

3. **Configurar Evolução:**
   - População: 50-200
   - Gerações: 20-100
   - Fitness alvo: 1.5-2.0

4. **Configurar Validação:**
   - Validação estatística: ON/OFF
   - Monte Carlo: ON/OFF
   - Número de simulações: 50-200

5. **Salvar Configuração:**
   - Clique em "💾 Salvar Configuração"

### Passo 2: Mineração

1. **Iniciar Mineração:**
   - Clique em "🚀 Iniciar Mineração"
   - Acompanhe estatísticas em tempo real

2. **Monitorar:**
   - Veja quantas estratégias foram geradas
   - Veja quantas passaram em cada etapa do funil
   - Veja quantas foram salvas

3. **Visualizar:**
   - Gráfico de dispersão mostra todas as estratégias salvas
   - Tabela com métricas detalhadas

4. **Parar:**
   - Clique em "🛑 Parar Mineração" quando quiser

### Passo 3: Portfólio

1. **Filtrar Estratégias:**
   - Ajuste filtros (Sharpe, trades, drawdown)
   - Veja quantas estratégias atendem aos critérios

2. **Selecionar:**
   - Selecione estratégias para o portfólio
   - Recomendado: 3-10 estratégias

3. **Otimizar:**
   - Clique em "🔧 Otimizar Portfólio"
   - Veja alocação otimizada (HRP + RMT)
   - Veja métricas do portfólio
   - Veja equity curve

## Funil Estrito

O sistema aplica funil rigoroso:

```
Estratégia Gerada
    ↓
[1] Passou no Treino (IS)? → Sharpe >= mínimo
    ↓ SIM
[2] Passou no Teste (OOS)? → Sharpe >= mínimo
    ↓ SIM
[3] Passou no Monte Carlo? → Pass rate >= 70%
    ↓ SIM
[4] Passou na Validação? → CPCV + DSR aprovados
    ↓ SIM
[5] SALVA NO DATABANK ✓
```

## Estrutura do Databank

```
data/databank/
├── strategies/              # Funções compiladas (.pkl)
│   ├── STRAT_20260126_123456_abc123.pkl
│   └── ...
├── metadata.parquet         # Metadados (métricas rápidas)
└── STRAT_*_record.json      # Registros completos
```

## Dicas

1. **Para Testes Rápidos:**
   - Use dados sintéticos
   - População pequena (20-50)
   - Poucas gerações (10-20)
   - Desative validação completa inicialmente

2. **Para Produção:**
   - Use dados reais (CSV)
   - População grande (100-200)
   - Muitas gerações (50-200)
   - Ative todas as validações

3. **Monitoramento:**
   - Acompanhe taxa de aprovação
   - Se muito baixa (< 1%), ajuste filtros
   - Se muito alta (> 10%), pode estar muito permissivo

4. **Portfólio:**
   - Selecione estratégias diversificadas
   - Evite estratégias muito correlacionadas
   - Use HRP + RMT para otimização robusta

## Troubleshooting

### Interface não atualiza
- O Streamlit atualiza automaticamente quando há mudanças
- Se necessário, recarregue a página manualmente

### Mineração muito lenta
- Reduza população e gerações
- Desative validação completa temporariamente
- Use dados menores para teste

### Erro ao carregar estratégias
- Verifique se estratégias foram salvas
- Verifique permissões da pasta `data/databank/`

### Erro de importação
- Execute: `pip install -e .`
- Verifique se está no diretório correto

## Exemplo Completo

1. Abra interface: `streamlit run app.py`
2. Aba Configuração: Gere dados sintéticos, configure filtros
3. Salve configuração
4. Aba Mineração: Inicie mineração
5. Aguarde estratégias serem encontradas
6. Aba Portfólio: Selecione melhores estratégias
7. Otimize portfólio
8. Veja equity curve

**Pronto! Você tem uma plataforma completa de mineração de estratégias!**

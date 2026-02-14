# 🐋 WhaleTracker - Análise Comparativa e Implementações

Este diretório contém análise comparativa e implementações de duas estratégias de geração de receita em criptoativos:

1. **Whale Tracking/Copy Trading em Solana** (Pump.fun)
2. **UniswapX Filler** (Market Making)

---

## 📁 Arquivos

### 📊 `ANALISE_COMPARATIVA.md`
Análise detalhada comparando as duas estratégias em termos de:
- Potencial de retorno
- Nível de risco
- Requisitos de capital
- Complexidade técnica
- Concorrência
- Recomendações

### 🐋 `whale_tracker_advanced.py`
Implementação avançada de sistema de rastreamento de baleias em Solana, incluindo:
- Monitoramento on-chain em tempo real
- Cálculo de PnL histórico de baleias
- Detecção de insiders, snipers e wash trading
- Auditoria de segurança de tokens
- Execução via Jito Bundles
- Sistema de confiança e risco

### 💰 `uniswapx_filler.py`
Implementação de sistema de Market Making para UniswapX, incluindo:
- Monitoramento de intents (ordens) pendentes
- Cálculo de lucratividade de fills
- Otimização de gas fees
- Gestão de risco de slippage
- Execução automatizada de fills lucrativos

---

## 🚀 Como Usar

### Pré-requisitos

```bash
# Instalar dependências
pip install aiohttp web3 asyncio

# Para Whale Tracker (Solana)
pip install solders anchorpy  # Se necessário

# Para UniswapX Filler
pip install web3  # Já incluído acima
```

### Configuração

Crie um arquivo `.env` na raiz do projeto:

```env
# Para Whale Tracker
SOLANA_RPC_URL=https://api.mainnet-beta.solana.com
# Ou use Helius/QuickNode para melhor performance
# SOLANA_RPC_URL=https://mainnet.helius-rpc.com/?api-key=YOUR_KEY

PRIVATE_KEY=your_private_key_here  # Opcional - deixe vazio para simulação

# Para UniswapX Filler
ETH_RPC_URL=https://eth-mainnet.g.alchemy.com/v2/YOUR_KEY
# PRIVATE_KEY=your_private_key_here  # Mesmo acima
```

### Executar Whale Tracker

```bash
cd WhaleTracker
python whale_tracker_advanced.py
```

**Modo Simulação:**
- Se `PRIVATE_KEY` não estiver configurado, o sistema roda em modo simulação
- Todas as oportunidades são detectadas e logadas, mas trades não são executados

**Modo Real:**
- Configure `PRIVATE_KEY` para executar trades reais
- ⚠️ **CUIDADO**: Use apenas com capital que pode perder

### Executar UniswapX Filler

```bash
cd WhaleTracker

# Instalar dependências
npm install
# ou
pnpm install

# Configurar variáveis de ambiente
cp .env.example .env
# Edite .env com suas chaves

# Executar
npm run dev
# ou
pnpm dev
```

**Requisitos:**
- **Capital**: Apenas os tokens de saída necessários para cada ordem (pode começar com $100-500)
- RPC de Ethereum (ou L2 como Arbitrum) - use Alchemy, Infura, etc.
- TypeScript instalado (npm install -g typescript)

---

## 📊 Comparação Rápida

| Critério | Whale Tracking | UniswapX Filler |
|----------|---------------|-----------------|
| **Retorno** | 50-500% (alto risco) | 5-25% APY (consistente) |
| **Risco** | MUITO ALTO (9/10) | MÉDIO (5/10) |
| **Capital** | $500-1,000 | $100-500 (mínimo) |
| **Complexidade** | ALTA (8/10) | MÉDIA-ALTA (6/10) |
| **Concorrência** | EXTREMAMENTE ALTA | ALTA |

---

## 🎯 Recomendação

**Para a maioria dos desenvolvedores:**

1. **Comece com Whale Tracking** (capital menor, aprendizado rápido)
2. **Evolua para UniswapX Filler** (quando tiver capital e quiser estabilidade)

**Estratégia Híbrida:**
- Use whale tracking para aprender e gerar capital inicial
- Use filler para estabilidade e escalabilidade a longo prazo

---

## ⚠️ Avisos Importantes

### Whale Tracking
- ⚠️ 70-80% dos traders perdem dinheiro
- ⚠️ Alto risco de rug pulls e scams
- ⚠️ Requer monitoramento constante
- ⚠️ Pode ser ilegal se coordenado (pump and dump)

### UniswapX Filler
- ⚠️ Requer capital significativo
- ⚠️ Competição com players institucionais
- ⚠️ Margens podem ser apertadas
- ⚠️ Depende de volume de mercado

---

## 🔧 Desenvolvimento

### Status das Implementações

**Whale Tracker:**
- ✅ Estrutura básica
- ✅ Sistema de banco de dados
- ✅ Cálculo de métricas de baleias
- ⚠️ TODO: Integração real com RPC/WebSocket
- ⚠️ TODO: Decodificação Borsh de eventos
- ⚠️ TODO: Integração com Jito Bundles
- ⚠️ TODO: Detecção avançada de wash trading

**UniswapX Filler:**
- ✅ Estrutura básica
- ✅ Cálculo de lucratividade
- ✅ Sistema de gas optimization
- ⚠️ TODO: Integração com API do UniswapX
- ⚠️ TODO: Execução real de smart contracts
- ⚠️ TODO: Integração com oráculos de preço

### Próximos Passos

1. **Whale Tracker:**
   - Implementar conexão WebSocket com Solana RPC
   - Decodificar eventos Borsh da Pump.fun
   - Integrar com Jito SDK para bundles
   - Implementar detecção de wash trading com NetworkX

2. **UniswapX Filler:**
   - Integrar com API oficial do UniswapX
   - Implementar execução de smart contracts
   - Integrar com Chainlink/CoinGecko para preços
   - Otimizar para L2s (Polygon, Arbitrum)

---

## 📚 Recursos

### Documentação
- [Solana WebSocket API](https://docs.solana.com/api/websocket)
- [Jito Bundles](https://jito.wtf/)
- [UniswapX Documentation](https://docs.uniswap.org/)
- [Pump.fun API](https://pump.fun/)

### Ferramentas
- [Helius RPC](https://www.helius.dev/) - RPC otimizado para Solana
- [QuickNode](https://www.quicknode.com/) - RPC para múltiplas blockchains
- [The Graph](https://thegraph.com/) - Indexação de dados on-chain

---

## 📝 Licença

Este código é fornecido apenas para fins educacionais. Use por sua conta e risco.

---

**Última atualização:** 25/01/2026

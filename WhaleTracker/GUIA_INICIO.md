# 🚀 Guia Passo a Passo - Como Iniciar o UniswapX Filler

## 📋 Pré-requisitos - Instalação do Zero

### Passo 1: Instalar Node.js

**Windows:**
1. Acesse: https://nodejs.org/
2. Baixe a versão **LTS** (Long Term Support) - recomendada
3. Execute o instalador
4. Marque todas as opções (inclui npm)
5. Clique em "Install"
6. Reinicie o terminal/PowerShell

**Verificar instalação:**
```bash
node --version
npm --version
```

Você deve ver algo como:
```
v20.11.0
10.2.4
```

---

### Passo 2: Instalar TypeScript Globalmente

Abra o terminal/PowerShell e execute:

```bash
npm install -g typescript
npm install -g ts-node
```

**Verificar instalação:**
```bash
tsc --version
```

Você deve ver algo como:
```
Version 5.4.5
```

---

## 🔧 Configuração do Projeto

### Passo 3: Navegar até a Pasta

```bash
cd C:\Users\tilke\OneDrive\Documents\CryptoCrazy\WhaleTracker
```

---

### Passo 4: Instalar Dependências do Projeto

```bash
npm install
```

Isso vai instalar:
- `ethers` - Para interagir com Ethereum
- `axios` - Para fazer requisições HTTP
- `dotenv` - Para carregar variáveis de ambiente
- `typescript` - Compilador TypeScript
- `ts-node` - Para executar TypeScript diretamente

**Aguarde alguns minutos** enquanto instala...

---

### Passo 5: Criar Arquivo de Configuração

Crie um arquivo chamado `.env` na pasta `WhaleTracker`:

**Windows PowerShell:**
```powershell
New-Item -Path .env -ItemType File
```

**Ou crie manualmente:**
- Clique com botão direito na pasta `WhaleTracker`
- Novo → Arquivo de Texto
- Nomeie como `.env` (com o ponto no início!)

**Conteúdo do `.env` (MODO SIMULAÇÃO):**

```env
# MODO SIMULAÇÃO - Deixe PRIVATE_KEY vazio ou não configure
# PRIVATE_KEY=

# RPC URL (pode usar público ou criar conta grátis no Alchemy)
# Opção 1: RPC público (mais lento, mas funciona)
ETH_RPC_URL=https://eth.llamarpc.com

# Opção 2: Alchemy (recomendado - grátis até certo limite)
# Crie conta em: https://www.alchemy.com/
# ETH_RPC_URL=https://eth-mainnet.g.alchemy.com/v2/SUA_CHAVE_AQUI
# ALCHEMY_API_KEY=sua_chave_aqui

# Chain ID (1 = Mainnet Ethereum)
CHAIN_ID=1
```

**IMPORTANTE:** 
- Para modo simulação, você **NÃO precisa** de `PRIVATE_KEY`
- O código vai detectar que não tem chave e rodar em modo simulação
- Não vai executar trades reais, só vai mostrar oportunidades

---

## ▶️ Executar o Código

### Passo 6: Rodar em Modo Simulação

```bash
npm run dev
```

**OU se `npm run dev` não funcionar:**

```bash
npx ts-node uniswapx-filler.ts
```

---

## 📺 O Que Você Vai Ver

Quando executar, você verá algo assim:

```
======================================================================
🚀 UNISWAPX FILLER - Sistema de Market Making
======================================================================
📊 Rede: MAINNET
💰 Lucro mínimo: 0.1%
⛽ Gas máximo: 50 Gwei
💡 Capital necessário: Apenas os tokens de saída de cada ordem!
======================================================================

🔄 Iteração #1
📡 15 ordens abertas encontradas
🎯 3 oportunidades lucrativas encontradas
✅ [SIMULAÇÃO] Fill executado:
   🪙 Token: USDC
   💰 Lucro líquido: 2.345000 USDC
   📊 Spread: 0.15%
   🎯 Confidence: 75%

📊 Estatísticas:
   Oportunidades: 3
   Fills executados: 3
   Falhas: 0
   Lucro total: 0.002345 ETH (aproximado)

🔄 Iteração #2
...
```

---

## 🎓 Entendendo o Código TypeScript

### Diferenças Básicas Python vs TypeScript

**Python:**
```python
def calcular_lucro(valor1, valor2):
    return valor1 - valor2

resultado = calcular_lucro(100, 50)
print(resultado)  # 50
```

**TypeScript:**
```typescript
function calcularLucro(valor1: number, valor2: number): number {
    return valor1 - valor2;
}

const resultado = calcularLucro(100, 50);
console.log(resultado);  // 50
```

**Principais diferenças:**
- `def` → `function`
- `:` depois do nome da variável indica o tipo
- `const` ou `let` ao invés de apenas nomear
- `console.log()` ao invés de `print()`
- Ponto e vírgula (`;`) no final (opcional, mas recomendado)

---

## 🔍 Estrutura do Código

### Arquivo Principal: `uniswapx-filler.ts`

**1. Imports (importações):**
```typescript
import { ethers } from 'ethers';  // Biblioteca para Ethereum
import axios from 'axios';         // Para requisições HTTP
import * as dotenv from 'dotenv';  // Para .env
```

**2. Configurações:**
```typescript
const NETWORKS = {
  1: { name: "MAINNET", ... }
};
```

**3. Classe Principal:**
```typescript
class UniswapXFiller {
  // Propriedades da classe
  private provider: ethers.JsonRpcProvider;
  
  // Métodos (funções)
  async fetchOpenOrders() { ... }
  async calculateFillProfitability() { ... }
  async executeFill() { ... }
  async run() { ... }
}
```

**4. Função Principal:**
```typescript
async function main() {
  const filler = new UniswapXFiller(...);
  await filler.run();
}
```

---

## 🐛 Resolução de Problemas

### Erro: "npm não é reconhecido"

**Solução:**
1. Reinicie o terminal/PowerShell
2. Verifique se Node.js está instalado: `node --version`
3. Se não funcionar, reinstale Node.js

---

### Erro: "Cannot find module 'ethers'"

**Solução:**
```bash
cd C:\Users\tilke\OneDrive\Documents\CryptoCrazy\WhaleTracker
npm install
```

---

### Erro: "ts-node não encontrado"

**Solução:**
```bash
npm install -g ts-node
```

Ou use:
```bash
npx ts-node uniswapx-filler.ts
```

---

### Erro: "Cannot find module './uniswapx-filler'"

**Solução:**
Certifique-se de estar na pasta correta:
```bash
cd C:\Users\tilke\OneDrive\Documents\CryptoCrazy\WhaleTracker
ls  # ou dir no Windows
```

Você deve ver o arquivo `uniswapx-filler.ts`

---

### Código não mostra oportunidades

**Possíveis causas:**
1. **API do UniswapX pode estar lenta** - Normal, aguarde algumas iterações
2. **Gas muito alto** - O código filtra ordens com gas alto
3. **Sem ordens lucrativas no momento** - Normal, nem sempre há oportunidades

**Solução:**
- Deixe rodando por alguns minutos
- O código roda em loop infinito, verificando a cada 10 segundos

---

## 📊 Modificando Configurações

### Alterar Lucro Mínimo

No arquivo `uniswapx-filler.ts`, procure:

```typescript
minProfitPercentage: 0.1,  // 0.1% mínimo
```

Altere para:
```typescript
minProfitPercentage: 0.05,  // 0.05% mínimo (mais oportunidades)
```

---

### Alterar Intervalo de Verificação

No final do método `run()`, procure:

```typescript
await new Promise(resolve => setTimeout(resolve, 10000)); // 10 segundos
```

Altere para:
```typescript
await new Promise(resolve => setTimeout(resolve, 5000)); // 5 segundos (mais rápido)
```

---

## 🎯 Próximos Passos

### 1. Entender o Código
- Leia o arquivo `uniswapx-filler.ts`
- Compare com Python que você conhece
- Experimente modificar valores

### 2. Adicionar Logs
Adicione mais `console.log()` para entender o fluxo:

```typescript
console.log("🔍 Analisando ordem:", order.orderHash);
```

### 3. Estudar TypeScript
- [TypeScript Handbook](https://www.typescriptlang.org/docs/handbook/intro.html)
- [TypeScript em 5 minutos](https://www.typescriptlang.org/docs/handbook/typescript-in-5-minutes.html)

---

## ✅ Checklist de Início

- [ ] Node.js instalado (`node --version` funciona)
- [ ] TypeScript instalado (`tsc --version` funciona)
- [ ] Navegou até a pasta `WhaleTracker`
- [ ] Executou `npm install`
- [ ] Criou arquivo `.env` (pode estar vazio para simulação)
- [ ] Executou `npm run dev` ou `npx ts-node uniswapx-filler.ts`
- [ ] Viu a mensagem de inicialização
- [ ] Código está rodando e mostrando iterações

---

## 🎉 Pronto!

Se você chegou até aqui e o código está rodando, **parabéns!** 🎊

Você está:
- ✅ Rodando TypeScript
- ✅ Em modo simulação (sem risco)
- ✅ Aprendendo sobre UniswapX Filler
- ✅ Pronto para evoluir!

**Dica:** Deixe rodando por alguns minutos para ver como funciona. O código vai mostrar oportunidades (ou a falta delas) em tempo real.

---

**Dúvidas?** Revise este guia ou verifique os erros comuns acima!

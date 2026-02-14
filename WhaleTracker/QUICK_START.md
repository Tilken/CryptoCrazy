# ⚡ Início Rápido - UniswapX Filler

## 🎯 Para Iniciantes em TypeScript

### Opção 1: Início Automático (Mais Fácil) 🚀

1. **Clique duas vezes no arquivo:** `INICIAR.bat`
2. **Aguarde** a instalação automática
3. **Pronto!** O código vai rodar automaticamente

---

### Opção 2: Manual (Passo a Passo) 📝

#### 1️⃣ Instalar Node.js (se ainda não tiver)

- Acesse: https://nodejs.org/
- Baixe a versão **LTS**
- Instale (Next, Next, Install)
- **Reinicie o terminal**

#### 2️⃣ Abrir Terminal na Pasta

**Windows:**
- Abra PowerShell ou CMD
- Digite:
```bash
cd C:\Users\tilke\OneDrive\Documents\CryptoCrazy\WhaleTracker
```

#### 3️⃣ Instalar TypeScript Globalmente

```bash
npm install -g typescript ts-node
```

#### 4️⃣ Instalar Dependências do Projeto

```bash
npm install
```

**Aguarde alguns minutos...**

#### 5️⃣ Criar Arquivo .env

Crie um arquivo chamado `.env` na pasta `WhaleTracker`:

**Conteúdo mínimo (MODO SIMULAÇÃO):**
```env
ETH_RPC_URL=https://eth.llamarpc.com
CHAIN_ID=1
```

**Ou deixe vazio** - o código vai usar valores padrão!

#### 6️⃣ Executar

```bash
npm run dev
```

**OU:**

```bash
npx ts-node uniswapx-filler.ts
```

---

## ✅ O Que Esperar

Você verá algo assim:

```
======================================================================
🚀 UNISWAPX FILLER - Sistema de Market Making
======================================================================
⚠️ Modo simulação - configure PRIVATE_KEY para executar trades reais
📊 Rede: MAINNET
💰 Lucro mínimo: 0.1%
⛽ Gas máximo: 50 Gwei
💡 Capital necessário: Apenas os tokens de saída de cada ordem!
======================================================================

🔄 Iteração #1
📡 12 ordens abertas encontradas
🎯 2 oportunidades lucrativas encontradas
✅ [SIMULAÇÃO] Fill executado:
   🪙 Token: USDC
   💰 Lucro líquido: 1.234000 USDC
   📊 Spread: 0.12%
   🎯 Confidence: 68%
```

---

## 🛑 Para Parar

Pressione: **Ctrl + C**

---

## ❓ Problemas Comuns

### "npm não é reconhecido"
→ Instale Node.js: https://nodejs.org/

### "Cannot find module"
→ Execute: `npm install`

### "ts-node não encontrado"
→ Execute: `npm install -g ts-node`

### Nada aparece / Sem oportunidades
→ **Normal!** Nem sempre há ordens lucrativas. Deixe rodando alguns minutos.

---

## 📚 Aprender TypeScript

**Comparação Rápida Python → TypeScript:**

| Python | TypeScript |
|--------|------------|
| `def funcao():` | `function funcao(): void` |
| `x = 10` | `const x: number = 10` |
| `print("oi")` | `console.log("oi")` |
| `import modulo` | `import { algo } from 'modulo'` |
| `async def`: | `async function` |

**Recursos:**
- [TypeScript em 5 min](https://www.typescriptlang.org/docs/handbook/typescript-in-5-minutes.html)
- [TypeScript Handbook](https://www.typescriptlang.org/docs/handbook/intro.html)

---

## 🎉 Pronto!

Se você viu a mensagem de inicialização, **está funcionando!** 🚀

Deixe rodando e observe as oportunidades aparecerem (ou não aparecerem - isso é normal!).

---

**Dúvidas?** Veja o arquivo `GUIA_INICIO.md` para mais detalhes!

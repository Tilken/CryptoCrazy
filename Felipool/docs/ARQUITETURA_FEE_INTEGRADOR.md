# Arquitetura do fee de integrador — não-custodial

**Status**: design + primeira implementação (EVM/Base). Nada em mainnet,
nenhum contrato deployado, nenhum fundo real tocado.

## A regra que não se quebra

**O principal nunca passa por nós.** O usuário assina uma transação que, no
mesmo ato, deposita a liquidez na posição *dele* e paga a fração de
integrador para o nosso endereço. Não existe momento em que o Felipool possa
reter, mover ou bloquear o capital do usuário entre transações.

Consequências de design que seguem daí:

1. O NFT/posição é mintado com `recipient = carteira do usuário`, nunca nossa.
2. Não existe endpoint que envie transação. O backend **monta e devolve**
   calldata; quem assina e transmite é a carteira.
3. O fee é cobrado sobre o **notional depositado**, nos próprios tokens do
   depósito (pro-rata nas duas pernas) — sem swap, sem rota extra, sem
   precisar de oráculo de preço na hora de cobrar.
4. O valor do fee aparece na tela antes de assinar e está no payload que a
   carteira mostra. Se o usuário recusar, nada acontece.

## Parâmetros

| Parâmetro | Valor | Onde |
|---|---|---|
| Fee de integrador | **15 bps (0,15%)** do notional depositado | `INTEGRATOR_FEE_BPS` |
| Teto de sanidade | 50 bps — acima disso o plano é recusado | `MAX_FEE_BPS` |
| Piso econômico | se o fee < custo de gás do transfer, é **zerado** | `MIN_FEE_USD` |
| Destinatário | por chain, via env | `FEE_RECIPIENT_<chainId>` |

O piso existe porque cobrar 4 centavos gastando 20 de gás destrói valor dos
dois lados. Abaixo do piso a tela mostra "fee dispensado neste tamanho".

## EVM (Uniswap v3 — Base)

O `NonfungiblePositionManager.mint()` da Uniswap **não tem** parâmetro de
fee-recipient. As três saídas reais:

### Opção A — batch atômico via EIP-5792 `wallet_sendCalls` ← **escolhida agora**

Uma lista de chamadas que a carteira executa como uma unidade:

```
1. token0.transfer(feeRecipient, fee0)      ← fee, direto do usuário
2. token1.transfer(feeRecipient, fee1)
3. token0.approve(NPM, amount0)
4. token1.approve(NPM, amount1)
5. NPM.mint({... recipient: usuário ...})   ← posição vai pro usuário
```

- **Prós**: zero contrato para deployar, zero superfície de auditoria, o fee
  é uma transferência ERC-20 comum e legível na carteira, e nós nunca
  aparecemos como destinatário da posição.
- **Contras**: `wallet_sendCalls` (EIP-5792) ainda não é universal. Em
  carteira com smart account (Coinbase Wallet na Base, por exemplo) é
  atômico de verdade; em EOA sem suporte, a carteira degrada para envio
  sequencial — o fee pode ser assinado e o mint recusado (ou vice-versa).
- **Mitigação**: detectamos suporte via `wallet_getCapabilities`. Sem
  suporte, a UI declara que serão N assinaturas e **ordena o mint primeiro**,
  para que uma desistência no meio nunca cobre fee sem entregar a posição.

### Opção B — router mínimo com fee embutido ← **caminho de produção**

Um contrato `FelipoolRouter.mintWithFee(...)` que: puxa os tokens por
`transferFrom`, separa o fee, aprova o NPM, chama `mint` com
`recipient = msg.sender` e devolve a poeira.

- **Prós**: atômico em qualquer carteira, uma assinatura só, fee garantido.
  É o que a Revert faz nos contratos `v3-utils`.
- **Contras**: exige deploy + auditoria. O contrato encosta nos fundos
  *dentro* da transação — continua não-custodial desde que não exista
  nenhuma função de saque administrativo e o saldo no fim da tx seja sempre
  zero. Essas duas propriedades viram invariante de teste antes de qualquer
  deploy.
- **Quando**: depois que o fluxo A estiver validado em testnet e houver
  orçamento de auditoria. Não nesta fase.

### Opção C — transação de fee separada ← **descartada**

Duas transações independentes. Não é atômico e o fee é trivialmente
puláve. Só serviria como "gorjeta", não como modelo de receita.

## Solana (Orca / Meteora)

Transação Solana é **atômica por construção** — não existe o problema do
EVM. Basta anexar uma instrução de transferência SPL na mesma transação:

```
ix[0..n]  open_position / increase_liquidity (Orca Whirlpool ou Meteora DLMM)
ix[n+1]   spl_token::transfer_checked(user_ata -> fee_ata, fee)
```

Uma assinatura, tudo ou nada, sem contrato nosso. Quando a Fase 1 chegar em
Solana, este é o caminho — e é mais simples que o EVM.

## O que está implementado agora

| Peça | Estado |
|---|---|
| Cálculo do fee (bps, piso, teto) | **real**, com testes |
| Resolução e **verificação on-chain** dos endereços | **real** (factory/pool/NPM conferidos por `eth_call`) |
| Tick math + alinhamento ao `tickSpacing` | **real**, testado contra a matemática já validada |
| Montagem do calldata (approve/transfer/mint) | **real** (viem `encodeFunctionData`) |
| Envio da transação | **não existe** — por design. A carteira assina. |
| Router on-chain (opção B) | **não escrito** — é a fase seguinte |
| Solana | **não implementado** — só documentado acima |

## Verificação de endereço (por que não confiamos em constante)

Endereço errado = fundo perdido. Então nenhum endereço crítico entra por
memória: o plano de mint só é emitido depois de, no RPC da chain,

1. `NPM.factory()` devolver exatamente o factory configurado;
2. `factory.getPool(token0, token1, fee)` devolver um endereço não-zero;
3. `pool.token0()` / `pool.token1()` / `pool.fee()` baterem com o pedido;
4. `pool.tickSpacing()` vir da própria pool (não de tabela local).

Qualquer divergência **recusa o plano** com o motivo. É melhor falhar alto
do que montar uma transação plausível para o endereço errado.

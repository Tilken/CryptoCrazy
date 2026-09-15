# Felipool Design System — "Instrumento de precisão on-chain"

> **Leitura obrigatória para as Fases 2 (/simulator) e 3 (/portfolio).**
> Fonte da verdade dos tokens: `src/app/globals.css`. Este documento diz
> como usá-los. Se algo aqui conflitar com um hábito seu, ganha o documento.

## 1. Filosofia

Felipool é um **instrumento de medição** para LP concentrada + hedge. Nem
cassino neon, nem banco engravatado. Referências: Linear, Vercel, Phantom,
Apple. Regras de ouro:

1. **Um acento só.** Emerald é sinal/positivo/CTA. Se tudo brilha, nada brilha.
2. **Vermelho = negativo, âmbar = aviso.** Nunca decorativos.
3. **Números são sagrados.** Todo valor numérico em `font-mono` (tabular-nums
   já é global no `body`). Texto corrido em Inter.
4. **Hairlines, não sombras.** Separação por `border-border` (white/9%) e
   degraus de fundo, não por box-shadow. A única "sombra" permitida é o glow
   emerald sutil em CTAs primários e no Wordmark.
5. **Densidade com respiro.** Dados densos, espaçamento em múltiplos de 4/8.

## 2. Tokens (globals.css)

### Fundo — quase-preto azulado (hue 255, nunca cinza puro)

| Token | Valor | Uso |
|---|---|---|
| `--background` / `bg-background` | `oklch(0.125 0.022 255)` | body, base |
| `--card` / `bg-card` | `oklch(0.15 0.022 255)` | cards, painéis (+0.025 L) |
| `--popover` / `bg-popover` | `oklch(0.175 0.022 255)` | dropdowns, tooltips (+0.05 L) |
| `--muted` / `bg-muted` | `oklch(0.2 0.022 255)` | skeletons, trilhas de slider |
| `--accent` / `bg-accent` | `oklch(0.205 0.024 255)` | hover de itens de lista/menu |

Padrão para cards "de vidro" da landing: `bg-card/40` + `border-border`,
hover `hover:bg-card hover:border-primary/30`.

### Cor semântica

| Token | Classe | Valor | Uso |
|---|---|---|---|
| `--primary` | `text-primary` `bg-primary` | `oklch(0.75 0.15 165)` | CTA, sinal, série principal |
| `--positive` | `text-positive` | = primary | P&L positivo, deltas ≥ 0 |
| `--negative` | `text-negative` | `oklch(0.68 0.17 25)` | P&L negativo, erros de dado |
| `--warning` | `text-warning` | `oklch(0.8 0.13 85)` | avisos, limiares, dados parciais |
| `--steel` | `text-steel` | `oklch(0.65 0.08 245)` | 2ª série de gráfico (comparação) |
| `--destructive` | shadcn padrão | = negative | botões destrutivos |

Séries de gráfico, **nesta ordem**: `--chart-1` emerald (principal),
`--chart-2` steel (comparação), `--chart-3` âmbar, `--chart-4` vermelho,
`--chart-5` cinza-azulado (referência/benchmark). Em SVG inline use
`stroke="var(--chart-1)"` ou os literais oklch com alpha
(`oklch(0.75 0.15 165 / 30%)`) para variações translúcidas.

### Chains (identidade discreta — dots, nunca logos grandes)

`--chain-base` #0052FF · `--chain-arbitrum` #28A0F0 · `--chain-ethereum`
#627EEA · Solana = gradiente `--chain-solana-a` #14F195 → `--chain-solana-b`
#9945FF (135deg). Sempre via componente `<ChainDot />`.

### Hairlines e radius

- Bordas: `border-border` (white/9%). Inputs: `border-input` (white/12%).
- Radius: **`rounded-xl` (12px) para cards**, **`rounded-lg` (8px) para
  inputs/botões**, `rounded-full` para pills/badges. (`--radius: 0.5rem`.)

## 3. Tipografia

Inter (`font-sans`, com `cv11`/`ss01` globais) + JetBrains Mono
(`font-mono`). `tabular-nums` é global. **Escala:**

| Papel | Classes exatas |
|---|---|
| Display (hero) | `text-5xl sm:text-6xl lg:text-7xl font-semibold tracking-tight` (48→72px) |
| H1 (título de página) | `text-3xl font-semibold tracking-tight` (30px) |
| H2 (seção) | `text-xl sm:text-2xl font-semibold tracking-tight` (20→24px) |
| H3 (card) | `text-xl font-semibold tracking-tight` ou `text-base` em cards densos |
| Body | `text-sm` (14px); parágrafos longos `leading-relaxed text-muted-foreground` |
| Caption | `text-xs text-muted-foreground` (12px) |
| **Label técnica** | **`text-label`** (utilitário: 11px, uppercase, tracking 0.08em, medium) — normalmente com `text-muted-foreground`, ou `text-primary` como eyebrow |
| Número grande | `font-mono font-medium tracking-tight` + tamanho — ou use `<StatBlock />` |

## 4. Movimento

- **Entrada de seção:** `animate-rise` (fade + translateY 14px, 400ms,
  ease-out expo). Escalone com arbitrary delay: `[animation-delay:80ms]`,
  `[animation-delay:160ms]`… `prefers-reduced-motion` já é respeitado.
- **Interações:** `transition-colors duration-150` (links/nav) ou
  `transition-all duration-200` (cards/botões). Nada acima de 200ms.
- **Skeleton:** componente `<Skeleton />` já usa `animate-shimmer`
  (varredura de luz sobre `bg-muted/60`). Não reintroduza `animate-pulse`.

## 5. Assinatura visual

- **`bg-blueprint`** — grid de 1px a cada 32px, ~2.5% de opacidade. Só em
  fundos amplos (hero da landing; opcionalmente header de página). Nunca em
  cards.
- **`<GlowLine />`** — divisor hairline com gradiente emerald. 1–2 por
  página, entre seções que merecem ênfase. Divisor comum =
  `border-t border-border`.
- **Glow de CTA:** `shadow-[0_0_32px_-8px] shadow-primary/50` apenas no CTA
  primário da página (um por página).

## 6. Componentes

### shadcn refinados (APIs intactas — não mude props)
`button` (variants default/outline/secondary/ghost/destructive/link; sizes
xs/sm/default/lg/icon\*), `card` (Card/Header/Title/Description/Action/
Content/Footer), `input`, `select`, `slider`, `skeleton`, `table`, `sonner`.
Eles já herdam os tokens novos — use-os cru, sem recolorir.

### Novos — `src/components/ui/`

**`<ChainDot chain hideName? size? className? />`** (`ui/chain-dot.tsx`)
`chain: "base" | "arbitrum" | "ethereum" | "solana"` (tipo `ChainId`
exportado). `size="sm"` (6px) para tabelas densas, `md` (8px) padrão.
`hideName` deixa só o dot (nome vai para `title` + `sr-only`).
```tsx
<ChainDot chain="base" />                      // ● Base
<ChainDot chain="solana" hideName size="sm" /> // só o dot, em pills/tabelas
```

**`<StatBlock label value hint? tone? size? align? />`** (`ui/stat-block.tsx`)
A unidade de leitura do instrumento: label `text-label` + valor mono.
`tone: "default" | "positive" | "negative" | "warning"` ·
`size: "md"`(20px)`| "lg"`(30px)`| "xl"`(36px) · `align: left|center|right`.
```tsx
<StatBlock label="Net APR (p50)" value="+14.2%" tone="positive" size="lg"
  hint="após custos" />
```
Use SEMPRE que exibir métrica com rótulo — não recrie o padrão à mão.

**`<SectionHeader eyebrow? title description? align? as? />`**
(`ui/section-header.tsx`) — eyebrow emerald + título + descrição.
`as="h1"` para topo de página (30px), default `h2` para seções.

**`<GlowLine from? />`** (`ui/glow-line.tsx`) — `from="center"` (default)
ou `"left"`.

### Novos — `src/components/brand/`

**`<Wordmark size? hideName? />`** (`brand/Wordmark.tsx`) — F em quadrado
emerald + "Felipool". `size: sm|md|lg`. Navbar usa `md`, rodapé `sm`.

**`<HonestyBadge />` / `<HonestySeal />`** (`brand/Honesty.tsx`) — o selo de
3 princípios ("Informação, não recomendação · Dados reais verificáveis ·
Você decide"). Badge = pill inline; Seal = 3 pilares em cards. O array
`HONESTY_PRINCIPLES` é exportado se precisar do texto.

### Navbar (`layout/Navbar.tsx`, client)
h-14, hairline embaixo, Wordmark à esquerda, links Home/Simulator/Portfolio
com estado ativo por rota (`usePathname`, underline emerald de 1px), CTA
"Abrir simulador" (`Button variant="outline" size="sm"`) à direita.

## 7. Receitas para as Fases 2/3

- **Página:** `<main className="mx-auto max-w-7xl px-6 py-10">` +
  `<SectionHeader as="h1" ...>` no topo. Hero de página pode usar
  `bg-blueprint` num banner com `border-b border-border`.
- **Grid de métricas:** `grid grid-cols-2 gap-6 sm:grid-cols-4` de
  `<StatBlock size="md">` dentro de um `<Card>`.
- **Tabela financeira:** `table` shadcn; células numéricas
  `font-mono text-right`; valores com sinal → `text-positive`/`text-negative`;
  chain da linha → `<ChainDot size="sm" hideName />` ao lado do par.
- **Gráfico SVG:** fundo transparente, eixo zero
  `stroke="oklch(1 0 0 / 10%)" strokeDasharray="2 6"`, série principal
  `var(--chart-1)` width 2, comparação `var(--chart-2)` width 1.5, banda de
  percentis fill emerald 9–16% de alpha, rótulos `font-mono` 9–11px. Veja
  `HeroCurve`/`SimCurves`/`FanChart` em `src/app/page.tsx` como referência.
- **Loading:** `<Skeleton className="h-8 w-32" />` espelhando o layout final.
- **Estados vazios/erro:** texto `text-sm text-muted-foreground`; erro de
  dado usa `text-negative`, nunca um card vermelho inteiro.

## 8. Proibições

- Nenhuma lib nova de UI/gráfico/animação (CSS + SVG + React puros).
- Não usar `green-500`/`red-500`/`emerald-400` etc. hardcoded — só tokens.
- Não usar box-shadow para elevação (só o glow de CTA/Wordmark descrito).
- Não colocar `bg-blueprint` em cards, nem mais de um glow por página.
- Não tocar em `src/services/**`, `src/utils/**`, `src/lib/**`.

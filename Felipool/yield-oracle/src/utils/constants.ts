// Arbitrum One Token Addresses
export const TOKENS = {
  WETH: {
    address: "0x82aF49447D8a07e3bd95BD0d56f35241523fBab1" as const,
    symbol: "WETH",
    name: "Wrapped Ether",
    decimals: 18,
  },
  USDC: {
    address: "0xaf88d065e77c8cC2239327C5EDb3A432268e5831" as const,
    symbol: "USDC",
    name: "USD Coin",
    decimals: 6,
  },
  USDT: {
    address: "0xFd086bC7CD5C481DCC9C85ebE478A1C0b69FCbb9" as const,
    symbol: "USDT",
    name: "Tether USD",
    decimals: 6,
  },
  LINK: {
    address: "0xf97f4df75117a78c1A5a0DBb814Af92458539FB4" as const,
    symbol: "LINK",
    name: "Chainlink",
    decimals: 18,
  },
  ARB: {
    address: "0x912CE59144191C1204E64559FE8253a0e49E6548" as const,
    symbol: "ARB",
    name: "Arbitrum",
    decimals: 18,
  },
  WBTC: {
    address: "0x2f2a2543B76A4166549F7aaB2e75Bef0aefC5B0f" as const,
    symbol: "WBTC",
    name: "Wrapped Bitcoin",
    decimals: 8,
  },
  wstETH: {
    address: "0x5979D7b546E38E414F7E9822514be443A4800529" as const,
    symbol: "wstETH",
    name: "Wrapped stETH",
    decimals: 18,
  },
} as const;

// Trading pairs available for LP
export const PAIRS = [
  { token0: TOKENS.WETH, token1: TOKENS.USDC, label: "WETH / USDC" },
  { token0: TOKENS.WETH, token1: TOKENS.LINK, label: "WETH / LINK" },
  { token0: TOKENS.wstETH, token1: TOKENS.WETH, label: "wstETH / WETH" },
  { token0: TOKENS.WETH, token1: TOKENS.ARB, label: "WETH / ARB" },
  { token0: TOKENS.WBTC, token1: TOKENS.WETH, label: "WBTC / WETH" },
  { token0: TOKENS.WETH, token1: TOKENS.USDT, label: "WETH / USDT" },
] as const;

// Uniswap V3 Arbitrum Addresses
export const UNISWAP = {
  FACTORY: "0x1F98431c8aD98523631AE4a59f267346ea31F984" as const,
  ROUTER: "0xE592427A0AEce92De3Edee1F18E0157C05861564" as const,
  POSITION_MANAGER: "0xC36442b4a4522E871399CD717aBDD847Ab11FE88" as const,
  QUOTER_V2: "0x61fFE014bA17989E743c5F6cB21bF9697530B21e" as const,
} as const;

// Risk levels
export const RISK_LEVELS = {
  0: { label: "Conservative", color: "text-green-400", rangeWidth: 5 },
  25: { label: "Moderate", color: "text-blue-400", rangeWidth: 15 },
  50: { label: "Balanced", color: "text-yellow-400", rangeWidth: 25 },
  75: { label: "Aggressive", color: "text-orange-400", rangeWidth: 40 },
  100: { label: "Degen", color: "text-red-400", rangeWidth: 60 },
} as const;

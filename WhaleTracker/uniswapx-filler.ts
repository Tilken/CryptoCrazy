/**
 * UniswapX Filler - Sistema de Market Making
 * Implementação baseada na documentação oficial: https://docs.uniswap.org/contracts/uniswapx/guides/createfiller
 * 
 * IMPORTANTE: Você NÃO precisa de $10k+ para começar!
 * Você só precisa ter os tokens de saída (output tokens) para cada ordem específica.
 * Pode começar com valores pequenos ($100-500) e crescer gradualmente.
 */

import { ethers } from 'ethers';
import axios from 'axios';
import * as dotenv from 'dotenv';
import * as parquet from 'parquetjs';
import * as fs from 'fs';
import * as path from 'path';

dotenv.config();

// ==========================================
// CONFIGURAÇÕES
// ==========================================

interface NetworkConfig {
  name: string;
  rpc: string;
  dutchOrderReactor: string;  // Endereço do Dutch Order Reactor
  exclusiveDutchOrderReactor: string;  // Para Limit Orders
  chainId: number;
  minProfitPercentage: number;  // Lucro mínimo em % (ex: 0.1 = 0.1%)
  maxGasPriceGwei: number;
  weth: string;  // Endereço do WETH
  quoter: string;  // Endereço do Quoter V3
}

// Endereços dos contratos UniswapX (Mainnet)
// Fonte: https://docs.uniswap.org/contracts/uniswapx/overview

// Endereços do Quoter V3 por rede
const QUOTER_V3_ADDRESSES: Record<number, string> = {
  1: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6", // Mainnet
  42161: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6", // Arbitrum
  10: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6", // Optimism
  137: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6", // Polygon
  8453: "0x3d4e44Eb1374240CE5F1B871ab261CD16335B76a", // Base
  56: "0xB048Bbc1Ee6b733FFfCFb9e9CeF7375518e25997", // BSC
  43114: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6", // Avalanche
  324: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6", // zkSync Era
  59144: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6", // Linea
  534352: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6", // Scroll
  250: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6", // Fantom
  100: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6", // Gnosis
};

// Endereços do Router V2 por rede
const ROUTER_V2_ADDRESSES: Record<number, string> = {
  1: "0x7a250d5630B4cF539739dF2C5dAcb4c659F2488D", // Mainnet
  42161: "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24", // Arbitrum
  10: "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24", // Optimism
  137: "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24", // Polygon
  8453: "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24", // Base
  56: "0x10ED43C718714eb63d5aA57B78B54704E256024E", // BSC (PancakeSwap Router)
  43114: "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24", // Avalanche
  324: "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24", // zkSync Era
  59144: "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24", // Linea
  534352: "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24", // Scroll
  250: "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24", // Fantom
  100: "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24", // Gnosis
};

// Endereços do Quoter V4 por rede
const QUOTER_V4_ADDRESSES: Record<number, string> = {
  1: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // Mainnet
  42161: "0x3972c00f7ed4885e145823eb7c655375d275a1c5", // Arbitrum
  10: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // Optimism (assumir mesmo que mainnet)
  137: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // Polygon (assumir mesmo que mainnet)
  8453: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // Base (assumir mesmo que mainnet)
  56: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // BSC (assumir mesmo que mainnet)
  43114: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // Avalanche (assumir mesmo que mainnet)
  324: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // zkSync Era (assumir mesmo que mainnet)
  59144: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // Linea (assumir mesmo que mainnet)
  534352: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // Scroll (assumir mesmo que mainnet)
  250: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // Fantom (assumir mesmo que mainnet)
  100: "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203", // Gnosis (assumir mesmo que mainnet)
};

// Função helper para obter RPC URL
function getRpcUrl(envVar?: string, fallback?: string): string {
  if (envVar && envVar.trim().length > 0 && !envVar.includes("YOUR_KEY")) {
    return envVar.trim();
  }
  if (fallback && fallback.trim().length > 0 && !fallback.includes("YOUR_KEY")) {
    return fallback.trim();
  }
  // RPC público como último recurso
  return "https://eth.llamarpc.com";
}

const NETWORKS: Record<number, NetworkConfig> = {
  1: {
    name: "MAINNET",
    rpc: getRpcUrl(process.env.ETH_RPC_URL, `https://eth-mainnet.g.alchemy.com/v2/${process.env.ALCHEMY_API_KEY}`),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 1,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 50,
    weth: "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",
    quoter: QUOTER_V3_ADDRESSES[1]
  },
  42161: {
    name: "ARBITRUM",
    rpc: getRpcUrl(process.env.ARBITRUM_RPC_URL, `https://arb-mainnet.g.alchemy.com/v2/${process.env.ALCHEMY_API_KEY}`),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 42161,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 0.1,
    weth: "0x82aF49447D8a07e3bd95BD0d56f35241523fBab1",
    quoter: QUOTER_V3_ADDRESSES[42161]
  },
  10: {
    name: "OPTIMISM",
    rpc: getRpcUrl(process.env.OPTIMISM_RPC_URL, `https://opt-mainnet.g.alchemy.com/v2/${process.env.ALCHEMY_API_KEY}`),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 10,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 0.1,
    weth: "0x4200000000000000000000000000000000000006",
    quoter: QUOTER_V3_ADDRESSES[10]
  },
  137: {
    name: "POLYGON",
    rpc: getRpcUrl(process.env.POLYGON_RPC_URL, `https://polygon-mainnet.g.alchemy.com/v2/${process.env.ALCHEMY_API_KEY}`),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 137,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 50,
    weth: "0x0d500B1d8E8eF31E21C99d1Db9A6444d3ADf1270",
    quoter: QUOTER_V3_ADDRESSES[137]
  },
  8453: {
    name: "BASE",
    rpc: getRpcUrl(process.env.BASE_RPC_URL, `https://base-mainnet.g.alchemy.com/v2/${process.env.ALCHEMY_API_KEY}`),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 8453,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 0.1,
    weth: "0x4200000000000000000000000000000000000006",
    quoter: QUOTER_V3_ADDRESSES[8453] || "0x3d4e44Eb1374240CE5F1B871ab261CD16335B76a"
  },
  56: {
    name: "BSC",
    rpc: getRpcUrl(process.env.BSC_RPC_URL, "https://bsc-dataseed1.binance.org"),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 56,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 5,
    weth: "0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c", // WBNB
    quoter: QUOTER_V3_ADDRESSES[56]
  },
  43114: {
    name: "AVALANCHE",
    rpc: getRpcUrl(process.env.AVALANCHE_RPC_URL, "https://api.avax.network/ext/bc/C/rpc"),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 43114,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 30,
    weth: "0xB31f66AA3C1e785363F0875A1B74E27b85FD66c7", // WAVAX
    quoter: QUOTER_V3_ADDRESSES[43114]
  },
  324: {
    name: "ZKSYNC_ERA",
    rpc: getRpcUrl(process.env.ZKSYNC_RPC_URL, "https://mainnet.era.zksync.io"),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 324,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 0.1,
    weth: "0x5AEa5775959fBC2557Cc8789bC1bf90A239D9a91",
    quoter: QUOTER_V3_ADDRESSES[324]
  },
  59144: {
    name: "LINEA",
    rpc: getRpcUrl(process.env.LINEA_RPC_URL, "https://rpc.linea.build"),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 59144,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 0.1,
    weth: "0xe5D7C2a44FfDDD6A115a51d449E54B10e0CEC0e0",
    quoter: QUOTER_V3_ADDRESSES[59144]
  },
  534352: {
    name: "SCROLL",
    rpc: getRpcUrl(process.env.SCROLL_RPC_URL, "https://rpc.scroll.io"),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 534352,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 0.1,
    weth: "0x5300000000000000000000000000000000000004",
    quoter: QUOTER_V3_ADDRESSES[534352]
  },
  250: {
    name: "FANTOM",
    rpc: getRpcUrl(process.env.FANTOM_RPC_URL, "https://rpc.ftm.tools"),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 250,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 50,
    weth: "0x21be370D5312f44cB42ce377BC9b8a0cEF1A4C83", // WFTM
    quoter: QUOTER_V3_ADDRESSES[250]
  },
  100: {
    name: "GNOSIS",
    rpc: getRpcUrl(process.env.GNOSIS_RPC_URL, "https://rpc.gnosischain.com"),
    dutchOrderReactor: "0x6000da47483062A0D734Ba9dc90a0E7f0c3b1a30",
    exclusiveDutchOrderReactor: "0x0000000000000000000000000000000000000000",
    chainId: 100,
    minProfitPercentage: 0.1,
    maxGasPriceGwei: 1,
    weth: "0x6A023CCd1ff6F2045C3309768eAd9E68F978f6e1", // WXDAI
    quoter: QUOTER_V3_ADDRESSES[100]
  }
};

// URLs da API UniswapX
// Tentar primeiro a API pública (se ainda existir), depois a API com autenticação
const UNISWAPX_ORDERS_API_PUBLIC = "https://api.uniswap.org/v2/orders"; // API pública (pode não funcionar mais)
const UNISWAPX_ORDERS_API = "https://trade-api.gateway.uniswap.org/v1/orders"; // API com autenticação
const UNISWAPX_LIMIT_ORDERS_API = "https://trade-api.gateway.uniswap.org/v1/orders";

// Endereço zero (ETH nativo)
const ETH_ZERO_ADDR = "0x0000000000000000000000000000000000000000";

// Mapeamento de tokens conhecidos (endereço -> símbolo)
const KNOWN_TOKENS: Record<string, { symbol: string; decimals: number }> = {
  // Mainnet Ethereum
  "0x0000000000000000000000000000000000000000": { symbol: "ETH", decimals: 18 },
  "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2": { symbol: "WETH", decimals: 18 },
  "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48": { symbol: "USDC", decimals: 6 },
  "0xdac17f958d2ee523a2206206994597c13d831ec7": { symbol: "USDT", decimals: 6 },
  "0x6b175474e89094c44da98b954eedeac495271d0f": { symbol: "DAI", decimals: 18 },
  "0x2260fac5e5542a773aa44fbcfedf7c193bc2c599": { symbol: "WBTC", decimals: 8 },
  "0x514910771af9ca656af840dff83e8264ecf986ca": { symbol: "LINK", decimals: 18 },
  "0x7fc66500c84a76ad7e9c93437bfc5ac33e2ddae9": { symbol: "AAVE", decimals: 18 },
  "0x1f9840a85d5af5bf1d1762f925bdaddc4201f984": { symbol: "UNI", decimals: 18 },
  "0x4449cd34d1eb1fedcf02a1be3834ffde8e6a6180": { symbol: "CRV", decimals: 18 },
  "0xd533a949740bb3306d119cc777fa900ba034cd52": { symbol: "CRV", decimals: 18 },
  "0x4e15361fd6b4bb609fa63c81a2be19d873717870": { symbol: "FTM", decimals: 18 },
  "0x0f5d2fb29fb7d3cfee444a200298f468908cc942": { symbol: "MANA", decimals: 18 },
  "0x9f8f72aa9304c8b593d555f12ef6589cc3a579a2": { symbol: "MKR", decimals: 18 },
  "0x408e41876cccdc0f92210600ef50372656052a38": { symbol: "REN", decimals: 18 },
  "0xc011a73ee8576fb46f5e1c5751ca3b9fe0af2a6f": { symbol: "SNX", decimals: 18 },
  "0x0bc529c00c6401aef6d220be8c6ea1667f6ad93e": { symbol: "YFI", decimals: 18 },
  "0xe41d2489571d322189246dafa5ebde1f4699f498": { symbol: "ZRX", decimals: 18 },
  "0x0d8775f648430679a709e98d2b0cb6250d2887ef": { symbol: "BAT", decimals: 18 },
  "0x1985365e9f78359a9b6ad760e32412f4a445e862": { symbol: "REP", decimals: 18 },
  "0xdd974d5c2e2928dea5f71b9825b8b646686bd200": { symbol: "KNC", decimals: 18 },
  "0x960b236a07cf122663c4303350609a66a7b288c0": { symbol: "ANT", decimals: 18 },
  "0x1494ca1f11d487c2bbe4543e90080aeba4ba3c2b": { symbol: "DPI", decimals: 18 },
  "0x8798249c2e607446efb7ad49ec89dd1865ff72b2": { symbol: "xSUSHI", decimals: 18 },
  "0x6b3595068778dd592e39a122f4f5a5cf09c90fe2": { symbol: "SUSHI", decimals: 18 },
  "0xba100000625a3754423978a60c9317c58a424e3d": { symbol: "BAL", decimals: 18 },
  "0x6810e776880c02933d47db1b9fc05908e5386b96": { symbol: "GNO", decimals: 18 },
  "0xec67005c4e498ec7f55e092bd1d35cbc47c91892": { symbol: "MLN", decimals: 18 },
  "0xbbbbca6a901c926f240b89eacb641d8aec7aeafd": { symbol: "LRC", decimals: 18 },
  "0x5d3a536e4d6dbd6114cc1ead35777bab948e3643": { symbol: "cDAI", decimals: 8 },
  "0x39aa39c021dfbae8fac545936693ac917d5e7563": { symbol: "cUSDC", decimals: 8 },
  "0x4ddc2d193948926d02f9b1fe9e1daa0718270ed5": { symbol: "cETH", decimals: 8 },
  
  // Arbitrum
  "0x82af49447d8a07e3bd95bd0d56f35241523fbab1": { symbol: "WETH", decimals: 18 },
  "0xff970a61a04b1ca14834a43f5de4533ebddb5cc8": { symbol: "USDC", decimals: 6 },
  "0xfd086bc7cd5c481dcc9c85ebe478a1c0b69fcbb9": { symbol: "USDT", decimals: 6 },
  "0xda10009cbd5d07dd0cecc66161fc93d7c9000da1": { symbol: "DAI", decimals: 18 },
  "0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f": { symbol: "WBTC", decimals: 8 },
  "0xfa7f8980b0f1e64a2062791cc3b0871572f1f7f0": { symbol: "UNI", decimals: 18 },
  "0xf97f4df75117a78c1a5a0dbb814af92458539fb4": { symbol: "LINK", decimals: 18 },
  
  // Polygon
  "0x0d500b1d8e8ef31e21c99d1db9a6444d3adf1270": { symbol: "WMATIC", decimals: 18 },
  "0x2791bca1f2de4661ed88a30c99a7a9449aa84174": { symbol: "USDC", decimals: 6 },
  "0xc2132d05d31c914a87c6611c10748aeb04b58e8f": { symbol: "USDT", decimals: 6 },
  "0x8f3cf7ad23cd3cadbd9735aff958023239c6a063": { symbol: "DAI", decimals: 18 },
  "0x1bfd67037b42cf73acf2047067bd4f2c47d9bfd6": { symbol: "WBTC", decimals: 8 },
  "0x53e0bca35ec356bd5dddfebbd1fc0fd03fabad39": { symbol: "LINK", decimals: 18 },
  "0xb33eaad8d922b1083446dc23f610c2567fb5180f": { symbol: "UNI", decimals: 18 },
  
  // Optimism
  "0x4200000000000000000000000000000000000006": { symbol: "WETH", decimals: 18 }, // Compartilhado com Base
  "0x7f5c764cbc14f9669b88837ca1490cca17c31607": { symbol: "USDC", decimals: 6 },
  "0x94b008aa00579c1307b0ef2c499ad98a8ce58e58": { symbol: "USDT", decimals: 6 },
  "0x68f180fcce6836688e9084f035309e29bf0a2095": { symbol: "WBTC", decimals: 8 },
  "0x350a791bfc2c21f9ed5d10980dad2e2638ffa7f6": { symbol: "LINK", decimals: 18 },
  
  // Base
  "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913": { symbol: "USDC", decimals: 6 },
  "0x50c5725949a6f0c72e6c4a641f24049a917e0c69": { symbol: "DAI", decimals: 18 },
  
  // BSC (Binance Smart Chain)
  "0xbb4cdb9cbd36b01bd1cbaebf2de08d9173bc095c": { symbol: "WBNB", decimals: 18 },
  "0x55d398326f99059ff775485246999027b3197955": { symbol: "USDT", decimals: 18 },
  "0x8ac76a51cc950d9822d68b83fe1ad97b32cd580d": { symbol: "USDC", decimals: 18 },
  "0x1af3f329e8be154074d8769d1ffa4ee058b1dbc3": { symbol: "DAI", decimals: 18 },
  "0x2170ed0880ac9a755fd29b2688956bd959f933f8": { symbol: "ETH", decimals: 18 },
  "0x7130d2a12b9bcbfae4f2634d864a1ee1ce3ead9c": { symbol: "BTCB", decimals: 18 },
  "0xf8a0bf9cf54bb92f17374d9e9a321e6a111a51bd": { symbol: "LINK", decimals: 18 },
  "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82": { symbol: "CAKE", decimals: 18 },
  "0x7083609fce4d1d8dc0c979aab8c869ea2c873402": { symbol: "DOT", decimals: 18 },
  "0x0d8ce2a99bb6e3b7dbdaed9eb786e1e1e2e2e2e2": { symbol: "ADA", decimals: 18 },
  
  // Avalanche
  "0xb31f66aa3c1e785363f0875a1b74e27b85fd66c7": { symbol: "WAVAX", decimals: 18 },
  "0xb97ef9ef8734c71904d8002f8b6bc66dd9c48a6e": { symbol: "USDC", decimals: 6 },
  "0x9702230a8ea53601f5cd2dc00fdbc13d4df4a8c7": { symbol: "USDT", decimals: 6 },
  "0xd586e7f844cea2f87f50152665bcbc2c279d8d70": { symbol: "DAI", decimals: 18 },
  "0x49d5c2bdffac6ce2bfdb6640f4f80f226bc10bab": { symbol: "WETH", decimals: 18 },
  "0x50b7545627a5162f82a992c33b87adc75187b218": { symbol: "WBTC", decimals: 8 },
  "0x5947bb275c521040051d82396192181b413227a3": { symbol: "LINK", decimals: 18 },
  "0x60781c2586d68229fde47564546784ab3faca982": { symbol: "PNG", decimals: 18 },
  "0x8729438eb15e2c8b576fcc6aecda6a148776c0f5": { symbol: "QI", decimals: 18 },
  
  // zkSync Era
  "0x5aea5775959fbc2557cc8789bc1bf90a239d9a91": { symbol: "WETH", decimals: 18 },
  "0x3355df6d4c9c3035724fd0e3914de96a5a83aaf4": { symbol: "USDC", decimals: 6 },
  "0x493257fd37edb34451f62edf8d2a0c418852ba4c": { symbol: "USDT", decimals: 6 },
  
  // Linea
  "0xe5d7c2a44ffddd6a115a51d449e54b10e0cec0e0": { symbol: "WETH", decimals: 18 },
  "0x176211869ca2b568f2a7d4ee941e073a821ee1ff": { symbol: "USDC", decimals: 6 },
  
  // Scroll
  "0x5300000000000000000000000000000000000004": { symbol: "WETH", decimals: 18 },
  "0x06efdbff2a14a7c8e15944d1f4a48f9f95f663a4": { symbol: "USDC", decimals: 6 },
  
  // Fantom
  "0x21be370d5312f44cb42ce377bc9b8a0cef1a4c83": { symbol: "WFTM", decimals: 18 },
  "0x04068da6c83afcfa0e13ba15a6696662335d5b75": { symbol: "USDC", decimals: 6 },
  "0x049d68029688eabf473097a2fc38ef61633a3c7a": { symbol: "USDT", decimals: 6 },
  "0x8d11ec38a3eb5e956b052f67da8bdc9bef8abf3e": { symbol: "DAI", decimals: 18 },
  "0x74b23882a30290451a17c44f4f05243b6b58c76d": { symbol: "WETH", decimals: 18 },
  "0x321162cd933e2be498cd2267a90534a804051b11": { symbol: "WBTC", decimals: 8 },
  
  // Gnosis
  "0x6a023ccd1ff6f2045c3309768ead9e68f978f6e1": { symbol: "WXDAI", decimals: 18 },
  "0xddafbb505ad214d7b80b1f830fccc89b60fb7a83": { symbol: "USDC", decimals: 6 },
  "0x4ecaba5870353805a9f068101a40e0f32ed605c6": { symbol: "USDT", decimals: 6 },
  
  // Tokens adicionais Mainnet (DeFi populares) - apenas novos tokens não duplicados
  "0x853d955acef822db058eb8505911ed77f175b99e": { symbol: "FRAX", decimals: 18 },
  "0x956f47f50a910163d8bf957cf5846d573e7f87ca": { symbol: "FEI", decimals: 18 },
  "0x5f98805a4e8be255a32880fdec7f6728c6568ba0": { symbol: "LUSD", decimals: 18 },
  "0x4fabb145d64652a948d72533023f6e7a623c7c53": { symbol: "BUSD", decimals: 18 },
  "0x8e870d67f660d95d5be530380d0ec0bd388289e1": { symbol: "USDP", decimals: 18 },
  "0x57ab1ec28d129707052df4df418d58a2d46d5f51": { symbol: "SUSD", decimals: 18 },
  "0x3472a5a71965499acd81997a54bba8d852c6e53d": { symbol: "BADGER", decimals: 18 },
  "0xc00e94cb662c3520282e6f5717214004a7f26888": { symbol: "COMP", decimals: 18 },
  "0x4e3fbd56cd56c3e72c1403e103b45db9da5b9d2b": { symbol: "CVX", decimals: 18 },
  "0x383518188c0c6d7730d91b2c03a03c837814a899": { symbol: "OHM", decimals: 9 },
  "0x64aa3364f17a4d01c6f1751fd97c2bd3d7e7f1d5": { symbol: "OHM_V2", decimals: 9 },
  "0xdb25f211ab05b1c97d595516f45794528a807ad8": { symbol: "EURS", decimals: 2 },
  "0x056fd409e1d7a124bd7017459dfea2f387b6d5cd": { symbol: "GUSD", decimals: 2 },
  "0xbc396689893d065f41bc2c6ecbee5e0085233447": { symbol: "PERP", decimals: 18 },
  "0x111111111117dc0aa78b770fa6a738034120c302": { symbol: "1INCH", decimals: 18 },
  "0xc944e90c64b2c07662a292be6244bdf05cda44a7": { symbol: "GRT", decimals: 18 },
  "0x7d1afa7b718fb893db30a3abc0cfc608aacfebb0": { symbol: "MATIC", decimals: 18 },
  "0x0f2d719407fdbeff09d87557abb7232601fd9f29": { symbol: "KNC_V2", decimals: 18 },
  
  // Meme coins e tokens populares
  "0xd2877702675e6ceb990b4a8caf0a8d7a17b7541c": { symbol: "LUNA", decimals: 18 },
  "0x95ad61b0a150d79219dcf64e1e6cc01f0b64c4ce": { symbol: "SHIB", decimals: 18 },
  "0x6982508145454ce325ddbe47a25d4ec3d2311933": { symbol: "PEPE", decimals: 18 },
  "0x4d224452801aced8b2f0aebe155379bb5d594381": { symbol: "APE", decimals: 18 },
  "0x1a92f7381b9f03921564a437210bb9396471050c": { symbol: "COCK", decimals: 18 },
  "0x4206931337dc273a630d328da6441786bfad668f": { symbol: "DOGE", decimals: 8 },
};

// ==========================================
// ABIs DOS CONTRATOS
// ==========================================

// ABI do Dutch Order Reactor (simplificado)
const DUTCH_ORDER_REACTOR_ABI = [
  "function execute((bytes,address,address,(address,uint256),(address,uint256)[],uint256,uint256,uint256,uint256,bytes32,bytes32),bytes) external",
  "function executeBatch((bytes,address,address,(address,uint256),(address,uint256)[],uint256,uint256,uint256,uint256,bytes32,bytes32)[],bytes[]) external"
];

// ABI do ERC20 (para approve e balance)
const ERC20_ABI = [
  "function decimals() view returns (uint8)",
  "function symbol() view returns (string)",
  "function balanceOf(address) view returns (uint256)",
  "function approve(address,uint256) returns (bool)",
  "function allowance(address,address) view returns (uint256)"
];

// ABI do Uniswap V3 Quoter
const QUOTER_V3_ABI = [
  "function quoteExactInputSingle(address tokenIn, address tokenOut, uint24 fee, uint256 amountIn, uint160 sqrtPriceLimitX96) view returns (uint256 amountOut)"
];

// ABI do Uniswap V2 Router (para obter amounts out)
const ROUTER_V2_ABI = [
  "function getAmountsOut(uint amountIn, address[] calldata path) view returns (uint[] memory amounts)"
];

// ABI do Uniswap V4 Quoter
const QUOTER_V4_ABI = [
  "function quote(QuoteParams memory params) external view returns (uint256 amountOut)"
];

// ==========================================
// TIPOS E INTERFACES
// ==========================================

interface UniswapXOrder {
  orderHash: string;
  encodedOrder: string;
  order: {
    info: {
      reactor: string;
      swapper: string;
      nonce: string;
      deadline: string;
      additionalValidationContract: string;
      additionalValidationData: string;
    };
    input: {
      token: string;
      amount: string;
      startAmount?: string;
      endAmount?: string;
    };
    outputs: Array<{
      token: string;
      amount: string;
      startAmount?: string;
      endAmount?: string;
      recipient: string;
    }>;
  };
  chainId: number;
  orderStatus: string;
}

interface FillOpportunity {
  order: UniswapXOrder;
  expectedProfit: bigint;
  profitPercentage: number;
  gasCostEstimate: bigint;
  netProfit: bigint;
  confidenceScore: number;
  outputToken: string;
  outputAmount: bigint;
}

// Resultado da análise de lucratividade (pode ser lucrativo ou não)
interface ProfitabilityAnalysis {
  isProfitable: boolean;
  opportunity: FillOpportunity | null;
  rejectionReason?: string;
  marketOutputAmount: bigint;
  outputAmountRequired: bigint;
  gasPriceGwei: number;
}

// Interface para dados salvos em Parquet (TODAS as ordens processadas)
interface TradingData {
  timestamp: string;
  network: string;
  chainId: number;
  orderHash: string;
  inputToken: string;
  inputTokenSymbol: string;
  inputAmount: string;
  inputAmountReadable: number;
  outputToken: string;
  outputTokenSymbol: string;
  outputAmount: string;
  outputAmountReadable: number;
  
  // Preços de mercado
  marketOutputAmount: string;
  marketOutputAmountReadable: number;
  
  // Lucratividade
  isProfitable: boolean;
  profitGross?: string;
  profitGrossReadable?: number;
  profitNet?: string;
  profitNetReadable?: number;
  profitPercentage?: number;
  
  // Razões para não ser lucrativa
  rejectionReason?: string; // "gas_too_high", "not_profitable", "below_min_profit", "market_price_too_low", etc.
  
  // Gas
  gasCostEstimate: string;
  gasCostEstimateReadable: number;
  gasPriceGwei: number;
  
  // Confidence
  confidenceScore?: number;
  
  // Dutch Auction info
  isDutchAuction: boolean;
  dutchStartAmount?: string;
  dutchEndAmount?: string;
  dutchCurrentAmount?: string;
  dutchCurrentAmountReadable?: number;
  deadline?: number;
  
  // Status
  executed: boolean;
  executionSuccess?: boolean;
  
  // Informações adicionais para análise
  normalizedSuccessfully: boolean;
  hasValidInput: boolean;
  hasValidOutput: boolean;
  
  // Métricas adicionais para ML
  spreadPercentage?: number; // Diferença percentual entre preço de mercado e ordem
  slippageEstimate?: number; // Slippage estimado (%)
  priceImpact?: number; // Impacto de preço estimado (%)
  orderSizeUsd?: number; // Tamanho da ordem em USD (estimado)
  liquidityScore?: number; // Score de liquidez (0-1)
  timeToDeadline?: number; // Tempo até deadline (segundos)
  blockNumber?: number; // Bloco atual quando processado
  
  [key: string]: any; // Index signature para compatibilidade com parquetjs
}

// ==========================================
// CLASSE PRINCIPAL: UNISWAPX FILLER
// ==========================================

interface MonitoredOrder {
  order: UniswapXOrder;
  firstSeen: number;
  lastChecked: number;
  bestProfit: number;
  bestTime: number | null;
}

class UniswapXFiller {
  private provider: ethers.JsonRpcProvider;
  private wallet: ethers.Wallet | null = null;
  private network: NetworkConfig;
  private reactorContract: ethers.Contract;
  
  // Cache
  private tokenCache: Map<string, { symbol: string; decimals: number }> = new Map();
  
  // Monitoramento de Dutch Auctions
  private monitoredOrders: Map<string, MonitoredOrder> = new Map();
  private readonly MONITOR_DURATION = 300; // Monitorar por 5 minutos
  
  // Estatísticas
  private totalOpportunities = 0;
  private totalFills = 0;
  private totalProfit = BigInt(0);
  private totalFailed = 0;
  
  // Parquet data storage
  private dataDirectory: string;
  private parquetWriter: parquet.ParquetWriter | null = null;
  private pendingData: TradingData[] = [];
  private readonly BATCH_SIZE = 10; // Salvar a cada 10 registros

  /**
   * Valida se uma private key é válida
   */
  private isValidPrivateKey(privateKey?: string): boolean {
    if (!privateKey) return false;
    
    // Remover espaços
    const trimmed = privateKey.trim();
    
    // Verificar se está vazia
    if (trimmed.length === 0) return false;
    
    // Verificar se é um placeholder comum
    const placeholders = [
      "0x...",
      "your_private_key_here",
      "SUA_CHAVE_AQUI",
      "PRIVATE_KEY",
      "..."
    ];
    
    if (placeholders.some(p => trimmed.toLowerCase().includes(p.toLowerCase()))) {
      return false;
    }
    
    // Verificar formato básico (deve começar com 0x e ter 66 caracteres)
    if (!trimmed.startsWith("0x")) return false;
    if (trimmed.length !== 66) return false;
    
    // Verificar se são apenas caracteres hexadecimais
    const hexRegex = /^0x[0-9a-fA-F]{64}$/;
    if (!hexRegex.test(trimmed)) return false;
    
    return true;
  }

  constructor(network: NetworkConfig, privateKey?: string) {
    this.network = network;
    this.provider = new ethers.JsonRpcProvider(network.rpc);
    
    // Criar diretório para dados
    this.dataDirectory = path.join(process.cwd(), 'data');
    if (!fs.existsSync(this.dataDirectory)) {
      fs.mkdirSync(this.dataDirectory, { recursive: true });
    }
    
    // Validar e inicializar wallet se private key fornecida
    if (this.isValidPrivateKey(privateKey)) {
      try {
        this.wallet = new ethers.Wallet(privateKey!, this.provider);
        console.log(`✅ Wallet conectado: ${this.wallet.address}`);
      } catch (error: any) {
        console.log(`⚠️ Erro ao criar wallet: ${error.message}`);
        console.log("⚠️ Continuando em modo simulação...");
        this.wallet = null;
      }
    } else {
      console.log("⚠️ Modo simulação - configure PRIVATE_KEY válida para executar trades reais");
      this.wallet = null;
    }
    
    // Inicializar contrato do reactor
    this.reactorContract = new ethers.Contract(
      network.dutchOrderReactor,
      DUTCH_ORDER_REACTOR_ABI,
      this.provider
    );
    
    console.log(`🚀 UniswapX Filler inicializado para ${network.name}`);
    console.log(`📊 Lucro mínimo: ${network.minProfitPercentage}%`);
    console.log(`⛽ Gas máximo: ${network.maxGasPriceGwei} Gwei`);
    console.log(`💾 Dados serão salvos em: ${this.dataDirectory}`);
  }

  /**
   * Busca ordens abertas da API UniswapX com paginação
   */
  async fetchOpenOrders(): Promise<UniswapXOrder[]> {
    try {
      const allOrders: UniswapXOrder[] = [];
      let offset = 0;
      const limit = 100; // Máximo por página
      const maxPages = 10; // Aumentado para 10 páginas para coletar mais dados durante a noite
      
      // Headers para a API UniswapX
      // A API requer x-api-key, mas vamos tentar primeiro sem ela (pode haver endpoint público)
      const headers: Record<string, string> = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Origin": "https://app.uniswap.org",
        "Referer": "https://app.uniswap.org/",
        "Content-Type": "application/json"
      };
      
      // Adicionar API key se disponível
      const apiKey = process.env.UNISWAP_API_KEY;
      const hasApiKey = apiKey && 
        apiKey.trim().length > 0 && 
        !apiKey.includes("YOUR_KEY") && 
        !apiKey.includes("your_api_key") &&
        !apiKey.includes("your_api_key_here");
      
      if (hasApiKey) {
        headers["x-api-key"] = apiKey.trim();
      }
      
      // Escolher endpoint baseado na disponibilidade de API key
      // A API pública pode não funcionar mais, mas tentamos primeiro
      let apiEndpoint = hasApiKey ? UNISWAPX_ORDERS_API : UNISWAPX_ORDERS_API_PUBLIC;
      
      // Buscar múltiplas páginas
      for (let page = 0; page < maxPages; page++) {
        // Parâmetros da API (orderStatus é obrigatório)
        const params: Record<string, any> = {
          orderStatus: "open",
          chainId: this.network.chainId.toString(),
          limit: limit.toString(),
          offset: offset.toString()
        };
        
        try {
          const response = await axios.get(apiEndpoint, { 
            params, 
            headers, 
            timeout: 30000,
            validateStatus: (status) => status < 500 // Aceitar 400/404 mas não 500+
          });
          
          if (response.status === 200) {
            // A API pode retornar { orders: [...] } ou array direto
            const orders = response.data?.orders || response.data?.data || (Array.isArray(response.data) ? response.data : []);
            
            if (!Array.isArray(orders) || orders.length === 0) {
              if (page === 0) {
                console.log(`   ℹ️ Nenhuma ordem encontrada para ${this.network.name} (chainId: ${this.network.chainId})`);
              }
              break; // Não há mais ordens
            }
            
            allOrders.push(...(orders as UniswapXOrder[]));
            
            // Se retornou menos que o limite, não há mais páginas
            if (orders.length < limit) {
              break;
            }
            
            offset += limit;
          } else if (response.status === 400) {
            // Bad Request - mostrar detalhes do erro
            const errorMsg = response.data?.message || response.data?.error || JSON.stringify(response.data);
            console.error(`❌ Erro 400 na API para ${this.network.name}: ${errorMsg}`);
            console.error(`   Parâmetros enviados: ${JSON.stringify(params)}`);
            break;
          } else if (response.status === 403) {
            // Forbidden - API key necessária ou bloqueio
            const errorMsg = response.data?.message || response.data?.error || "Forbidden";
            if (page === 0) {
              if (!hasApiKey) {
                // Se estava tentando API pública e deu 403, tentar com endpoint autenticado se tiver API key
                if (apiEndpoint === UNISWAPX_ORDERS_API_PUBLIC && apiKey && apiKey.trim().length > 0) {
                  // Tentar novamente com API key no próximo loop
                  headers["x-api-key"] = apiKey.trim();
                  apiEndpoint = UNISWAPX_ORDERS_API;
                  console.log(`   ⚠️ API pública bloqueada, tentando com API key...`);
                  continue; // Tentar novamente
                } else {
                  console.error(`❌ Erro 403 na API para ${this.network.name}: API key necessária`);
                  console.error(`   💡 Configure UNISWAP_API_KEY no arquivo .env`);
                  console.error(`   💡 Obtenha uma API key em: https://developers.uniswap.org/portal`);
                  console.error(`   ⚠️ Esta rede será pulada até que uma API key seja configurada`);
                }
              } else {
                console.error(`❌ Erro 403 na API para ${this.network.name}: ${errorMsg}`);
                console.error(`   ⚠️ API key pode estar inválida ou expirada`);
                console.error(`   ⚠️ Verifique se a API key está correta no arquivo .env`);
              }
            }
            break;
          } else if (response.status === 404) {
            // Not Found - pode ser que a rede não tenha ordens ou não seja suportada
            if (page === 0) {
              console.log(`   ℹ️ Nenhuma ordem encontrada para ${this.network.name} (chainId: ${this.network.chainId})`);
            }
            break;
          } else {
            // Outro erro
            const errorMsg = response.data?.message || response.data?.error || "";
            console.error(`❌ Erro ${response.status} na API para ${this.network.name}${errorMsg ? `: ${errorMsg}` : ''}`);
            break;
          }
        } catch (error: any) {
          // Se erro na página, mostrar detalhes apenas na primeira vez
          if (page === 0) {
            if (error.response) {
              const status = error.response.status;
              const errorData = error.response.data;
              console.error(`❌ Erro ao buscar ordens para ${this.network.name} (chainId: ${this.network.chainId}):`);
              console.error(`   Status: ${status}`);
              console.error(`   Mensagem: ${errorData?.message || errorData?.error || error.message}`);
              if (errorData) {
                console.error(`   Detalhes: ${JSON.stringify(errorData).substring(0, 200)}`);
              }
            } else {
              console.error(`❌ Erro de rede ao buscar ordens para ${this.network.name}: ${error.message}`);
            }
          }
          break;
        }
      }
      
      // Log da estrutura para debug (apenas primeira vez)
      if (allOrders.length > 0 && this.totalOpportunities === 0) {
        console.log(`\n📋 Estrutura da primeira ordem recebida (debug):`);
        console.log(JSON.stringify(allOrders[0], null, 2).substring(0, 2000));
      }
      
      return allOrders;
    } catch (error: any) {
      console.error(`❌ Erro ao buscar ordens: ${error.message}`);
      if (error.response) {
        console.error(`   Status: ${error.response.status}`);
        console.error(`   Data: ${JSON.stringify(error.response.data)}`);
      }
      return [];
    }
  }

  /**
   * Obtém informações de um token (com cache)
   */
  async getTokenInfo(tokenAddress: string): Promise<{ symbol: string; decimals: number }> {
    const cacheKey = tokenAddress.toLowerCase();
    
    // Verificar cache primeiro
    if (this.tokenCache.has(cacheKey)) {
      return this.tokenCache.get(cacheKey)!;
    }
    
    // Verificar tokens conhecidos
    const knownToken = KNOWN_TOKENS[tokenAddress] || KNOWN_TOKENS[cacheKey];
    if (knownToken) {
      this.tokenCache.set(cacheKey, knownToken);
      return knownToken;
    }
    
    // ETH nativo
    if (tokenAddress === ETH_ZERO_ADDR || cacheKey === ETH_ZERO_ADDR.toLowerCase()) {
      const info = { symbol: "ETH", decimals: 18 };
      this.tokenCache.set(cacheKey, info);
      return info;
    }
    
    // Tentar buscar on-chain
    try {
      const tokenContract = new ethers.Contract(tokenAddress, ERC20_ABI, this.provider);
      const [symbol, decimals] = await Promise.all([
        tokenContract.symbol(),
        tokenContract.decimals()
      ]);
      
      const info = { symbol: symbol as string, decimals: Number(decimals) };
      this.tokenCache.set(cacheKey, info);
      return info;
    } catch (error) {
      // Fallback: usar endereço encurtado
      const info = { symbol: `${tokenAddress.slice(0, 6)}...`, decimals: 18 };
      this.tokenCache.set(cacheKey, info);
      return info;
    }
  }

  /**
   * Obtém quote do Uniswap V2
   */
  private async getV2Quote(
    tokenIn: string,
    tokenOut: string,
    amountIn: bigint
  ): Promise<bigint> {
    try {
      const routerV2Address = ROUTER_V2_ADDRESSES[this.network.chainId];
      if (!routerV2Address) {
        return BigInt(0);
      }
      
      const routerContract = new ethers.Contract(
        routerV2Address,
        ROUTER_V2_ABI,
        this.provider
      );
      
      // Converter ETH nativo para WETH
      const tIn = tokenIn === ETH_ZERO_ADDR ? this.network.weth : ethers.getAddress(tokenIn);
      const tOut = tokenOut === ETH_ZERO_ADDR ? this.network.weth : ethers.getAddress(tokenOut);
      
      const path = [tIn, tOut];
      const amounts = await routerContract.getAmountsOut(amountIn, path);
      
      if (amounts && amounts.length >= 2) {
        return BigInt(amounts[1].toString());
      }
      
      return BigInt(0);
    } catch (error) {
      return BigInt(0);
    }
  }

  /**
   * Obtém melhor quote do Uniswap V3 testando múltiplas fees
   */
  private async getV3Quote(
    tokenIn: string,
    tokenOut: string,
    amountIn: bigint
  ): Promise<{ amountOut: bigint; fee: number }> {
    try {
      const quoterContract = new ethers.Contract(
        this.network.quoter,
        QUOTER_V3_ABI,
        this.provider
      );
      
      // Converter ETH nativo para WETH
      const tIn = tokenIn === ETH_ZERO_ADDR ? this.network.weth : ethers.getAddress(tokenIn);
      const tOut = tokenOut === ETH_ZERO_ADDR ? this.network.weth : ethers.getAddress(tokenOut);
      
      // Testar múltiplas fees (0.01%, 0.05%, 0.3%, 1%)
      const fees = [100, 500, 3000, 10000];
      const promises = fees.map(async (fee) => {
        try {
          const amountOut = await quoterContract.quoteExactInputSingle(
            tIn,
            tOut,
            fee,
            amountIn,
            0
          );
          return { amountOut: BigInt(amountOut.toString()), fee };
        } catch {
          return { amountOut: BigInt(0), fee };
        }
      });
      
      const results = await Promise.all(promises);
      
      // Encontrar melhor quote
      let bestOut = BigInt(0);
      let bestFee = 0;
      
      for (const res of results) {
        if (res.amountOut > bestOut) {
          bestOut = res.amountOut;
          bestFee = res.fee;
        }
      }
      
      return { amountOut: bestOut, fee: bestFee };
    } catch (error: any) {
      return { amountOut: BigInt(0), fee: 0 };
    }
  }

  /**
   * Obtém melhor quote testando V2, V3 e V4 (retorna o maior)
   */
  private async getBestQuote(
    tokenIn: string,
    tokenOut: string,
    amountIn: bigint
  ): Promise<{ amountOut: bigint; fee: number; source: string }> {
    const quotes: Array<{ amountOut: bigint; fee: number; source: string }> = [];
    
    // Tentar V2
    try {
      const v2Quote = await this.getV2Quote(tokenIn, tokenOut, amountIn);
      if (v2Quote > BigInt(0)) {
        quotes.push({ amountOut: v2Quote, fee: 3000, source: "V2" }); // V2 tem fee de 0.3%
      }
    } catch (error) {
      // Ignorar erro
    }
    
    // Tentar V3
    try {
      const v3Quote = await this.getV3Quote(tokenIn, tokenOut, amountIn);
      if (v3Quote.amountOut > BigInt(0)) {
        quotes.push({ ...v3Quote, source: "V3" });
      }
    } catch (error) {
      // Ignorar erro
    }
    
    // Tentar V4 (se disponível)
    try {
      const quoterV4Address = QUOTER_V4_ADDRESSES[this.network.chainId];
      if (quoterV4Address) {
        // V4 Quoter requer estrutura mais complexa - por enquanto pular
        // TODO: Implementar quando tiver acesso ao ABI completo
      }
    } catch (error) {
      // Ignorar erro
    }
    
    // Retornar melhor quote
    if (quotes.length === 0) {
      return { amountOut: BigInt(0), fee: 0, source: "NONE" };
    }
    
    const best = quotes.reduce((best, current) => 
      current.amountOut > best.amountOut ? current : best
    );
    
    return best;
  }

  /**
   * Calcula o preço atual de um token testando V2, V3 e V4
   */
  async getCurrentMarketPrice(
    tokenIn: string,
    tokenOut: string,
    amountIn: bigint
  ): Promise<bigint> {
    const quote = await this.getBestQuote(tokenIn, tokenOut, amountIn);
    if (quote.amountOut === BigInt(0)) {
      // Log para debug
      const inputInfo = await this.getTokenInfo(tokenIn);
      const outputInfo = await this.getTokenInfo(tokenOut);
      console.log(`   ⚠️ Nenhum quote encontrado para ${inputInfo.symbol} -> ${outputInfo.symbol} (tentou V2, V3)`);
    }
    return quote.amountOut;
  }

  /**
   * Tenta extrair informações do encodedOrder (hex)
   */
  private decodeEncodedOrder(encodedOrder: string): { inputToken?: string; inputAmount?: string } | null {
    try {
      if (!encodedOrder || !encodedOrder.startsWith("0x")) {
        return null;
      }
      
      // O encodedOrder contém os dados da ordem em formato ABI-encoded
      // Vamos tentar extrair informações básicas
      // Nota: Esta é uma decodificação simplificada - para produção, use o SDK oficial
      
      // O formato geralmente tem:
      // - Input token (address, 20 bytes = 40 hex chars + 0x = 42 chars, offset ~130)
      // - Input amount (uint256, 32 bytes = 64 hex chars)
      
      // Tentar encontrar endereços (começam com 0x e têm 42 caracteres)
      const addressRegex = /0x[a-fA-F0-9]{40}/g;
      const addresses = encodedOrder.match(addressRegex);
      
      // Tentar encontrar valores grandes (provavelmente amounts)
      // Procurar por padrões que parecem ser valores
      
      if (addresses && addresses.length >= 2) {
        // Primeiro endereço geralmente é o input token
        // Segundo pode ser output token ou outro campo
        return {
          inputToken: addresses[0],
          inputAmount: undefined // Precisaria decodificar ABI para pegar amount
        };
      }
      
      return null;
    } catch (error) {
      return null;
    }
  }

  /**
   * Valida se uma ordem tem a estrutura esperada
   */
  private isValidOrder(order: any): boolean {
    try {
      // Verificar se tem a estrutura básica
      if (!order) return false;
      
      // Pode ter order.order ou order direto
      const orderData = order.order || order;
      
      if (!orderData) return false;
      
      // Verificar outputs (sempre necessário)
      const outputs = orderData.outputs || order.outputs;
      if (!outputs || outputs.length === 0) return false;
      if (!outputs[0].token) return false;
      
      // Input pode estar em vários lugares ou no encodedOrder
      const hasInput = orderData.input || orderData.tokenIn || order.encodedOrder;
      
      return hasInput !== undefined;
    } catch (error) {
      return false;
    }
  }

  /**
   * Normaliza uma ordem para o formato esperado
   */
  private async normalizeOrder(order: any): Promise<UniswapXOrder | null> {
    try {
      // Se já está no formato correto
      if (order.order && order.order.input && order.order.outputs) {
        return order as UniswapXOrder;
      }
      
      // Tentar normalizar de diferentes formatos
      const orderData = order.order || order;
      
      if (!this.isValidOrder(order)) {
        return null;
      }
      
      // Tentar obter outputs
      let outputs = orderData.outputs || order.outputs;
      if (!outputs || outputs.length === 0) {
        // Tentar formato alternativo
        if (orderData.tokenOut) {
          outputs = [{
            token: orderData.tokenOut,
            amount: orderData.amountOut || orderData.endAmount || "0",
            startAmount: orderData.startAmount,
            endAmount: orderData.endAmount,
            recipient: orderData.recipient || orderData.swapper || ""
          }];
        } else {
          return null;
        }
      }
      
      // Tentar obter input de várias fontes
      let input = orderData.input;
      
      if (!input) {
        // Tentar formato alternativo
        if (orderData.tokenIn) {
          input = {
            token: orderData.tokenIn,
            amount: orderData.amountIn || "0",
            startAmount: orderData.startAmount,
            endAmount: orderData.endAmount
          };
        } else if (order.encodedOrder) {
          // Tentar extrair do encodedOrder manualmente
          // O encodedOrder geralmente tem o input token em posições específicas
          // Vamos procurar por endereços no encodedOrder
          const addressMatches = order.encodedOrder.match(/0x[a-fA-F0-9]{40}/g);
          if (addressMatches && addressMatches.length >= 2) {
            // Primeiro endereço geralmente é o input token
            // Segundo pode ser output token ou outro campo
            const potentialInputToken = addressMatches[0];
            
            // Verificar se não é o mesmo que o output token
            if (potentialInputToken.toLowerCase() !== outputs[0].token.toLowerCase()) {
              input = {
                token: potentialInputToken,
                // NÃO usar output amount como input amount - são tokens diferentes!
                // Tentar extrair do encodedOrder ou usar placeholder que será validado depois
                amount: "0" // Será calculado via Quoter reverso se necessário
              };
              console.log(`   ℹ️ Input token extraído do encodedOrder: ${potentialInputToken.slice(0, 10)}...`);
              console.log(`   ⚠️ Input amount não extraído - será estimado via Quoter`);
            } else {
              // Se for o mesmo, tentar próximo endereço
              if (addressMatches.length >= 3) {
                input = {
                  token: addressMatches[1],
                  amount: "0" // Será calculado via Quoter reverso
                };
                console.log(`   ℹ️ Input token extraído do encodedOrder (alternativo): ${addressMatches[1].slice(0, 10)}...`);
                console.log(`   ⚠️ Input amount não extraído - será estimado via Quoter`);
              } else {
                // Não conseguiu extrair input token corretamente
                console.log(`   ⚠️ Não foi possível extrair input token do encodedOrder`);
                return null; // Pular esta ordem
              }
            }
          } else {
            // Não conseguiu extrair input do encodedOrder
            console.log(`   ⚠️ Não foi possível extrair input do encodedOrder - pulando ordem`);
            return null; // Pular esta ordem se não conseguir extrair input
          }
        } else {
          return null;
        }
      }
      
      // Se input amount não foi extraído, tentar estimar via Quoter reverso
      // (dado o output amount, qual input amount seria necessário?)
      if (!input.amount || input.amount === "0") {
        try {
          // Tentar estimar input amount usando Quoter reverso
          // Isso é uma aproximação - o ideal seria decodificar o encodedOrder corretamente
          const outputAmount = BigInt(outputs[0].startAmount || outputs[0].amount || "0");
          if (outputAmount > 0) {
            // Fazer quote reverso: outputToken -> inputToken
            // Nota: Isso é uma estimativa aproximada
            const reverseQuote = await this.getBestQuote(
              outputs[0].token, // output token como input
              input.token,      // input token como output
              outputAmount      // usar output amount como base
            );
            
            if (reverseQuote.amountOut > 0) {
              input.amount = reverseQuote.amountOut.toString();
              console.log(`   ℹ️ Input amount estimado via Quoter reverso: ${input.amount}`);
            } else {
              console.log(`   ⚠️ Não foi possível estimar input amount - pulando ordem`);
              return null;
            }
          } else {
            console.log(`   ⚠️ Output amount inválido - pulando ordem`);
            return null;
          }
        } catch (error) {
          console.log(`   ⚠️ Erro ao estimar input amount: ${error} - pulando ordem`);
          return null;
        }
      }
      
      // Validar que input amount não é absurdo (não pode ser maior que 1e30)
      const inputAmountBigInt = BigInt(input.amount);
      const MAX_REASONABLE_AMOUNT = BigInt("1000000000000000000000000000000"); // 1e30
      if (inputAmountBigInt > MAX_REASONABLE_AMOUNT) {
        console.log(`   ⚠️ Input amount absurdo detectado (${input.amount}) - pulando ordem`);
        return null;
      }
      
      // Construir info
      const info = orderData.info || order.info || {
        reactor: orderData.reactor || order.reactor || "",
        swapper: orderData.swapper || outputs[0]?.recipient || "",
        nonce: orderData.nonce || "0",
        deadline: orderData.deadline || order.deadline || "0",
        additionalValidationContract: orderData.additionalValidationContract || "",
        additionalValidationData: orderData.additionalValidationData || ""
      };
      
      return {
        orderHash: order.orderHash || order.hash || "",
        encodedOrder: order.encodedOrder || order.encoded || "",
        order: {
          info,
          input,
          outputs
        },
        chainId: order.chainId || this.network.chainId,
        orderStatus: order.orderStatus || order.status || "open"
      };
    } catch (error: any) {
      console.error(`❌ Erro ao normalizar ordem: ${error.message}`);
      return null;
    }
  }

  /**
   * Calcula o preço atual na Dutch Auction baseado no tempo
   */
  private calculateDutchAuctionPrice(
    startAmount: bigint,
    endAmount: bigint,
    startTime: number,
    endTime: number
  ): bigint {
    const now = Math.floor(Date.now() / 1000);
    
    if (endTime === 0 || startTime === 0) {
      return startAmount; // Sem decay válido
    }
    
    if (now <= startTime) {
      return startAmount; // Ainda não começou
    }
    
    if (now >= endTime) {
      return endAmount; // Já terminou
    }
    
    // Decay linear: price = startAmount - (startAmount - endAmount) * (elapsed / duration)
    const duration = endTime - startTime;
    const elapsed = now - startTime;
    
    if (duration <= 0) {
      return startAmount;
    }
    
    const delta = startAmount - endAmount;
    const decay = (delta * BigInt(elapsed)) / BigInt(duration);
    
    return startAmount - decay;
  }

  /**
   * Calcula quando uma Dutch Auction ficará lucrativa (se ficar)
   */
  private calculateProfitabilityTime(
    startAmount: bigint,
    endAmount: bigint,
    startTime: number,
    endTime: number,
    marketPrice: bigint
  ): number | null {
    // Se o preço de mercado já é maior que o endAmount, pode ser lucrativo
    if (marketPrice > endAmount) {
      // Calcular quando o preço da auction ficará igual ao mercado
      // marketPrice = startAmount - (startAmount - endAmount) * (elapsed / duration)
      // elapsed = (startAmount - marketPrice) * duration / (startAmount - endAmount)
      
      if (startAmount <= endAmount || startTime === 0 || endTime === 0) {
        return null;
      }
      
      const duration = endTime - startTime;
      const delta = startAmount - endAmount;
      
      if (delta === BigInt(0) || duration <= 0) {
        return null;
      }
      
      if (marketPrice >= startAmount) {
        return startTime; // Já é lucrativo agora
      }
      
      if (marketPrice <= endAmount) {
        return null; // Nunca será lucrativo
      }
      
      // Calcular tempo quando ficará lucrativo
      const priceDiff = startAmount - marketPrice;
      const elapsed = Number((priceDiff * BigInt(duration)) / delta);
      const profitableTime = startTime + elapsed;
      
      // Verificar se está dentro do período da auction
      if (profitableTime >= startTime && profitableTime <= endTime) {
        return profitableTime;
      }
    }
    
    return null;
  }

  /**
   * Analisa lucratividade de uma ordem (retorna análise completa, lucrativa ou não)
   */
  async analyzeOrderProfitability(order: any, checkFuture: boolean = true): Promise<ProfitabilityAnalysis | null> {
    try {
      // Normalizar ordem primeiro
      const normalizedOrder = await this.normalizeOrder(order);
      if (!normalizedOrder) {
        return {
          isProfitable: false,
          opportunity: null,
          rejectionReason: "normalization_failed",
          marketOutputAmount: BigInt(0),
          outputAmountRequired: BigInt(0),
          gasPriceGwei: 0
        };
      }
      
      const orderHash = normalizedOrder.orderHash || normalizedOrder.encodedOrder.slice(0, 20);
      const now = Math.floor(Date.now() / 1000);
      
      // Agora usar a ordem normalizada
      const inputToken = normalizedOrder.order.input.token;
      const outputToken = normalizedOrder.order.outputs[0].token;
      const inputAmount = BigInt(normalizedOrder.order.input.amount);
      
      // Obter preço de mercado atual (REAL agora!)
      const marketOutputAmount = await this.getCurrentMarketPrice(
        inputToken,
        outputToken,
        inputAmount
      );
      
      if (marketOutputAmount === BigInt(0)) {
        // Não conseguiu obter preço
        return {
          isProfitable: false,
          opportunity: null,
          rejectionReason: "market_price_unavailable",
          marketOutputAmount: BigInt(0),
          outputAmountRequired: BigInt(0),
          gasPriceGwei: 0
        };
      }
      
      // Calcular output amount esperado (considerando decay para Dutch Orders)
      let outputAmountRequired = BigInt(normalizedOrder.order.outputs[0].startAmount || normalizedOrder.order.outputs[0].amount || "0");
      let deadline = parseInt(normalizedOrder.order.info.deadline || "0");
      
      // Se for Dutch Order, calcular preço atual baseado no tempo
      if (normalizedOrder.order.outputs[0].startAmount && normalizedOrder.order.outputs[0].endAmount) {
        const startAmount = BigInt(normalizedOrder.order.outputs[0].startAmount);
        const endAmount = BigInt(normalizedOrder.order.outputs[0].endAmount);
        
        // Tentar extrair startTime e endTime do encodedOrder ou usar deadline
        // Por enquanto, usar deadline como endTime e assumir startTime = agora - pequeno offset
        const endTime = deadline > 0 ? deadline : now + 3600; // Se não tem deadline, assumir 1h
        const startTime = endTime - 3600; // Assumir que começou 1h atrás (pode ser extraído do encodedOrder)
        
        // Calcular preço atual na Dutch Auction
        outputAmountRequired = this.calculateDutchAuctionPrice(startAmount, endAmount, startTime, endTime);
        
        // Se não é lucrativo agora, verificar se ficará lucrativo no futuro
        if (checkFuture && marketOutputAmount <= outputAmountRequired && deadline > now) {
          const profitableTime = this.calculateProfitabilityTime(
            startAmount,
            endAmount,
            startTime,
            endTime,
            marketOutputAmount
          );
          
            if (profitableTime) {
              // Adicionar ao monitoramento
              if (!this.monitoredOrders.has(orderHash)) {
                this.monitoredOrders.set(orderHash, {
                  order: normalizedOrder,
                  firstSeen: now,
                  lastChecked: now,
                  bestProfit: 0,
                  bestTime: profitableTime
                });
                console.log(`   ⏰ Ordem será lucrativa em ~${Math.max(0, profitableTime - now)}s - adicionada ao monitoramento`);
              }
            // Estimar custo de gas antes de retornar
            const gasPrice = await this.provider.getFeeData();
            const gasPriceGwei = Number(gasPrice.gasPrice) / 1e9;
            
            return {
              isProfitable: false,
              opportunity: null,
              rejectionReason: "dutch_auction_monitoring",
              marketOutputAmount,
              outputAmountRequired,
              gasPriceGwei
            }; // Não é lucrativo agora, mas será monitorada
          }
        }
      }
      
      // Estimar custo de gas primeiro (precisamos para análise completa)
      const gasPrice = await this.provider.getFeeData();
      const gasPriceGwei = Number(gasPrice.gasPrice) / 1e9;
      
      // Log detalhado para debug
      const outputTokenInfo = await this.getTokenInfo(outputToken);
      const marketReadable = Number(marketOutputAmount) / Math.pow(10, outputTokenInfo.decimals);
      const requiredReadable = Number(outputAmountRequired) / Math.pow(10, outputTokenInfo.decimals);
      const diffReadable = marketReadable - requiredReadable;
      const diffPercent = requiredReadable > 0 ? (diffReadable / requiredReadable) * 100 : 0;
      
      console.log(`   💰 Preço mercado: ${marketReadable.toFixed(6)} ${outputTokenInfo.symbol}`);
      console.log(`   📋 Preço requerido: ${requiredReadable.toFixed(6)} ${outputTokenInfo.symbol}`);
      console.log(`   📊 Diferença: ${diffReadable >= 0 ? '+' : ''}${diffReadable.toFixed(6)} (${diffPercent >= 0 ? '+' : ''}${diffPercent.toFixed(2)}%)`);
      
      // Calcular lucro bruto
      if (marketOutputAmount <= outputAmountRequired) {
        // Verificar se está sendo monitorada
        if (this.monitoredOrders.has(orderHash)) {
          const monitored = this.monitoredOrders.get(orderHash)!;
          monitored.lastChecked = now;
          return {
            isProfitable: false,
            opportunity: null,
            rejectionReason: "market_price_too_low",
            marketOutputAmount,
            outputAmountRequired,
            gasPriceGwei
          }; // Ainda não é lucrativo, continuar monitorando
        }
        return {
          isProfitable: false,
          opportunity: null,
          rejectionReason: "market_price_too_low",
          marketOutputAmount,
          outputAmountRequired,
          gasPriceGwei
        }; // Não é lucrativo
      }
      
      const profitGross = marketOutputAmount - outputAmountRequired;
      
      if (gasPriceGwei > this.network.maxGasPriceGwei) {
        return {
          isProfitable: false,
          opportunity: null,
          rejectionReason: "gas_too_high",
          marketOutputAmount,
          outputAmountRequired,
          gasPriceGwei
        };
      }
      
      // Estimar gas necessário (swap típico: ~180k gas)
      const estimatedGas = BigInt(180000);
      const gasCostWei = estimatedGas * BigInt(Math.floor(gasPriceGwei * 1e9));
      
      // outputTokenInfo já foi obtido acima para os logs
      
      // Converter gas cost para o token de saída
      let gasCostInOutputToken = gasCostWei;
      if (outputToken !== ETH_ZERO_ADDR) {
        // Converter gas cost (em ETH/wei) para o token de saída
        // Fazer quote: ETH -> outputToken usando o mesmo amount de gas
        try {
          const gasCostQuote = await this.getBestQuote(
            this.network.weth, // WETH como input
            outputToken,        // Token de saída
            gasCostWei         // Amount de gas em wei
          );
          gasCostInOutputToken = gasCostQuote.amountOut;
          if (gasCostInOutputToken === BigInt(0)) {
            // Se não conseguiu converter, usar estimativa conservadora
            gasCostInOutputToken = gasCostWei / BigInt(2);
            console.log(`   ⚠️ Não conseguiu converter gas cost - usando estimativa conservadora`);
          }
        } catch (error) {
          // Se falhar, usar estimativa conservadora
          gasCostInOutputToken = gasCostWei / BigInt(2);
          console.log(`   ⚠️ Erro ao converter gas cost: ${error} - usando estimativa conservadora`);
        }
      }
      
      const gasCostReadable = Number(gasCostInOutputToken) / Math.pow(10, outputTokenInfo.decimals);
      console.log(`   ⛽ Gas cost: ${gasCostReadable.toFixed(6)} ${outputTokenInfo.symbol}`);
      
      // Lucro líquido
      const netProfit = profitGross - gasCostInOutputToken;
      const netProfitReadable = Number(netProfit) / Math.pow(10, outputTokenInfo.decimals);
      
      const profitGrossReadable = Number(profitGross) / Math.pow(10, outputTokenInfo.decimals);
      console.log(`   💵 Lucro bruto: ${profitGrossReadable.toFixed(6)} ${outputTokenInfo.symbol}`);
      console.log(`   💵 Lucro líquido: ${netProfitReadable.toFixed(6)} ${outputTokenInfo.symbol}`);
      
      if (netProfit <= 0) {
        console.log(`   ❌ Lucro líquido negativo ou zero`);
        return {
          isProfitable: false,
          opportunity: null,
          rejectionReason: "net_profit_negative",
          marketOutputAmount,
          outputAmountRequired,
          gasPriceGwei
        };
      }
      
      // Calcular porcentagem de lucro
      const profitPercentage = (Number(netProfit) / Number(outputAmountRequired)) * 100;
      console.log(`   📈 Lucro percentual: ${profitPercentage.toFixed(2)}% (mínimo: ${this.network.minProfitPercentage}%)`);
      
      if (profitPercentage < this.network.minProfitPercentage) {
        console.log(`   ❌ Lucro abaixo do mínimo (${profitPercentage.toFixed(2)}% < ${this.network.minProfitPercentage}%)`);
        return {
          isProfitable: false,
          opportunity: null,
          rejectionReason: "below_min_profit",
          marketOutputAmount,
          outputAmountRequired,
          gasPriceGwei
        };
      }
      
      // Calcular confidence score
      const confidenceScore = this.calculateConfidenceScore(
        profitPercentage,
        Number(outputAmountRequired) / Math.pow(10, outputTokenInfo.decimals),
        Number(gasCostInOutputToken) / Math.pow(10, outputTokenInfo.decimals)
      );
      
      // Remover do monitoramento se estava sendo monitorada
      if (this.monitoredOrders.has(orderHash)) {
        this.monitoredOrders.delete(orderHash);
      }
      
      const opportunity: FillOpportunity = {
        order: normalizedOrder,
        expectedProfit: profitGross,
        profitPercentage,
        gasCostEstimate: gasCostInOutputToken,
        netProfit,
        confidenceScore,
        outputToken,
        outputAmount: outputAmountRequired
      };
      
      return {
        isProfitable: true,
        opportunity,
        marketOutputAmount,
        outputAmountRequired,
        gasPriceGwei
      };
      
    } catch (error: any) {
      console.error(`❌ Erro ao calcular lucratividade: ${error.message}`);
      return {
        isProfitable: false,
        opportunity: null,
        rejectionReason: "calculation_error",
        marketOutputAmount: BigInt(0),
        outputAmountRequired: BigInt(0),
        gasPriceGwei: 0
      };
    }
  }
  
  /**
   * Calcula lucratividade de preencher uma ordem (com suporte a Dutch Auctions)
   * Mantido para compatibilidade - agora chama analyzeOrderProfitability
   */
  async calculateFillProfitability(order: any, checkFuture: boolean = true): Promise<FillOpportunity | null> {
    const analysis = await this.analyzeOrderProfitability(order, checkFuture);
    return analysis?.opportunity || null;
  }
  
  /**
   * Verifica ordens monitoradas para ver se ficaram lucrativas
   */
  private async checkMonitoredOrders(): Promise<FillOpportunity[]> {
    const now = Math.floor(Date.now() / 1000);
    const opportunities: FillOpportunity[] = [];
    const toRemove: string[] = [];
    
    for (const [orderHash, monitored] of this.monitoredOrders.entries()) {
      // Remover se muito antiga
      if (now - monitored.firstSeen > this.MONITOR_DURATION) {
        toRemove.push(orderHash);
        continue;
      }
      
      // Verificar se ficou lucrativa (sem checar futuro novamente)
      const analysis = await this.analyzeOrderProfitability(monitored.order, false);
      if (analysis) {
        // Salvar análise da ordem monitorada
        const normalizedOrder = await this.normalizeOrder(monitored.order);
        await this.saveOrderData(monitored.order, normalizedOrder, analysis, false);
        
        if (analysis.isProfitable && analysis.opportunity) {
          opportunities.push(analysis.opportunity);
          toRemove.push(orderHash);
          console.log(`   ✅ Ordem monitorada ficou lucrativa! Hash: ${orderHash.slice(0, 10)}...`);
        }
      }
    }
    
    // Remover ordens antigas ou que ficaram lucrativas
    for (const hash of toRemove) {
      this.monitoredOrders.delete(hash);
    }
    
    return opportunities;
  }

  /**
   * Calcula score de confiança (0-1) para uma oportunidade
   */
  private calculateConfidenceScore(
    profitPercentage: number,
    amountUsd: number,
    gasCostUsd: number
  ): number {
    // Normalizar spread (0-2% = 0-1)
    const spreadScore = Math.min(profitPercentage / 2.0, 1.0);
    
    // Normalizar amount (mais que $1000 = 1.0)
    const amountScore = Math.min(amountUsd / 1000.0, 1.0);
    
    // Gas score (gas menor que $10 = 1.0)
    const gasScore = gasCostUsd > 0 ? Math.min(10.0 / gasCostUsd, 1.0) : 1.0;
    
    // Média ponderada
    const confidence = (spreadScore * 0.5) + (amountScore * 0.3) + (gasScore * 0.2);
    
    return Math.min(confidence, 1.0);
  }

  /**
   * Verifica se temos saldo suficiente do token de saída
   */
  async checkBalance(outputToken: string, requiredAmount: bigint): Promise<boolean> {
    if (!this.wallet) {
      return false; // Modo simulação
    }
    
    try {
      if (outputToken === ETH_ZERO_ADDR) {
        // ETH nativo
        const balance = await this.provider.getBalance(this.wallet.address);
        return balance >= requiredAmount;
      } else {
        // ERC20 token
        const tokenContract = new ethers.Contract(outputToken, ERC20_ABI, this.provider);
        const balance = await tokenContract.balanceOf(this.wallet.address);
        return balance >= requiredAmount;
      }
    } catch (error) {
      console.error(`❌ Erro ao verificar saldo: ${error}`);
      return false;
    }
  }

  /**
   * Executa fill de uma ordem (Direct Filler Strategy)
   */
  async executeFill(opportunity: FillOpportunity): Promise<boolean> {
    if (!this.wallet) {
      console.log("⚠️ [SIMULAÇÃO] Fill executado (sem wallet configurado)");
      return this.simulateFill(opportunity);
    }
    
    try {
      console.log(`🚀 Executando fill: ${opportunity.order.orderHash.slice(0, 10)}...`);
      
      // Verificar saldo
      const hasBalance = await this.checkBalance(
        opportunity.outputToken,
        opportunity.outputAmount
      );
      
      if (!hasBalance) {
        console.log(`❌ Saldo insuficiente do token de saída`);
        return false;
      }
      
      // Se output token for ERC20, fazer approve
      if (opportunity.outputToken !== ETH_ZERO_ADDR) {
        const tokenContract = new ethers.Contract(
          opportunity.outputToken,
          ERC20_ABI,
          this.wallet
        );
        
        const allowance = await tokenContract.allowance(
          this.wallet.address,
          this.network.dutchOrderReactor
        );
        
        if (allowance < opportunity.outputAmount) {
          console.log(`📝 Fazendo approve do token...`);
          const approveTx = await tokenContract.approve(
            this.network.dutchOrderReactor,
            ethers.MaxUint256
          );
          await approveTx.wait();
          console.log(`✅ Approve confirmado`);
        }
      }
      
      // Decodificar ordem (simplificado - na prática use o SDK oficial)
      // TODO: Usar UniswapX SDK para decodificar: https://github.com/Uniswap/uniswapx-sdk
      const encodedOrder = opportunity.order.encodedOrder;
      
      // Construir transação
      // Nota: A estrutura exata depende do formato da ordem
      // Consulte a documentação e o SDK para decodificação correta
      const tx = await this.reactorContract.execute(
        encodedOrder,  // Ordem decodificada
        "0x"  // Callback data (vazio para Direct Filler)
      );
      
      console.log(`📤 Transação enviada: ${tx.hash}`);
      
      // Aguardar confirmação
      const receipt = await tx.wait();
      console.log(`✅ Fill confirmado no bloco ${receipt.blockNumber}`);
      
      // Salvar dados
      await this.saveTradingData(opportunity, true, true);
      
      this.totalFills++;
      this.totalProfit += opportunity.netProfit;
      
      return true;
      
    } catch (error: any) {
      console.error(`❌ Erro ao executar fill: ${error.message}`);
      
      // Salvar dados mesmo em caso de erro
      await this.saveTradingData(opportunity, true, false);
      
      this.totalFailed++;
      return false;
    }
  }

  /**
   * Salva dados de uma ordem processada (lucrativa ou não)
   */
  private async saveOrderData(
    order: any,
    normalizedOrder: UniswapXOrder | null,
    analysis: ProfitabilityAnalysis,
    executed: boolean = false,
    executionSuccess?: boolean
  ): Promise<void> {
    try {
      if (!normalizedOrder) {
        // Tentar salvar mesmo sem normalização (com dados limitados)
        const tradingData: TradingData = {
          timestamp: new Date().toISOString(),
          network: this.network.name,
          chainId: this.network.chainId,
          orderHash: order.orderHash || order.encodedOrder?.slice(0, 20) || "",
          inputToken: "",
          inputTokenSymbol: "UNKNOWN",
          inputAmount: "0",
          inputAmountReadable: 0,
          outputToken: "",
          outputTokenSymbol: "UNKNOWN",
          outputAmount: "0",
          outputAmountReadable: 0,
          marketOutputAmount: analysis.marketOutputAmount.toString(),
          marketOutputAmountReadable: 0,
          isProfitable: analysis.isProfitable,
          rejectionReason: analysis.rejectionReason || "normalization_failed",
          gasCostEstimate: "0",
          gasCostEstimateReadable: 0,
          gasPriceGwei: analysis.gasPriceGwei,
          isDutchAuction: false,
          normalizedSuccessfully: false,
          hasValidInput: false,
          hasValidOutput: false,
          executed,
          executionSuccess
        };
        this.pendingData.push(tradingData);
        if (this.pendingData.length >= this.BATCH_SIZE) {
          await this.flushParquetData();
        }
        return;
      }
      
      const inputToken = normalizedOrder.order.input.token;
      const outputToken = normalizedOrder.order.outputs[0].token;
      
      // Obter informações dos tokens
      const inputTokenInfo = await this.getTokenInfo(inputToken);
      const outputTokenInfo = await this.getTokenInfo(outputToken);
      
      // Calcular valores legíveis
      const inputAmount = BigInt(normalizedOrder.order.input.amount);
      const outputAmount = analysis.opportunity?.outputAmount || BigInt(normalizedOrder.order.outputs[0].startAmount || normalizedOrder.order.outputs[0].amount || "0");
      
      const inputAmountReadable = Number(inputAmount) / Math.pow(10, inputTokenInfo.decimals);
      const outputAmountReadable = Number(outputAmount) / Math.pow(10, outputTokenInfo.decimals);
      const marketOutputAmountReadable = Number(analysis.marketOutputAmount) / Math.pow(10, outputTokenInfo.decimals);
      
      // Valores de lucro (se lucrativo)
      let profitGross = BigInt(0);
      let profitNet = BigInt(0);
      let profitPercentage = 0;
      let confidenceScore = 0;
      
      if (analysis.isProfitable && analysis.opportunity) {
        profitGross = analysis.opportunity.expectedProfit;
        profitNet = analysis.opportunity.netProfit;
        profitPercentage = analysis.opportunity.profitPercentage;
        confidenceScore = analysis.opportunity.confidenceScore;
      }
      
      const profitGrossReadable = Number(profitGross) / Math.pow(10, outputTokenInfo.decimals);
      const profitNetReadable = Number(profitNet) / Math.pow(10, outputTokenInfo.decimals);
      
      // Gas cost
      const gasCost = analysis.opportunity?.gasCostEstimate || BigInt(180000) * BigInt(Math.floor(analysis.gasPriceGwei * 1e9));
      const gasCostReadable = Number(gasCost) / Math.pow(10, outputTokenInfo.decimals);
      
      // Verificar se é Dutch Auction
      const isDutchAuction = !!(normalizedOrder.order.outputs[0].startAmount && normalizedOrder.order.outputs[0].endAmount);
      const dutchCurrentAmount = isDutchAuction ? outputAmount : undefined;
      const dutchCurrentAmountReadable = isDutchAuction ? outputAmountReadable : undefined;
      
      // Calcular métricas adicionais
      const deadline = parseInt(normalizedOrder.order.info.deadline || "0");
      const now = Math.floor(Date.now() / 1000);
      const timeToDeadline = deadline > 0 ? deadline - now : undefined;
      
      // Spread: diferença entre preço de mercado e preço da ordem
      let spreadPercentage: number | undefined;
      if (analysis.marketOutputAmount > BigInt(0) && outputAmount > BigInt(0)) {
        const spread = Number(analysis.marketOutputAmount - outputAmount);
        spreadPercentage = (spread / Number(outputAmount)) * 100;
      }
      
      // Slippage estimado (simplificado: baseado na diferença de preço)
      const slippageEstimate = spreadPercentage ? Math.abs(spreadPercentage) : undefined;
      
      // Price impact (estimado baseado no tamanho da ordem)
      const priceImpact = spreadPercentage ? Math.min(Math.abs(spreadPercentage) * 0.1, 10) : undefined;
      
      // Order size em USD (estimado - usar preço de mercado)
      const orderSizeUsd = marketOutputAmountReadable > 0 ? marketOutputAmountReadable : undefined;
      
      // Liquidity score (simplificado: baseado no tamanho e spread)
      let liquidityScore: number | undefined;
      if (spreadPercentage !== undefined && orderSizeUsd !== undefined) {
        // Score baseado em spread baixo e tamanho razoável
        const spreadScore = Math.max(0, 1 - Math.abs(spreadPercentage) / 10); // Spread < 10% = bom
        const sizeScore = Math.min(1, orderSizeUsd / 1000); // Ordem > $1000 = bom
        liquidityScore = (spreadScore * 0.7 + sizeScore * 0.3);
      }
      
      // Obter block number atual
      let blockNumber: number | undefined;
      try {
        const block = await this.provider.getBlockNumber();
        blockNumber = block;
      } catch (error) {
        // Ignorar erro
      }
      
      const tradingData: TradingData = {
        timestamp: new Date().toISOString(),
        network: this.network.name,
        chainId: this.network.chainId,
        orderHash: normalizedOrder.orderHash || "",
        inputToken: inputToken,
        inputTokenSymbol: inputTokenInfo.symbol,
        inputAmount: inputAmount.toString(),
        inputAmountReadable: inputAmountReadable,
        outputToken: outputToken,
        outputTokenSymbol: outputTokenInfo.symbol,
        outputAmount: outputAmount.toString(),
        outputAmountReadable: outputAmountReadable,
        marketOutputAmount: analysis.marketOutputAmount.toString(),
        marketOutputAmountReadable: marketOutputAmountReadable,
        isProfitable: analysis.isProfitable,
        profitGross: profitGross.toString(),
        profitGrossReadable: profitGrossReadable,
        profitNet: profitNet.toString(),
        profitNetReadable: profitNetReadable,
        profitPercentage: profitPercentage,
        rejectionReason: analysis.rejectionReason,
        gasCostEstimate: gasCost.toString(),
        gasCostEstimateReadable: gasCostReadable,
        gasPriceGwei: analysis.gasPriceGwei,
        confidenceScore: confidenceScore,
        isDutchAuction: isDutchAuction,
        dutchStartAmount: normalizedOrder.order.outputs[0].startAmount,
        dutchEndAmount: normalizedOrder.order.outputs[0].endAmount,
        dutchCurrentAmount: dutchCurrentAmount?.toString(),
        dutchCurrentAmountReadable: dutchCurrentAmountReadable,
        deadline: parseInt(normalizedOrder.order.info.deadline || "0"),
        executed: executed,
        executionSuccess: executionSuccess,
        normalizedSuccessfully: true,
        hasValidInput: true,
        hasValidOutput: true,
        spreadPercentage: spreadPercentage,
        slippageEstimate: slippageEstimate,
        priceImpact: priceImpact,
        orderSizeUsd: orderSizeUsd,
        liquidityScore: liquidityScore,
        timeToDeadline: timeToDeadline,
        blockNumber: blockNumber
      };
      
      // Adicionar à fila
      this.pendingData.push(tradingData);
      
      // Salvar em lote
      if (this.pendingData.length >= this.BATCH_SIZE) {
        await this.flushParquetData();
      }
      
    } catch (error: any) {
      console.error(`❌ Erro ao salvar dados: ${error.message}`);
    }
  }
  
  /**
   * Salva dados de trading em Parquet (mantido para compatibilidade)
   */
  private async saveTradingData(opportunity: FillOpportunity, executed: boolean, executionSuccess?: boolean): Promise<void> {
    const analysis: ProfitabilityAnalysis = {
      isProfitable: true,
      opportunity,
      marketOutputAmount: opportunity.expectedProfit + opportunity.outputAmount,
      outputAmountRequired: opportunity.outputAmount,
      gasPriceGwei: 0 // Será calculado no saveOrderData
    };
    await this.saveOrderData(opportunity.order, opportunity.order, analysis, executed, executionSuccess);
  }
  
  /**
   * Salva dados pendentes em arquivo Parquet
   */
  async flushParquetData(): Promise<void> {
    if (this.pendingData.length === 0) return;
    
    try {
      const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, -5);
      const filename = `trading_data_${this.network.name.toLowerCase()}_${timestamp}.parquet`;
      const filepath = path.join(this.dataDirectory, filename);
      
      // Definir schema do Parquet
      const schema = new parquet.ParquetSchema({
        timestamp: { type: 'UTF8' },
        network: { type: 'UTF8' },
        chainId: { type: 'INT32' },
        orderHash: { type: 'UTF8' },
        inputToken: { type: 'UTF8' },
        inputTokenSymbol: { type: 'UTF8' },
        inputAmount: { type: 'UTF8' },
        inputAmountReadable: { type: 'DOUBLE' },
        outputToken: { type: 'UTF8' },
        outputTokenSymbol: { type: 'UTF8' },
        outputAmount: { type: 'UTF8' },
        outputAmountReadable: { type: 'DOUBLE' },
        marketOutputAmount: { type: 'UTF8' },
        marketOutputAmountReadable: { type: 'DOUBLE' },
        isProfitable: { type: 'BOOLEAN' },
        profitGross: { type: 'UTF8', optional: true },
        profitGrossReadable: { type: 'DOUBLE', optional: true },
        profitNet: { type: 'UTF8', optional: true },
        profitNetReadable: { type: 'DOUBLE', optional: true },
        profitPercentage: { type: 'DOUBLE', optional: true },
        rejectionReason: { type: 'UTF8', optional: true },
        gasCostEstimate: { type: 'UTF8' },
        gasCostEstimateReadable: { type: 'DOUBLE' },
        gasPriceGwei: { type: 'DOUBLE' },
        confidenceScore: { type: 'DOUBLE', optional: true },
        isDutchAuction: { type: 'BOOLEAN' },
        dutchStartAmount: { type: 'UTF8', optional: true },
        dutchEndAmount: { type: 'UTF8', optional: true },
        dutchCurrentAmount: { type: 'UTF8', optional: true },
        dutchCurrentAmountReadable: { type: 'DOUBLE', optional: true },
        deadline: { type: 'INT64', optional: true },
        executed: { type: 'BOOLEAN' },
        executionSuccess: { type: 'BOOLEAN', optional: true },
        normalizedSuccessfully: { type: 'BOOLEAN' },
        hasValidInput: { type: 'BOOLEAN' },
        hasValidOutput: { type: 'BOOLEAN' },
        spreadPercentage: { type: 'DOUBLE', optional: true },
        slippageEstimate: { type: 'DOUBLE', optional: true },
        priceImpact: { type: 'DOUBLE', optional: true },
        orderSizeUsd: { type: 'DOUBLE', optional: true },
        liquidityScore: { type: 'DOUBLE', optional: true },
        timeToDeadline: { type: 'INT64', optional: true },
        blockNumber: { type: 'INT64', optional: true }
      });
      
      // Criar writer
      const writer = await parquet.ParquetWriter.openFile(schema, filepath);
      
      // Escrever dados
      for (const data of this.pendingData) {
        await writer.appendRow(data as any);
      }
      
      // Fechar writer
      await writer.close();
      
      console.log(`💾 ${this.pendingData.length} registros salvos em: ${filename}`);
      
      // Limpar fila
      this.pendingData = [];
      
    } catch (error: any) {
      console.error(`❌ Erro ao salvar Parquet: ${error.message}`);
    }
  }

  /**
   * Simula execução de fill (para testes)
   */
  private async simulateFill(opportunity: FillOpportunity): Promise<boolean> {
    const outputTokenInfo = this.tokenCache.get(opportunity.outputToken.toLowerCase());
    const outputSymbol = outputTokenInfo?.symbol || "TOKEN";
    const outputAmountReadable = Number(opportunity.outputAmount) / Math.pow(10, outputTokenInfo?.decimals || 18);
    const profitReadable = Number(opportunity.netProfit) / Math.pow(10, outputTokenInfo?.decimals || 18);
    
    console.log(`✅ [SIMULAÇÃO] Fill executado:`);
    console.log(`   🪙 Token: ${outputSymbol}`);
    console.log(`   💰 Lucro líquido: ${profitReadable.toFixed(6)} ${outputSymbol}`);
    console.log(`   📊 Spread: ${opportunity.profitPercentage.toFixed(2)}%`);
    console.log(`   🎯 Confidence: ${(opportunity.confidenceScore * 100).toFixed(0)}%`);
    
    // Salvar dados
    await this.saveTradingData(opportunity, true, true);
    
    this.totalFills++;
    this.totalProfit += opportunity.netProfit;
    
    return true;
  }

  /**
   * Loop principal do filler
   */
  async run() {
    console.log("=".repeat(70));
    console.log("🚀 UNISWAPX FILLER - Sistema de Market Making");
    console.log("=".repeat(70));
    console.log(`📊 Rede: ${this.network.name}`);
    console.log(`💰 Lucro mínimo: ${this.network.minProfitPercentage}%`);
    console.log(`⛽ Gas máximo: ${this.network.maxGasPriceGwei} Gwei`);
    console.log(`💡 Capital necessário: Apenas os tokens de saída de cada ordem!`);
    console.log(`🌙 Modo noturno: Coletando dados para análise ML`);
    console.log("=".repeat(70));
    
    let iteration = 0;
    let consecutiveErrors = 0;
    const MAX_CONSECUTIVE_ERRORS = 10; // Máximo de erros consecutivos antes de pausar
    
    while (true) {
      iteration++;
      console.log(`\n🔄 Iteração #${iteration}`);
      
      try {
        // 1. Buscar ordens abertas
        const orders = await this.fetchOpenOrders();
        console.log(`📡 ${orders.length} ordens abertas encontradas`);
        
        if (orders.length === 0) {
          await new Promise(resolve => setTimeout(resolve, 5000));
          continue;
        }
        
        // 2. Analisar cada ordem
        const opportunities: FillOpportunity[] = [];
        
        // 2.1 Verificar ordens monitoradas primeiro
        const monitoredOpportunities = await this.checkMonitoredOrders();
        opportunities.push(...monitoredOpportunities);
        
        // 2.2 Analisar cada nova ordem
        for (let i = 0; i < orders.length; i++) {
          const order = orders[i];
          const orderHash = order.orderHash || order.encodedOrder?.slice(0, 20) || `order_${i}`;
          
          // Log da ordem sendo processada
          console.log(`\n🔍 Processando ordem #${i + 1}/${orders.length}`);
          
          // Normalizar ordem uma vez
          const normalizedOrder = await this.normalizeOrder(order);
          
          try {
            // Log de informações básicas
            if (normalizedOrder) {
              const inputToken = normalizedOrder.order.input.token;
              const outputToken = normalizedOrder.order.outputs[0].token;
              
              const inputInfo = await this.getTokenInfo(inputToken);
              const outputInfo = await this.getTokenInfo(outputToken);
              
              const inputAmount = BigInt(normalizedOrder.order.input.amount);
              const outputAmount = BigInt(normalizedOrder.order.outputs[0].startAmount || normalizedOrder.order.outputs[0].amount || "0");
              
              const inputReadable = Number(inputAmount) / Math.pow(10, inputInfo.decimals);
              const outputReadable = Number(outputAmount) / Math.pow(10, outputInfo.decimals);
              
              console.log(`   📥 Input: ${inputReadable.toFixed(4)} ${inputInfo.symbol}`);
              console.log(`   📤 Output: ${outputReadable.toFixed(4)} ${outputInfo.symbol}`);
              if (normalizedOrder.orderHash) {
                console.log(`   🔑 Hash: ${normalizedOrder.orderHash.slice(0, 16)}...`);
              }
              
              // Mostrar se é Dutch Auction
              if (normalizedOrder.order.outputs[0].startAmount && normalizedOrder.order.outputs[0].endAmount) {
                const startAmount = BigInt(normalizedOrder.order.outputs[0].startAmount);
                const endAmount = BigInt(normalizedOrder.order.outputs[0].endAmount);
                const startReadable = Number(startAmount) / Math.pow(10, outputInfo.decimals);
                const endReadable = Number(endAmount) / Math.pow(10, outputInfo.decimals);
                console.log(`   📉 Dutch Auction: ${startReadable.toFixed(4)} → ${endReadable.toFixed(4)} ${outputInfo.symbol}`);
              }
            } else {
              console.log(`   ⚠️ Formato desconhecido - tentando processar mesmo assim...`);
            }
          } catch (error) {
            // Ignorar erros de log
          }
          
          // Analisar ordem (retorna análise completa, lucrativa ou não)
          const analysis = await this.analyzeOrderProfitability(order, true);
          
          // Salvar TODAS as ordens processadas (lucrativas ou não)
          if (analysis) {
            await this.saveOrderData(order, normalizedOrder, analysis, false);
          } else {
            // Se não conseguiu analisar, salvar com dados mínimos
            const minimalAnalysis: ProfitabilityAnalysis = {
              isProfitable: false,
              opportunity: null,
              rejectionReason: "analysis_failed",
              marketOutputAmount: BigInt(0),
              outputAmountRequired: BigInt(0),
              gasPriceGwei: 0
            };
            await this.saveOrderData(order, normalizedOrder, minimalAnalysis, false);
          }
          
          // Se for lucrativa, adicionar à lista de oportunidades
          if (analysis?.isProfitable && analysis.opportunity) {
            opportunities.push(analysis.opportunity);
          }
        }
        
        console.log(`🎯 ${opportunities.length} oportunidades lucrativas encontradas`);
        if (this.monitoredOrders.size > 0) {
          console.log(`👀 ${this.monitoredOrders.size} ordens sendo monitoradas (Dutch Auctions)`);
        }
        
        // 3. Ordenar por lucro líquido (maior primeiro)
        opportunities.sort((a, b) => {
          if (a.netProfit > b.netProfit) return -1;
          if (a.netProfit < b.netProfit) return 1;
          return 0;
        });
        
        // 4. Executar fills (máximo 5 por iteração)
        for (const opportunity of opportunities.slice(0, 5)) {
          this.totalOpportunities++;
          
          const success = await this.executeFill(opportunity);
          
          if (success) {
            // Pausa entre fills
            await new Promise(resolve => setTimeout(resolve, 2000));
          }
        }
        
        // 6. Salvar dados pendentes antes de finalizar iteração
        if (this.pendingData.length > 0) {
          await this.flushParquetData();
        }
        
        // 7. Estatísticas
        console.log(`\n📊 Estatísticas:`);
        console.log(`   Oportunidades: ${this.totalOpportunities}`);
        console.log(`   Fills executados: ${this.totalFills}`);
        console.log(`   Falhas: ${this.totalFailed}`);
        if (this.totalProfit > 0) {
          console.log(`   Lucro total: ${ethers.formatEther(this.totalProfit)} ETH (aproximado)`);
        }
        
      } catch (error: any) {
        consecutiveErrors++;
        console.error(`❌ Erro na iteração #${iteration} (${consecutiveErrors}/${MAX_CONSECUTIVE_ERRORS}): ${error.message}`);
        if (error.stack) {
          console.error(`   Stack: ${error.stack.split('\n').slice(0, 3).join('\n')}`);
        }
        
        // Salvar dados pendentes mesmo em caso de erro
        if (this.pendingData.length > 0) {
          try {
            await this.flushParquetData();
          } catch (flushError: any) {
            console.error(`❌ Erro ao salvar dados após erro: ${flushError.message}`);
          }
        }
        
        // Se muitos erros consecutivos, pausar por mais tempo
        if (consecutiveErrors >= MAX_CONSECUTIVE_ERRORS) {
          console.error(`\n⚠️ Muitos erros consecutivos (${consecutiveErrors}). Pausando por 5 minutos...`);
          await new Promise(resolve => setTimeout(resolve, 300000)); // 5 minutos
          consecutiveErrors = 0; // Resetar contador
        } else {
          // Aguardar mais tempo após erro para não sobrecarregar
          await new Promise(resolve => setTimeout(resolve, 30000)); // 30 segundos após erro
        }
        continue;
      }
      
      // Resetar contador de erros se iteração foi bem-sucedida
      consecutiveErrors = 0;
      
      // Aguardar antes da próxima iteração
      await new Promise(resolve => setTimeout(resolve, 10000)); // 10 segundos
    }
  }
}

// ==========================================
// FUNÇÃO PRINCIPAL
// ==========================================

async function main() {
  // Ler variáveis de ambiente
  const privateKey = process.env.PRIVATE_KEY?.trim();
  
  // Obter lista de redes para monitorar
  // Se CHAIN_IDS não estiver definido, usar CHAIN_ID ou padrão para múltiplas redes
  const chainIdsEnv = process.env.CHAIN_IDS;
  let chainIds: number[] = [];
  
  if (chainIdsEnv) {
    // Múltiplas redes separadas por vírgula
    chainIds = chainIdsEnv.split(',').map(id => parseInt(id.trim())).filter(id => !isNaN(id));
  } else {
    // Rede única do CHAIN_ID ou padrão
    const singleChainId = parseInt(process.env.CHAIN_ID || "1");
    chainIds = [singleChainId];
  }
  
  // Se nenhuma rede válida, usar principais redes
  if (chainIds.length === 0) {
    chainIds = [1, 42161, 8453, 10, 137]; // Mainnet, Arbitrum, Base, Optimism, Polygon
    console.log("ℹ️ Nenhuma rede especificada - monitorando: Mainnet, Arbitrum, Base, Optimism, Polygon");
  }
  
  // Validar private key antes de passar
  if (privateKey) {
    const placeholders = ["0x...", "your_private_key_here", "SUA_CHAVE_AQUI"];
    if (placeholders.some(p => privateKey.toLowerCase().includes(p.toLowerCase()))) {
      console.log("⚠️ PRIVATE_KEY parece ser um placeholder - usando modo simulação");
    }
  }
  
  // Passar private key apenas se for válida, senão undefined
  const validPrivateKey = privateKey && 
    privateKey.length > 0 && 
    !privateKey.includes("...") &&
    !privateKey.includes("your_") &&
    privateKey.startsWith("0x") &&
    privateKey.length === 66
    ? privateKey 
    : undefined;
  
  // Criar fillers para cada rede
  const fillers: UniswapXFiller[] = [];
  const validNetworks: NetworkConfig[] = [];
  
  for (const chainId of chainIds) {
    const network = NETWORKS[chainId];
    if (!network) {
      console.error(`⚠️ Rede não suportada: ${chainId} - pulando`);
      continue;
    }
    validNetworks.push(network);
    const filler = new UniswapXFiller(network, validPrivateKey);
    fillers.push(filler);
  }
  
  if (fillers.length === 0) {
    console.error("❌ Nenhuma rede válida configurada!");
    process.exit(1);
  }
  
  console.log(`\n🌐 Monitorando ${fillers.length} rede(s): ${validNetworks.map(n => n.name).join(', ')}`);
  
  // Handler para salvar dados ao encerrar
  const shutdown = async () => {
    console.log('\n\n🛑 Encerrando... Salvando dados pendentes de todas as redes...');
    await Promise.all(fillers.map(f => f.flushParquetData()));
    console.log('✅ Dados salvos. Encerrando...');
    process.exit(0);
  };
  
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
  
  // Verificar se há API key configurada
  const apiKey = process.env.UNISWAP_API_KEY;
  const hasApiKey = apiKey && apiKey.trim().length > 0 && !apiKey.includes("YOUR_KEY") && !apiKey.includes("your_api_key");
  
  if (!hasApiKey) {
    console.warn("\n⚠️ ATENÇÃO: UNISWAP_API_KEY não configurada!");
    console.warn("   A API UniswapX requer autenticação (erro 403 sem API key)");
    console.warn("   Para obter uma API key:");
    console.warn("   1. Acesse: https://developers.uniswap.org/portal");
    console.warn("   2. Registre-se e solicite uma API key");
    console.warn("   3. Adicione no arquivo .env: UNISWAP_API_KEY=sua_chave_aqui");
    console.warn("\n   O script continuará tentando, mas pode não conseguir dados sem a API key.\n");
  } else {
    console.log("✅ API key configurada\n");
  }
  
  // Rodar fillers em paralelo (cada um em sua própria promise para não bloquear)
  try {
    // Usar Promise.allSettled para que uma rede com erro não pare as outras
    const results = await Promise.allSettled(
      fillers.map(async (filler, index) => {
        try {
          await filler.run();
        } catch (error: any) {
          console.error(`❌ Erro fatal no filler ${validNetworks[index].name}: ${error.message}`);
          // Salvar dados antes de sair
          await filler.flushParquetData().catch(() => {});
          throw error;
        }
      })
    );
    
    // Verificar resultados
    const failed = results.filter(r => r.status === 'rejected');
    if (failed.length > 0) {
      console.error(`\n⚠️ ${failed.length} rede(s) falharam. Verifique os logs acima.`);
    }
  } catch (error: any) {
    console.error(`❌ Erro fatal: ${error.message}`);
    // Salvar dados antes de sair
    await Promise.all(fillers.map(f => f.flushParquetData().catch(() => {})));
    process.exit(1);
  }
}

// Executar
if (require.main === module) {
  main().catch(console.error);
}

export { UniswapXFiller, NETWORKS };

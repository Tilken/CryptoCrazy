"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const ethers_1 = require("ethers");
const axios_1 = __importDefault(require("axios"));
const dotenv = __importStar(require("dotenv"));
dotenv.config();
// --- 🔑 SUA CHAVE MESTRA ---
const INFURA_API_KEY = process.env.INFURA_API_KEY || "4f68bab1930e4a1eb63ff3ef2710c251";
const NETWORKS = {
    1: {
        name: "MAINNET",
        rpc: `https://mainnet.infura.io/v3/${INFURA_API_KEY}`,
        quoter: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6",
        weth: "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",
        min_profit: 0.003 // ETH
    },
    42161: {
        name: "ARBITRUM",
        rpc: `https://arbitrum-mainnet.infura.io/v3/${INFURA_API_KEY}`,
        quoter: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6",
        weth: "0x82aF49447D8a07e3bd95BD0d56f35241523fBab1",
        min_profit: 0.0005 // ETH
    },
    10: {
        name: "OPTIMISM",
        rpc: `https://optimism-mainnet.infura.io/v3/${INFURA_API_KEY}`,
        quoter: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6",
        weth: "0x4200000000000000000000000000000000000006",
        min_profit: 0.0005 // ETH
    },
    137: {
        name: "POLYGON",
        rpc: `https://polygon-mainnet.infura.io/v3/${INFURA_API_KEY}`,
        quoter: "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6",
        weth: "0x0d500B1d8E8eF31E21C99d1Db9A6444d3ADf1270",
        min_profit: 1.0 // MATIC
    }
};
const UNISWAPX_API_URL = "https://api.uniswap.org/v2/orders";
const ETH_ZERO_ADDR = "0x0000000000000000000000000000000000000000";
// ABIs
const QUOTER_ABI = [
    "function quoteExactInputSingle(address tokenIn, address tokenOut, uint24 fee, uint256 amountIn, uint160 sqrtPriceLimitX96) view returns (uint256 amountOut)"
];
const ERC20_ABI = [
    "function decimals() view returns (uint8)",
    "function symbol() view returns (string)"
];
// Cache Global
const tokenCache = {};
async function getTokenInfo(chainId, provider, tokenAddress) {
    const cacheKey = `${chainId}_${tokenAddress}`;
    if (tokenAddress === ETH_ZERO_ADDR)
        return { symbol: "ETH", decimals: 18 };
    if (tokenCache[cacheKey])
        return tokenCache[cacheKey];
    try {
        const addr = ethers_1.ethers.getAddress(tokenAddress);
        const tokenContract = new ethers_1.ethers.Contract(addr, ERC20_ABI, provider);
        const [symbol, decimals] = await Promise.all([
            tokenContract.symbol(),
            tokenContract.decimals()
        ]);
        const info = { symbol: symbol, decimals: Number(decimals) };
        tokenCache[cacheKey] = info;
        return info;
    }
    catch (e) {
        return { symbol: tokenAddress.slice(0, 6), decimals: 18 };
    }
}
async function getBestQuote(quoterContract, wethAddr, tokenIn, tokenOut, amountIn) {
    const tIn = tokenIn === ETH_ZERO_ADDR ? wethAddr : ethers_1.ethers.getAddress(tokenIn);
    const tOut = tokenOut === ETH_ZERO_ADDR ? wethAddr : ethers_1.ethers.getAddress(tokenOut);
    const fees = [100, 500, 3000, 10000];
    const promises = fees.map(async (fee) => {
        try {
            const amountOut = await quoterContract.quoteExactInputSingle(tIn, tOut, fee, amountIn, 0);
            return { amountOut: BigInt(amountOut), fee };
        }
        catch {
            return { amountOut: 0n, fee };
        }
    });
    const results = await Promise.all(promises);
    let bestOut = 0n;
    let bestFee = 0;
    for (const res of results) {
        if (res.amountOut > bestOut) {
            bestOut = res.amountOut;
            bestFee = res.fee;
        }
    }
    return { bestOut, bestFee };
}
function calculateDecay(startAmount, endAmount, startTime, endTime) {
    const now = Math.floor(Date.now() / 1000);
    if (startTime === 0 || endTime === 0)
        return startAmount;
    if (now <= startTime)
        return startAmount;
    if (now >= endTime)
        return endAmount;
    const duration = BigInt(endTime - startTime);
    const elapsed = BigInt(now - startTime);
    const delta = startAmount - endAmount;
    // decayedAmount = delta * (elapsed / duration)
    const decayedAmount = (delta * elapsed) / duration;
    return startAmount - decayedAmount;
}
async function processOrder(order, chainId, provider, quoter, wethAddr, minProfit) {
    try {
        const info = order.info || {};
        const deadline = parseInt(info.deadline || "0");
        if (deadline > 0 && deadline < (Date.now() / 1000)) {
            return null;
        }
        const inToken = order.input.token;
        const outToken = order.outputs[0].token;
        const inAmt = BigInt(order.input.startAmount);
        const outStart = BigInt(order.outputs[0].startAmount);
        const outEnd = BigInt(order.outputs[0].endAmount);
        const decayStart = parseInt(info.decayStartTime || "0");
        const decayEnd = parseInt(info.decayEndTime || "0");
        const outAmtReq = calculateDecay(outStart, outEnd, decayStart, decayEnd);
        const [infoIn, infoOut, quoteRes] = await Promise.all([
            getTokenInfo(chainId, provider, inToken),
            getTokenInfo(chainId, provider, outToken),
            getBestQuote(quoter, wethAddr, inToken, outToken, inAmt)
        ]);
        const realOut = quoteRes.bestOut;
        const diff = realOut - outAmtReq;
        const thresholdWei = BigInt(Math.floor(minProfit * (10 ** infoOut.decimals)));
        if (diff > thresholdWei) {
            const diffReadable = Number(diff) / (10 ** infoOut.decimals);
            return {
                status: "PROFIT",
                chain: NETWORKS[chainId].name,
                msg: `[${NETWORKS[chainId].name}] 💰 L: ${diffReadable.toFixed(4)} ${infoOut.symbol} | ${infoIn.symbol}->${infoOut.symbol} | Req: ${outAmtReq} vs Mkt: ${realOut}`
            };
        }
        return null;
    }
    catch (e) {
        return null;
    }
}
async function scanChain(chainId) {
    const config = NETWORKS[chainId];
    console.log(`[*] Iniciando Worker: ${config.name}`);
    const provider = new ethers_1.ethers.JsonRpcProvider(config.rpc);
    const quoter = new ethers_1.ethers.Contract(config.quoter, QUOTER_ABI, provider);
    try {
        await provider.getNetwork();
    }
    catch {
        console.log(`❌ Falha ao conectar em ${config.name}`);
        return;
    }
    while (true) {
        try {
            const params = { orderStatus: "open", chainId: chainId };
            const headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Origin": "https://app.uniswap.org"
            };
            let orders = [];
            try {
                const resp = await axios_1.default.get(UNISWAPX_API_URL, { params, headers });
                if (resp.status === 200) {
                    orders = resp.data.orders || [];
                }
                else {
                    console.log(`[${config.name}] ❌ Erro API: ${resp.status}`);
                }
            }
            catch (err) {
                console.log(`[${config.name}] ❌ Erro API: ${err.message}`);
            }
            console.log(`[${config.name}] 💓 Heartbeat: ${orders.length} ordens encontradas.`);
            if (orders.length > 0) {
                const tasks = orders.map(o => processOrder(o, chainId, provider, quoter, config.weth, config.min_profit));
                const results = await Promise.all(tasks);
                for (const res of results) {
                    if (res && res.status === "PROFIT") {
                        console.log(`
${res.msg}`);
                    }
                }
            }
        }
        catch (e) {
            console.log(`⚠️ Erro em ${config.name}: ${e}`);
        }
        await new Promise(resolve => setTimeout(resolve, 2000));
    }
}
async function main() {
    if (INFURA_API_KEY.includes("SUA_CHAVE") || !INFURA_API_KEY) {
        console.log("❌ Configure sua INFURA_API_KEY.");
        return;
    }
    console.log(`🚀 Sniper Multi-Chain Iniciado (4 Redes)!`);
    console.log(`📡 Monitorando decaimento de preços (Dutch Auction)...`);
    console.log("---------------------------------------------------");
    const tasks = Object.keys(NETWORKS).map(id => scanChain(Number(id)));
    await Promise.all(tasks);
}
main();

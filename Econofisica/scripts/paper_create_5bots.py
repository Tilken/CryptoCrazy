"""
Cria 5 robôs em paper trading (3 BTC + 2 ETH) a partir dos genomas validados
e os inicia. Idempotente: se um robô com mesmo nome existir, reaproveita.
"""
import json
import sys
from pathlib import Path
import urllib.request
import urllib.error

API = "http://127.0.0.1:8002/api"
TOKEN = sys.argv[1] if len(sys.argv) > 1 else None
if not TOKEN:
    print("usage: paper_create_5bots.py <jwt>")
    sys.exit(2)

HEADERS = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}

ROOT = Path(__file__).resolve().parent.parent

SPEC = [
    ("BTC_a0eb350f_top1", "BTCUSDT", "results/genomes_btc_a0eb350f_1779339816.json", "03377c0b"),
    ("BTC_a0eb350f_top2", "BTCUSDT", "results/genomes_btc_a0eb350f_1779339816.json", "0436fafe"),
    ("BTC_a0eb350f_top3", "BTCUSDT", "results/genomes_btc_a0eb350f_1779339816.json", "eed744b2"),
    ("ETH_06378c01_top1", "ETHUSDT", "results/genomes_eth_06378c01_1779647328.json", "fcc245db"),
    ("ETH_06378c01_top2", "ETHUSDT", "results/genomes_eth_06378c01_1779647328.json", "78253679"),
]


def http(method: str, path: str, body=None):
    url = f"{API}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            txt = r.read().decode()
            return r.status, (json.loads(txt) if txt else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def load_genome(json_path: str, hash_prefix: str) -> dict:
    full = json.load(open(ROOT / json_path))
    for g in full["top_genomes"]:
        if g["genome_id"].startswith(hash_prefix):
            return g
    raise ValueError(f"genome {hash_prefix} not found in {json_path}")


def find_existing(name: str):
    status, robots = http("GET", "/robots/")
    if status != 200:
        return None
    for r in robots:
        if r["name"] == name:
            return r
    return None


def create_or_get(name: str, symbol: str, genome_dict: dict) -> dict:
    existing = find_existing(name)
    if existing:
        print(f"  [skip-create] {name} já existe id={existing['id']} status={existing['status']}")
        return existing

    # genome_dict is the wrapper {genome_id, sortino, ..., genome: {...}}
    raw_genome = genome_dict["genome"]

    # Strategy params = the raw genome (robot_runner consumes weights, kalman, etc directly).
    # Inject baselines for the decay detector from validation metrics.
    strategy_params = dict(raw_genome)
    strategy_params["sortino_baseline"] = float(genome_dict.get("sortino", 2.0))
    strategy_params["max_dd_baseline"] = float(genome_dict.get("max_drawdown", 5.0))
    strategy_params["source_genome_id"] = genome_dict["genome_id"]
    strategy_params["source_fitness"] = float(genome_dict.get("fitness", 0.0))

    sl_pct = float(raw_genome.get("stop_loss_pct", 2.0))
    tp_pct = float(raw_genome.get("take_profit_pct", 4.0))
    pos_pct = float(raw_genome.get("position_size_pct", 10.0))

    payload = {
        "name": name,
        "symbol": symbol,
        "timeframe": "5m",  # genomes have timeframe_idx=0 -> 5m
        "strategy": "combined",
        "strategy_params": strategy_params,
        "position_size": pos_pct,
        "position_size_type": "percent",
        "stop_loss_pct": min(max(sl_pct, 0.1), 50.0),
        "take_profit_pct": min(max(tp_pct, 0.1), 100.0),
        "max_daily_drawdown_pct": 5.0,
        "max_drawdown_pct": 15.0,
        "mode": "paper",
        "capital_initial": 10000.0,
        "ensemble_mode": False,
        "ensemble_genomes": None,
    }
    status, body = http("POST", "/robots/", payload)
    if status != 201:
        raise RuntimeError(f"create {name} failed: {status} {body}")
    print(f"  [created] {name} id={body['id']}")
    return body


def start(robot_id: str, name: str):
    status, body = http("POST", f"/robots/{robot_id}/start")
    if status not in (200, 201):
        raise RuntimeError(f"start {name} ({robot_id}) failed: {status} {body}")
    print(f"  [started] {name} → {body}")


def main():
    created = []
    print("== criando/recuperando robôs ==")
    for name, symbol, json_path, genome_hash in SPEC:
        g = load_genome(json_path, genome_hash)
        robot = create_or_get(name, symbol, g)
        created.append((name, symbol, robot["id"], robot["status"], robot.get("mode", "?")))

    print("\n== iniciando robôs ==")
    for name, symbol, rid, status, mode in created:
        if status == "active":
            print(f"  [skip-start] {name} já active")
            continue
        start(rid, name)

    print("\n== resumo final ==")
    s, robots = http("GET", "/robots/")
    if s == 200:
        for r in robots:
            if r["name"] in {x[0] for x in SPEC}:
                print(f"  {r['name']:<22} id={r['id']:<36} symbol={r['symbol']:<8} "
                      f"mode={r['mode']:<6} status={r['status']:<8} "
                      f"capital={r['capital_current']:.2f}")
    out_json = ROOT / "results" / "paper_run_20260524.json"
    out_json.write_text(json.dumps(
        [{"name": n, "symbol": s, "id": i, "status": st, "mode": m}
         for n, s, i, st, m in created], indent=2))
    print(f"\nresumo salvo em {out_json}")


if __name__ == "__main__":
    main()

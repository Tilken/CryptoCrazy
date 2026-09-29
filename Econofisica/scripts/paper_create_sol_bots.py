"""
Cria 3 robôs SOL em paper trading a partir do genomes_sol_3f476872_*.json
(post_validation, 3/3 sobreviveram). Idempotente.
"""
import json
import sys
from pathlib import Path
import urllib.request
import urllib.error

API = "http://127.0.0.1:8002/api"
TOKEN = sys.argv[1] if len(sys.argv) > 1 else None
if not TOKEN:
    print("usage: paper_create_sol_bots.py <jwt>"); sys.exit(2)
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
ROOT = Path(__file__).resolve().parent.parent

JSON_PATH = ROOT / "results" / "genomes_sol_3f476872_1779702667.json"
EVO_SHORT = "3f476872"
SYMBOL = "SOLUSDT"


def http(method, path, body=None):
    url = f"{API}{path}"; data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            t = r.read().decode(); return r.status, (json.loads(t) if t else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def find_existing(name):
    s, robots = http("GET", "/robots/")
    if s != 200: return None
    for r in robots:
        if r["name"] == name: return r
    return None


def create_or_get(name, genome_wrapper):
    existing = find_existing(name)
    if existing:
        print(f"  [skip-create] {name} ja existe id={existing['id']} status={existing['status']}"); return existing
    raw = genome_wrapper["genome"]
    strategy_params = dict(raw)
    strategy_params["sortino_baseline"] = float(genome_wrapper.get("sortino", 2.0))
    strategy_params["max_dd_baseline"] = float(genome_wrapper.get("max_drawdown", 5.0))
    strategy_params["source_genome_id"] = genome_wrapper["genome_id"]
    strategy_params["source_fitness"] = float(genome_wrapper.get("fitness", 0.0))
    sl_pct = float(raw.get("stop_loss_pct", 2.0))
    tp_pct = float(raw.get("take_profit_pct", 4.0))
    pos_pct = float(raw.get("position_size_pct", 10.0))
    payload = {
        "name": name, "symbol": SYMBOL, "timeframe": "5m",
        "strategy": "combined", "strategy_params": strategy_params,
        "position_size": pos_pct, "position_size_type": "percent",
        "stop_loss_pct": min(max(sl_pct, 0.1), 50.0),
        "take_profit_pct": min(max(tp_pct, 0.1), 100.0),
        "max_daily_drawdown_pct": 5.0, "max_drawdown_pct": 15.0,
        "mode": "paper", "capital_initial": 10000.0,
        "ensemble_mode": False, "ensemble_genomes": None,
    }
    s, body = http("POST", "/robots/", payload)
    if s != 201: raise RuntimeError(f"create {name} failed: {s} {body}")
    print(f"  [created] {name} id={body['id']}")
    return body


def start(rid, name):
    s, body = http("POST", f"/robots/{rid}/start")
    if s not in (200, 201): raise RuntimeError(f"start {name} ({rid}) failed: {s} {body}")
    msg = body.get('message') if isinstance(body, dict) else str(body)
    print(f"  [started] {name} -> {msg}")


def main():
    d = json.loads(JSON_PATH.read_text())
    created = []
    print(f"== Carregando {len(d['top_genomes'])} genomas SOL ==")
    for rank, g in enumerate(d["top_genomes"], start=1):
        name = f"SOL_{EVO_SHORT}_top{rank}"
        robot = create_or_get(name, g)
        created.append((name, robot["id"], robot["status"]))

    print("\n== Iniciando robos ==")
    for name, rid, status in created:
        if status == "active":
            print(f"  [skip-start] {name} ja active"); continue
        start(rid, name)

    print("\n== Resumo ==")
    s, robots = http("GET", "/robots/")
    if s == 200:
        for r in robots:
            if r["name"].startswith("SOL_"):
                print(f"  {r['name']:<22} id={r['id']} status={r['status']} cap={r['capital_current']:.2f}")
    out = ROOT / "results" / "paper_sol_run_20260525.json"
    out.write_text(json.dumps([{"name": n, "id": i, "status": s} for n, i, s in created], indent=2))
    print(f"\nSalvo: {out}")


if __name__ == "__main__":
    main()

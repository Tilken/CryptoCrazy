"""Cria robôs paper a partir do portfolio_optimizer_20260526.json.

Reusa lógica de paper_create_5bots.py — adaptado para:
- Ler allocation do otimizador.
- Capital por robô = amount_usd da allocation Markowitz.
- Nome padronizado: {SYM}_{source}_{hash8}_top{rank}.
- Idempotente: skip-create se nome já existe.

Uso: python paper_create_v2_portfolio.py <jwt>
"""
import json
import sys
from pathlib import Path
import urllib.request
import urllib.error

API = "http://127.0.0.1:8002/api"
TOKEN = sys.argv[1] if len(sys.argv) > 1 else None
if not TOKEN:
    print("usage: paper_create_v2_portfolio.py <jwt>")
    sys.exit(2)

HEADERS = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
ROOT = Path(__file__).resolve().parent.parent
OPTIMIZER_JSON = ROOT / "results" / "portfolio_optimizer_20260526.json"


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


def find_existing(name: str):
    status, robots = http("GET", "/robots/")
    if status != 200:
        return None
    for r in robots:
        if r["name"] == name:
            return r
    return None


def slot_to_robot_name(slot: dict, rank: int) -> str:
    sym = slot["symbol"].replace("USDT", "")
    src = slot["source"]  # v1_rc / v2_cpcv
    src_tag = "v1rc" if src == "v1_rc" else "v2cpcv"
    return f"{sym}_{src_tag}_{slot['candidate_id']}_r{rank}"


def create_or_get(name: str, symbol: str, slot: dict) -> dict:
    existing = find_existing(name)
    if existing:
        print(f"  [skip-create] {name} ja existe id={existing['id']} status={existing['status']}")
        return existing

    raw_genome = slot.get("genome_dict") or {}
    if not raw_genome:
        raise ValueError(f"genome_dict ausente em {name}")

    strategy_params = dict(raw_genome)
    strategy_params["source_genome_id"] = slot["candidate_id"]
    strategy_params["source_label"] = slot["label"]
    strategy_params["allocation_weight"] = slot["weight"]
    strategy_params["allocation_amount_usd"] = slot["amount_usd"]

    sl_pct = float(raw_genome.get("stop_loss_pct", 2.0))
    tp_pct = float(raw_genome.get("take_profit_pct", 4.0))
    pos_pct = float(raw_genome.get("position_size_pct", 10.0))

    payload = {
        "name": name,
        "symbol": symbol,
        "timeframe": "5m",
        "strategy": "combined",
        "strategy_params": strategy_params,
        "position_size": pos_pct,
        "position_size_type": "percent",
        "stop_loss_pct": min(max(sl_pct, 0.1), 50.0),
        "take_profit_pct": min(max(tp_pct, 0.1), 100.0),
        "max_daily_drawdown_pct": 5.0,
        "max_drawdown_pct": 15.0,
        "mode": "paper",
        "capital_initial": float(slot["amount_usd"]),
        "ensemble_mode": False,
        "ensemble_genomes": None,
    }
    status, body = http("POST", "/robots/", payload)
    if status != 201:
        raise RuntimeError(f"create {name} failed: {status} {body}")
    print(f"  [created] {name} id={body['id']} capital=${slot['amount_usd']:.0f}")
    return body


def start(robot_id: str, name: str):
    status, body = http("POST", f"/robots/{robot_id}/start")
    if status not in (200, 201):
        raise RuntimeError(f"start {name} ({robot_id}) failed: {status} {body}")
    print(f"  [started] {name}")


def main():
    if not OPTIMIZER_JSON.exists():
        print(f"ERRO: rode primeiro scripts/portfolio_optimizer_v2.py")
        sys.exit(2)
    d = json.load(open(OPTIMIZER_JSON))
    slots = d.get("slots") or []
    if not slots:
        print("ERRO: sem slots na allocation otimizada")
        sys.exit(2)

    print(f"== portfolio_optimizer carregado ==")
    print(f"  capital total: ${d['capital_total_usd']:,.0f}")
    print(f"  selected: {d['selected_for_paper_trading']}")
    print(f"  slots ({len(slots)}):")
    for s in slots:
        print(f"    {s['label']:<30} {s['symbol']:<8} ${s['amount_usd']:>8.0f} w={s['weight']*100:.1f}%")

    created = []
    print(f"\n== criando/recuperando robos ==")
    for rank, slot in enumerate(slots, 1):
        name = slot_to_robot_name(slot, rank)
        robot = create_or_get(name, slot["symbol"], slot)
        created.append((name, slot["symbol"], robot["id"], robot["status"], robot.get("mode", "?"), slot["amount_usd"]))

    print(f"\n== iniciando robos ==")
    for name, symbol, rid, status, mode, amt in created:
        if status == "active":
            print(f"  [skip-start] {name} ja active")
            continue
        try:
            start(rid, name)
        except Exception as e:
            print(f"  [WARN] start {name}: {e}")

    print(f"\n== resumo final ==")
    s, robots = http("GET", "/robots/")
    summary = []
    if s == 200:
        names_set = {c[0] for c in created}
        for r in robots:
            if r["name"] in names_set:
                row = (r["name"], r["id"], r["symbol"], r.get("mode","?"), r.get("status","?"),
                       float(r.get("capital_current") or 0))
                print(f"  {row[0]:<30} id={row[1][:36]} sym={row[2]:<8} mode={row[3]:<6} status={row[4]:<8} cap=${row[5]:.2f}")
                summary.append({"name": row[0], "id": row[1], "symbol": row[2],
                                "mode": row[3], "status": row[4], "capital_current": row[5]})

    out_path = ROOT / "results" / "paper_portfolio_v2_20260526.json"
    out_path.write_text(json.dumps({
        "timestamp_start": d.get("timestamp"),
        "optimizer_json": str(OPTIMIZER_JSON.name),
        "selected_allocation": d["selected_for_paper_trading"],
        "n_robots_created": len(created),
        "robots": summary,
    }, indent=2, default=str))
    print(f"\nresumo salvo em {out_path}")


if __name__ == "__main__":
    main()

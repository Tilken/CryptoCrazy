"""Local HTTP Server + Research Launcher API for quant_core Dashboard.

Serves ``data/reports/`` on http://127.0.0.1:8050 and exposes three lightweight
JSON endpoints so the user can launch new strategy research campaigns directly
from a button in the web dashboard:
  * GET  /api/status        -> live state of active/last research job + log tail
  * GET  /api/runs          -> list of saved dashboard HTML / JSON reports
  * POST /api/run-research  -> launches round3 / round2 / overnight in background
"""

from __future__ import annotations

import argparse
import datetime as dt
import http.server
import json
import os
import socketserver
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

from .paper_view import load_paper_trading_payload

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_REPORTS_DIR = PROJECT_ROOT / "data" / "reports"


class _JobManager:
    """Thread-safe single-flight subprocess manager for UI-triggered research runs."""

    def __init__(self, reports_dir: Path) -> None:
        self.reports_dir = reports_dir
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._state: dict[str, Any] = {
            "status": "idle",
            "mode": None,
            "started_at": None,
            "finished_at": None,
            "exit_code": None,
            "log_file": None,
            "command": None,
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            if self._proc is not None:
                rc = self._proc.poll()
                if rc is not None:
                    self._state["status"] = "done" if rc == 0 else "error"
                    self._state["exit_code"] = int(rc)
                    self._state["finished_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    self._proc = None

            out = dict(self._state)
            log_path = Path(out["log_file"]) if out.get("log_file") else None
            if log_path and log_path.exists():
                try:
                    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                    out["log_tail"] = "\n".join(lines[-45:])
                except Exception:
                    out["log_tail"] = ""
            else:
                out["log_tail"] = ""
            return out

    def stop(self) -> tuple[bool, dict[str, Any]]:
        with self._lock:
            stop_flag = self.reports_dir / "factory_stop.flag"
            if self._proc is None or self._proc.poll() is not None:
                return False, {"error": "Nenhuma execução em andamento para parar.", **self._state}

            # Signal graceful checkpoint & exit for gpu_factory
            try:
                stop_flag.write_text("stop", encoding="utf-8")
            except Exception:
                pass

            # For non-factory campaigns (which don't poll factory_stop.flag), terminate after short grace
            if self._state.get("mode") != "gpu_factory":
                try:
                    self._proc.terminate()
                except Exception:
                    pass
            self._state["stopping"] = True
            return True, dict(self._state)

    def start(
        self,
        *,
        mode: str = "gpu_factory",
        timeframes: str = "1d,4h",
        exchange: str = "binance",
        bootstrap: int = 500,
        sync_data: bool = False,
        duration_minutes: float = 30.0,
        continuous: bool = False,
        reset_history: bool = False,
    ) -> tuple[bool, dict[str, Any]]:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return False, {"error": "Já existe uma execução em andamento.", **self._state}

            stop_flag = self.reports_dir / "factory_stop.flag"
            if stop_flag.exists():
                try:
                    stop_flag.unlink()
                except Exception:
                    pass

            m = mode.strip().lower()
            if m == "gpu_factory":
                module = "quant_core.research.gpu_factory"
                args = [
                    "--exchange", exchange,
                    "--timeframes", timeframes,
                    "--bootstrap", str(int(bootstrap)),
                    "--duration-minutes", "0" if continuous else str(float(duration_minutes)),
                ]
                if continuous or float(duration_minutes) <= 0.0:
                    args.append("--continuous")
                if reset_history:
                    args.append("--reset")
            elif m == "discovery_gpu":
                module = "quant_core.research.discovery_gpu"
                args = ["--exchange", exchange, "--timeframes", timeframes, "--bootstrap", str(int(bootstrap))]
            elif m == "round5":
                module = "quant_core.research.round5"
                args = ["--exchange", exchange, "--timeframes", timeframes, "--bootstrap", str(int(bootstrap))]
            elif m == "round4":
                module = "quant_core.research.round4"
                args = ["--exchange", exchange, "--timeframes", timeframes, "--bootstrap", str(int(bootstrap))]
            elif m == "round3":
                module = "quant_core.research.round3"
                args = ["--exchange", exchange, "--timeframes", timeframes, "--bootstrap", str(int(bootstrap))]
            elif m == "round2":
                module = "quant_core.research.round2"
                args = ["--exchange", exchange, "--timeframes", timeframes, "--bootstrap", str(int(bootstrap))]
            elif m == "overnight":
                module = "quant_core.research.overnight"
                args = ["--exchange", exchange, "--timeframes", timeframes, "--bootstrap", str(int(bootstrap))]
            else:
                return False, {"error": f"Modo inválido: {mode!r}"}

            stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
            self.reports_dir.mkdir(parents=True, exist_ok=True)
            log_file = self.reports_dir / f"ui_run_{m}_{stamp}.log"

            env = os.environ.copy()
            src_dir = str(PROJECT_ROOT / "src")
            env["PYTHONPATH"] = src_dir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            env["PYTHONUNBUFFERED"] = "1"

            if sync_data:
                # Chain quick incremental sync (30d) + research campaign
                py_cmd = (
                    f"import subprocess, sys; "
                    f"r1 = subprocess.run([sys.executable, '-u', '-m', 'quant_core.data.cli', 'sync', "
                    f"'--timeframes', {timeframes!r}, '--exchanges', {exchange!r}, '--days', '30', "
                    f"'--include-spot', '--include-funding']); "
                    f"r2 = subprocess.run([sys.executable, '-u', '-m', {module!r}, *{args!r}]); "
                    f"sys.exit(r2.returncode)"
                )
                cmd = [sys.executable, "-u", "-c", py_cmd]
            else:
                cmd = [sys.executable, "-u", "-m", module, *args]

            fh = log_file.open("w", encoding="utf-8")
            self._proc = subprocess.Popen(
                cmd,
                cwd=str(PROJECT_ROOT),
                env=env,
                stdout=fh,
                stderr=subprocess.STDOUT,
                text=True,
            )
            self._state = {
                "status": "running",
                "mode": m,
                "started_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "finished_at": None,
                "exit_code": None,
                "log_file": str(log_file),
                "command": " ".join(cmd[:6]),
            }
            return True, dict(self._state)


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    # On Windows, SO_REUSEADDR allows dual-binding where an older stale server keeps
    # intercepting HTTP requests; disable reuse on Windows so port conflicts fail fast.
    allow_reuse_address = os.name != "nt"


def _make_handler(reports_dir: Path, jobs: _JobManager):
    class DashboardHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(reports_dir), **kwargs)

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path in ("/", ""):
                self.send_response(302)
                self.send_header("Location", "/dashboard_latest.html")
                self.end_headers()
                return
            if self.path == "/api/status":
                st = jobs.status()
                st["supported_modes"] = ["gpu_factory", "discovery_gpu", "round5", "round4", "round3", "round2", "overnight"]
                self._send_json(200, st)
                return
            if self.path == "/api/runs":
                dashboards = sorted(
                    [p.name for p in reports_dir.glob("dashboard_*.html") if p.name != "dashboard_latest.html"],
                    reverse=True,
                )
                self._send_json(200, {"dashboards": dashboards})
                return
            if self.path == "/api/paper/books":
                self._send_json(200, load_paper_trading_payload(reports_dir=reports_dir))
                return
            super().do_GET()

        def do_POST(self) -> None:
            if self.path == "/api/paper/step":
                length = int(self.headers.get("Content-Length", "0") or 0)
                body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                try:
                    req = json.loads(body) if body.strip() else {}
                except json.JSONDecodeError:
                    self._send_json(400, {"error": "Invalid JSON body"})
                    return

                run_name = str(req.get("run_name", "live_paper_carry_pm")).strip() or "live_paper_carry_pm"
                # Sanitize run_name to simple path-safe token
                run_name = "".join(ch for ch in run_name if ch.isalnum() or ch in ("_", "-")) or "live_paper_carry_pm"
                capital = float(req.get("capital", 10_000.0))
                blend = bool(req.get("blend", False))
                sync_data = bool(req.get("sync_data", False))

                env = os.environ.copy()
                src_dir = str(PROJECT_ROOT / "src")
                env["PYTHONPATH"] = src_dir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
                env["PYTHONUNBUFFERED"] = "1"

                try:
                    if sync_data:
                        subprocess.run(
                            [
                                sys.executable, "-m", "quant_core.data.cli", "sync",
                                "--exchanges", "binance", "--timeframes", "1d",
                                "--days", "7", "--include-spot", "--include-funding",
                            ],
                            cwd=str(PROJECT_ROOT),
                            env=env,
                            capture_output=True,
                            text=True,
                            timeout=60,
                            check=False,
                        )

                    cmd = [
                        sys.executable, "-m", "quant_core.execution.cli", "paper-step",
                        "--run-name", run_name, "--capital", str(capital),
                    ]
                    if blend:
                        cmd.append("--blend")
                    res = subprocess.run(
                        cmd,
                        cwd=str(PROJECT_ROOT),
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=60,
                        check=False,
                    )
                    if res.returncode != 0:
                        self._send_json(500, {"error": res.stderr.strip() or res.stdout.strip() or "Paper step failed"})
                        return
                    step_report = json.loads(res.stdout) if res.stdout.strip().startswith("{") else {"raw": res.stdout}
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "step_report": step_report,
                            "paper": load_paper_trading_payload(reports_dir=reports_dir),
                        },
                    )
                except Exception as exc:
                    self._send_json(500, {"error": str(exc)})
                return

            if self.path == "/api/stop-research":
                ok_s, info_s = jobs.stop()
                self._send_json(200 if ok_s else 409, info_s)
                return

            if self.path != "/api/run-research":
                self._send_json(404, {"error": "Not found"})
                return
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            try:
                req = json.loads(body) if body.strip() else {}
            except json.JSONDecodeError:
                self._send_json(400, {"error": "Invalid JSON body"})
                return

            ok, info = jobs.start(
                mode=str(req.get("mode", "gpu_factory")),
                timeframes=str(req.get("timeframes", "1d,4h")),
                exchange=str(req.get("exchange", "binance")),
                bootstrap=int(req.get("bootstrap", 500)),
                sync_data=bool(req.get("sync_data", False)),
                duration_minutes=float(req.get("duration_minutes", 30.0)),
                continuous=bool(req.get("continuous", False)),
                reset_history=bool(req.get("reset_history", False)),
            )
            self._send_json(200 if ok else 409, info)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # Keep console clean (skip noisy /api/status polling logs)
            if args and "/api/status" in str(args[0]):
                return
            super().log_message(format, *args)

    return DashboardHandler


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="quant_core.reporting.server", description="Host quant_core dashboard & API")
    p.add_argument("--port", type=int, default=8050)
    p.add_argument("--dir", default=str(DEFAULT_REPORTS_DIR))
    p.add_argument("--open", action="store_true", help="Open dashboard_latest.html in default browser")
    args = p.parse_args(argv)

    root = Path(args.dir)
    root.mkdir(parents=True, exist_ok=True)
    jobs = _JobManager(root)
    handler = _make_handler(root, jobs)
    url = f"http://127.0.0.1:{args.port}/dashboard_latest.html"

    print("=" * 72)
    print(f"  quant_core Dashboard Server rodando em: {url}")
    print("  Botao 'Gerar Novas Estrategias' habilitado via API local (/api/run-research)")
    print("  Pressione Ctrl+C para encerrar.")
    print("=" * 72, flush=True)

    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nEncerrando servidor...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

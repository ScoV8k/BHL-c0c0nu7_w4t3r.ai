"""Uruchamia cały system na pokaz jedną komendą i zatrzymuje go Ctrl+C.

  python start_demo.py [--reset] [--no-basal] [--no-whisper] [--no-worker] [--no-browser]

Uruchamia (każdy jako osobny proces, logi w katalogu tymczasowym, ścieżka wypisana na starcie):
  backend     uvicorn backend.app.main:app            :8000
  whisper     python -m whisper.live_server           :8001  (mikrofon z dashboardu -> tekst)
  basal       basal-serve (MLX)                       :8002  (kategorie; inny port niż backend)
  worker      python -m ai.worker --basal                    (LLM w Ollamie + basal, gdy rozmowa ucichnie;
                                                              bez basala --llm-labels: kategorie z LLM)
Po ocenie backend uruchamia agenta (AGENT_MODEL w Ollamie), który robi odprawę dla operatora (panel zgłoszenia).
Backend dostaje BHL_SIM_AI=worker: nagranie z dashboardu tylko transkrybuje, ocenia worker (bez podwójnej oceny).
  dashboard   npm run dev                             :5173
Usługa, która już działa na swoim porcie, nie jest uruchamiana drugi raz. Ollama musi działać osobno
(sprawdzamy tylko, czy odpowiada i czy ma model). Basal: BASAL_SERVE (domyślnie ~/basal-env/bin/basal-serve)
i BASAL_MODEL (domyślnie ~/models/basal-omni-1.0-mini-MLX), tryb BASAL_MODE (domyślnie mlx).
"""
import argparse
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
import webbrowser

ROOT = pathlib.Path(__file__).resolve().parent
PY = sys.executable
LOGS = pathlib.Path(tempfile.gettempdir()) / "bhl-demo"
HOME = pathlib.Path.home()
BASAL_PORT = 8002
OLLAMA = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("CLEANER_MODEL", "qwen3:4b")
AGENT_MODEL = os.environ.get("AGENT_MODEL", "Qwen-9B-uncensored:latest")


def get(url, timeout=1.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, r.read()
    except Exception:  # noqa: BLE001 - brak odpowiedzi = usługa nie działa
        return None, b""


def up(url):
    # Vite nasłuchuje na "localhost" (często tylko IPv6), uvicorn na 127.0.0.1: sprawdzamy oba adresy.
    for u in {url, url.replace("127.0.0.1", "localhost")}:
        status, _ = get(u)
        if status is not None and status < 500:
            return True
    return False


def start(name, cmd, env=None, cwd=ROOT):
    LOGS.mkdir(parents=True, exist_ok=True)
    log = open(LOGS / f"{name}.log", "w", encoding="utf-8")
    flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    return subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, env={**os.environ, **(env or {})}, **flags)


def wait(url, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if up(url):
            return True
        time.sleep(0.5)
    return False


def stop(procs):
    for p in procs.values():
        if p.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
            else:
                os.killpg(p.pid, signal.SIGTERM)
    for p in procs.values():
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset", action="store_true", help="baza od nowa z danymi testowymi (backend/seed.py --reset)")
    ap.add_argument("--no-basal", action="store_true")
    ap.add_argument("--no-whisper", action="store_true")
    ap.add_argument("--no-worker", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)        # status widać od razu, także gdy wyjście idzie do pliku

    procs, status = {}, {}
    print(f"Logi: {LOGS}")

    if a.reset:
        subprocess.run([PY, "backend/seed.py", "--reset"], cwd=ROOT, check=True)

    def service(name, health, cmd, seconds, env=None, cwd=ROOT):
        if up(health):
            status[name] = "już działał"
            return True
        try:
            procs[name] = start(name, cmd, env, cwd)
        except FileNotFoundError:
            status[name] = f"NIE WSTAŁ: nie ma polecenia {cmd[0]}"
            return False
        ok = wait(health, seconds)
        status[name] = "OK" if ok else f"NIE WSTAŁ (log: {LOGS / (name + '.log')})"
        return ok

    try:
        if not service("backend", "http://127.0.0.1:8000/health",
                       [PY, "-m", "uvicorn", "backend.app.main:app", "--port", "8000"], 30,
                       env={"BHL_SIM_AI": "inline" if a.no_worker else "worker", "BHL_API": "http://127.0.0.1:8000"}):
            raise SystemExit("Backend nie działa, reszta nie ma sensu. Zobacz log backendu.")

        if not a.no_whisper and service("whisper", "http://127.0.0.1:8001/health",
                                        [PY, "-m", "whisper.live_server", "--port", "8001"], 60):
            time.sleep(3)                                           # model ładuje się w tle; błąd importu widać od razu
            _, body = get("http://127.0.0.1:8001/health")
            err = json.loads(body or b"{}").get("error")
            if err:
                status["whisper"] = f"NIE DZIAŁA: {err} (pip install faster-whisper)"

        basal_ok = False
        if not a.no_basal:
            serve = os.environ.get("BASAL_SERVE", str(HOME / "basal-env/bin/basal-serve"))
            model = os.environ.get("BASAL_MODEL", str(HOME / "models/basal-omni-1.0-mini-MLX"))
            if shutil.which(serve) or pathlib.Path(serve).exists():
                basal_ok = service("basal", f"http://127.0.0.1:{BASAL_PORT}/health", [
                    serve, "--model", model, "--mode", os.environ.get("BASAL_MODE", "mlx"), "--port", str(BASAL_PORT)],
                    90, env={"HF_HUB_OFFLINE": "1"})
            else:
                status["basal"] = f"pominięty: nie ma {serve} (ustaw BASAL_SERVE)"

        code, body = get(f"{OLLAMA}/api/tags")
        if code is None:
            status["ollama"] = "NIE DZIAŁA: uruchom Ollamę (bez niej worker nie policzy streszczenia)"
        else:
            names = [m.get("name", "") for m in json.loads(body or b"{}").get("models", [])]
            missing = [m for m in (OLLAMA_MODEL, AGENT_MODEL) if not any(n == m or n == f"{m}:latest" for n in names)]
            status["ollama"] = "OK" if not missing else "brak modelu: " + "; ".join(f"ollama pull {m}" for m in missing)

        if not a.no_worker:
            cmd = [PY, "-m", "ai.worker", "--api", "http://127.0.0.1:8000"] + (["--basal"] if basal_ok else ["--llm-labels"])
            procs["worker"] = start("worker", cmd, env={"BASAL_URL": f"http://127.0.0.1:{BASAL_PORT}"})
            time.sleep(4)
            status["worker"] = ("OK" + ("" if basal_ok else " (bez basala: kategorie z LLM, do sprawdzenia)")) if procs["worker"].poll() is None \
                else f"NIE WSTAŁ (log: {LOGS / 'worker.log'})"

        npm = shutil.which("npm") or shutil.which("npm.cmd") or "npm"
        service("dashboard", "http://127.0.0.1:5173/", [npm, "run", "dev", "--", "--port", "5173", "--strictPort"], 60,
                cwd=ROOT / "dashboard")

        print()
        for name, s in status.items():
            print(f"  {name:<10} {s}")
        print("\nDashboard: http://localhost:5173  (mikrofon działa tylko pod localhost). Ctrl+C zatrzymuje wszystko.")
        if not a.no_browser and up("http://127.0.0.1:5173/"):
            webbrowser.open("http://localhost:5173")

        while True:
            time.sleep(2)
            for name, p in list(procs.items()):
                if p.poll() is not None:
                    print(f"!! {name} zakończył się (kod {p.returncode}), log: {LOGS / (name + '.log')}")
                    del procs[name]
    except KeyboardInterrupt:
        pass
    finally:
        print("\nZatrzymuję…")
        stop(procs)


if __name__ == "__main__":
    main()

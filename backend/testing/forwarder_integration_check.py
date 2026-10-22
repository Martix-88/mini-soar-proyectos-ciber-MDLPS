import json, os, sqlite3, subprocess, sys, time, urllib.request, tempfile, importlib.util, socket

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # raiz del repo
spec = importlib.util.spec_from_file_location("forwarder", os.path.join(root, "ingest/forwarder.py"))
fw = importlib.util.module_from_spec(spec); spec.loader.exec_module(fw)

tmp = tempfile.mkdtemp()
out = os.path.join(tmp, "out"); os.makedirs(out)
db = os.path.join(tmp, "db", "soar.db"); state = os.path.join(tmp, "state", "f.json")
port = 8765
url = f"http://127.0.0.1:{port}/ingest"

def start_backend():
    env = dict(os.environ, DATABASE_PATH=db)
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--port", str(port), "--app-dir", os.path.join(root, "backend")],
                         env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1); return p
        except Exception: time.sleep(0.2)
    raise SystemExit("backend no arranca")

def count():
    c = sqlite3.connect(db); n = c.execute("select count(*) from raw_events").fetchone()[0]; c.close(); return n

def ev(off, msg="m"):
    return json.dumps({"message": msg, "log": {"offset": off, "file": {"fingerprint": "fp"}}}) + "\n"

def check(name, cond):
    print(("OK   " if cond else "FALLO"), name)
    if not cond: global failed; failed = True
failed = False

# orden de ficheros (caso real observado + dia siguiente + sufijo >9)
for n in ["events-20261019-10.ndjson","events-20261019.ndjson","events-20261019-2.ndjson","events-20261020.ndjson","events-20261019-1.ndjson","otro.txt"]:
    open(os.path.join(out, n), "w").close()
check("orden por (fecha, numero)", fw.list_event_files(out) == ["events-20261019.ndjson","events-20261019-1.ndjson","events-20261019-2.ndjson","events-20261019-10.ndjson","events-20261020.ndjson"])
for n in os.listdir(out): os.remove(os.path.join(out, n))

# 1) backend CAIDO: no pierde nada
f1 = os.path.join(out, "events-20261019.ndjson")
open(f1, "w").write(ev(1) + ev(2))
try: fw.run_once(out, state, url); check("backend caido lanza BackendDown", False)
except fw.BackendDown: check("backend caido lanza BackendDown", True)
check("con backend caido el puntero no avanza", fw.load_state(state).get("events-20261019.ndjson", 0) == 0)

# 2) backend arriba: envia
p = start_backend()
check("envia 2 eventos al volver el backend", fw.run_once(out, state, url) == 2 and count() == 2)
# 3) sin novedades: no reenvia
check("sin lineas nuevas no envia nada", fw.run_once(out, state, url) == 0)
# 4) linea a medio escribir
with open(f1, "a") as f: f.write(ev(3)[:20])
check("linea incompleta se espera", fw.run_once(out, state, url) == 0 and count() == 2)
with open(f1, "a") as f: f.write(ev(3)[20:])
check("linea completada se envia", fw.run_once(out, state, url) == 1 and count() == 3)
# 5) estado perdido: reenvia todo pero el backend deduplica
os.remove(state)
fw.run_once(out, state, url)
check("sin estado se reenvia pero NO se duplica", count() == 3)
# 6) fichero nuevo tras reinicio de Filebeat (-1)
open(os.path.join(out, "events-20261019-1.ndjson"), "w").write(ev(100, "otro"))
check("fichero con sufijo -1 se lee", fw.run_once(out, state, url) == 1 and count() == 4)
# 7) linea basura / rechazada y linea en blanco
with open(os.path.join(out, "events-20261019-1.ndjson"), "a") as f: f.write("no es json\n\n" + "[1,2]\n" + ev(101, "despues"))
n = fw.run_once(out, state, url)
check("lineas invalidas se saltan sin bloquear las buenas", n == 1 and count() == 5)
# 8) rotacion: fichero borrado se olvida del estado
os.remove(os.path.join(out, "events-20261019.ndjson")); fw.run_once(out, state, url)
check("fichero borrado sale del estado", "events-20261019.ndjson" not in fw.load_state(state))
# 9) estado corrupto
open(state, "w").write("{{basura")
fw.run_once(out, state, url)
check("estado corrupto no rompe y no duplica", count() == 5)
# 10) backend se cae a mitad: conserva lo enviado
p.terminate(); p.wait()
open(os.path.join(out, "events-20261019-1.ndjson"), "a").write(ev(102, "x"))
try: fw.run_once(out, state, url)
except fw.BackendDown: pass
p = start_backend()
check("tras caida a mitad se recupera sin duplicar", fw.run_once(out, state, url) == 1 and count() == 6)
p.terminate()
print("RESULTADO:", "FALLOS" if failed else "todo OK")
sys.exit(1 if failed else 0)
"""Local-only API Studio, Python 3.11+, no third-party dependencies."""
import json
import os
import secrets
import sqlite3
import threading
import uuid
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from providers import PROVIDERS, probe, now
from vault import seal, unseal

ROOT = Path(__file__).resolve().parent
PORT = 8766
ORIGIN = f"http://127.0.0.1:{PORT}"
TOKEN = secrets.token_urlsafe(32)
DB = Path(os.environ.get("LOCALAPPDATA", str(Path.home()/".local"/"share"))) / "APIStudio" / "studio.sqlite3"
LOCK = threading.RLock()
PROBING = set()
FIELDS = ("label","provider","account","expiry","credit_expiry","daily_limit","daily_used","monthly_limit","monthly_used","quota_model","notes","enabled")

def connect():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c = sqlite3.connect(DB,timeout=10)
    c.row_factory = sqlite3.Row
    return c

def init():
    with connect() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("""CREATE TABLE IF NOT EXISTS credentials(
            id TEXT PRIMARY KEY, label TEXT NOT NULL, provider TEXT NOT NULL,
            account TEXT NOT NULL, expiry TEXT, credit_expiry TEXT,
            daily_limit INTEGER, daily_used INTEGER, monthly_limit INTEGER, monthly_used INTEGER,
            quota_model TEXT, notes TEXT, enabled INTEGER NOT NULL,
            secret BLOB, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, snapshot TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS checks(
            id INTEGER PRIMARY KEY, credential_id TEXT NOT NULL, checked_at TEXT NOT NULL,
            status TEXT NOT NULL, metadata_calls INTEGER NOT NULL, quota TEXT NOT NULL)""")

def public(row):
    d = dict(row)
    d["has_secret"] = d.pop("secret") is not None
    d["snapshot"] = json.loads(d["snapshot"]) if d["snapshot"] else None
    d["enabled"] = bool(d["enabled"])
    return d

def bounded_text(value, size):
    if not isinstance(value,str) or len(value)>size: raise ValueError("Texte invalide ou trop long.")
    return value.strip()

def parse(data):
    p = data.get("provider")
    if p not in PROVIDERS: raise ValueError("Fournisseur inconnu.")
    label = bounded_text(data.get("label",""),100)
    if not label: raise ValueError("Nom obligatoire.")
    values = {"provider":p,"label":label,"account":bounded_text(data.get("account",""),100),
              "quota_model":bounded_text(data.get("quota_model",""),150),"notes":bounded_text(data.get("notes",""),1500)}
    for field in ("expiry","credit_expiry"):
        s = data.get(field) or None
        if s is not None:
            if not isinstance(s,str): raise ValueError("Date invalide.")
            s = date.fromisoformat(s).isoformat()
        values[field]=s
    for field in ("daily_limit","daily_used","monthly_limit","monthly_used"):
        v = data.get(field)
        if v is not None and (type(v) is not int or not 0 <= v <= 10**12): raise ValueError("Quota invalide.")
        values[field]=v
    if type(data.get("enabled",True)) is not bool: raise ValueError("État invalide.")
    values["enabled"]=int(data.get("enabled",True))
    return values

def save(data):
    values = parse(data)
    kid = data.get("id")
    key = bounded_text(data.get("secret",""),4096)
    if key and any(ord(ch)<33 or ord(ch)>126 for ch in key): raise ValueError("Caractères de clé invalides.")
    with LOCK, connect() as c:
        old = c.execute("SELECT * FROM credentials WHERE id=?",(kid,)).fetchone() if kid else None
        if kid and old is None: raise ValueError("Clé introuvable.")
        if kid in PROBING: raise ValueError("Vérification en cours.")
        if old and old["provider"] != values["provider"]: raise ValueError("Créer une nouvelle fiche pour changer de fournisseur.")
        encrypted = seal(key) if key else old["secret"] if old else None
        # Reject accidental duplicate secrets for same provider without exposing them.
        if key:
            for r in c.execute("SELECT id,secret FROM credentials WHERE provider=? AND secret IS NOT NULL",(values["provider"],)):
                if r["id"] != kid and secrets.compare_digest(unseal(r["secret"]),key):
                    raise ValueError("Cette clé est déjà enregistrée.")
        kid = kid or uuid.uuid4().hex
        stamp = now()
        args = [values[f] for f in FIELDS]
        if old:
            c.execute("UPDATE credentials SET "+",".join(f+"=?" for f in FIELDS)+",secret=?,updated_at=?,snapshot=? WHERE id=?",
                      (*args,encrypted,stamp,None if key else old["snapshot"],kid))
        else:
            cols = ",".join(FIELDS)
            c.execute(f"INSERT INTO credentials(id,{cols},secret,created_at,updated_at) VALUES ({','.join('?' for _ in range(len(FIELDS)+4))})",
                      (kid,*args,encrypted,stamp,stamp))
    return kid

def state():
    with connect() as c:
        keys = [public(r) for r in c.execute("SELECT * FROM credentials ORDER BY created_at")]
        checks = [dict(r) for r in c.execute("SELECT * FROM checks ORDER BY id DESC LIMIT 200")]
    for item in checks: item["quota"]=json.loads(item["quota"])
    return {"providers":{k:{"name":v["name"],"dashboard":v["dashboard"],"automatic":bool(v["url"])} for k,v in PROVIDERS.items()},
            "credentials":keys,"checks":checks,"csrf":TOKEN}

def check(kid):
    with LOCK, connect() as c:
        row = c.execute("SELECT * FROM credentials WHERE id=?",(kid,)).fetchone()
        if row is None or not row["enabled"]: raise ValueError("Clé absente ou désactivée.")
        if kid in PROBING: raise ValueError("Vérification déjà en cours.")
        PROBING.add(kid)
    try:
        secret = unseal(row["secret"]) if row["secret"] else ""
        result = probe(row["provider"],secret)
        # Never persist arbitrary provider content containing the supplied secret.
        raw = json.dumps(result,ensure_ascii=True)
        if secret and (secret in raw or secret in json.dumps(result,ensure_ascii=False)):
            raise ValueError("Réponse contenant une donnée sensible ; ignorée.")
        with LOCK, connect() as c:
            c.execute("UPDATE credentials SET snapshot=? WHERE id=?",(raw,kid))
            c.execute("INSERT INTO checks(credential_id,checked_at,status,metadata_calls,quota) VALUES(?,?,?,?,?)",
                      (kid,result["checked_at"],result["status"],result["metadata_calls"],json.dumps(result["quota"])))
        return result["status"]
    finally:
        with LOCK: PROBING.discard(kid)

def remove(kid):
    with LOCK, connect() as c:
        if kid in PROBING: raise ValueError("Vérification en cours.")
        c.execute("DELETE FROM checks WHERE credential_id=?",(kid,))
        c.execute("DELETE FROM credentials WHERE id=?",(kid,))

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,data,mime="application/json; charset=utf-8"):
        payload=json.dumps(data,ensure_ascii=False).encode() if mime.startswith("application/json") else data
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; connect-src 'self'")
        self.send_header("X-Frame-Options","DENY")
        self.end_headers()
        self.wfile.write(payload)
    def allowed(self,write=False):
        if self.headers.get("Host") != f"127.0.0.1:{PORT}": return False
        if self.headers.get("Origin") not in (None,ORIGIN): return False
        if self.headers.get("Sec-Fetch-Site") not in (None,"same-origin","none"): return False
        return not write or (secrets.compare_digest(self.headers.get("X-Studio-Token",""),TOKEN) and self.headers.get("Content-Type","").split(";")[0]=="application/json")
    def do_GET(self):
        if not self.allowed(): return self.reply(403,{"error":"Accès local uniquement."})
        path=urlsplit(self.path).path
        if path=="/api/state": return self.reply(200,state())
        if path=="/health": return self.reply(200,{"status":"ok"})
        static={"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),"/style.css":("style.css","text/css")}
        if path in static:
            name,mime=static[path]
            return self.reply(200,(ROOT/"static"/name).read_bytes(),mime+"; charset=utf-8")
        self.reply(404,{"error":"Introuvable."})
    def do_POST(self):
        if not self.allowed(True): return self.reply(403,{"error":"Requête locale non autorisée."})
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=32768: raise ValueError("Taille de requête invalide.")
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict): raise ValueError("Objet JSON attendu.")
            path=urlsplit(self.path).path
            if path=="/api/save": result={"id":save(data)}
            elif path=="/api/check": result={"status":check(data.get("id"))}
            elif path=="/api/delete": remove(data.get("id")); result={"ok":True}
            else: return self.reply(404,{"error":"Introuvable."})
            self.reply(200,result)
        except (ValueError,TypeError):
            # Do not echo untrusted input or exception messages that could contain a key.
            self.reply(400,{"error":"Données invalides, clé déjà présente ou opération en cours."})
        except (RuntimeError,OSError,sqlite3.Error):
            self.reply(503,{"error":"Coffre Windows ou stockage local indisponible."})
        except Exception:
            self.reply(500,{"error":"Erreur interne ; aucune donnée sensible affichée."})

if __name__=="__main__":
    init()
    print("API Studio : "+ORIGIN,flush=True)
    ThreadingHTTPServer(("127.0.0.1",PORT),Handler).serve_forever()

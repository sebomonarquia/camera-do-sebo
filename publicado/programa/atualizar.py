"""Atualização pela internet. Só aceita versão assinada com a chave do dono e mais nova que a instalada."""
import hashlib
import json
import os
import re
import shutil
import ssl
import threading
import time
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(AQUI)
NOVA = os.path.join(APP, "programa_nova")
FONTE = os.environ.get("SEBO_FONTE") or "https://raw.githubusercontent.com/sebomonarquia/camera-do-sebo/main/publicado"
CHAVE = "26feca443b75792b51ec7f05e7a3d923b009e69d5f440d50977d284b2205b4fd"
NOME = re.compile(r"(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9_.\-]*(/[A-Za-z0-9_][A-Za-z0-9_.\-]*)*")

# ---- conferência Ed25519 (RFC 8032), só verificação ----
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P


def _soma(a, b):
    A, B = (a[1] - a[0]) * (b[1] - b[0]) % _P, (a[1] + a[0]) * (b[1] + b[0]) % _P
    C, D = 2 * a[3] * b[3] * _D % _P, 2 * a[2] * b[2] % _P
    E, F, G, H = B - A, D - C, D + C, B + A
    return E * F % _P, G * H % _P, F * G % _P, E * H % _P


def _vezes(n, p):
    q = (0, 1, 1, 0)
    while n:
        if n & 1:
            q = _soma(q, p)
        p = _soma(p, p)
        n >>= 1
    return q


def _ponto(b):
    y = int.from_bytes(b, "little")
    s, y = y >> 255, y & (1 << 255) - 1
    if y >= _P:
        raise ValueError("ponto")
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * pow(2, (_P - 1) // 4, _P) % _P
    if (x * x - x2) % _P or (x == 0 and s):
        raise ValueError("ponto")
    if x & 1 != s:
        x = _P - x
    return x, y, 1, x * y % _P


_G = _ponto((4 * pow(5, _P - 2, _P) % _P).to_bytes(32, "little"))


def assinatura_vale(chave, dados, ass):
    try:
        if len(ass) != 64 or len(chave) != 32:
            return False
        A, R, s = _ponto(chave), _ponto(ass[:32]), int.from_bytes(ass[32:], "little")
        if s >= _L:
            return False
        h = int.from_bytes(hashlib.sha512(ass[:32] + chave + dados).digest(), "little") % _L
        a, b = _vezes(s, _G), _soma(R, _vezes(h, A))
        return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0
    except ValueError:
        return False


# ---- baixar e preparar ----
def instalada():
    try:
        with open(os.path.join(AQUI, "versao.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"n": 0, "versao": "?"}


def _seguro():
    c = ssl.create_default_context()        # certificados do Windows (inclui o do antivírus, se houver)
    try:
        import certifi
        c.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return c


def _baixar(caminho, maximo):
    r = urllib.request.Request(FONTE + "/" + caminho, headers={"User-Agent": "camera-do-sebo", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(r, timeout=30, context=_seguro() if FONTE.startswith('https') else None) as f:
        d = f.read(maximo + 1)
    if len(d) > maximo:
        raise ValueError("arquivo maior que o esperado")
    return d


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


class Atualizador:
    def __init__(self, interno, log):
        self.ruins, self.log = os.path.join(interno, "versoes_ruins.json"), log
        self.atual, self.estado, self.nova, self.texto = instalada(), "", "", ""
        self.trava, self.quando = threading.Lock(), 0.0

    def recusadas(self):
        try:
            with open(self.ruins, encoding="utf-8") as f:
                return set(json.load(f))
        except (OSError, ValueError, TypeError):
            return set()

    def ao_abrir(self):
        """Painel aberto: procura versão nova em segundo plano, no máximo uma vez por minuto."""
        if self.estado != "pronta" and time.time() - self.quando > 60:
            threading.Thread(target=self.procurar, daemon=True).start()

    def procurar(self):
        """Baixa só os arquivos que mudaram. Nada é trocado aqui: a troca é feita pelo iniciar.py."""
        if not FONTE.startswith("http") or not self.trava.acquire(blocking=False):
            return
        try:
            self.quando = time.time()
            if self.estado != "pronta":
                self.estado = "procurando"
            cru = _baixar("versao.json", 1 << 20)
            if not assinatura_vale(bytes.fromhex(CHAVE), cru, _baixar("versao.sig", 64)):
                raise ValueError("assinatura não confere")
            m = json.loads(cru)
            if m["n"] <= self.atual["n"] or m["n"] in self.recusadas():
                self.estado = "em dia"
                return
            pronta = os.path.join(NOVA, "pronta.ok")
            if os.path.exists(pronta):
                with open(pronta) as f:
                    if f.read() == str(m["n"]):
                        self.estado, self.nova, self.texto = "pronta", m["versao"], m.get("texto", "")
                        return
            self.estado, self.nova, self.texto = "baixando", m["versao"], m.get("texto", "")
            shutil.rmtree(NOVA, ignore_errors=True)
            os.makedirs(NOVA)
            if sum(a["tam"] for a in m["arquivos"].values()) > 400 << 20:
                raise ValueError("pacote grande demais")
            for nome, a in m["arquivos"].items():
                if not NOME.fullmatch(nome):
                    raise ValueError("nome de arquivo inválido")
                de, para = os.path.join(AQUI, *nome.split("/")), os.path.join(NOVA, *nome.split("/"))
                os.makedirs(os.path.dirname(para), exist_ok=True)
                if os.path.isfile(de) and os.path.getsize(de) == a["tam"] and _sha(de) == a["sha"]:
                    shutil.copyfile(de, para)
                    continue
                d = _baixar("programa/" + nome, a["tam"])
                if hashlib.sha256(d).hexdigest() != a["sha"]:
                    raise ValueError("arquivo veio diferente: " + nome)
                with open(para, "wb") as f:
                    f.write(d)
                    f.flush()
                    os.fsync(f.fileno())
            with open(pronta, "w") as f:
                f.write(str(m["n"]))
                f.flush()
                os.fsync(f.fileno())
            self.estado = "pronta"
            self.log.info("versão %s baixada, esperando a hora de entrar", m["versao"])
        except Exception as e:
            self.estado = "erro"
            self.log.warning("atualização: %s: %s", type(e).__name__, e)
        finally:
            self.trava.release()

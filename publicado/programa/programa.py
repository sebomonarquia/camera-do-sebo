"""Câmera do Sebo - programa do PC. Recebe as fotos do celular, trata e mostra no painel."""
import contextlib
import ctypes
import hashlib
import hmac
import http.client
import io
import json
import logging
import logging.handlers
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
import zlib
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from acervo import DIAS_GUARDADAS, PASTAS, Acervo, ler_nome, nome_do, partes, valido  # noqa: E402
from atualizar import Atualizador, instalada  # noqa: E402
import sgi  # noqa: E402

PORTA, PORTA_BUSCA = 8790, 8791
MAX_FOTO = 40 * 1024 * 1024
RAIZ = os.environ.get("SEBO_FOTOS") or os.path.join(os.path.expanduser("~"), "Fotos do Sebo")
INTERNO = os.environ.get("SEBO_DADOS") or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Camera do Sebo", "dados")
os.makedirs(INTERNO, exist_ok=True)
log = logging.getLogger("sebo")
log.setLevel(logging.INFO)
_h = logging.handlers.RotatingFileHandler(os.path.join(INTERNO, "registro.txt"), maxBytes=1_000_000, backupCount=2, encoding="utf-8")
_h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
log.addHandler(_h)


class Config:
    def __init__(self):
        self.arq = os.path.join(INTERNO, "config.json")
        try:
            with open(self.arq, encoding="utf-8") as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            self.d = {}
        self.d.setdefault("chave", secrets.token_hex(24))
        self.d.setdefault("pc", secrets.token_hex(6))
        self.salvar()
        self.novo_codigo()
        self.celular = {}
        self.mexeu = 0.0

    def salvar(self):
        tmp = self.arq + ".parte"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.d, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.arq)

    def novo_codigo(self):
        self.codigo, self.erros = f"{secrets.randbelow(10**6):06d}", 0

    _vez = threading.Lock()
    total, livre_em = 0, 0.0

    def parear(self, codigo):
        """Um palpite por vez, um segundo por erro; depois de 20 erros, pausa de 10 minutos."""
        with self._vez:
            if time.time() < self.livre_em:
                return False
            if hmac.compare_digest(codigo.encode(), self.codigo.encode()):
                self.erros = self.total = 0
                return True
            time.sleep(1)
            self.erros += 1
            self.total += 1
            if self.erros >= 5:
                self.novo_codigo()
            if self.total >= 20:
                self.total, self.livre_em = 0, time.time() + 600
                log.warning("muitos códigos errados: ligação de celular pausada por 10 minutos")
            return False


def meu_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.255.254", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# ---------------- trabalho em segundo plano ----------------
def trabalhar(ac, estado, of=None):
    try:
        import capa
        import dvd
        import livro
        import lp
        import tratamento
        pasta = os.path.join(AQUI, "modelos")
        # um detector por categoria: cada um só conhece o que foi ensinado a recortar
        tr = {"L": livro.TratadorLivro(pasta), "CD": capa.TratadorCD(pasta), "DVD": dvd.TratadorDVD(pasta), "LP": lp.TratadorLP(pasta)}
    except Exception:
        log.exception("tratamento não carregou")
        estado["erro"] = "O tratamento de fotos não iniciou. Reinicie o PC; se continuar, instale de novo."
        return
    try:
        import correcoes
        of = of or correcoes.Oficina(ac, pasta)
        of.tr = tr
    except Exception:
        log.exception("corrigir recorte não carregou")       # as fotos continuam sendo tratadas
    estado["pronto"] = True
    seguidas = 0
    while True:
        try:
            uma_foto(ac, tr, tratamento, of)
            seguidas = 0
            if estado["erro"].startswith("Não consegui salvar"):
                estado["erro"] = ""
        except Exception:
            # disco cheio, pasta sumida...: avisa no painel e tenta de novo, sem nunca parar de trabalhar
            log.exception("trabalho interrompido")
            seguidas += 1
            estado["erro"] = "Não consegui salvar as fotos prontas. Confira se há espaço no disco. Vou tentar de novo sozinho."
            try:
                ac.devolver()
            except Exception:
                log.exception("devolver")
            time.sleep(min(60, 5 * seguidas))


def uma_foto(ac, tr, tratamento, of=None):
    f = ac.proxima()
    if not f:
        acordado(False)
        ac.sinal.clear()
        if not ac.na_fila():
            ac.sinal.wait(5)
        return
    acordado(True)
    try:
        with open(ac.original(f), "rb") as arq:
            dados = arq.read()
        if f["giro"]:
            from PIL import Image, ImageOps
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(dados))).convert("RGB").rotate(-f["giro"], expand=True)
            b = io.BytesIO()
            im.save(b, "JPEG", quality=95, subsampling=0)
            dados = b.getvalue()
        if f["modo"] == "inteira":
            jpeg, duv, est = tratamento.inteira(dados), [], "pronta"
        else:
            cat, _, letra = partes(f["num"])
            # capa e verso de CD e LP vão até a beirada da foto; o resto tem o respiro branco dos livros
            margem = 0 if cat in ("CD", "LP") and letra <= 2 else tratamento.MARGEM
            try:
                pronta = corrigida(ac, f, dados, tr[cat], tratamento, margem) if f["modo"] == "corrigida" else None
                if pronta:
                    jpeg, duv = pronta, []
                else:
                    with of.usando if of else contextlib.nullcontext():
                        jpeg, duv = tr[cat].tratar(dados, margem)
                        m = tr[cat].ultima
                    try:
                        import cv2
                        ac.guardar_recorte(f, cv2.imencode(".png", m)[1].tobytes())
                    except Exception:
                        log.exception("guardar contorno")     # só faz falta para corrigir; a foto está pronta
                est = "duvida" if duv else "pronta"
            except tratamento.FotoInvalida as e:
                duv, est = [str(e)], "duvida"
                try:
                    jpeg = tratamento.inteira(dados)   # melhor a foto inteira do que nenhuma
                except tratamento.FotoInvalida:
                    jpeg, est = None, "falhou"
            if cat != "L":
                duv = [re.sub(r"\blivro\b", cat, d) for d in duv]
    except Exception as e:
        log.exception("falha na foto %s/%s", f["dia"], f["num"])
        jpeg, duv, est = None, ["Erro ao tratar: " + type(e).__name__], "falhou"
    ac.concluir(f, jpeg, duv, est)


def corrigida(ac, f, dados, tr, tratamento, margem):
    """Foto corrigida pela pessoa: refaz a partir do contorno dela. None se o contorno se perdeu."""
    import correcoes
    a = tratamento.abrir(dados)
    m = correcoes.contorno(ac, f, a.shape)
    return None if m is None else tr.terminar(a, m, tr.capa_clara(a, m), (), margem)[0]


def faxina(ac):
    """Uma vez por dia, mesmo com o PC sempre ligado."""
    while True:
        try:
            n = ac.limpar_antigas()
            if n:
                log.info("faxina: %d arquivos com mais de %d dias apagados", n, DIAS_GUARDADAS)
        except Exception:
            log.exception("faxina")
        time.sleep(24 * 3600)


def cuidar_da_versao(at, ac, cfg):
    """Procura versão nova ao abrir e a cada 6 horas; troca quando ninguém está usando."""
    time.sleep(20)
    while True:
        if time.time() - at.quando > 6 * 3600 or (at.estado == "erro" and time.time() - at.quando > 1800):
            at.procurar()
        parado = time.time() - max(cfg.celular.get("visto", 0), cfg.mexeu) > 300
        if at.estado == "pronta" and parado and not ac.na_fila():
            reiniciar()
        time.sleep(30)


def reiniciar():
    log.info("reiniciando para atualizar")
    threading.Timer(.4, os._exit, (75,)).start()


def acordado(sim):
    """Evita que o Windows durma no meio da fila."""
    if os.name == "nt":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (1 if sim else 0))


def hora_da_foto(dados, caminho):
    try:
        from PIL import Image
        ex = Image.open(io.BytesIO(dados)).getexif()
        sub = ex.get_ifd(0x8769)
        h = sub.get(36867) or ex.get(306)
        if h:
            d = datetime.strptime(str(h)[:19], "%Y:%m:%d %H:%M:%S")
            return d.strftime("%Y-%m-%dT%H:%M:%S") + "." + re.sub(r"\D", "", str(sub.get(37521) or "0")).ljust(3, "0")[:3]
    except Exception:
        pass
    return datetime.fromtimestamp(os.path.getmtime(caminho)).isoformat(timespec="milliseconds")


def natural(s):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", s)]


def vigiar_pasta(ac):
    """Pasta 'Fotos novas': qualquer foto colocada ali é tratada, na ordem em que foi tirada."""
    antes, teimosas = {}, {}
    while True:
        time.sleep(2)
        try:
            agora = {}
            for n in os.listdir(ac.novas):
                p = os.path.join(ac.novas, n)
                if os.path.isfile(p) and n.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                    st = os.stat(p)
                    if teimosas.get(p) != (st.st_size, st.st_mtime):
                        agora[p] = (st.st_size, st.st_mtime)
            # espera a cópia do lote inteiro terminar, para não errar a ordem
            if agora and agora == antes:
                lote = []
                for p in agora:
                    with open(p, "rb") as f:
                        d = f.read()
                    lote.append((hora_da_foto(d, p), natural(os.path.basename(p)), p))
                lote.sort()
                for h, _, p in lote:
                    with open(p, "rb") as f:
                        d = f.read()
                    ac.receber_da_pasta(h[:10], h, d)
                    try:
                        os.chmod(p, 0o666)      # foto "somente leitura" não deixa apagar no Windows
                        os.remove(p)
                    except OSError:
                        teimosas[p] = agora[p]  # não conseguiu tirar da pasta: não trata de novo
                        log.warning("não consegui tirar da pasta: %s", os.path.basename(p))
                agora = {}
            antes = agora
        except Exception:
            log.exception("pasta Fotos novas")


def responder_busca(cfg):
    """O celular pergunta na rede 'cadê o PC do sebo?' e o programa responde. Assim o IP pode mudar."""
    while True:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("0.0.0.0", PORTA_BUSCA))
            while True:
                try:
                    d, quem = s.recvfrom(200)
                except ConnectionError:      # no Windows, resposta a um celular que já saiu volta como erro
                    continue
                if d.startswith(b"SEBO?"):
                    s.sendto(json.dumps({"sebo": cfg.d["pc"], "nome": socket.gethostname(), "porta": PORTA}).encode(), quem)
        except OSError:
            log.exception("busca na rede")
            time.sleep(10)


# ---------------- servidor ----------------
class Pedido(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Sebo"
    sys_version = ""
    timeout = 60

    def log_message(self, *a):
        pass

    def log_error(self, formato, *a):
        log.info("pedido incompleto: " + formato, *a)

    def responder(self, corpo, tipo="application/json; charset=utf-8", cod=200, extra=()):
        if isinstance(corpo, (dict, list)):
            corpo = json.dumps(corpo, ensure_ascii=False).encode()
        elif isinstance(corpo, str):
            corpo = corpo.encode()
        self.send_response(cod)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in extra:
            self.send_header(k, v)
        if cod >= 400:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(corpo)

    def arquivo(self, p, tipo, extra=()):
        try:
            with open(p, "rb") as f:
                d = f.read()
        except OSError:
            return self.responder({"erro": "não encontrado"}, cod=404)
        self.responder(d, tipo, extra=extra)

    def corpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > MAX_FOTO:
            raise ValueError("tamanho")
        b = self.rfile.read(n)
        if len(b) != n:
            raise ValueError("incompleto")
        return b

    def do_GET(self):
        self.tratar(False)

    def do_POST(self):
        self.tratar(True)

    def tratar(self, post):
        try:
            u = urllib.parse.urlsplit(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            if u.path.startswith("/celular/"):
                return self.celular(u.path[9:], q, post)
            if u.path in ("/app", "/app/") and not post:
                return self.arquivo(os.path.join(AQUI, "paginas", "celular.html"), "text/html; charset=utf-8")
            if u.path == "/app/camera-do-sebo.apk" and not post:
                return self.arquivo(os.path.join(AQUI, "camera-do-sebo.apk"), "application/vnd.android.package-archive",
                                    [("Content-Disposition", 'attachment; filename="camera-do-sebo.apk"')])
            if u.path in ("/icone.png", "/marca.png", "/marca-escura.png", "/logo.png", "/logo-escuro.png") and not post:
                return self.arquivo(os.path.join(AQUI, "paginas", u.path[1:]), "image/png")
            # daqui para baixo é o painel: só neste computador
            anfitriao = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if self.client_address[0] != "127.0.0.1" or anfitriao not in ("localhost", "127.0.0.1"):
                return self.responder({"erro": "O painel só abre no computador."}, cod=403)
            return self.painel(u.path, q, post)
        except (ConnectionError, TimeoutError) as e:
            log.info("conexão caiu em %s: %r", self.path.split("?")[0], e)     # o celular tenta de novo sozinho
            self.close_connection = True
        except (ValueError, KeyError) as e:
            self.responder({"erro": f"pedido inválido: {e}"}, cod=400)
        except Exception:
            log.exception("pedido %s", self.path.split("?")[0])
            self.responder({"erro": "falha interna"}, cod=500)

    # ---- celular ----
    @staticmethod
    def _dia(q):
        d = q["dia"]
        datetime.strptime(d, "%Y-%m-%d")
        if len(d) != 10:
            raise ValueError("dia")
        return d

    @staticmethod
    def _fotos(q):
        """'001,L002b,CD001-A' -> [(1, ''), (2, 'b'), (1000101, '')]"""
        r = [ler_nome(x) for x in q["fotos"].split(",")]
        if not all(r):
            raise ValueError("fotos")
        return r

    def celular(self, o, q, post):
        ac, cfg = self.server.acervo, self.server.cfg
        if o == "ola":
            return self.responder({"sebo": cfg.d["pc"], "nome": socket.gethostname()})
        if o == "saude":
            return self.responder({"pronto": self.server.estado["pronto"], "n": instalada()["n"]})
        if o == "parear" and post:
            self.corpo()
            if not cfg.parear(q.get("codigo", "")):
                return self.responder({"erro": "Código errado"}, cod=403)
            log.info("celular pareado: %s", self.client_address[0])
            cfg.novo_codigo()
            return self.responder({"chave": cfg.d["chave"], "sebo": cfg.d["pc"], "nome": socket.gethostname()})
        if not hmac.compare_digest((self.headers.get("X-Chave") or "").encode(), cfg.d["chave"].encode()):
            return self.responder({"erro": "chave"}, cod=401)
        cfg.celular = {"visto": time.time(), "faltam": int(q.get("faltam", 0)), "ip": self.client_address[0]}
        if o == "oi":
            dia = self._dia(q)
            u = ac.ultimos(dia)
            return self.responder({"ultimo": u["L"], "apk": self.server.apk, **{"ultimo" + c: u[c] for c in ("CD", "DVD", "LP")}})
        if o == "foto" and post:
            dados = self.corpo()
            sha = hashlib.sha256(dados).hexdigest()
            if q["sha"] != sha:
                return self.responder({"erro": "a foto chegou incompleta"}, cod=422)
            num = int(q["num"])
            if not valido(num) or not re.fullmatch(r"[\w-]{4,64}", q["serie"]):
                raise ValueError("num")
            if q.get("num0") == "sim":   # veio do navegador: o PC numera
                num = ac.receber_da_pasta(self._dia(q), q.get("hora", ""), dados)
            else:
                sha = ac.receber(self._dia(q), num, q["serie"], int(q["versao"]), q.get("hora", ""), dados)
            return self.responder({"ok": True, "sha": sha, "num": num})
        if o == "apagar" and post:
            self.corpo()
            ac.apagar(self._dia(q), int(q["num"]), q["serie"], int(q["versao"]))
            return self.responder({"ok": True})
        if o == "situacao":
            return self.responder([{"num": f["num"], "versao": f["versao"], "estado": f["estado"], "duvidas": json.loads(f["duvidas"])}
                                   for f in ac.do_dia(self._dia(q)) if f["serie"] == q.get("serie")])
        if o == "mini":
            f = ac.achar(self._dia(q), int(q["num"]), q["serie"])
            if f and f["estado"] in ("pronta", "duvida"):
                return self.responder(self.mini(ac.pronta(f)), "image/jpeg")
            return self.responder({"erro": "ainda não"}, cod=404)
        return self.responder({"erro": "?"}, cod=404)

    @staticmethod
    def mini(p, lado=420):
        from PIL import Image, ImageOps
        im = Image.open(p)
        im.draft("RGB", (lado * 2, lado * 2))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((lado, lado))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=85)
        return b.getvalue()

    # ---- painel ----
    def painel(self, p, q, post):
        ac, cfg, est = self.server.acervo, self.server.cfg, self.server.estado
        if post:
            corpo = self.corpo()
            if self.headers.get("X-Painel") != "1":
                return self.responder({"erro": "origem"}, cod=403)
            if p == "/sair":
                self.responder({"ok": True})
                log.info("encerrado a pedido")
                threading.Timer(.3, os._exit, (0,)).start()
                return
            cfg.mexeu = time.time()
            if p == "/atualizar":
                at = self.server.at
                if q.get("o") == "aplicar" and at.estado == "pronta":
                    if ac.na_fila():
                        return self.responder({"erro": "Espere terminar as fotos que estão sendo tratadas."}, cod=409)
                    reiniciar()
                else:
                    threading.Thread(target=at.procurar, daemon=True).start()
                return self.responder({"ok": True})
            if p == "/sgi":                 # a página de consulta de preço bipou um livro
                if not re.fullmatch(r"97[89]\d{10}", q["isbn"]):
                    raise ValueError("isbn")
                try:
                    return self.responder({"ok": True, "texto": sgi.abrir(q["isbn"])})
                except sgi.Parou as e:
                    log.info("sgi: %s", e)
                    return self.responder({"ok": False, "texto": str(e)})
            if p == "/abrir":
                alvo = {"novas": ac.novas, "raiz": ac.raiz}.get(q.get("o")) or os.path.join(ac.prontas, self._dia(q), PASTAS.get(q.get("cat"), ""))
                os.makedirs(alvo, exist_ok=True)
                if os.name == "nt":
                    os.startfile(alvo)
                return self.responder({"ok": True})
            if p.startswith("/corrigir/"):
                return self.corrigir(p[10:], q, corpo)
            if p == "/recortar-dia":
                return self.responder({"n": ac.recortar_dia(self._dia(q))})
            if p == "/apagar":
                return self.responder({"n": ac.apagar_varias(self._dia(q), self._fotos(q))})
            if p == "/restaurar":
                n = ac.restaurar(self._dia(q), self._fotos(q))
                return self.responder({"n": n} if n else {"erro": "A foto original não está mais guardada."}, cod=200 if n else 409)
            dia, num, suf = self._dia(q), int(q["num"]), q.get("suf", "")
            if p == "/acao":
                a = q["a"]
                if a == "conferir":
                    ac.conferir(dia, num, suf)
                elif a == "apagar":
                    f = ac.achar(dia, num, sufixo=suf)
                    if f:
                        ac.apagar(dia, num, f["serie"], f["versao"])
                elif a in ("inteira", "recorte", "girar"):
                    if not ac.pedir(dia, num, suf, None if a == "girar" else a, a == "girar"):
                        return self.responder({"erro": "A foto original não está mais guardada."}, cod=409)
                else:
                    raise ValueError("a")
                return self.responder({"ok": True})
            return self.responder({"erro": "?"}, cod=404)
        if p == "/":
            self.server.at.ao_abrir()       # quem abre o painel já vê se há versão nova
            return self.arquivo(os.path.join(AQUI, "paginas", "painel.html"), "text/html; charset=utf-8")
        if p == "/dados":
            hoje = date.today().isoformat()
            dias = ac.dias()
            dia = self._dia(q) if q.get("dia") else (dias[0] if dias else hoje)
            fs = [{"num": f["num"], "suf": f["sufixo"], "nome": ac.nome(f), "cat": partes(f["num"])[0], "base": nome_do(f["num"], f["antiga"]), "quando": f["hora"] or "", "estado": f["estado"], "duvidas": json.loads(f["duvidas"]),
                   "modo": f["modo"], "conferida": f["conferida"], "v": int(f["mexida"] * 1000), "hora": (f["hora"] or "")[11:16]} for f in ac.do_dia(dia)]
            # buraco na sequência: foi apagada ou ainda não chegou? O painel precisa dizer
            buracos = ac.buracos(dia, {f["num"] for f in fs})
            c = dict(cfg.celular)
            c["segundos"] = int(time.time() - c.pop("visto")) if c else None
            try:
                livre = shutil.disk_usage(ac.raiz).free
            except OSError:
                livre = 10**12
            return self.responder({"hoje": hoje, "dia": dia, "dias": dias, "fotos": fs, "buracos": buracos, "fila": ac.na_fila(), "pronto": est["pronto"],
                                   "erro": est["erro"] or ("O disco está quase cheio." if livre < 10**9 else ""), "celular": c,
                                   "codigo": cfg.codigo, "versao": self.server.at.atual, "nova": {"estado": self.server.at.estado, "versao": self.server.at.nova, "texto": self.server.at.texto},
                                   "endereco": f"http://{meu_ip()}:{PORTA}/app"})
        if p in ("/corrigir/foto", "/corrigir/veu", "/corrigir/previa"):
            of = self.server.oficina
            try:
                if p == "/corrigir/veu":
                    return self.responder(of.veu(q["id"]), "image/png")
                return self.responder((of.foto if p == "/corrigir/foto" else of.previa)(q["id"]), "image/jpeg")
            except of.Fechada as e:
                return self.responder({"erro": str(e)}, cod=409)
        if p == "/qr.svg":
            import segno
            b = io.BytesIO()
            segno.make(f"http://{meu_ip()}:{PORTA}/app", error="m").save(b, kind="svg", scale=6, border=2)
            return self.responder(b.getvalue(), "image/svg+xml")
        if p == "/img":
            f = ac.achar(self._dia(q), int(q["num"]), sufixo=q.get("suf", ""))
            if not f:
                return self.responder({"erro": "?"}, cod=404)
            arq = ac.original(f) if q.get("qual") == "original" else ac.pronta(f)
            if not os.path.exists(arq):
                return self.responder({"erro": "?"}, cod=404)
            if q.get("grande"):
                return self.responder(self.mini(arq, 1500), "image/jpeg")
            return self.responder(self.mini(arq), "image/jpeg")
        return self.responder({"erro": "?"}, cod=404)


    def corrigir(self, o, q, corpo):
        """Corrigir recorte: abrir, mexer, usar ou fechar."""
        ac, of = self.server.acervo, self.server.oficina
        if not of or not of.tr:
            return self.responder({"erro": "O programa ainda está preparando o recorte. Tente de novo em instantes."}, cod=409)
        try:
            if o == "abrir":
                f = ac.achar(self._dia(q), int(q["num"]), sufixo=q.get("suf", ""))
                if not f or f["estado"] not in ("pronta", "duvida") or not os.path.exists(ac.original(f)):
                    return self.responder({"erro": "A foto original não está mais guardada."}, cod=409)
                return self.responder(of.abrir(f))
            if o == "usar":
                of.usar(q["id"])
                log.info("recorte corrigido à mão")
                return self.responder({"ok": True})
            if o == "fechar":
                of.fechar(q["id"])
                return self.responder({"ok": True})
            return self.responder(of.fazer(q["id"], o, q, corpo))
        except of.Fechada as e:
            return self.responder({"erro": str(e)}, cod=409)


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"   # no Windows, reuse deixaria dois programas na mesma porta


def ja_aberto():
    try:
        c = http.client.HTTPConnection("127.0.0.1", PORTA, timeout=2)
        c.request("GET", "/celular/ola")
        return "sebo" in json.loads(c.getresponse().read())
    except (OSError, ValueError):
        return False


def avisar_icone():
    """O Windows guarda o ícone antigo dos atalhos: avisa uma vez quando o arquivo muda."""
    try:
        with open(os.path.join(AQUI, "icone.ico"), "rb") as f:
            novo = str(zlib.crc32(f.read()))
        marca = os.path.join(INTERNO, "icone.txt")
        if os.path.exists(marca):
            with open(marca) as f:
                if f.read() == novo:
                    return
        if os.name == "nt":
            ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
        with open(marca, "w") as f:
            f.write(novo)
    except Exception as e:
        log.warning("ícone: %s", e)


def main():
    if "--sair" in sys.argv:
        try:
            c = http.client.HTTPConnection("127.0.0.1", PORTA, timeout=4)
            c.request("POST", "/sair", headers={"X-Painel": "1", "Content-Length": "0"})
            c.getresponse().read()
            time.sleep(1.5)
        except OSError:
            pass
        return
    quieto = "--quieto" in sys.argv
    painel = f"http://localhost:{PORTA}/"
    if ja_aberto():
        if not quieto:
            webbrowser.open(painel)
        return
    try:
        srv = Servidor(("0.0.0.0", PORTA), Pedido)
    except OSError:
        log.exception("porta ocupada")
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(0, "Outro programa está usando a porta 8790. Reinicie o PC e abra de novo.", "Câmera do Sebo", 0x30)
        return
    ac, cfg, estado = Acervo(RAIZ, INTERNO), Config(), {"pronto": False, "erro": ""}
    srv.acervo, srv.cfg, srv.estado, srv.at = ac, cfg, estado, Atualizador(INTERNO, log)
    try:
        import correcoes
        srv.oficina = correcoes.Oficina(ac, os.path.join(AQUI, "modelos"))
    except Exception:
        log.exception("corrigir recorte")
        srv.oficina = None
    try:
        with open(os.path.join(AQUI, "apk.json"), encoding="utf-8") as f:
            srv.apk = json.load(f)["n"]
    except (OSError, ValueError, KeyError):
        srv.apk = 0
    for f, a in ((trabalhar, (ac, estado, srv.oficina)), (vigiar_pasta, (ac,)), (faxina, (ac,)), (cuidar_da_versao, (srv.at, ac, cfg)), (responder_busca, (cfg,))):
        threading.Thread(target=f, args=a, daemon=True).start()
    log.info("iniciado em %s, fotos em %s", meu_ip(), RAIZ)
    avisar_icone()
    if not quieto:
        webbrowser.open(painel)
    srv.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log.exception("encerrado por erro")
        raise

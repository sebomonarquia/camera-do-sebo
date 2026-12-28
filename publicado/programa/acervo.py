"""Guarda as fotos em disco e a situação de cada uma num banco pequeno (sqlite).

Regra de ouro: o número nasce na hora da foto e nunca muda. Apagou, fica o buraco.
"""
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta

DIAS_GUARDADAS = 30      # depois disso, prontas e originais são apagadas sozinhas


def gravar_seguro(caminho, dados):
    """Escreve num temporário, garante no disco e só então troca. Tenta de novo se o SGI estiver com a foto aberta."""
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    tmp = caminho + ".parte"
    with open(tmp, "wb") as f:
        f.write(dados)
        f.flush()
        os.fsync(f.fileno())
    for i in range(20):
        try:
            os.replace(tmp, caminho)
            return
        except PermissionError:
            time.sleep(.25)
    os.replace(tmp, caminho)


def apagar(caminho):
    for i in range(12):
        try:
            os.remove(caminho)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            time.sleep(.25)


class Acervo:
    def __init__(self, raiz, interno):
        self.raiz = raiz
        self.prontas = os.path.join(raiz, "Fotos prontas")
        self.novas = os.path.join(raiz, "Fotos novas")
        self.originais = os.path.join(raiz, "Fotos originais")
        for p in (self.prontas, self.novas, self.originais, interno):
            os.makedirs(p, exist_ok=True)
        self.trava = threading.RLock()
        self.sinal = threading.Event()
        self.mudou = 0
        self.db = sqlite3.connect(os.path.join(interno, "fotos.db"), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS fotos(
            dia TEXT, num INTEGER, serie TEXT, sufixo TEXT DEFAULT '', versao INTEGER, sha TEXT, hora TEXT,
            estado TEXT, duvidas TEXT DEFAULT '[]', modo TEXT DEFAULT 'recorte', giro INTEGER DEFAULT 0,
            conferida INTEGER DEFAULT 0, mexida REAL, PRIMARY KEY(dia,num,serie))""")
        # se o PC desligou no meio, volta para a fila
        self.db.execute("UPDATE fotos SET estado='fila' WHERE estado='tratando'")

    # ---- caminhos ----
    @staticmethod
    def nome(f):
        return f"{f['num']:03d}{f['sufixo']}"

    def pronta(self, f):
        return os.path.join(self.prontas, f["dia"], self.nome(f) + ".jpg")

    def original(self, f):
        return os.path.join(self.originais, f["dia"], self.nome(f) + ".jpg")

    # ---- consultas ----
    def achar(self, dia, num, serie=None, sufixo=None):
        with self.trava:
            if serie is not None:
                return self.db.execute("SELECT * FROM fotos WHERE dia=? AND num=? AND serie=?", (dia, num, serie)).fetchone()
            return self.db.execute("SELECT * FROM fotos WHERE dia=? AND num=? AND sufixo=?", (dia, num, sufixo or "")).fetchone()

    def do_dia(self, dia):
        with self.trava:
            return self.db.execute("SELECT * FROM fotos WHERE dia=? AND estado!='apagada' ORDER BY num,sufixo", (dia,)).fetchall()

    def apagadas(self, dia):
        """{número: nomes que ainda dá para restaurar}. Lista vazia: a original não está mais no PC."""
        with self.trava:
            fs = self.db.execute("SELECT * FROM fotos WHERE dia=? AND estado='apagada' ORDER BY num,sufixo", (dia,)).fetchall()
        guardadas, r = self._nomes_em(self.originais, dia) if fs else set(), {}
        for f in fs:
            r.setdefault(f["num"], []).extend([self.nome(f)] if self.nome(f) in guardadas else [])
        return r

    def dias(self):
        with self.trava:
            ds = self.db.execute("SELECT dia,SUM(estado!='apagada') FROM fotos GROUP BY dia ORDER BY dia DESC").fetchall()
        # dia com tudo apagado continua na lista enquanto der para restaurar
        return [d for d, vivas in ds if vivas or any(self.apagadas(d).values())][:60]

    @staticmethod
    def _nomes_em(raiz, dia):
        try:
            return {os.path.splitext(n)[0] for n in os.listdir(os.path.join(raiz, dia)) if n.lower().endswith(".jpg")}
        except OSError:
            return set()

    def _nomes_no_disco(self, dia):
        return self._nomes_em(self.prontas, dia) | self._nomes_em(self.originais, dia)

    def ultimo_numero(self, dia):
        """Olha o banco e também as pastas: se o banco se perder, nenhuma foto antiga é sobrescrita."""
        with self.trava:
            n = self.db.execute("SELECT COALESCE(MAX(num),0) FROM fotos WHERE dia=?", (dia,)).fetchone()[0]
        for x in self._nomes_no_disco(dia):
            d = x.rstrip("bcdefghijklmnopqrstuvwxyz")
            if d.isdigit() and len(d) <= 4:
                n = max(n, int(d))
        return n

    def _sufixo(self, dia, num, dados=None):
        """'' se o número está livre; senão b, c... Nunca reaproveita o nome de outra foto."""
        usados = {r[0] for r in self.db.execute("SELECT sufixo FROM fotos WHERE dia=? AND num=?", (dia, num))}
        disco = self._nomes_no_disco(dia)
        if dados is not None:
            # queda de luz entre gravar o arquivo e registrar: é a mesma foto, fica com o mesmo nome
            for s in [""] + list("bcdefghijklmnopqrstuvwxyz"):
                p = os.path.join(self.originais, dia, f"{num:03d}{s}.jpg")
                if s not in usados and os.path.exists(p) and os.path.getsize(p) == len(dados):
                    with open(p, "rb") as a:
                        if a.read() == dados:
                            return s
        return next(s for s in [""] + list("bcdefghijklmnopqrstuvwxyz") if s not in usados and f"{num:03d}{s}" not in disco)

    def na_fila(self):
        with self.trava:
            return self.db.execute("SELECT COUNT(*) FROM fotos WHERE estado IN('fila','tratando')").fetchone()[0]

    # ---- entrada ----
    def receber(self, dia, num, serie, versao, hora, dados):
        """Aceita a foto. Repetir o envio não duplica; versão maior (refeita) substitui no mesmo número."""
        sha = hashlib.sha256(dados).hexdigest()
        with self.trava:
            f = self.achar(dia, num, serie)
            if f and versao <= f["versao"]:
                if f["sha"] == sha or f["estado"] == "apagada":
                    return sha
                # mesma etiqueta, foto diferente: guarda as duas, nunca descarta em silêncio
                serie = f"{serie}#{sha[:8]}"
                f = self.achar(dia, num, serie)
                if f:
                    return sha
            # número já usado por outro celular (ou app reinstalado): vira 001b, nunca sobrescreve
            suf = f["sufixo"] if f else self._sufixo(dia, num, dados)
            novo = {"dia": dia, "num": num, "sufixo": suf}
            gravar_seguro(self.original(novo), dados)
            if f:
                apagar(self.pronta(f))      # foto refeita: a versão antiga não pode ir para o SGI por engano
            self.db.execute("""INSERT OR REPLACE INTO fotos(dia,num,serie,sufixo,versao,sha,hora,estado,mexida)
                               VALUES(?,?,?,?,?,?,?,'fila',?)""", (dia, num, serie, suf, versao, sha, hora, time.time()))
            self._avisar()
        return sha

    def receber_da_pasta(self, dia, hora, dados):
        with self.trava:
            # a mesma foto de novo (queda de luz no meio, envio repetido) não ganha outro número
            ja = self.db.execute("SELECT num FROM fotos WHERE dia=? AND serie='pasta' AND sha=? AND estado!='apagada'",
                                 (dia, hashlib.sha256(dados).hexdigest())).fetchone()
            if ja:
                return ja[0]
            num = self.ultimo_numero(dia) + 1
            self.receber(dia, num, "pasta", 1, hora, dados)
            return num

    def apagar(self, dia, num, serie, versao):
        with self.trava:
            f = self.achar(dia, num, serie)
            if not f:
                # apagada no celular antes de chegar: registra, para o número não ser reaproveitado
                self.db.execute("INSERT INTO fotos(dia,num,serie,sufixo,versao,estado,mexida) VALUES(?,?,?,?,?,'apagada',?)",
                                (dia, num, serie, self._sufixo(dia, num), versao, time.time()))
            elif versao >= f["versao"]:
                self.db.execute("UPDATE fotos SET estado='apagada',versao=?,mexida=? WHERE dia=? AND num=? AND serie=?",
                                (versao, time.time(), dia, num, serie))
                apagar(self.pronta(f))
            self._avisar()

    def apagar_varias(self, dia, fotos):
        """Apaga as escolhidas no painel. A original fica guardada, para dar para restaurar. Devolve quantas saíram."""
        n = 0
        for num, suf in fotos:
            with self.trava:
                f = self.achar(dia, num, sufixo=suf)
                if f and f["estado"] != "apagada":
                    self.apagar(dia, num, f["serie"], f["versao"])
                    n += 1
        return n

    def restaurar(self, dia, fotos):
        """Traz de volta com o mesmo número: a foto é tratada de novo a partir da original."""
        n = 0
        with self.trava:
            for num, suf in fotos:
                f = self.achar(dia, num, sufixo=suf)
                if f and f["estado"] == "apagada" and os.path.exists(self.original(f)):
                    self.db.execute("UPDATE fotos SET estado='fila',mexida=? WHERE dia=? AND num=? AND serie=?", (time.time(), dia, num, f["serie"]))
                    n += 1
            self._avisar()
        return n

    def pedir(self, dia, num, sufixo, modo=None, girar=False):
        with self.trava:
            f = self.achar(dia, num, sufixo=sufixo)
            if not f or f["estado"] == "apagada" or not os.path.exists(self.original(f)):
                return False
            self.db.execute("UPDATE fotos SET estado='fila',modo=?,giro=?,conferida=1,mexida=? WHERE dia=? AND num=? AND sufixo=?",
                            (modo or f["modo"], (f["giro"] + (90 if girar else 0)) % 360, time.time(), dia, num, sufixo))
            self._avisar()
            return True

    def recortar_dia(self, dia):
        """Refaz o recorte de todas as fotos do dia a partir das originais. As marcadas "sem recorte" ficam como estão."""
        n = 0
        with self.trava:
            for f in self.do_dia(dia):
                if f["modo"] != "recorte" or f["estado"] in ("fila", "tratando") or not os.path.exists(self.original(f)):
                    continue
                self.db.execute("UPDATE fotos SET estado='fila',conferida=0,mexida=? WHERE dia=? AND num=? AND serie=?",
                                (time.time(), dia, f["num"], f["serie"]))
                n += 1
            self._avisar()
        return n

    def conferir(self, dia, num, sufixo):
        with self.trava:
            self.db.execute("UPDATE fotos SET conferida=1,mexida=? WHERE dia=? AND num=? AND sufixo=?", (time.time(), dia, num, sufixo))
            self._avisar()

    # ---- fila de tratamento ----
    def proxima(self):
        with self.trava:
            f = self.db.execute("SELECT * FROM fotos WHERE estado='fila' ORDER BY dia DESC,num LIMIT 1").fetchone()
            if f:
                self.db.execute("UPDATE fotos SET estado='tratando' WHERE dia=? AND num=? AND serie=?", (f["dia"], f["num"], f["serie"]))
            return f

    def devolver(self):
        with self.trava:
            self.db.execute("UPDATE fotos SET estado='fila' WHERE estado='tratando'")

    def concluir(self, f, jpeg, duvidas, estado):
        with self.trava:
            a = self.achar(f["dia"], f["num"], f["serie"])
            # foi refeita, girada ou apagada enquanto era tratada: descarta este resultado
            if not a or a["estado"] != "tratando" or a["versao"] != f["versao"]:
                return
            if jpeg:
                gravar_seguro(self.pronta(f), jpeg)
            else:
                apagar(self.pronta(f))
            self.db.execute("UPDATE fotos SET estado=?,duvidas=?,mexida=? WHERE dia=? AND num=? AND serie=?",
                            (estado, json.dumps(duvidas, ensure_ascii=False), time.time(), f["dia"], f["num"], f["serie"]))
            self._avisar()

    def _avisar(self):
        self.mudou += 1
        self.sinal.set()

    def limpar_antigas(self, dias=DIAS_GUARDADAS):
        """Prontas e originais saem do disco 30 dias depois de tiradas E de chegarem ao PC.
        Só mexe em pastas de dia (2026-12-23) e em arquivos do programa (001.jpg, 001b.jpg)."""
        corte = datetime.now() - timedelta(days=dias)
        limite, n = corte.strftime("%Y-%m-%d"), 0
        for raiz in (self.prontas, self.originais):
            for d in os.listdir(raiz):
                pasta = os.path.join(raiz, d)
                if not re.fullmatch(r"\d{4}-\d\d-\d\d", d) or d >= limite or not os.path.isdir(pasta):
                    continue
                with self.trava:
                    # foto antiga que chegou há pouco ainda não venceu; na fila, muito menos
                    ficam = {self.nome(f) for f in self.db.execute("SELECT * FROM fotos WHERE dia=?", (d,))
                             if f["mexida"] > corte.timestamp() or f["estado"] in ("fila", "tratando")}
                    for x in os.listdir(pasta):
                        p, nome = os.path.join(pasta, x), os.path.splitext(x)[0]
                        if re.fullmatch(r"\d{3,4}[b-z]?\.jpg", x) and nome not in ficam and os.path.getmtime(p) < corte.timestamp():
                            apagar(p)
                            n += 1
                    self.db.execute("UPDATE fotos SET estado='apagada' WHERE dia=? AND mexida<=? AND estado NOT IN('fila','tratando')", (d, corte.timestamp()))
                try:
                    os.rmdir(pasta)      # só some se ficou vazia
                except OSError:
                    pass
        return n

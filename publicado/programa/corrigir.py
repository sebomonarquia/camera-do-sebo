"""Corrigir recorte: a pessoa mostra com um clique o que faltou ou o que sobrou, e o programa refaz só aquele pedaço.

Tudo roda neste computador, sem internet e sem custo. Três conhecimentos trabalham juntos:
- MobileSAM (Apache 2.0) diz qual é o objeto debaixo do clique;
- as redes do sebo encostam o pedaço novo na borda, como no recorte normal;
- as regras aprendidas nos testes: disco é redondo, lado de caixa e capa é reto, sombra e mesa não são item.
O original nunca é alterado e nada é inventado: a correção só escolhe que parte da foto aparece.
"""
import logging
import os

import cv2
import numpy as np
import onnxruntime as ort

import disco
import duvida
import tratamento as T

LADO = 1500          # tamanho em que o contorno é trabalhado (o mesmo do recorte)
_MEDIA = np.array([123.675, 116.28, 103.53], np.float32)
_DESVIO = np.array([58.395, 57.12, 57.375], np.float32)


def tapar(m):
    f = np.zeros_like(m)
    cv2.drawContours(f, cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], -1, 1, -1)
    return f


def _iou(a, b):
    return float((a & b).sum()) / max(1., float((a | b).sum()))


def _el(n):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n | 1, n | 1))


class Sam:
    def __init__(self, pasta):
        o = ort.SessionOptions()
        o.enable_cpu_mem_arena = False
        o.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)

        def s(n):
            with open(os.path.join(pasta, n), "rb") as f:
                return ort.InferenceSession(f.read(), o, providers=["CPUExecutionProvider"])
        self.enc, self.dec = s("sam_enc.onnx"), s("sam_dec.onnx")

    def ver(self, b, janela):
        """Olha uma janela (x, y, w, h) da foto. Devolve o que pedir() precisa."""
        x, y, w, h = janela
        s = 1024 / max(w, h)
        c = cv2.resize(b[y:y + h, x:x + w], (min(1024, round(w * s)), min(1024, round(h * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
        z = np.zeros((1024, 1024, 3), np.float32)
        z[:c.shape[0], :c.shape[1]] = (c[..., ::-1].astype(np.float32) - _MEDIA) / _DESVIO
        return self.enc.run(None, {"x": z.transpose(2, 0, 1)[None]})[0], janela, s, b.shape[:2]

    def pedir(self, visto, pontos, tipos):
        """pontos na foto; tipos: 1 é item, 0 não é, 2 e 3 cantos de uma caixa. Devolve [(máscara, nota)]."""
        emb, (x, y, w, h), s, forma = visto
        p = (np.float32(pontos) - [x, y]) * s
        t = np.float32(tipos)
        if 2 not in tipos:
            p, t = np.vstack([p, [[0, 0]]]), np.r_[t, -1]
        lo, nota = self.dec.run(None, {"emb": emb, "pc": p[None].astype(np.float32), "pl": t[None].astype(np.float32)})
        r = []
        for m, v in zip(lo[0], nota[0]):
            m = cv2.resize(m, (1024, 1024), interpolation=cv2.INTER_LINEAR)[:max(1, round(h * s)), :max(1, round(w * s))]
            z = np.zeros(forma, np.uint8)
            z[y:y + h, x:x + w] = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR) > 0
            r.append((z, float(v)))
        return r


class Correcao:
    """Uma foto aberta para corrigir. k é o recorte atual (0/1) no tamanho de trabalho."""

    def __init__(self, a, m, tr, sam):
        self.a, self.tr, self.sam = a, tr, sam
        H, W = a.shape[:2]
        self.s = LADO / max(H, W)
        self.b = cv2.resize(a, (round(W * self.s), round(H * self.s)), interpolation=cv2.INTER_AREA if self.s < 1 else cv2.INTER_LINEAR)
        self.k = (cv2.resize(m, self.b.shape[1::-1], interpolation=cv2.INTER_AREA) > 127).astype(np.uint8)
        self.m0, self.k0 = m, self.k.copy()       # onde ninguém mexer, vale a máscara cheia de antes
        self.volta, self.opcoes, self.qual = [], [], 0
        self.visto = {}
        self.lab = cv2.cvtColor(cv2.GaussianBlur(self.b, (0, 0), 1.1).astype(np.float32) / 255, cv2.COLOR_BGR2LAB)

    # ---- o que a foto mostra ----
    def _ver(self, x=None, y=None):
        """Primeiro olha de perto, só em volta do item; clique fora dali olha a foto inteira."""
        H, W = self.k.shape
        if self.k0.any():
            X, Y, w, h = cv2.boundingRect(self.k0)
            f = round(.12 * max(w, h))
            j = max(0, X - f), max(0, Y - f), min(W, X + w + f) - max(0, X - f), min(H, Y + h + f) - max(0, Y - f)
        else:
            j = 0, 0, W, H
        if x is not None and not (j[0] < x < j[0] + j[2] and j[1] < y < j[1] + j[3]) or j[2] * j[3] > .8 * W * H:
            j = 0, 0, W, H
        if j not in self.visto:
            self.visto[j] = self.sam.ver(self.b, j)
        return self.visto[j]

    def _fundo(self):
        """Certeza (0..1) de cada ponto ser mesa ou parede: cor parecida com a de fora do recorte, longe dele."""
        longe = cv2.dilate(self.k0, _el(round(LADO * .02))) == 0
        if longe.sum() < 2000:
            return np.zeros(self.k.shape, np.float32)
        p = self.lab[longe]
        cor = np.median(p[p[:, 0] >= np.percentile(p[:, 0], 40)], 0)
        return np.exp(-(np.linalg.norm((self.lab - cor) * [.6, 1.6, 1.6], axis=2) / 9) ** 2).astype(np.float32)

    def _encosta(self, mancha):
        """Quantos lados da foto a mancha toca por um bom trecho: item não faz isso, mesa faz."""
        return sum(v.mean() > .12 for v in (mancha[2], mancha[-3], mancha[:, 2], mancha[:, -3]))

    # ---- acabamento do pedaço mexido ----
    def _acabar(self, novo, antes):
        """Encosta na borda só o que mudou; o resto do recorte continua exatamente como estava."""
        novo = novo.copy()
        mexeu = novo ^ antes
        if not mexeu.any():
            return novo
        zona = cv2.dilate(mexeu, _el(round(LADO * .012)))
        n, l, st, _ = cv2.connectedComponentsWithStats(novo)
        H, W = novo.shape
        for j in range(1, n):
            peca = (l == j).astype(np.uint8)
            if not (peca & zona).any() or st[j, 4] < 400:
                continue
            x, y, w, h = st[j, :4]
            x0, y0, x1, y1 = max(0, x - 60), max(0, y - 60), min(W, x + w + 60), min(H, y + h + 60)
            j_ = np.s_[y0:y1, x0:x1]
            peca, b, z = peca[j_].copy(), self.b[j_], zona[j_]
            try:
                p = T.passo2(self.tr.borda, b, cv2.GaussianBlur(peca.astype(np.float32), (0, 0), 1.5))
                # a rede só encosta: se quiser desfazer o que a pessoa pediu, não vale
                perto = cv2.dilate(peca, _el(9)) & (1 - cv2.erode(peca, _el(9), borderValue=0))
                q = np.where((perto > 0) & (z > 0), p > .5, peca > 0).astype(np.uint8)
                es = [e for e, _ in disco.achar(b, q.astype(np.float32)) if (disco.cheio(e, q.shape, 4) & z).any()]
                if es:
                    q = (disco.refazer(q.astype(np.float32), es) > .5).astype(np.uint8)
                novo[j_] = np.where((peca > 0) | (q > 0), q, novo[j_])
            except Exception:
                logging.getLogger("sebo").exception("acabamento da correção")
        # sem farpa nem dente na emenda
        liso = (cv2.GaussianBlur(novo.astype(np.float32), (0, 0), 2.2) > .5).astype(np.uint8)
        return np.where(zona > 0, liso, novo).astype(np.uint8)

    # ---- cliques ----
    def clicar(self, x, y, mais):
        """x, y de 0 a 1. mais: faltou este pedaço; senão, sobrou. Devolve True se algo mudou."""
        H, W = self.k.shape
        x, y = int(np.clip(x, 0, .9999) * W), int(np.clip(y, 0, .9999) * H)
        self.opcoes = [o for o in (self._faltou(x, y) if mais else self._sobrou(x, y))]
        self.qual = 0
        if not self.opcoes:
            return False
        self._por(self.opcoes[0])
        return True

    def outra(self):
        """Próxima leitura do mesmo clique."""
        if len(self.opcoes) < 2:
            return False
        self.qual = (self.qual + 1) % len(self.opcoes)
        self.k = self._acabar(self.opcoes[self.qual], self.volta[-1])
        return True

    def _por(self, novo):
        self.volta = self.volta[-19:] + [self.k]
        self.k = self._acabar(novo, self.k)

    def desfazer(self):
        self.opcoes = []
        if self.volta:
            self.k = self.volta.pop()

    def cercar(self, x0, y0, x1, y1):
        """Caixa desenhada em volta de um item inteiro: ele entra no recorte."""
        H, W = self.k.shape
        x0, x1 = sorted(int(np.clip(v, 0, 1) * (W - 1)) for v in (x0, x1))
        y0, y1 = sorted(int(np.clip(v, 0, 1) * (H - 1)) for v in (y0, y1))
        self.opcoes, r = [], []
        if min(x1 - x0, y1 - y0) < 12:
            return False
        caixa = np.zeros_like(self.k)
        f = round(LADO * .008)
        caixa[max(0, y0 - f):y1 + f, max(0, x0 - f):x1 + f] = 1
        meio = (x0 + x1) // 2, (y0 + y1) // 2
        for t in ([(x0, y0), (x1, y1)], [2, 3]), ([meio, (x0, y0), (x1, y1)], [1, 2, 3]):
            for c, nota in self.sam.pedir(self._ver(*meio), *t):
                c = tapar(cv2.morphologyEx(c & caixa, cv2.MORPH_OPEN, _el(7)))
                cheio = c.sum() / ((x1 - x0) * (y1 - y0))
                if cheio > .25 and (c & (1 - self.k)).sum() > 100:
                    es = [e for e, _ in disco.achar(self.b, c.astype(np.float32))]
                    if es:
                        c = (disco.refazer(c.astype(np.float32), es) > .5).astype(np.uint8)
                    r.append((nota + .3 * min(cheio, .9), self.k | c))     # cercou o item inteiro: o maior é o certo
        self.opcoes, self.qual = self._ordenar(r), 0
        if not self.opcoes:
            return False
        self._por(self.opcoes[0])
        return True

    def limpar(self):
        """Começar do zero: nada recortado; cada clique põe um item."""
        self.opcoes = []
        self.volta = self.volta[-19:] + [self.k]
        self.k = np.zeros_like(self.k)

    def pincel(self, pontos, raio, mais):
        """Traço à mão: vale exatamente onde passou."""
        H, W = self.k.shape
        q = np.round(np.clip(np.float64(pontos).reshape(-1, 2), 0, 1) * [W, H]).astype(np.int32)
        r = max(1, round(float(np.clip(raio, .002, .2)) * W))
        novo = self.k.copy()
        cv2.polylines(novo, [q], False, int(mais), 2 * r)
        for p in (q[0], q[-1]):
            cv2.circle(novo, tuple(int(v) for v in p), r, int(mais), -1)
        self.opcoes = []
        self.volta = self.volta[-19:] + [self.k]
        self.k = (cv2.GaussianBlur(novo.astype(np.float32), (0, 0), 1.2) > .5).astype(np.uint8)

    def _faltou(self, x, y):
        k, area = self.k, self.k.size
        if k[y, x]:
            return []
        r, fundo = [], self._fundo()
        pares = self.sam.pedir(self._ver(x, y), [(x, y)], [1])
        # o mesmo pedaço, sabendo que ele continua o item que já está recortado ali do lado
        d, i = cv2.distanceTransformWithLabels(1 - cv2.erode(k, _el(31), borderValue=0), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        if k.any() and d[y, x] < LADO * .15:
            v = np.argwhere(i == i[y, x])
            v = [q for q in v if d[q[0], q[1]] == 0]
            if v:
                pares += self.sam.pedir(self._ver(x, y), [(x, y), (int(v[0][1]), int(v[0][0]))], [1, 1])
        for c, nota in pares:
            c = tapar(cv2.morphologyEx(c, cv2.MORPH_OPEN, _el(7)))
            if not c[y, x] or c.mean() > .75 or self._encosta(c) >= 2:
                continue
            n, l = cv2.connectedComponents(c)
            c = (l == l[y, x]).astype(np.uint8)
            mais = c & (1 - k)
            if mais.sum() < area * 2e-4:
                continue
            nota -= .5 * float(fundo[mais > 0].mean())                     # pedaço da cor da mesa é suspeito
            nota -= .35 * (self._encosta(c) > 0)
            novo = tapar(k | c)
            novo = cv2.morphologyEx(novo, cv2.MORPH_CLOSE, _el(9))         # emenda fina entre o velho e o novo
            n, l = cv2.connectedComponents(novo)
            peca = (l == l[y, x]).astype(np.uint8)
            es = [(e, v) for e, v in disco.achar(self.b, peca.astype(np.float32)) if disco.cheio(e, k.shape)[y, x]]
            if es:                                                          # completou um disco: é isso
                q = (disco.refazer(peca.astype(np.float32), [es[0][0]]) > .5).astype(np.uint8)
                novo, nota = np.where(peca > 0, q, novo | q).astype(np.uint8), nota + .4
            r.append((nota, novo))
        q = self._lado_reto(x, y)
        if q is not None:
            r.append((.62, q))
        return self._ordenar(r)

    def _lado_reto(self, x, y):
        """Mordida no lado de uma caixa, capa ou livro (branco no branco): fecha até a linha dos lados."""
        n, l = cv2.connectedComponents(self.k)
        for j in range(1, n):
            p = (l == j).astype(np.uint8)
            if p.sum() < .01 * p.size:
                continue
            h = np.zeros_like(p)
            cv2.fillConvexPoly(h, cv2.convexHull(cv2.findContours(p, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0][0]), 1)
            if h[y, x] and p.sum() > .7 * h.sum():
                n2, l2 = cv2.connectedComponents(h & (1 - self.k))
                return self.k | (l2 == l2[y, x]).astype(np.uint8)
        return None

    def _sobrou(self, x, y):
        k = self.k
        if not k[y, x]:
            return []
        r, tot = [], float(k.sum())
        n, l = cv2.connectedComponents(k)
        peca = (l == l[y, x]).astype(np.uint8)
        if n > 2 and peca.sum() < .6 * tot:
            r.append((.8, k & (1 - peca)))                                  # peça solta inteira
        pares = [(c, v) for c, v in self.sam.pedir(self._ver(x, y), [(x, y)], [1])]
        fundo_dali = self._fundo()[y, x] > .5
        for c, nota in pares:
            tira = cv2.morphologyEx(c & k, cv2.MORPH_OPEN, _el(3))
            m, l2 = cv2.connectedComponents(tira)
            if not tira[y, x]:
                continue
            tira = (l2 == l2[y, x]).astype(np.uint8)
            f = tira.sum() / tot
            if f > .6 or tira.sum() < 40:
                continue
            fica = k & (1 - tira)
            # o que sai fica na beirada do recorte; buraco no meio do item é outra coisa
            if tapar(fica)[y, x]:
                continue
            r.append((nota + (.15 if fundo_dali else 0) - .3 * f, fica))
        # o item sem aquele pedaço: um ponto dentro dele, outro no que sobrou
        d = cv2.distanceTransform(np.pad(peca, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
        i = np.unravel_index(int(d.argmax()), d.shape)
        X, Y, w, h = cv2.boundingRect(peca)
        for c, nota in self.sam.pedir(self._ver(x, y), [(int(i[1]), int(i[0])), (x, y), (X, Y), (X + w, Y + h)], [1, 0, 2, 3]):
            sai = cv2.morphologyEx(peca & (1 - tapar(c)), cv2.MORPH_OPEN, _el(5))
            if not sai[y, x]:
                continue
            m, l2 = cv2.connectedComponents(sai)
            sai = (l2 == l2[y, x]).astype(np.uint8)
            if sai.sum() < .45 * peca.sum():
                r.append((nota - .05 - .3 * sai.sum() / tot, k & (1 - sai)))
        return self._ordenar(r)

    def _ordenar(self, r):
        out = []
        for nota, m in sorted(r, key=lambda v: -v[0]):
            mud = m ^ self.k
            if all(_iou(mud, o ^ self.k) < .85 for o in out):
                out.append(m)
        return out[:4]

    # ---- verificar sozinho ----
    def verificar(self):
        """Procura o erro sem ninguém apontar: refaz cada peça por outro caminho e compara. Só mexe quando a
        diferença é grande de verdade. Devolve a frase que explica o que fez; a pessoa decide se fica."""
        k, tot = self.k, max(1, int(self.k.sum()))
        if not k.any():
            return "vazio", "Não achei o item sozinho. Cerque com o mouse cada item da foto."
        n, l, st, _ = cv2.connectedComponentsWithStats(k)
        novo, disse, perdido = k.copy(), [], self._encosta(k) >= 1 or k.mean() > .8
        for j in range(1, n):
            X, Y, w, h, ar = (int(v) for v in st[j])
            if ar < .03 * tot:
                if ar < .01 * tot:
                    novo[l == j] = 0                                         # cisco solto
                continue
            peca = (l == j).astype(np.uint8)
            c, nota = max(self.sam.pedir(self._ver(), [(X, Y), (X + w, Y + h)], [2, 3]), key=lambda v: v[1])
            c = tapar(cv2.morphologyEx(c, cv2.MORPH_OPEN, _el(7)))
            es = [e for e, _ in disco.achar(self.b, c.astype(np.float32))]
            if es:
                c = (disco.refazer(c.astype(np.float32), es) > .5).astype(np.uint8)
            if nota < .93:
                perdido = True
            if nota < .97 or duvida.grosso(peca ^ c) < 34:
                continue
            if c.sum() < .5 * ar:                                            # viu só uma parte do item: não serve
                perdido = True
                continue
            # só o pedaço grosso em que os dois discordam; na beirada fina, o recorte de antes é melhor
            dif = np.pad(peca ^ c, 20)
            dif = cv2.dilate(cv2.morphologyEx(dif, cv2.MORPH_OPEN, _el(25)), _el(15))[20:-20, 20:-20] & (peca ^ c)
            falta, sobra = duvida.grosso(dif & c & (1 - k)), duvida.grosso(dif & peca & (1 - c))
            novo = np.where(dif > 0, c, novo).astype(np.uint8)
            disse.append("faltava um pedaço" if falta > sobra else "sobrava um pedaço")
        if perdido:
            return "perdido", "O fundo confundiu o recorte. Clique em Começar do zero e cerque com o mouse cada item."
        if not disse:
            return "nada", "Não achei sozinho um erro claro. Clique no pedaço que faltou ou que sobrou."
        self._por(novo)
        return "mudou", "Achei e corrigi: " + " e ".join(dict.fromkeys(disse)) + ". Confira."

    # ---- resultado ----
    def mascara(self):
        """Máscara 0..255 no tamanho da foto. Longe do que mudou é a de antes, ponto por ponto."""
        H, W = self.m0.shape
        cheia = cv2.resize(self.k.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
        cheia = cv2.GaussianBlur(cheia, (0, 0), max(1., 1.2 / self.s))
        cheia = np.round(np.clip((cheia - .5) * 3 + .5, 0, 1) * 255).astype(np.uint8)
        mexeu = cv2.dilate(self.k ^ self.k0, _el(9))
        zona = cv2.resize(mexeu, (W, H), interpolation=cv2.INTER_NEAREST) > 0
        q = np.where(zona, cheia, self.m0).astype(np.uint8)
        # disco refeito sai como elipse exata, sem o degrau do ponto inteiro
        for e, volta in disco.achar(self.b, self.k.astype(np.float32)):
            if volta > .97 and (disco.cheio(e, self.k.shape, 5) & mexeu).any():
                p = (disco.pontos(e, 1440)[0] + .5) / self.s - .5
                f = np.zeros_like(q)
                cv2.fillPoly(f, [np.round(p * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
                aro = np.zeros_like(q)
                cv2.polylines(aro, [np.round(p).astype(np.int32)], True, 1, max(3, round(8 / self.s)))
                so = cv2.resize(self.k & (1 - disco.cheio(e, self.k.shape, 5)), (W, H), interpolation=cv2.INTER_NEAREST) > 0
                q = np.where((aro > 0) & ~so, f, q)
        return q.astype(np.uint8)

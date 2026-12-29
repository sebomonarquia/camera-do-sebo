"""Recorte de DVDs: caixa fechada, caixa aberta, luvas, boxes, pilhas e digipaks compridos.

Mesmo tratamento dos livros (luz, cor, filtro e montagem), com duas redes próprias, treinadas com DVDs.
A mais: o vão entre as peças (mesa aparecendo entre a caixa aberta e a luva) também sai.
Nada aqui muda o recorte dos livros.
"""
import os

import cv2
import numpy as np
import onnxruntime as ort

import tratamento as T


def _vaos(g, q, tam):
    """Buracos de fundo cercados pelas peças, segundo a primeira rede. Só os claros e de tamanho visível."""
    f = ((g < .5) & (q > 127)).astype(np.uint8)
    f = cv2.morphologyEx(f, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, r, st, _ = cv2.connectedComponentsWithStats(f)
    dentro = cv2.erode((q > 127).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return [(r == j).astype(np.uint8) for j in range(1, n)
            if st[j, 4] > tam * tam * .0004 and g[r == j].min() < .15 and dentro[r == j].mean() > .9]


class TratadorDVD(T.Tratador):
    def __init__(self, pasta_modelos):
        o = ort.SessionOptions()
        o.enable_cpu_mem_arena = False
        o.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)

        def s(n):
            with open(os.path.join(pasta_modelos, n), "rb") as f:
                return ort.InferenceSession(f.read(), o, providers=["CPUExecutionProvider"])
        self.livro, self.borda = s("dvd-inteiro.onnx"), s("dvd-borda.onnx")

    def mascara(self, a):
        q, duvidas = super().mascara(a)
        q = self._abrir_vaos(a, q)
        return q, [d.replace("livro", "DVD") for d in duvidas]

    def _abrir_vaos(self, a, q):
        H, W = q.shape
        s = self.LADO_CORTE / max(H, W)
        b = cv2.resize(a, (round(W * s), round(H * s)), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
        k = cv2.resize(q, (b.shape[1], b.shape[0]), interpolation=cv2.INTER_AREA)
        g = (T.passo1(self.livro, b) + T.passo1(self.livro, b[:, ::-1])[:, ::-1]) / 2
        for v in _vaos(g, k, max(k.shape)):
            # a rede da borda olha o vão de perto; vale só o que ela confirmar perto do que a primeira viu
            p = self._refinar(b, g, v)
            perto = cv2.dilate(v, np.ones((31, 31), np.uint8)) > 0
            f = np.where(perto, 1 - p, 0).astype(np.float32)
            f = cv2.resize(cv2.GaussianBlur(f, (0, 0), 1.2), (W, H), interpolation=cv2.INTER_LINEAR)
            q = np.minimum(q, np.round(np.clip((.5 - f) * 3 + .5, 0, 1) * 255).astype(np.uint8))
        return q

    def _refinar(self, b, g, v):
        P, B = T.P, T.P // 2
        for _ in range(2):
            bb = cv2.copyMakeBorder(b, B, B, B, B, cv2.BORDER_REPLICATE)
            gg = cv2.copyMakeBorder(g, B, B, B, B, cv2.BORDER_REPLICATE)
            w1 = np.clip(1 - np.abs(np.arange(P) - (P - 1) / 2) / (P / 2), 0, 1) ** 2 + 1e-4
            w = np.outer(w1, w1).astype(np.float32)
            som, pes = np.zeros(gg.shape, np.float32), np.zeros(gg.shape, np.float32)
            c = np.concatenate(cv2.findContours(v, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0])[:, 0]
            for x, y in c[::60]:
                L = np.concatenate([T._ent(bb[y:y + P, x:x + P]), gg[None, y:y + P, x:x + P] * 2 - 1])[None]
                som[y:y + P, x:x + P] += self.borda.run(None, {"x": L.astype(np.float32)})[0][0, 0] * w
                pes[y:y + P, x:x + P] += w
            t = np.clip(pes / .02, 0, 1)
            g = (som / np.maximum(pes, 1e-6) * t + gg * (1 - t))[B:-B, B:-B].astype(np.float32)
        return g

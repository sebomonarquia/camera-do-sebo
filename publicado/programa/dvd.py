"""Recorte de DVDs e Blu-rays: caixa fechada, caixa aberta, luvas, boxes, pilhas e digipaks compridos.

Mesmo tratamento dos livros (luz, cor, filtro e montagem), só com duas redes próprias, treinadas com
DVDs e Blu-rays. Nada aqui muda o recorte dos livros.
"""
import os

import cv2
import numpy as np
import onnxruntime as ort

import tratamento as T


def fechar_mordida(a, m):
    """Capa branca encostada em parede branca: a rede às vezes morde um pedaço da lateral.
    Só fecha mordida funda, em peça única e compacta, e só onde o fundo é claro e limpo: sombra nunca volta."""
    k = (m > 127).astype(np.uint8)
    tam = max(k.shape)
    cs = [c for c in cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0] if cv2.contourArea(c) > .01 * tam * tam]
    if len(cs) != 1:
        return m
    h = cv2.convexHull(cs[0])
    if cv2.contourArea(cs[0]) < .985 * cv2.contourArea(h):
        return m
    f = np.zeros_like(k)
    cv2.fillPoly(f, [h], 1)
    luz = cv2.cvtColor(a, cv2.COLOR_BGR2LAB)[..., 0]
    fora = luz[cv2.dilate(f, np.ones((round(tam * .02),) * 2, np.uint8)) == 0]
    if len(fora) < 1000:
        return m
    claro = np.percentile(fora[::50], 70) - 14
    n, r, st, _ = cv2.connectedComponentsWithStats(((f > 0) & (k == 0)).astype(np.uint8))
    for j in range(1, n):
        if st[j, 4] < .0005 * tam * tam:
            continue
        p = (r == j).astype(np.uint8)
        fundo = cv2.distanceTransform(cv2.copyMakeBorder(p, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 3).max()
        if fundo > .0067 * tam and np.percentile(luz[p > 0], 10) > claro:
            m = np.maximum(m, p * 255)
    return m


class TratadorDVD(T.Tratador):
    def __init__(self, pasta_modelos):
        o = ort.SessionOptions()
        o.enable_cpu_mem_arena = False
        o.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)  # deixa o PC livre para o SGI

        def s(n):
            # lê em bytes: caminhos com acento falham em algumas bibliotecas no Windows
            with open(os.path.join(pasta_modelos, n), "rb") as f:
                return ort.InferenceSession(f.read(), o, providers=["CPUExecutionProvider"])
        self.livro, self.borda = s("dvd-inteiro.onnx"), s("dvd-borda.onnx")

    def mascara(self, a):
        try:
            m, duvidas = super().mascara(a)
        except T.FotoInvalida as e:
            raise T.FotoInvalida(str(e).replace("livro", "DVD")) from e
        return fechar_mordida(a, m), [d.replace("livro", "DVD") for d in duvidas]

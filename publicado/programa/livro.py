"""Recorte de livros: o tratamento comum, com a primeira rede vendo a foto maior e os lados aparados."""
import cv2
import numpy as np

import tratamento as T

CANTO = .07        # raio, em volta de cada canto, onde não se preenche nada (parte do lado maior da foto)


def aprumar(c, tam):
    """Lado de livro é reto, ou curva bem suave. Plástico e sombra que passam dele são aparados, e mordida
    no meio do lado é fechada. Perto dos cantos nada se preenche: ali fica a quina da lombada."""
    m = np.zeros((int(c[:, 1].max()) + 40, int(c[:, 0].max()) + 40), np.uint8)
    cv2.fillPoly(m, [np.round(c).astype(np.int32)], 1)
    h, q = cv2.convexHull(c[:, None].astype(np.float32)), None
    for e in np.arange(.015, .09, .005):
        p = cv2.approxPolyDP(h, e * cv2.arcLength(h, True), True)
        if len(p) == 4:
            q = p[:, 0]
            break
    if q is None or cv2.contourArea(c[:, None].astype(np.float32)) < .93 * cv2.contourArea(q[:, None]):
        return c
    if cv2.contourArea(q[:, None], True) < 0:
        q = q[::-1]
    lados = [np.linalg.norm(q[(i + 1) % 4] - q[i]) for i in range(4)]
    aberta = max(lados[0], lados[2]) > 1.7 * max(lados[1], lados[3]) or max(lados[1], lados[3]) > 1.7 * max(lados[0], lados[2])
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(c, -1, 0) - c, axis=1))])
    s = np.arange(0, d[-1], 1.5)
    f = np.vstack([c, c[:1]])
    pts = np.stack([np.interp(s, d, f[:, i]) for i in (0, 1)], 1)
    dentro, fora = [], []
    for i in range(4):
        a, b, L = q[i], q[(i + 1) % 4], lados[i]
        u = (b - a) / L
        n = np.array([u[1], -u[0]])
        t, y = (pts - a) @ u / L, (pts - a) @ n
        k = (t > .03) & (t < .97) & (np.abs(y) < L * .06)
        if k.sum() < 40:
            return c
        tt, yy = t[k], y[k]
        # onde está a maior parte do lado: reta que junta mais pontos; depois a curva suave
        g, melhor = np.random.default_rng(3), None
        for _ in range(160):
            j = g.integers(0, len(tt), 2)
            if abs(tt[j[0]] - tt[j[1]]) < .25:
                continue
            r = np.polyfit(tt[j], yy[j], 1)
            v = np.exp(-((yy - np.polyval(r, tt)) / (tam * .0025)) ** 2).sum()
            if melhor is None or v > melhor[0]:
                melhor = v, r
        if melhor is None:
            return c
        r = np.r_[0., melhor[1]]
        for z in (.006, .004, .0028, .0028):
            j = np.abs(yy - np.polyval(r, tt)) < tam * z
            if j.sum() < .35 * len(tt):
                return c
            r = np.polyfit(tt[j], yy[j], 2)
        if abs(r[0]) / 4 > tam * .012 or tt[j].max() - tt[j].min() < .6:
            return c
        folga = tam * (.0065 if aberta and L > 1.5 * min(lados) else .0025)
        T_ = np.linspace(-.12, 1.12, 160)
        base = a + u * (T_ * L)[:, None]
        cur = np.polyval(r, np.clip(T_, -.02, 1.02)) + np.where(T_ < -.02, (T_ + .02) * (r[1] - .04 * r[0]), np.where(T_ > 1.02, (T_ - 1.02) * (r[1] + 2.04 * r[0]), 0))
        for lista, o in ((fora, folga), (dentro, -folga)):
            borda = base + n * (cur + o)[:, None]
            longe = base + n * (cur + o + tam)[:, None]
            lista.append(np.vstack([borda, longe[::-1]]))
    H, W = m.shape
    def poli(lista):
        z = np.ones((H, W), np.uint8)
        for w in lista:
            cv2.fillPoly(z, [np.round(w).astype(np.int32)], 0)
        return z
    fo, de = poli(fora), poli(dentro)
    # canto arredondado ou com degrau é da caixa: ali só se corta o que passa, não se preenche
    for v in q:
        cv2.circle(de, tuple(int(x) for x in v), int(tam * CANTO), 0, -1)
    novo = (m | de) & fo
    # o que passa muito do lado não é sombra: é disco apoiado na capa, ou outra parte do objeto
    k, r, st, _ = cv2.connectedComponentsWithStats(m & (1 - novo))
    for j in range(1, k):
        x, y, w, h = st[j, :4]
        p = np.pad((r[y:y + h, x:x + w] == j).astype(np.uint8), 1)
        if 2 * cv2.distanceTransform(p, cv2.DIST_L2, 5).max() > tam * .016:
            return c
    # preencher mordida em caixa é seguro (os 4 lados são conhecidos); cortar, só pouco
    if (novo & m).sum() < .97 * m.sum() or m.sum() < .93 * novo.sum():
        return c
    p = np.pad(novo ^ m, 1)
    if 2 * cv2.distanceTransform(p, cv2.DIST_L2, 5).max() < tam * .003:    # nada que se veja: fica como está
        return c
    z = max(cv2.findContours(novo, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)[:, 0].astype(np.float32)
    w = cv2.getGaussianKernel(9, 1.6).ravel()    # tira o serrilhado do pixel inteiro
    e = np.concatenate([z[-4:], z, z[:4]])
    return np.stack([np.convolve(e[:, i], w, "valid") for i in (0, 1)], 1).astype(np.float32)


class TratadorLivro(T.Tratador):
    LADO_REDE = 448        # a primeira rede vê a foto maior: acerta plástico, sombra estreita e lombada clara
    AVISO = 2.846          # nota de duvida.py acima da qual sai "confira o recorte"

    def acabar(self, lab, g):
        cs, notas = T.acabar(lab, g)
        return [aprumar(c, max(g.shape)) for c in cs], notas

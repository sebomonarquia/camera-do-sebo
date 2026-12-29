"""Capa de CD fotografada um pouco torta ou de lado vira um retângulo certo, para ocupar a largura toda da foto."""
import logging

import cv2
import numpy as np

import cd
import tratamento as T

FOLGA = .0022        # quanto a beirada passa do retângulo, para não sobrar fio branco


def endireitar(a, m, q):
    """q: os 4 cantos (cima-esquerda, cima-direita, baixo-direita, baixo-esquerda) na escala da foto.
    Devolve (foto, máscara) com a capa em pé, na proporção em que foi vista."""
    q = np.asarray(q, np.float64)
    L = np.linalg.norm(np.roll(q, -1, 0) - q, axis=1)
    larg, alt = (L[0] + L[2]) / 2, (L[1] + L[3]) / 2
    n = 2 * T.LADO / max(larg, alt)
    NX, NY, B = round(larg * n), round(alt * n), 60
    H = cv2.getPerspectiveTransform(np.float32([(0, 0), (1, 0), (1, 1), (0, 1)]), q.astype(np.float32)).astype(np.float64)
    c = max(cv2.findContours((m > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)
    r = cv2.perspectiveTransform(c.astype(np.float64), np.linalg.inv(H))[:, 0]
    # a lente curva um pouco os lados: mede a barriga de cada um (até 1,5%) e desfaz
    pol = []
    for i, v in ((0, 0.), (0, 1.), (1, 0.), (1, 1.)):       # esquerda, direita, cima, baixo
        t, d = r[:, 1 - i], r[:, i] - v
        k = (np.abs(d) < .03) & (t > .03) & (t < .97)
        t, d, w = t[k], d[k], np.ones(k.sum())
        if len(t) < 50:
            return None
        for _ in range(15):
            f = np.polyfit(t, d, 2, w=np.sqrt(w))
            w = 1 / np.maximum(np.abs(d - np.polyval(f, t)), 6e-4)
        pol.append(f if np.abs(np.polyval(f, np.linspace(0, 1, 9))).max() < .015 else np.zeros(3))
    eixo = lambda N: (((np.arange(N + 2 * B) - B + .5) / N - .5) * (1 - 2 * FOLGA) + .5).astype(np.float32)
    sx, sy = eixo(NX), eixo(NY)
    lx, ly = np.clip(sx, 0, 1), np.clip(sy, 0, 1)
    ce, cd, cc, cb = (np.polyval(f, l).astype(np.float32) for f, l in zip(pol, (ly, ly, lx, lx)))
    x = sx[None] + (1 - lx)[None] * ce[:, None] + lx[None] * cd[:, None]
    y = sy[:, None] + (1 - ly)[:, None] * cc[None] + ly[:, None] * cb[None]
    H = H.astype(np.float32)
    z = H[2, 0] * x + H[2, 1] * y + H[2, 2]
    X, Y = (H[0, 0] * x + H[0, 1] * y + H[0, 2]) / z, (H[1, 0] * x + H[1, 1] * y + H[1, 2]) / z
    a = cv2.remap(a, X, Y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    m = cv2.remap(m, X, Y, cv2.INTER_LINEAR, borderValue=0)
    m[:B], m[-B:], m[:, :B], m[:, -B:] = 0, 0, 0, 0
    return a, m


class TratadorCD(cd.TratadorCD):
    def montar(self, a, m, sombra, margem=T.MARGEM):
        """Capa e verso (sem margem) são endireitados antes de montar. Se algo falhar, monta como livro."""
        if margem == 0:
            try:
                q = cd.cantos(m)
                z = endireitar(a, m, q) if q is not None else None
                if z is not None:
                    a, m = z
            except Exception:
                logging.getLogger("sebo").exception("endireitar CD")
        return T.Tratador.montar(a, m, sombra, margem)

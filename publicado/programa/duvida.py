"""Aviso de dúvida, comum às quatro categorias: dá uma nota de 'pode ter saído errado' a um recorte.
Não muda a máscara. Uso, no fim de mascara(), com b = foto a 1500 px, g1/g2 = passo1 normal e espelhado,
p = saída da beirada (antes do acabar) e q = máscara final em qualquer tamanho:
    n = duvida.nota(b, g1, g2, p, q)
    if n > LIMITE: duvidas.append("confira o recorte")
O LIMITE se ajusta por categoria (duvida.limite), em fotos fora do treino. Não roda rede nenhuma: custa uns centésimos de segundo."""
import cv2
import numpy as np

NOMES = ("amb2", "t_g12", "d_mpf")
MEDIA = np.array([0.2087, 2.2372, 2.3381])
DESVIO = np.array([0.1129, 0.4851, 0.5293])
PESO = np.array([0.3808, 1.0174, 1.1034])
LIMITE = 2.846      # CDs: 95% das fotos certas das divisões 0 e 1 ficam abaixo


def grosso(x):
    """Largura da faixa mais grossa em que duas máscaras discordam."""
    return 2 * float(cv2.distanceTransform(np.pad(x.astype(np.uint8), 1), cv2.DIST_L2, 5).max())


def _cont(m):
    c = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
    return np.concatenate(c)[:, 0] if c else None


def desvio(a, b):
    r, ca, cb = 0., _cont(a), _cont(b)
    if ca is None or cb is None:
        return float(max(a.shape))
    for x, y in ((ca, cb), (cb, ca)):
        q = np.ones(a.shape, np.uint8)
        q[y[:, 1], y[:, 0]] = 0
        r = max(r, float(cv2.distanceTransform(q, cv2.DIST_L2, 5)[x[:, 1], x[:, 0]].max()))
    return r


def medidas(b, g1, g2, p, q):
    h, w = b.shape[:2]
    m = cv2.resize(q, (w, h), interpolation=cv2.INTER_AREA) > 127
    amb = ((p > .08) & (p < .92)).astype(np.float32)                  # borda indecisa
    return dict(amb2=float(cv2.boxFilter(amb, -1, (41, 41)).max()),
                t_g12=grosso((g1 > .5) ^ (g2 > .5)),                  # primeira rede: normal x espelhada
                d_mpf=desvio(m, p > .5))                              # acabamento x segunda rede


def nota(b, g1, g2, p, q):
    d = medidas(b, g1, g2, p, q)
    return pontos(d)


def pontos(d):
    return float((np.log1p([d[k] for k in NOMES]) - MEDIA) / DESVIO @ PESO)


def limite(notas_das_certas, a_toa=.05):
    """Limite da categoria: deixa passar 95% das fotos certas (fora do treino)."""
    return float(np.quantile(notas_das_certas, 1 - a_toa))

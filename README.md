# Câmera do Sebo

Fotos de livros do celular direto para o PC, já recortadas em 1500x1500 com fundo branco, numeradas por dia e sem apagar marcas de uso.

- `publicado/`: versão em uso. O programa do PC confere esta pasta e se atualiza sozinho. Só aceita versão assinada.
- `android/`: app de câmera (Java, sem dependências). `montar.sh` gera o APK.
- `instalador/`: instalador do Windows e o iniciador, que troca a versão e desfaz se ela não abrir.
- `publicar/`: monta e assina uma versão nova.
- `consulta-de-preco/`: extensão do Brave. Bipa o ISBN e abre a Estante Virtual, a Amazon e, pelo programa do PC (`sgi.py`), o cadastro do SGI. Não se atualiza sozinha.
- `teste/`: testes automáticos.

As chaves que assinam as versões não ficam aqui.

O botão "Corrigir recorte" do painel roda no próprio PC, sem internet: a foto não sai dali.

A correção do recorte usa MobileSAM (licença Apache 2.0, em `publicado/programa/modelos`) e o recorte usa U²-Net (Apache 2.0).

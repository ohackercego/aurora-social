# Reempacota zip + instalador usando a pasta do programa ja gerada, para
# pegar o modulos.json novo (signal com 4 arquivos, 30 MB, sem as DLLs de
# runtime da raiz). Roda dentro do repo: python ferramentas/reempacotar.py
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "ferramentas"))
sys.path.insert(0, RAIZ)

import empacotar as e  # noqa: E402
import publicar  # noqa: E402  (ferramentas/publicar.py)


def main():
    programa = os.path.join(e.TRABALHO, "programa", "Aurora Social")
    zip_ = os.path.join(e.SAIDA, "Aurora Social.zip")
    print("2/3 Montando %s..." % zip_)
    hash_zip = publicar.montar_zip(programa, zip_)
    with open(zip_ + ".sha256", "w", encoding="utf-8") as f:
        f.write("%s *Aurora Social.zip\n" % hash_zip)
    print("3/3 Gerando o instalador...")
    e.pyinstaller(
        os.path.join(RAIZ, "ferramentas", "empacotar", "Instalador.spec"),
        e.SAIDA, os.path.join(e.TRABALHO, "work-instalador"),
        {"AURORA_SOCIAL_PACOTE": zip_,
         "AURORA_SOCIAL_VERSAO": e.arquivo_de_versao(
             e.TRABALHO, "Instalador do Aurora Social", "Aurora Social.exe")})
    exe = os.path.join(e.SAIDA, "Aurora Social.exe")
    print("Pronto: zip %.0f MB | instalador %.0f MB"
          % (os.path.getsize(zip_) / 1048576,
             os.path.getsize(exe) / 1048576))


if __name__ == "__main__":
    main()

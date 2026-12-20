#!/bin/bash
# Gera o .deb do Aurora Social a partir da pasta compilada pelo PyInstaller.
#
# Uso: empacotar-linux.sh [pasta_do_programa] [pasta_de_saida]
#   pasta_do_programa: onde está o executável "aurora-social" (+ dependências)
#   padrão: /tmp/build-linux/dist/aurora-social
#   pasta_de_saida:   onde o .deb é gravado (padrão: ./dist-linux)
#
# Layout do pacote:
#   /usr/bin/aurora-social            -> lança /usr/lib/aurora-social/aurora-social
#   /usr/lib/aurora-social/           -> o programa compilado
#   /usr/share/icons/hicolor/.../aurora-social.png
#   /usr/share/applications/aurora-social.desktop
#
# Sem sudo: o .deb é só um diretório + controle, montado aqui e empacotado
# com dpkg-deb (a instalação com sudo apt é do usuário).
set -e

PROG="${1:-/tmp/build-linux/dist/aurora-social}"
SAIDA="${2:-./dist-linux}"
VERSAO="${VERSAO:-$(cd "$(dirname "$0")/.." && pwd)}"
VERSAO=$(cd "$(dirname "$0")/../.." && python3 -c "from aurora_social import VERSAO; print(VERSAO)")
ARQUITETURA=$(dpkg --print-architecture 2>/dev/null || echo amd64)

[ -d "$PROG" ] || { echo "não achei o programa compilado em $PROG"; exit 1; }

PASTA=$(mktemp -d)
trap 'rm -rf "$PASTA"' EXIT
RAIZ="$PASTA/aurora-social_${VERSAO}_${ARQUITETURA}"

mkdir -p "$RAIZ/DEBIAN" "$RAIZ/usr/bin" "$RAIZ/usr/lib/aurora-social" \
         "$RAIZ/usr/share/applications" \
         "$RAIZ/usr/share/icons/hicolor/256x256/apps" \
         "$RAIZ/usr/share/doc/aurora-social"

# o programa compilado inteiro
cp -a "$PROG/." "$RAIZ/usr/lib/aurora-social/"

# lançador no PATH
cat > "$RAIZ/usr/bin/aurora-social" <<'EOF'
#!/bin/sh
exec /usr/lib/aurora-social/aurora-social "$@"
EOF
chmod 0755 "$RAIZ/usr/bin/aurora-social"

# ícone (a janela usa o .ico; o menu do Linux quer PNG)
if [ -f "$(dirname "$0")/../../aurora_social/imagens/aurora_social.ico" ]; then
  python3 -c "
from PIL import Image
im = Image.open(r'$(dirname "$0")/../../aurora_social/imagens/aurora_social.ico')
im.size = (256, 256)
im.save(r'$RAIZ/usr/share/icons/hicolor/256x256/apps/aurora-social.png')
" 2>/dev/null || true
fi

# entrada no menu
cat > "$RAIZ/usr/share/applications/aurora-social.desktop" <<'EOF'
[Desktop Entry]
Name=Aurora Social
Comment=Converse no WhatsApp, Telegram, Signal e Discord com leitor de tela
Exec=/usr/bin/aurora-social
Icon=aurora-social
Terminal=false
Type=Application
Categories=Network;Chat;InstantMessaging;
EOF

# documentação
cp "$(dirname "$0")/../../README.md" "$RAIZ/usr/share/doc/aurora-social/README.md" 2>/dev/null || true

# controle
TAMANHO=$(du -sk "$RAIZ" | cut -f1)
# O PyInstaller COLLECT embute Python + módulos + .so; só o runtime de fala
# fica no host (speech-dispatcher é um serviço do sistema). Comentário fora do heredoc.
cat > "$RAIZ/DEBIAN/control" <<EOF
Package: aurora-social
Version: ${VERSAO}
Architecture: ${ARQUITETURA}
Maintainer: Juan Mathews Rebello Santos <contato@juanmathewsrebellosantos.com>
Installed-Size: ${TAMANHO}
Depends: speech-dispatcher, speech-dispatcher-espeak-ng, libportaudio2, libmagic1, libgstreamer-plugins-base1.0-0, libxcursor1, libxfixes3, libxi6, libxss1, libdecor-0-0, libwayland-client0, libwayland-cursor0, libwayland-egl1, libxkbcommon0
Section: net
Priority: optional
Homepage: https://ohackercego.github.io/aurora-social/
Description: Cliente de conversa multiprovedor acessível para Linux
 Aurora Social reúne WhatsApp, Telegram, Signal e Discord numa janela só,
 feita para quem usa leitor de tela (NVDA/JAWS no Windows, speech-dispatcher
 no Linux).
EOF

mkdir -p "$SAIDA"
dpkg-deb --root-owner-group --build "$RAIZ" \
  "$SAIDA/aurora-social_${VERSAO}_${ARQUITETURA}.deb" 2>&1 | tail -1

# Zip portátil Linux: mesma estrutura do Windows (pasta "Aurora Social/"
# com o executável e o _internal), mas com o binário aurora-social. Assim o
# atualizador e o instalador podem usar o zip em qualquer sistema.
ZIP_DIR=$(mktemp -d)
trap 'rm -rf "$ZIP_DIR"' EXIT
mkdir -p "$ZIP_DIR/Aurora Social"
cp -a "$PROG/." "$ZIP_DIR/Aurora Social/"
SAIDA_ABS=$(cd "$SAIDA" && pwd)
(cd "$ZIP_DIR" && zip -qr "$SAIDA_ABS/Aurora Social Linux.zip" "Aurora Social")
(cd "$SAIDA" && sha256sum "Aurora Social Linux.zip" > "Aurora Social Linux.zip.sha256")
ls -la "$SAIDA"/*.deb "$SAIDA"/*.zip

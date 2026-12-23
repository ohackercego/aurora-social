neonize-0.13.0-winzapp-linux-amd64.zip

Rebuild do neonize 0.13.0 com os patches do WinZapp (neonize + whatsmeow +
meowcaller), gerado por `neonize_bridge/build_neonize.py` com Go 1.26.12.
É o que dá as chamadas de voz do WhatsApp no Linux.

sha256 36047972877851bc20949215c2928b5306067ffd633f9f9184d4dd3811844640

O CI Linux instala este zip por cima do neonize do PyPI. Para gerar de novo:
prepare --force, generate, build e install --venv.

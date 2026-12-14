# Rename dos textos visiveis: Contra Golpe -> Me Protect (mantendo identificadores
# tecnicos como com.contragolpe e contragolpe:// intactos).
import os

pasta = r"C:\Users\azure\Downloads\protect\meprotect\app\lib"
trocas = [
    ("Iniciando o Contra Golpe...", "Iniciando o Me Protect..."),
    ("title: const Text('Contra Golpe')", "title: const Text('Me Protect')"),
    ('escolha Contra Golpe.', 'escolha Me Protect.'),
    ("'O Contra Golpe está configurado", "'O Me Protect está configurado"),
    ("'Contra Golpe v1.0.0\\nSegurança Defensiva para o Cidadão'",
     "'Me Protect v1.0.0\\nSegurança Defensiva para o Cidadão'"),
    ("=== LOGS CONTRA GOLPE ===", "=== LOGS ME PROTECT ==="),
    ("class ContraGolpeApp", "class MeProtectApp"),
    ("runApp(const ContraGolpeApp());", "runApp(const MeProtectApp());"),
    ("const ContraGolpeApp({super.key});", "const MeProtectApp({super.key});"),
]

alterados = 0
for raiz, _, arquivos in os.walk(pasta):
    for a in arquivos:
        if not a.endswith(".dart"):
            continue
        cam = os.path.join(raiz, a)
        s = open(cam, encoding="utf-8").read()
        orig = s
        for velho, novo in trocas:
            s = s.replace(velho, novo)
        if s != orig:
            open(cam, "w", encoding="utf-8").write(s)
            alterados += 1
            print("alterado:", os.path.relpath(cam, pasta))
print("arquivos alterados:", alterados)

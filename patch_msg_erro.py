p = r'C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\signal.py'
s = open(p, encoding='utf-8').read()
old = '            raise ErroMidia("Esta mensagem não tem anexo baixável.")'
new = ('            raise ErroMidia('
                  '"Mídia recebida antes da atualização — peça para enviarem '
                  'de novo (o Signal apaga o arquivo do servidor em algumas semanas).")')
assert old in s
s = s.replace(old, new, 1)
open(p, 'w', encoding='utf-8').write(s)
print('mensagem de erro melhorada')

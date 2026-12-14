p = r'C:\Users\azure\Downloads\protect\meprotect\app\lib\services\setup_bridge.dart'
s = open(p, encoding='utf-8').read()
old = '''  /// Abre as Configurações de Acessibilidade (canal já existente).
  static Future<void> openAccessibilitySettings() async {
    try {
      await _channel.invokeMethod('openAccessibilitySettings');
    } catch (e) {
      LogService.error('Setup', 'openAccessibilitySettings falhou: $e');
    }
  }'''
new = '''  /// Abre as Configurações de Acessibilidade. O handler nativo vive no
  /// canal de monitoramento (não no call_screening).
  static const MethodChannel _monitoring =
      MethodChannel('com.contragolpe/monitoring');

  static Future<void> openAccessibilitySettings() async {
    try {
      await _monitoring.invokeMethod('openAccessibilitySettings');
    } catch (e) {
      LogService.error('Setup', 'openAccessibilitySettings falhou: $e');
    }
  }'''
assert old in s
s = s.replace(old, new, 1)
open(p, 'w', encoding='utf-8').write(s)
print('SetupBridge -> canal monitoring no acesso a acessibilidade')

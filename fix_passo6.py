# Passo 6 (bateria): o estado 'battery' nunca era populado no checkSetupPermissions
# -> nunca ficava verde. Fix: (1) Kotlin reporta isIgnoringBatteryOptimizations;
# (2) Dart le a chave certa.
# 1. Kotlin: adicionar batteryOptimized no mapa (apos dialerRole)
p = r"C:\Users\azure\Downloads\protect\meprotect\app\android\app\src\main\kotlin\com\contragolpe\contragolpe\MainActivity.kt"
s = open(p, encoding="utf-8").read()

old = '''                        "dialerRole" to (
                            rm?.isRoleHeld("android.app.role.DIALER") == true ||
                            (getSystemService(Context.APP_OPS_SERVICE) as? android.app.AppOpsManager)
                                ?.unsafeCheckOpNoThrow(
                                    "android:manage_ongoing_calls",
                                    android.os.Process.myUid(), packageName
                                ) == android.app.AppOpsManager.MODE_ALLOWED
                        )'''
new = old + ''',
                        "batteryOptimized" to (getSystemService(android.os.PowerManager::class.java)
                            ?.isIgnoringBatteryOptimizations(packageName) == true)'''
assert old in s, "dialerRole anchor"
s = s.replace(old, new, 1)
open(p, "w", encoding="utf-8").write(s)
print("kotlin: batteryOptimized no mapa")

# 2. Dart: o passoOk generico le a chave 'battery' -> apontar para batteryOptimized
p2 = r"C:\Users\azure\Downloads\protect\meprotect\app\lib\screens\setup_screen.dart"
s2 = open(p2, encoding="utf-8").read()
old2 = '''    if (_passos[i]['chave'] == 'accessibility') {
      return _acessVista || estado == true;
    }'''
new2 = '''    if (_passos[i]['chave'] == 'accessibility') {
      return _acessVista || estado == true;
    }
    if (_passos[i]['chave'] == 'battery') {
      return _estado['batteryOptimized'] == true;
    }'''
assert old2 in s2, "passoOk anchor"
s2 = s2.replace(old2, new2, 1)
open(p2, "w", encoding="utf-8").write(s2)
print("dart: passo bateria le batteryOptimized")

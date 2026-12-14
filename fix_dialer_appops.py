# Wizard passo 5: aceitar TAMBEM o caminho AppOps MANAGE_ONGOING_CALLS (concedido
# via ADB), porque o One UI bloqueia a concessao do papel DIALER (bug interno de
# setUidMode CAMERA p/ uid 1000).
p = r"C:\Users\azure\Downloads\protect\meprotect\app\android\app\src\main\kotlin\com\contragolpe\contragolpe\MainActivity.kt"
s = open(p, encoding="utf-8").read()

old = '''                        "dialerRole" to (rm?.isRoleHeld("android.app.role.DIALER") == true)'''
new = '''                        "dialerRole" to (
                            rm?.isRoleHeld("android.app.role.DIALER") == true ||
                            (getSystemService(Context.APP_OPS_SERVICE) as? android.app.AppOpsManager)
                                ?.unsafeCheckOpNoThrow(
                                    android.app.AppOpsManager.OPSTR_MANAGE_ONGOING_CALLS,
                                    android.os.Process.myUid(), packageName
                                ) == android.app.AppOpsManager.MODE_ALLOWED
                        )'''
assert old in s, "dialerRole anchor"
s = s.replace(old, new, 1)
open(p, "w", encoding="utf-8").write(s)
print("checkSetupPermissions: dialerRole aceita AppOps")

p = r'C:\Users\azure\Downloads\protect\meprotect\app\android\app\src\main\kotlin\com\contragolpe\contragolpe\MainActivity.kt'
s = open(p, encoding='utf-8').read()
s = s.replace('android.app.AppOpsManager.OPSTR_MANAGE_ONGOING_CALLS,',
              '"android:manage_ongoing_calls",')
open(p, 'w', encoding='utf-8').write(s)
print('op string literal')

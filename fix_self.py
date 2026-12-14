p = r'C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs'
s = open(p, encoding='utf-8').read()
old = '''        #[prost(message, optional, tag = "3")]
        pub group: Option<Group>,
        #[prost(message, optional, tag = "5", name = "self")]
        pub self_user: Option<SelfUser>,
    }'''
new = '''        #[prost(message, optional, tag = "3")]
        pub group: Option<Group>,
    }'''
assert old in s
s = s.replace(old, new, 1)
open(p, 'w', encoding='utf-8').write(s)
print('self removido')

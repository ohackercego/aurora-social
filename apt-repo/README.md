# Repositório apt do Aurora Social

Instale com:

```bash
echo "deb [trusted=yes] https://raw.githubusercontent.com/ohackercego/aurora-social/main/apt-repo stable main" | sudo tee /etc/apt/sources.list.d/aurora-social.list
sudo apt update
sudo apt install aurora-social
```

O `.deb` (168 MB, acima do limite do git) fica na release do repositório;
o índice em `dists/stable` aponta para a URL dela.

# 💸 Finanças

App pessoal de controle financeiro que roda **só no seu computador**. Ele substitui a planilha do Google Sheets (fixos, parcelas, gastos do mês, entradas, panorama anual) e acrescenta:

- **Categorização automática**: aprende com as categorias que você escolhe e sugere sozinho (tudo local, sem IA externa);
- **Importação de extratos**: OFX de qualquer banco e CSV/Excel, com detecção de duplicatas e de transferências entre suas contas;
- **Cartão de crédito de verdade**: cada compra cai na fatura certa pelo dia de fechamento, parcelas são lançadas nos meses seguintes, e pagar a fatura não conta o gasto duas vezes;
- **Contas fixas**: aparecem como "previstas" todo mês, e você só marca "pago";
- **Alertas e previsão**: orçamento estourando, categoria acima da média, gasto fora do padrão, e quanto deve sobrar no fim do mês;
- **Metas**, **investimentos** (com o simulador de cenários), **panorama anual** e **backup**.

---

## Como rodar (Windows + WSL)

### 1. Instale o Docker (uma vez só)

Duas opções, escolha uma:

- **Docker Desktop** (mais fácil): instale pelo site da Docker. Depois, em *Settings → Resources → WSL integration*, ative a sua distro (Ubuntu).
- **Docker direto no WSL**, sem o Desktop:
  ```bash
  curl -fsSL https://get.docker.com | sh
  sudo usermod -aG docker $USER
  # feche e abra o terminal do WSL
  ```

Para testar: `docker compose version`.

### 2. Suba o app

Dentro do WSL, na pasta do projeto:

```bash
docker compose up -d --build
```

Abra **http://localhost:8000** no navegador do Windows.

- `docker compose up -d` liga o app (o `--build` só é necessário na primeira vez ou depois de mudar o código).
- `docker compose down` desliga.
- `docker compose logs -f` mostra os logs.

> 💡 Deixe a pasta do projeto **dentro do WSL** (ex.: `~/projetos/financas`), e não em `/mnt/c/...`: assim fica bem mais rápido.

### 3. Primeiros passos no app

1. **Importar → Planilha**: no Google Sheets, faça *Arquivo → Fazer download → Microsoft Excel (.xlsx)*, envie o arquivo, clique em *Analisar* e depois em *Importar tudo*.
2. **Configurações → Contas**: confira o **dia de fechamento e de vencimento do cartão**. Depois clique em **Ajustar saldo** em cada conta e digite o saldo real que aparece no banco hoje.
3. **Configurações → Categorias**: se quiser, preencha o **orçamento por mês** de cada categoria (o "valor esperado" da planilha). O painel passa a avisar quando o ritmo vai estourar.
4. No dia a dia: aperte **N** em qualquer tela para lançar um gasto, ou importe o extrato e a fatura de vez em quando.

---

## Os dados e o GitHub

- Tudo fica no arquivo `data/financas.db` (SQLite), na pasta do projeto.
- O `.gitignore` **impede** que o banco, planilhas (.xlsx), extratos (.ofx/.csv) e backups subam pro GitHub.
- **Backup**: *Configurações → Backup → Baixar backup (.db)*. Guarde no Drive.
- **Trocar de máquina**: clone o repositório, rode `docker compose up -d --build` e, no app, use *Restaurar backup* com o seu `.db`. Também dá pra copiar o arquivo direto para `data/financas.db` antes de subir.

## Como importar extratos

| De onde | Como exportar | No app |
|---|---|---|
| C6 – conta | Web banking → Extrato → exportar **OFX** | Conta "C6 Conta" |
| C6 – cartão | App → Cartões → Baixar fatura → **CSV** ou Excel | Conta "C6 Crédito" + mês da fatura |
| Bradesco / 99Pay / outros | OFX se tiver; senão CSV/Excel | Escolha a conta; na 1ª vez confira as colunas e **salve o modelo** |

Na tela de revisão, cada linha vem com:
- a **categoria sugerida** e o motivo (✨ "igual a 3 lançamentos anteriores", "palavra-chave uber"…);
- um aviso de **"já existe"** quando o lançamento parece estar no app (ele vem desmarcado);
- **transferências** entre suas contas reconhecidas pelas "palavras que identificam" cada conta (ex.: `99pay`, `bradesco`). Vale colocar o seu nome completo nas contas Bradesco e 99Pay, porque Pix entre contas da mesma pessoa costuma vir com o nome.

Corrigiu uma categoria? O app aprende na hora. Para forçar algo, crie uma **regra** em Configurações.

---

## Estrutura do projeto

```
financas/
├── docker-compose.yml       # sobe tudo com um comando
├── Dockerfile               # compila o React e roda o Python
├── data/                    # seu banco SQLite (fora do Git)
├── backend/                 # Python + Starlette + SQLite
│   ├── app/
│   │   ├── main.py          # rotas da API
│   │   ├── db.py            # tabelas e dados iniciais (contas, categorias)
│   │   ├── services.py      # lançamentos, parcelas, faturas, saldos, fixos
│   │   ├── categorizer.py   # categorização automática (regras + histórico + Naive Bayes)
│   │   ├── insights.py      # resumo do mês, alertas, previsão, panorama anual
│   │   └── importers/       # planilha .xlsx, OFX, CSV/XLSX
│   └── tests/
└── frontend/                # React (compilado com esbuild)
    └── src/
        ├── main.jsx         # layout e navegação
        ├── pages/           # Painel, Lançamentos, Cartões, Fixos, Metas…
        ├── charts.jsx       # gráficos em SVG
        └── styles.css
```

### Desenvolver sem Docker (opcional)

```bash
# backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# frontend (outro terminal)
cd frontend
npm install
npm run dev      # recompila a cada alteração em frontend/dist
```

Testes: `cd backend && pip install pytest && python -m pytest -q`

### Atualizar o app depois de mudar o código

```bash
docker compose up -d --build
```

Seus dados continuam em `data/` e não são afetados.

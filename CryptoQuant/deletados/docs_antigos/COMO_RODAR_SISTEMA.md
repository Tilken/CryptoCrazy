# Como rodar o CryptoQuant

Você tem **duas interfaces** disponíveis.

---

## 1. Interface NiceGUI (app principal – mineração, databank, portfólio)

**Um único comando; tudo na mesma aplicação.**

### Windows
```cmd
cd CryptoQuant
run_app.bat
```

### Linux/Mac ou manual
```bash
cd CryptoQuant
pip install -e .
pip install -r requirements.txt
python app.py
```

**Acesso:** [http://localhost:8080](http://localhost:8080)

Abas: Dados, Configuração, Mineração, Análise, Walk-Forward, Portfólio.

---

## 2. API FastAPI + frontend React (nova interface)

Dois terminais: um para a API, outro para o React.

### Terminal 1 – Backend (API)
```bash
cd CryptoQuant
pip install -e .
pip install -r backend/requirements.txt
cd backend
python -m uvicorn api.app:app --reload --host 0.0.0.0 --port 8000
```
**Windows:** use `python -m uvicorn` se o comando `uvicorn` não for reconhecido.

**API:** [http://localhost:8000](http://localhost:8000)  
**Docs (Swagger):** [http://localhost:8000/docs](http://localhost:8000/docs)

### Terminal 2 – Frontend (React)
```bash
cd CryptoQuant/frontend
npm install
npm start
```
**Windows (PowerShell):** se aparecer "running scripts is disabled", use uma das opções:
- **Opção A:** Abrir **CMD** (Prompt de Comando) em vez de PowerShell e rodar `npm install` e `npm start`.
- **Opção B:** No PowerShell, permitir scripts: `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser` (depois `npm install` e `npm start`).
- **Opção C:** Chamar o npm pelo .cmd: `npm.cmd install` e `npm.cmd start`.

**Interface:** [http://localhost:3000](http://localhost:3000)

O React usa a API em `http://localhost:8000` por padrão.

---

## Resumo rápido

| O que você quer        | Comando principal              | Onde abre        |
|------------------------|--------------------------------|------------------|
| Interface completa (NiceGUI) | `python app.py` ou `run_app.bat` | http://localhost:8080 |
| Só a API (testar endpoints)  | `cd backend && uvicorn api.app:app --reload --port 8000` | http://localhost:8000/docs |
| API + React (nova UI)        | Backend no terminal 1, `npm start` no terminal 2 (em `frontend`) | http://localhost:3000 |

---

## Parar

- **NiceGUI:** `Ctrl+C` no terminal do `app.py`.
- **API:** `Ctrl+C` no terminal do uvicorn.
- **React:** `Ctrl+C` no terminal do `npm start`.

---

## Primeira vez (dependências)

Na raiz do projeto, uma vez:

```bash
cd CryptoQuant
pip install -e .
pip install -r requirements.txt
pip install -r backend/requirements.txt
```

Depois use os comandos da seção que você escolheu (NiceGUI ou API + React).

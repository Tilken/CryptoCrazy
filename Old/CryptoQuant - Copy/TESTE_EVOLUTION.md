# Guia de Teste - Evolution Lab

## Problema Atual
Evolution Lab mostra "Network error" ao tentar iniciar evolução.

## Passo a Passo para Debug

### 1. Testar Imports
```bash
cd CryptoQuant
python test_backend.py
```

**Resultado Esperado**: Todos os imports devem mostrar `[OK]`

---

### 2. Iniciar Backend
```bash
cd CryptoQuant\backend
run_api.bat
```

**Verifique**:
- Backend deve iniciar na porta 8000
- Deve mostrar: `INFO:     Application startup complete.`
- Deve mostrar: `INFO:     Database initialized successfully`
- **NÃO deve ter erros de import**

---

### 3. Testar Endpoints da API
Em outro terminal:
```bash
cd CryptoQuant
python test_api_endpoints.py
```

**Resultado Esperado**:
```
[1/4] Testando /health...
Status: 200
[OK] Health check passou

[2/4] Testando /api/v1/evolution/jobs...
Status: 200
[OK] Evolution jobs endpoint OK

[3/4] Testando POST /api/v1/evolution/start...
Status: 200
[OK] Evolution start endpoint OK
Task ID: xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx

[4/4] Testando GET /api/v1/evolution/status/xxx...
Status: 200
[OK] Status endpoint OK
```

---

### 4. Iniciar Frontend
```bash
cd CryptoQuant\frontend
run_frontend.bat
```

---

### 5. Testar Evolution Lab no Browser
1. Acesse: http://localhost:3000
2. Vá em "Evolution Lab"
3. Configure:
   - Symbol: BTCUSDT
   - Population: 10 (pequeno para teste)
   - Generations: 5 (pequeno para teste)
4. Clique "Start Evolution"

---

## Possíveis Problemas e Soluções

### Problema 1: Backend não inicia
**Erro**: `ImportError: attempted relative import...`
**Solução**: Já corrigido. Se ainda ocorrer, verifique se rodou de `backend\run_api.bat`

### Problema 2: Evolution endpoint não responde
**Erro**: Status 404 ou 500
**Solução**:
- Verifique logs do backend
- Execute `test_api_endpoints.py`
- Veja qual endpoint está falhando

### Problema 3: CORS error no frontend
**Erro**: Console do browser mostra erro de CORS
**Solução**:
- Verifique se backend está em `localhost:8000`
- Verifique se frontend está em `localhost:3000`
- CORS está configurado em `backend/api/app.py` linhas 52-58

### Problema 4: "Network error" no Evolution Lab
**Possíveis causas**:
1. Backend não está rodando
2. URL da API está errada no frontend
3. Endpoint de evolution tem erro interno
4. CORS bloqueando requisição

**Debug**:
1. Abra DevTools do browser (F12)
2. Vá em "Network"
3. Tente iniciar evolution novamente
4. Veja qual requisição falhou e o erro exato

---

## Logs Importantes

### Backend
Logs aparecem no terminal onde rodou `run_api.bat`

Procure por:
```
INFO:     CryptoQuant API starting...
INFO:     Database initialized successfully
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8000
```

Se houver erro:
```
ERROR: ...
Traceback: ...
```

### Frontend
Logs aparecem no **Console do Browser** (F12 → Console)

Procure por:
```
POST http://localhost:8000/api/v1/evolution/start
```

Se houver erro:
```
Network Error
CORS Error
404 Not Found
500 Internal Server Error
```

---

## Checklist de Verificação

- [ ] `test_backend.py` passa todos os testes
- [ ] Backend inicia sem erros
- [ ] `test_api_endpoints.py` passa todos os testes
- [ ] Frontend compila e abre no browser
- [ ] Browser DevTools não mostra erros de CORS
- [ ] POST para `/api/v1/evolution/start` retorna 200
- [ ] Evolution Lab mostra progresso da evolução

---

## Próximos Passos

Se todos os testes passarem mas Evolution Lab ainda não funcionar:
1. Cole aqui os logs do backend
2. Cole o erro do Console do browser (F12)
3. Cole o resultado de `test_api_endpoints.py`

Isso vai ajudar a identificar exatamente onde está o problema!

# CryptoQuant Frontend

React SPA que consome a API do backend.

## Rodar

```bash
cd frontend
npm install
npm start
```

Abre em http://localhost:3000. Configure `REACT_APP_API_URL=http://localhost:8000` se a API estiver em outro host.

## Build

```bash
npm run build
```

## Estrutura

- `src/components/` - DataExplorer, EvolutionPanel, BacktestViewer, PortfolioOptimizer, LiveMonitor
- `src/services/api.js` - Cliente Axios para a API
- `src/App.js` - Rotas e layout

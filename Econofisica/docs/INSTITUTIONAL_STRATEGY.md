# 🏛️ Econofisica: Institutional Scaling Strategy (Trillionaire Grade)

> Documento de diretrizes para evolução de escala institucional.

## 1. Arquitetura de Dados (Data Foundation)
*   **Migração PostgreSQL + TimescaleDB**: Substituir SQLite para suportar centenas de robôs concorrentes sem locks de escrita.
*   **Data Lake Cold Storage**: Armazenar 10+ anos de ticks (L2) em S3/GCS para backtests de alta fidelidade.
*   **Redis Cache**: Buffer de tempo real para o Order Book e Tickers para evitar IO excessivo no banco.

## 2. Execução de Baixa Latência (Execution Engine)
*   **Full WebSocket Duplex**: Migrar execução de ordens e consulta de dados de REST para WebSockets (latência <30ms).
*   **Co-location**: Deploy do motor de execução em AWS Tokyo (aprox. à Bybit) para minimizar RTT.
*   **Private Connectivity**: Uso de AWS Direct Connect ou similar para evitar instabilidades da internet pública.

## 3. Resiliência & Segurança (Reliability)
*   **Dead Man's Switch**: Script externo (Watchdog) que cancela todas as ordens abertas se o motor principal parar de enviar batimentos cardíacos (heartbeats) por > 10s.
*   **HSM (Hardware Security Module)**: Armazenamento de API Keys em hardware seguro (ex: AWS KMS ou Vault com HSM) em vez de apenas criptografia Fernet em software.
*   **Circuit Breakers Multi-Nível**: Bloqueio de novas ordens não apenas por Drawdown, mas por picos de latência na exchange ou anomalias no fluxo de dados.

## 4. Orquestração & Escala (Infrastructure)
*   **Microservices (Kubernetes)**:
    *   `svc-evolution`: Worker nodes elásticos (GPU/TPU) apenas para Differential Evolution.
    *   `svc-execution`: Pods de alta prioridade para o Robot Runner.
    *   `svc-data`: Ingestão de market data e microestrutura.
*   **Shadow Mode**: Rodar novos genomas em "Shadow" (calculando sinais mas não executando) por 30 dias antes da promoção para capital real.

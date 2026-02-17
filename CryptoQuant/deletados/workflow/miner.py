"""
Strategy Miner - Motor de Mineração Contínua

Implementa o processo de mineração contínua de estratégias com funil estrito.
"""

import numpy as np
from typing import Dict, List, Optional, Callable, Any
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import logging
import threading
import time
import uuid
from collections import deque

from CryptoQuant.evolution import GeneticEvolver, EvolutionConfig
from CryptoQuant.genome import compile_to_numba
from CryptoQuant.simulation import VectorBTBacktester
from CryptoQuant.simulation.fast_backtester import fast_backtest
from .databank import StrategyDatabank, StrategyRecord
from .strategy_log import StrategyLogger


@dataclass
class MiningConfig:
    """Configuração de mineração."""
    # Dados
    data: Dict[str, np.ndarray]
    prices: np.ndarray
    timestamps: Optional[np.ndarray] = None
    source_timeframe: str = "1h"  # Timeframe dos dados de entrada
    symbol: Optional[str] = None  # Ex: ETHBRL (para o log de estratégias)
    
    # Evolução (população maior = mais diversidade = mais chance de passar OOS)
    population_size: int = 200  # Aumentado de 100 para mais exploração
    n_generations: int = 50
    target_fitness: float = 1.0  # Reduzido de 1.5 para 1.0 (Sharpe >= 1 já é bom)
    max_generations_without_improvement: int = 30  # Aumentado de 10 para 30
    # Modelo de ilhas (diversidade)
    n_islands: int = 4  # 1 = desabilitado; 4 ou 8 = ilhas com migração
    migration_interval: int = 10  # Migrar a cada N gerações
    migration_size: int = 2  # Indivíduos trocados entre ilhas
    
    # Filtros (valores mais permissivos para encontrar estratégias)
    min_trades: int = 5  # Reduzido para permitir estratégias posicionais
    min_trades_per_week: float = 0.0  # Desabilitado por padrão
    min_sharpe: float = 0.3
    max_drawdown: float = 0.5
    use_physics_filters: bool = False  # Desabilitado por padrão
    exit_mode: str = "holding"  # Modo de saída: "signal", "holding", "atr_stop"
    
    # Validação (CPCV+DSR) - desabilitada por padrão para velocidade
    validate_best: bool = False  # DESABILITADO - usamos o funil IS/OOS
    validation_num_tests: int = 100
    validation_min_confidence: float = 0.95
    
    # Multi-Timeframe (NOVO)
    use_multi_timeframe: bool = False  # Se True, valida em múltiplos timeframes
    target_timeframes: List[str] = None  # Timeframes para testar (ex: ['2h', '4h'])
    min_sharpe_per_tf: float = 0.2  # Sharpe mínimo em cada timeframe
    require_all_tf_positive: bool = True  # Exige Sharpe > 0 em todos os TFs
    
    # Monte Carlo (testes de robustez - sempre aplicado após OOS)
    use_monte_carlo: bool = True  # Por padrão: o que passa OOS vai para testes de robustez
    monte_carlo_simulations: int = 50
    monte_carlo_min_pass_rate: float = 0.6

    # Mineração: sempre até atingir X estratégias no banco de robustez
    target_valid_strategies: int = 100  # Para quando atingir este número no databank
    mining_interval: float = 0.5

    # Databank
    databank_path: str = "data/databank"
    
    def __post_init__(self):
        """Inicializa valores padrão para listas."""
        if self.target_timeframes is None:
            self.target_timeframes = ['2h', '4h']


class StrategyMiner:
    """
    Motor de mineração contínua de estratégias.
    
    Implementa funil estrito:
    1. In-Sample (Treino) - Evolução genética
    2. Out-of-Sample (Teste) - Verifica generalização
    3. Monte Carlo - Testa robustez
    4. Validação Estatística - CPCV + DSR
    5. Salva no Databank se passou em tudo
    """
    
    def __init__(
        self,
        config: MiningConfig,
        logger: Optional[logging.Logger] = None,
        on_strategy_found: Optional[Callable[[StrategyRecord], None]] = None
    ):
        """
        Inicializa miner.
        
        Args:
            config: Configuração de mineração
            logger: Logger
            on_strategy_found: Callback quando estratégia é encontrada
        """
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.on_strategy_found = on_strategy_found
        
        # Databank
        self.databank = StrategyDatabank(config.databank_path)
        # Log de estratégias (path absoluto para o arquivo ser criado independente do cwd)
        self.strategy_log = StrategyLogger(str(Path(config.databank_path).resolve()), append=True)

        # Estado
        self.is_mining = False
        self.mining_thread: Optional[threading.Thread] = None
        self.stop_event = threading.Event()  # Event para controle de parada
        self.stats = {
            'total_generated': 0,
            'passed_is': 0,
            'passed_oos': 0,
            'passed_mc': 0,
            'passed_validation': 0,
            'saved': 0,
            'current_generation': 0
        }
        
        # Histórico de convergência (fitness por geração)
        self.fitness_history: List[Dict[str, Any]] = []
        
        # Última melhor estratégia (para visualização)
        self.last_best_strategy_info: Optional[Dict[str, Any]] = None
        
        # Lock para thread safety
        self.lock = threading.Lock()
    
    def start_mining(self):
        """
        Inicia processo de mineração em thread separada.
        
        NOTA: Este método apenas inicia a thread. A mineração real
        acontece em _mining_loop() que roda em background.
        
        IMPORTANTE: Se você já está rodando em uma thread separada (ex: chamado
        de app.py com threading explícito), use run_mining_loop() diretamente.
        """
        if self.is_mining:
            self.logger.warning("Mineracao ja esta em andamento")
            return
        
        # Limpa evento de parada
        self.stop_event.clear()
        self.is_mining = True
        
        # Cria e inicia thread daemon
        # IMPORTANTE: Thread deve ser criada ANTES de ser acessada
        self.mining_thread = threading.Thread(target=self._mining_loop, daemon=True, name="MiningThread")
        self.mining_thread.start()
        
        self.logger.info(f"Mineracao iniciada em thread separada (Thread ID: {self.mining_thread.ident if self.mining_thread.ident else 'N/A'})")
    
    def run_mining_loop(self):
        """
        Executa o loop de mineração diretamente (sem criar thread).
        
        Use este método quando você já está controlando a thread externamente
        (ex: no app.py com threading.Thread explícito).
        """
        if self.is_mining:
            self.logger.warning("Mineracao ja esta em andamento")
            return
        
        # Limpa evento de parada
        self.stop_event.clear()
        self.is_mining = True
        
        # Executa loop diretamente (sem criar thread)
        self.logger.info("Loop de mineracao iniciado (thread externa)")
        self._mining_loop()
    
    def stop_mining(self):
        """Para processo de mineração de forma segura."""
        if not self.is_mining:
            return
        
        self.logger.info("Solicitando parada da mineracao...")
        self.stop_event.set()  # Sinaliza parada
        self.is_mining = False
        
        # Aguarda thread terminar (com timeout)
        if self.mining_thread and self.mining_thread.is_alive():
            self.mining_thread.join(timeout=10.0)
            if self.mining_thread.is_alive():
                self.logger.warning("Thread de mineracao nao terminou apos timeout")
        
        self.logger.info("Mineracao parada")
    
    def _mining_loop(self):
        """
        Loop principal de mineração (roda em thread separada).
        
        Verifica stop_event periodicamente para permitir parada suave.
        
        NOTA: Este método pode ser chamado diretamente (via run_mining_loop())
        ou dentro de uma thread criada por start_mining().
        """
        self.logger.info("Loop de mineracao iniciado")
        self.logger.info(
            f"Configuração: pop={self.config.population_size}, gens={self.config.n_generations}, "
            f"alvo={self.config.target_valid_strategies} estratégias no banco de robustez"
        )

        while not self.stop_event.is_set():
            try:
                saved_count = len(self.databank.list_strategies())
                if saved_count >= self.config.target_valid_strategies:
                    self.logger.info(
                        f"Alvo atingido: {saved_count}/{self.config.target_valid_strategies} estratégias no banco de robustez"
                    )
                    self.stop_event.set()
                    break
                
                # Verifica se deve parar antes de iniciar nova mineração
                if self.stop_event.is_set():
                    break
                
                # Executa uma tentativa de mineração
                # Esta função pode levar muito tempo, mas verifica stop_event internamente
                try:
                    self._mine_strategy()
                except Exception as e:
                    # Erro durante mineração de uma estratégia específica
                    # Não para o loop, apenas registra e continua
                    self.logger.error(f"Erro durante mineração de estratégia: {e}", exc_info=True)
                    # Continua para próxima tentativa
                
                # Log após cada tentativa (não chamar get_stats() sob self.lock: get_stats usa o mesmo lock e causaria deadlock)
                try:
                    with self.lock:
                        stats = self.stats.copy()
                    self.logger.info(f"Estatísticas: Geradas={stats['total_generated']}, IS={stats['passed_is']}, OOS={stats['passed_oos']}, MC={stats['passed_mc']}, Salvas={stats['saved']}")
                except Exception as e:
                    self.logger.error(f"Erro ao obter estatísticas: {e}")
                    # Continua mesmo com erro nas estatísticas
                
                # Verifica novamente após mineração
                if self.stop_event.is_set():
                    break
                
                # Aguarda intervalo (verificando stop_event periodicamente)
                wait_time = 0
                while wait_time < self.config.mining_interval and not self.stop_event.is_set():
                    time.sleep(0.1)  # Verifica a cada 100ms
                    wait_time += 0.1
                
            except KeyboardInterrupt:
                # Interrupção manual - para o loop
                self.logger.info("Interrupção manual recebida")
                self.stop_event.set()
                break
            except Exception as e:
                # Erro crítico no loop principal - registra mas NÃO PARA
                # Isso evita que a thread morra e perca conexão com NiceGUI
                self.logger.error(f"ERRO CRÍTICO no loop de mineracao (continuando...): {e}", exc_info=True)
                # Aguarda antes de tentar novamente (verificando stop_event)
                # Não para o loop completamente - permite recuperação
                # Isso é crítico: se parar aqui, a thread morre e NiceGUI perde conexão
                try:
                    wait_time = 0
                    while wait_time < 5.0 and not self.stop_event.is_set():
                        time.sleep(0.1)
                        wait_time += 0.1
                except Exception:
                    # Mesmo se houver erro no wait, continua o loop
                    pass
                # CONTINUA o loop - não retorna nem quebra
                continue
        
        # Marca como não minerando ANTES de logar (evita race condition)
        self.is_mining = False
        self.logger.info("Loop de mineracao finalizado")
        
        # Limpa referências para evitar memory leaks
        with self.lock:
            # Mantém histórico e stats, mas limpa referências grandes
            if len(self.fitness_history) > 1000:
                # Mantém apenas últimas 500 entradas para não crescer infinitamente
                self.fitness_history = self.fitness_history[-500:]
    
    def _mine_strategy(self):
        """
        Executa uma tentativa de mineração de estratégia.
        
        Verifica stop_event periodicamente para permitir parada durante evolução.
        """
        # Verifica se deve parar antes de começar
        if self.stop_event.is_set():
            return
        
        with self.lock:
            self.stats['total_generated'] += 1
            gen_num = self.stats['total_generated']
        
        self.logger.info(f"[Tentativa {gen_num}] Iniciando mineração de estratégia...")

        # Log: início da tentativa (config + contexto de dados)
        try:
            config_snapshot = {
                "population_size": self.config.population_size,
                "n_generations": self.config.n_generations,
                "target_fitness": self.config.target_fitness,
                "max_generations_without_improvement": self.config.max_generations_without_improvement,
                "min_trades": self.config.min_trades,
                "min_trades_per_week": self.config.min_trades_per_week,
                "min_sharpe": self.config.min_sharpe,
                "max_drawdown": self.config.max_drawdown,
                "use_physics_filters": self.config.use_physics_filters,
                "validate_best": self.config.validate_best,
                "use_monte_carlo": self.config.use_monte_carlo,
                "monte_carlo_simulations": self.config.monte_carlo_simulations,
                "monte_carlo_min_pass_rate": self.config.monte_carlo_min_pass_rate,
                "exit_mode": self.config.exit_mode,
                "n_islands": self.config.n_islands,
                "migration_interval": self.config.migration_interval,
                "migration_size": self.config.migration_size,
            }
            self.strategy_log.log_run_start(
                attempt_id=gen_num,
                config=config_snapshot,
                n_candles=len(self.config.prices),
                source_timeframe=getattr(self.config, "source_timeframe", "1h"),
                symbol=getattr(self.config, "symbol", None),
            )
        except Exception as e:
            self.logger.debug(f"Erro ao escrever log run_start: {e}")

        # 1. Configura evolução
        evolution_config = EvolutionConfig(
            population_size=self.config.population_size,
            n_generations=self.config.n_generations,
            target_fitness=self.config.target_fitness,
            max_generations_without_improvement=self.config.max_generations_without_improvement,
            train_split=0.7,
            use_out_of_sample=True,
            use_filters=False,  # DESABILITADO - usamos o funil de aprovação que já verifica tudo
            filter_config={
                'use_physics': False,  # Desabilitado
                'min_trades': self.config.min_trades,
                'min_trades_per_week': self.config.min_trades_per_week,
                'min_sharpe': self.config.min_sharpe,
                'exit_mode': self.config.exit_mode
            },
            validate_best=False,  # DESABILITADO - muito lento, usamos o funil de aprovação
            validation_config={
                'num_tests': self.config.validation_num_tests,
                'min_trades_per_week': self.config.min_trades_per_week,
                'min_sharpe': self.config.min_sharpe,
                'min_confidence': self.config.validation_min_confidence,
                'apply_physics_filters': False  # Desabilita filtros pesados
            },
            use_monte_carlo=self.config.use_monte_carlo,
            monte_carlo_simulations=self.config.monte_carlo_simulations,
            n_islands=self.config.n_islands,
            migration_interval=self.config.migration_interval,
            migration_size=self.config.migration_size
        )
        
        # Verifica se deve parar antes de evoluir
        if self.stop_event.is_set():
            return
        
        # 2. Executa evolução
        # NOTA: A evolução pode levar muito tempo, mas não podemos interrompê-la facilmente
        # O GeneticEvolver não tem suporte nativo para parada, então apenas verificamos antes
        self.logger.info(f"[Tentativa {gen_num}] Iniciando evolução genética (pop={self.config.population_size}, gens={self.config.n_generations})...")
        
        # Callback para atualizar histórico em tempo real durante a evolução
        def on_generation_callback(gen_num_internal, avg_fitness, max_fitness, test_fitness):
            """Atualiza histórico de fitness a cada geração. Lock breve para não bloquear a UI."""
            try:
                with self.lock:
                    # Garante que valores são escalares (já devem estar, mas proteção extra)
                    avg_fit = float(avg_fitness) if not isinstance(avg_fitness, (list, np.ndarray)) else float(np.mean(avg_fitness))
                    max_fit = float(max_fitness) if not isinstance(max_fitness, (list, np.ndarray)) else float(np.mean(max_fitness))
                    test_fit = None
                    if test_fitness is not None:
                        if isinstance(test_fitness, (list, np.ndarray)):
                            test_fit = float(np.mean(test_fitness)) if len(test_fitness) > 0 else None
                        else:
                            test_fit = float(test_fitness)
                    
                    # Calcula número de geração global baseado no histórico existente
                    # Cada tentativa de mineração começa do 1, mas mantém sequência global
                    if self.fitness_history:
                        # Pega a última geração e adiciona o número interno
                        last_gen = max([h['generation'] for h in self.fitness_history])
                        global_gen = last_gen + 1
                    else:
                        # Primeira tentativa, começa do 1
                        global_gen = gen_num_internal
                    
                    entry = {
                        'generation': global_gen,
                        'avg_fitness': avg_fit,
                        'max_fitness': max_fit,
                        'test_fitness': test_fit
                    }
                    
                    self.fitness_history.append(entry)
                    
                    # Atualiza geração atual nas estatísticas
                    self.stats['current_generation'] = gen_num_internal
            except Exception as e:
                # Erro no callback não deve quebrar a evolução
                self.logger.debug(f"Erro no callback de geração: {e}")
        
        evolver = GeneticEvolver(evolution_config, logger=self.logger, on_generation=on_generation_callback)
        
        try:
            self.logger.debug(f"[Tentativa {gen_num}] Chamando evolver.evolve()...")
            result = evolver.evolve(
                self.config.data,
                self.config.prices,
                self.config.timestamps
            )
            self.logger.info(f"[Tentativa {gen_num}] Evolução concluída. Melhor fitness: {result.best_fitness:.4f}")
        except Exception as e:
            # Se houver erro e stop_event estiver setado, pode ser parada solicitada
            if self.stop_event.is_set():
                self.logger.info("Evolucao interrompida por solicitacao de parada")
                return
            # Log do erro mas continua para próxima tentativa
            self.logger.error(f"[Tentativa {gen_num}] Erro durante evolucao: {e}", exc_info=True)
            # NÃO retorna aqui - deixa o loop continuar para próxima tentativa
            return  # Retorna apenas desta tentativa, não do loop principal
        
        # Verifica se deve parar após evolução
        if self.stop_event.is_set():
            return
        
        # Atualiza histórico de convergência
        # NOTA: O histórico já foi atualizado em tempo real através do callback on_generation
        # Aqui apenas atualizamos as estatísticas finais
        with self.lock:
            self.stats['current_generation'] = result.generation if hasattr(result, 'generation') else 0
            
            # Se por algum motivo o histórico não foi populado pelo callback, tenta adicionar agora
            # (fallback para compatibilidade)
            if len(self.fitness_history) == 0 and hasattr(result, 'train_fitness_history') and result.train_fitness_history:
                self.logger.warning(f"[Tentativa {gen_num}] Histórico vazio, populando do resultado...")
                existing_gens = [h['generation'] for h in self.fitness_history] if self.fitness_history else []
                start_gen = max(existing_gens, default=0) + 1
                
                for gen_idx, avg_fitness in enumerate(result.train_fitness_history):
                    gen_num = start_gen + gen_idx
                    
                    max_fitness = result.best_train_fitness if (gen_idx == len(result.train_fitness_history) - 1 and hasattr(result, 'best_train_fitness')) else avg_fitness
                    test_fitness = result.test_fitness_history[gen_idx] if (hasattr(result, 'test_fitness_history') and result.test_fitness_history and gen_idx < len(result.test_fitness_history)) else None
                    
                    self.fitness_history.append({
                        'generation': gen_num,
                        'avg_fitness': float(avg_fitness),
                        'max_fitness': float(max_fitness),
                        'test_fitness': float(test_fitness) if test_fitness is not None else None
                    })
        
        # 3. Funil Estrito
        
        # Passo 1: Passou no Treino (In-Sample)?
        # Garante que best_train_fitness é escalar
        best_train_fitness = float(result.best_train_fitness) if not isinstance(result.best_train_fitness, (list, np.ndarray)) else float(np.mean(result.best_train_fitness))
        self.logger.info(f"[Tentativa {gen_num}] Testando In-Sample: fitness={best_train_fitness:.4f} (min={self.config.min_sharpe:.4f})")
        if best_train_fitness < self.config.min_sharpe:
            self.logger.info(f"[Tentativa {gen_num}] ❌ Rejeitada: Fitness treino muito baixo")
            try:
                self.strategy_log.log_rejection(
                    attempt_id=gen_num,
                    stage="IS",
                    reason="train_fitness_below_min_sharpe",
                    generation=getattr(result, "generation", None),
                    train_fitness=best_train_fitness,
                    test_fitness=None,
                )
            except Exception:
                pass
            return
        
        with self.lock:
            self.stats['passed_is'] += 1
        self.logger.info(f"[Tentativa {gen_num}] ✅ Passou In-Sample")
        
        # Passo 2: Passou no Teste (Out-of-Sample)?
        # Garante que best_test_fitness é escalar
        if result.best_test_fitness is not None:
            best_test_fitness = float(result.best_test_fitness) if not isinstance(result.best_test_fitness, (list, np.ndarray)) else float(np.mean(result.best_test_fitness))
        else:
            best_test_fitness = None
        
        test_fit_str = f"{best_test_fitness:.4f}" if best_test_fitness is not None else "N/A"
        self.logger.info(f"[Tentativa {gen_num}] Testando Out-of-Sample: fitness={test_fit_str} (min={self.config.min_sharpe:.4f})")
        if best_test_fitness is None or best_test_fitness < self.config.min_sharpe:
            self.logger.info(f"[Tentativa {gen_num}] ❌ Rejeitada: Fitness teste muito baixo")
            try:
                self.strategy_log.log_rejection(
                    attempt_id=gen_num,
                    stage="OOS",
                    reason="test_fitness_below_min_sharpe_or_none",
                    generation=getattr(result, "generation", None),
                    train_fitness=best_train_fitness,
                    test_fitness=best_test_fitness,
                )
            except Exception:
                pass
            return
        
        with self.lock:
            self.stats['passed_oos'] += 1
        self.logger.info(f"[Tentativa {gen_num}] ✅ Passou Out-of-Sample")

        # Banco virtual: registra candidato OOS (será testado em robustez em seguida)
        try:
            self.databank.append_oos_candidate(
                attempt_id=gen_num,
                train_fitness=best_train_fitness,
                test_fitness=best_test_fitness,
                generation=getattr(result, "generation", None),
                tree_repr=str(result.best_individual),
            )
        except Exception as e:
            self.logger.debug(f"Erro ao registrar candidato OOS: {e}")

        # Passo 3: Passou no Monte Carlo? (testes de robustez)
        if self.config.use_monte_carlo:
            self.logger.info(f"[Tentativa {gen_num}] Testando Monte Carlo...")
            # Garante que robust é escalar antes de comparar
            if not result.monte_carlo_results:
                self.logger.info(f"[Tentativa {gen_num}] ❌ Rejeitada: Sem resultados de Monte Carlo")
                try:
                    self.strategy_log.log_rejection(
                        attempt_id=gen_num,
                        stage="MC",
                        reason="no_monte_carlo_results",
                        generation=getattr(result, "generation", None),
                        train_fitness=best_train_fitness,
                        test_fitness=best_test_fitness,
                    )
                except Exception:
                    pass
                return
            
            robust_raw = result.monte_carlo_results.get('robust', False)
            # Converte para booleano escalar
            if isinstance(robust_raw, (list, np.ndarray)):
                robust = bool(np.any(robust_raw)) if len(robust_raw) > 0 else False
            else:
                robust = bool(robust_raw)
            
            if not robust:
                self.logger.info(f"[Tentativa {gen_num}] ❌ Rejeitada: Falhou em Monte Carlo")
                try:
                    self.strategy_log.log_rejection(
                        attempt_id=gen_num,
                        stage="MC",
                        reason="monte_carlo_not_robust",
                        generation=getattr(result, "generation", None),
                        train_fitness=best_train_fitness,
                        test_fitness=best_test_fitness,
                        monte_carlo=result.monte_carlo_results,
                    )
                except Exception:
                    pass
                return
            
            # Garante que pass_rate é escalar
            pass_rate_raw = result.monte_carlo_results.get('pass_rate', 0.0)
            pass_rate = float(pass_rate_raw) if not isinstance(pass_rate_raw, (list, np.ndarray)) else float(np.mean(pass_rate_raw))
            self.logger.info(f"[Tentativa {gen_num}] Monte Carlo: pass_rate={pass_rate:.2%} (min={self.config.monte_carlo_min_pass_rate:.2%})")
            if pass_rate < self.config.monte_carlo_min_pass_rate:
                self.logger.info(f"[Tentativa {gen_num}] ❌ Rejeitada: Pass rate muito baixo")
                try:
                    self.strategy_log.log_rejection(
                        attempt_id=gen_num,
                        stage="MC",
                        reason="monte_carlo_pass_rate_below_min",
                        generation=getattr(result, "generation", None),
                        train_fitness=best_train_fitness,
                        test_fitness=best_test_fitness,
                        monte_carlo=result.monte_carlo_results,
                    )
                except Exception:
                    pass
                return
            self.logger.info(f"[Tentativa {gen_num}] ✅ Passou Monte Carlo")
        
        with self.lock:
            self.stats['passed_mc'] += 1
        
        # Passo 4: Passou na Validação Estatística?
        if self.config.validate_best:
            self.logger.info(f"[Tentativa {gen_num}] Testando Validação Estatística...")
            if not result.validation_results:
                self.logger.info(f"[Tentativa {gen_num}] ❌ Rejeitada: Sem resultados de validação")
                try:
                    self.strategy_log.log_rejection(
                        attempt_id=gen_num,
                        stage="validation",
                        reason="no_validation_results",
                        generation=getattr(result, "generation", None),
                        train_fitness=best_train_fitness,
                        test_fitness=best_test_fitness,
                        validation=result.validation_results,
                    )
                except Exception:
                    pass
                return
            
            # Garante que passed é escalar antes de comparar
            passed_raw = result.validation_results.get('passed', False)
            if isinstance(passed_raw, (list, np.ndarray)):
                passed = bool(np.any(passed_raw)) if len(passed_raw) > 0 else False
            else:
                passed = bool(passed_raw)
            
            if not passed:
                self.logger.info(f"[Tentativa {gen_num}] ❌ Rejeitada: Falhou em validação estatística")
                try:
                    self.strategy_log.log_rejection(
                        attempt_id=gen_num,
                        stage="validation",
                        reason="validation_failed",
                        generation=getattr(result, "generation", None),
                        train_fitness=best_train_fitness,
                        test_fitness=best_test_fitness,
                        validation=result.validation_results,
                    )
                except Exception:
                    pass
                return
            self.logger.info(f"[Tentativa {gen_num}] ✅ Passou Validação Estatística")
        
        with self.lock:
            self.stats['passed_validation'] += 1
        
        # 5. Validação Multi-Timeframe (opcional)
        if self.config.use_multi_timeframe and self.config.target_timeframes:
            self.logger.info(f"[Tentativa {gen_num}] Testando Multi-Timeframe: {self.config.target_timeframes}...")
            try:
                from CryptoQuant.data_engine import MultiTimeframeValidator
                
                # Compila estratégia para teste
                strategy_func_test = compile_to_numba(result.best_individual, evolver.pset)
                
                # Cria validador multi-timeframe
                mtf_validator = MultiTimeframeValidator(
                    data=self.config.data,
                    prices=self.config.prices,
                    timestamps=self.config.timestamps,
                    source_tf=self.config.source_timeframe,
                    target_tfs=self.config.target_timeframes,
                    min_sharpe_per_tf=self.config.min_sharpe_per_tf,
                    require_all_positive=self.config.require_all_tf_positive
                )
                
                mtf_passed, mtf_results = mtf_validator.validate(strategy_func_test, fees=0.001)
                
                # Log dos resultados por timeframe
                for tf, sharpe in mtf_results.items():
                    status = "✓" if sharpe > 0 else "✗"
                    self.logger.info(f"  {tf}: Sharpe = {sharpe:.3f} {status}")
                
                if not mtf_passed:
                    self.logger.info(f"[Tentativa {gen_num}] ❌ Rejeitada: Falhou em validação Multi-Timeframe")
                    try:
                        self.strategy_log.log_rejection(
                            attempt_id=gen_num,
                            stage="multi_tf",
                            reason="multi_timeframe_validation_failed",
                            generation=getattr(result, "generation", None),
                            train_fitness=best_train_fitness,
                            test_fitness=best_test_fitness,
                            metrics={"mtf_results": mtf_results},
                        )
                    except Exception:
                        pass
                    return
                
                self.logger.info(f"[Tentativa {gen_num}] ✅ Passou Multi-Timeframe em {len(mtf_results)} timeframes")
                
            except Exception as e:
                self.logger.warning(f"Erro em validação Multi-Timeframe (continuando): {e}")
        
        # 6. Estratégia APROVADA - Salva no Databank
        self.logger.info(f"[Tentativa {gen_num}] 🎉 ESTRATÉGIA APROVADA! Salvando no databank...")
        strategy_id = f"STRAT_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        
        # Compila estratégia
        try:
            strategy_func = compile_to_numba(result.best_individual, evolver.pset)
        except Exception as e:
            self.logger.error(f"Erro ao compilar estrategia: {e}")
            return
        
        # Calcula métricas finais usando fast_backtester (muito mais rápido!)
        try:
            entries = strategy_func(self.config.data)
            if len(entries) != len(self.config.prices):
                entries = np.resize(entries, len(self.config.prices))
            entries = entries.astype(bool)
            
            # Holding period adaptativo
            signal_ratio = np.sum(entries) / len(self.config.prices)
            if signal_ratio > 0.10:
                holding = 5
            elif signal_ratio > 0.02:
                holding = 20
            else:
                holding = 50
            
            exits = np.roll(entries, holding)
            exits[:holding] = False
            
            # Usa fast_backtester em vez de VectorBT
            fast_metrics = fast_backtest(self.config.prices, entries, exits, fees=0.001)
            metrics = fast_metrics.to_dict()

            # Extrai métricas
            sharpe = float(fast_metrics.sharpe_ratio)
            total_return = float(fast_metrics.total_return)
            num_trades = int(fast_metrics.num_trades)
            
            # Armazena informações da última melhor estratégia para visualização
            try:
                # Calcula equity curve simples
                equity_curve = np.ones(len(self.config.prices))
                current_equity = 1.0
                in_position = False
                entry_price = 0.0
                
                for i in range(len(self.config.prices)):
                    if not in_position and entries[i]:
                        in_position = True
                        entry_price = self.config.prices[i]
                    
                    if in_position:
                        ret = (self.config.prices[i] - entry_price) / entry_price
                        equity_curve[i] = current_equity * (1 + ret)
                        
                        if exits[i]:
                            current_equity = equity_curve[i] * 0.999  # Fee
                            in_position = False
                    else:
                        equity_curve[i] = current_equity
                
                # Calcula retornos diários
                returns = np.diff(equity_curve) / equity_curve[:-1]
                returns = np.insert(returns, 0, 0)
                
                with self.lock:
                    self.last_best_strategy_info = {
                        'prices': self.config.prices.copy(),
                        'entries': entries.copy(),
                        'exits': exits.copy(),
                        'equity_curve': equity_curve,
                        'returns': returns,
                        'sharpe': sharpe,
                        'total_return': total_return,
                        'num_trades': num_trades,
                        'generation': result.generation if hasattr(result, 'generation') else 0
                    }
            except Exception as e:
                self.logger.warning(f"Erro ao extrair equity curve: {e}")
                with self.lock:
                    self.last_best_strategy_info = {
                        'prices': self.config.prices.copy(),
                        'entries': entries.copy(),
                        'exits': exits.copy(),
                        'equity_curve': self.config.prices.copy(),
                        'returns': np.zeros(len(self.config.prices)),
                        'sharpe': sharpe,
                        'total_return': total_return,
                        'num_trades': num_trades,
                        'generation': result.generation if hasattr(result, 'generation') else 0
                    }
        except Exception as e:
            self.logger.error(f"Erro ao calcular metricas: {e}")
            with self.lock:
                self.last_best_strategy_info = None
            return

        # Métricas para o registro (usa dict completo do fast_metrics quando disponível)
        record_metrics = {
            'sharpe_ratio': sharpe,
            'total_return': total_return,
            'max_drawdown': float(metrics.get('max_drawdown', 0.0)),
            'win_rate': float(metrics.get('win_rate', 0.0)),
            'num_trades': num_trades,
            'train_fitness': best_train_fitness,
            'test_fitness': best_test_fitness if best_test_fitness is not None else 0.0
        }

        # Cria registro
        record = StrategyRecord(
            strategy_id=strategy_id,
            timestamp=datetime.now(),
            tree_repr=str(result.best_individual),
            metrics=record_metrics,
            validation_results=result.validation_results,
            monte_carlo_results=result.monte_carlo_results,
            filter_results=[fr.__dict__ if hasattr(fr, '__dict__') else {} for fr in (result.filter_results or [])],
            config=evolution_config.__dict__ if hasattr(evolution_config, '__dict__') else {}
        )

        # Log: estratégia aprovada e salva (para análise e melhoria)
        try:
            cfg = {
                "population_size": self.config.population_size,
                "n_generations": self.config.n_generations,
                "min_sharpe": self.config.min_sharpe,
                "use_monte_carlo": self.config.use_monte_carlo,
                "validate_best": self.config.validate_best,
            }
            self.strategy_log.log_strategy_saved(
                strategy_id=strategy_id,
                attempt_id=gen_num,
                tree_repr=str(result.best_individual),
                metrics=record_metrics,
                generation=getattr(result, "generation", None),
                n_candles=len(self.config.prices),
                source_timeframe=getattr(self.config, "source_timeframe", "1h"),
                symbol=getattr(self.config, "symbol", None),
                config_snapshot=cfg,
                validation_results=result.validation_results,
                monte_carlo_results=result.monte_carlo_results,
                filter_results=[fr.__dict__ if hasattr(fr, '__dict__') else {} for fr in (result.filter_results or [])],
            )
        except Exception as e:
            self.logger.debug(f"Erro ao escrever log strategy_saved: {e}")

        # Salva no databank
        if self.databank.save_strategy(strategy_id, strategy_func, record):
            self.databank.save_strategy_record(record)
            
            with self.lock:
                self.stats['saved'] += 1
            
            self.logger.info(f"[Tentativa {gen_num}] 💾 Estratégia salva: {strategy_id} (Sharpe: {sharpe:.4f}, Retorno: {total_return:.2%})")
            
            self.logger.info(
                f"Estrategia APROVADA e salva: {strategy_id} | "
                f"Sharpe: {sharpe:.4f} | "
                f"Return: {total_return*100:.2f}%"
            )
            
            # Callback
            if self.on_strategy_found:
                try:
                    self.on_strategy_found(record)
                except Exception as e:
                    self.logger.error(f"Erro no callback: {e}")
        else:
            self.logger.error(f"Erro ao salvar estrategia {strategy_id}")
    
    # Timeout curto para leitura pela UI - evita bloquear o event loop e perder conexão WebSocket
    _UI_LOCK_TIMEOUT = 0.05

    def get_stats(self) -> Dict[str, Any]:
        """Retorna estatísticas de mineração. Não bloqueia a UI (timeout 50ms)."""
        if not self.lock.acquire(timeout=self._UI_LOCK_TIMEOUT):
            return {'total_generated': 0, 'passed_is': 0, 'passed_oos': 0, 'passed_mc': 0, 'saved': 0, 'current_generation': 0}
        try:
            return self.stats.copy()
        finally:
            self.lock.release()

    def get_fitness_history(self) -> List[Dict[str, Any]]:
        """
        Retorna histórico de convergência (fitness por geração).
        Não bloqueia a UI (timeout 50ms).
        """
        if not self.lock.acquire(timeout=self._UI_LOCK_TIMEOUT):
            return []
        try:
            return self.fitness_history.copy()
        finally:
            self.lock.release()

    def get_last_best_strategy_info(self) -> Optional[Dict[str, Any]]:
        """
        Retorna informações da última melhor estratégia para visualização.
        Não bloqueia a UI (timeout 50ms).
        """
        if not self.lock.acquire(timeout=self._UI_LOCK_TIMEOUT):
            return None
        try:
            if self.last_best_strategy_info is None:
                return None
            info = self.last_best_strategy_info
            return {
                'prices': np.array(info['prices']).copy() if 'prices' in info else np.array([]),
                'entries': np.array(info['entries']).copy() if 'entries' in info else np.array([]),
                'exits': np.array(info['exits']).copy() if 'exits' in info else np.array([]),
                'equity_curve': np.array(info['equity_curve']).copy() if 'equity_curve' in info else np.array([]),
                'returns': np.array(info['returns']).copy() if 'returns' in info else np.array([]),
                'sharpe': float(info.get('sharpe', 0.0)),
                'total_return': float(info.get('total_return', 0.0)),
                'num_trades': int(info.get('num_trades', 0)),
                'generation': int(info.get('generation', 0))
            }
        finally:
            self.lock.release()
    
    def get_databank_stats(self) -> Dict[str, Any]:
        """Retorna estatísticas do databank."""
        metadata = self.databank.get_metadata()
        
        if len(metadata) == 0:
            return {
                'total_strategies': 0,
                'avg_sharpe': 0.0,
                'avg_return': 0.0,
                'avg_drawdown': 0.0
            }
        
        return {
            'total_strategies': len(metadata),
            'avg_sharpe': float(metadata['sharpe_ratio'].mean()),
            'avg_return': float(metadata['total_return'].mean()),
            'avg_drawdown': float(metadata['max_drawdown'].mean()),
            'max_sharpe': float(metadata['sharpe_ratio'].max()),
            'min_drawdown': float(metadata['max_drawdown'].min())
        }

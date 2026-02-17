"""
Genetic Evolver - Sistema Completo de Evolução Genética

Sistema completo para evolução genética com separação in-sample/out-of-sample,
múltiplas gerações, filtros e critérios de parada.
"""

import numpy as np
from typing import Dict, List, Optional, Callable, Any, Tuple
from CryptoQuant.evolution.filters import FilterResult
from dataclasses import dataclass, field
from datetime import datetime
import random
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
import os

from deap import tools, creator, base, gp
from CryptoQuant.genome import create_toolbox, create_primitive_set, compile_to_numba
from CryptoQuant.simulation import evaluate_strategy_fitness
from CryptoQuant.simulation.fast_backtester import fast_evaluate_fitness
from CryptoQuant.validation import validate_strategy
from .filters import FilterChain, FilterType
from .monte_carlo import MonteCarloSimulator

try:
    from ..physics_lab.regime_detection import RegimeDetector, RegimeFilter, infer_strategy_type
    _HAS_REGIME = True
except ImportError:
    RegimeDetector = None
    RegimeFilter = None
    infer_strategy_type = None
    _HAS_REGIME = False


@dataclass
class EvolutionConfig:
    """Configuração de evolução genética."""
    # População (maior = mais diversidade e chance de generalizar no OOS)
    population_size: int = 200
    min_tree_height: int = 1  # Reduzido para permitir estratégias simples
    max_tree_height: int = 4  # Reduzido para evitar overfitting
    
    # Evolução - mais mutação para explorar melhor
    n_generations: int = 50
    crossover_prob: float = 0.5  # Reduzido para dar mais espaço à mutação
    mutation_prob: float = 0.5  # Aumentado para explorar mais
    tournament_size: int = 5  # Aumentado para maior pressão seletiva
    elite_size: int = 10  # Aumentado para preservar mais bons indivíduos
    
    # Modelo de ilhas (diversidade e escape de ótimos locais)
    n_islands: int = 1  # 1 = desabilitado; 4 ou 8 = múltiplas ilhas com migração
    migration_interval: int = 10  # Migrar a cada N gerações
    migration_size: int = 2  # Quantos melhores indivíduos trocar entre ilhas
    
    # Critérios de parada
    target_fitness: float = 0.8  # Reduzido (Sharpe >= 0.8 já é aceitável)
    max_generations_without_improvement: int = 50  # Mais paciência
    min_fitness_improvement: float = 0.001  # Muito permissivo
    
    # Separação de dados
    train_split: float = 0.7  # 70% treino, 30% teste
    use_out_of_sample: bool = True
    
    # Filtros
    use_filters: bool = True
    filter_config: Dict[str, Any] = field(default_factory=dict)
    
    # Validação
    validate_best: bool = True
    validation_config: Dict[str, Any] = field(default_factory=dict)
    
    # Monte Carlo
    use_monte_carlo: bool = False
    monte_carlo_simulations: int = 100

    # Regime detection (HMM) - penaliza estratégias incompatíveis com regime atual
    use_regime_filter: bool = False

    # Fitness formula: "sharpe_simple" (só Sharpe + bônus/penalidade) ou "sharpe_with_dd" (0.7*Sharpe + 0.3*(1-|DD|))
    fitness_formula: str = "sharpe_simple"

    # Data quality: maior gap de dados aceitável (em horas) para rejeitar datasets ruins
    max_allowed_data_gap_hours: float = 96.0


@dataclass
class EvolutionResult:
    """Resultado da evolução."""
    best_individual: Any
    best_fitness: float
    generation: int
    train_fitness_history: List[float]
    test_fitness_history: List[float]
    best_train_fitness: float
    best_test_fitness: Optional[float]
    filter_results: Optional[List[FilterResult]] = None
    validation_results: Optional[Dict] = None
    monte_carlo_results: Optional[Dict] = None


class GeneticEvolver:
    """
    Evolvedor genético completo com separação in-sample/out-of-sample.
    """
    
    def __init__(
        self,
        config: EvolutionConfig,
        logger: Optional[logging.Logger] = None,
        on_generation: Optional[Callable[[int, float, float, Optional[float]], None]] = None
    ):
        """
        Inicializa evolvedor.
        
        Args:
            config: Configuração de evolução
            logger: Logger
            on_generation: Callback chamado a cada geração (gen_num, avg_fitness, max_fitness, test_fitness)
        """
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.on_generation = on_generation
        
        # Cria tipos DEAP se necessário
        if not hasattr(creator, "FitnessMax"):
            creator.create("FitnessMax", base.Fitness, weights=(1.0,))
        if not hasattr(creator, "Individual"):
            creator.create("Individual", gp.PrimitiveTree, fitness=creator.FitnessMax)
        
        # Cria primitive set e toolbox
        self.pset = create_primitive_set(
            include_physics=config.filter_config.get('use_physics', True),
            include_technical=True
        )
        self.toolbox = create_toolbox(
            self.pset,
            min_tree_height=config.min_tree_height,
            max_tree_height=config.max_tree_height
        )
        
        # Filtros
        self.filter_chain = FilterChain()
        if config.use_filters:
            self._setup_filters()
        
        # Monte Carlo
        self.monte_carlo = None
        if config.use_monte_carlo:
            self.monte_carlo = MonteCarloSimulator(
                n_simulations=config.monte_carlo_simulations
            )
    
    def _setup_filters(self):
        """Configura cadeia de filtros."""
        filter_config = self.config.filter_config
        
        # Filtros básicos
        if filter_config.get('min_trades', 0) > 0:
            self.filter_chain.add_filter(
                FilterType.MIN_TRADES,
                {'min_trades': filter_config['min_trades']}
            )
        
        if filter_config.get('min_trades_per_week', 0) > 0:
            self.filter_chain.add_filter(
                FilterType.MIN_TRADES_PER_WEEK,
                {'min_trades_per_week': filter_config['min_trades_per_week']}
            )
        
        if filter_config.get('min_sharpe', 0) > 0:
            self.filter_chain.add_filter(
                FilterType.MIN_SHARPE,
                {'min_sharpe': filter_config['min_sharpe']}
            )
        
        # Filtros de física
        if filter_config.get('use_physics', True):
            self.filter_chain.add_filter(FilterType.PHYSICS_HURST)
            self.filter_chain.add_filter(FilterType.PHYSICS_ENTROPY)

        # Filtro de qualidade de dados (usa timestamps dos candles)
        max_gap_hours = filter_config.get('max_allowed_data_gap_hours')
        if max_gap_hours is not None:
            try:
                max_gap_hours_val = float(max_gap_hours)
            except (TypeError, ValueError):
                max_gap_hours_val = None

            if max_gap_hours_val is not None and max_gap_hours_val > 0:
                self.filter_chain.add_filter(
                    FilterType.DATA_QUALITY_CHECK,
                    {'max_allowed_data_gap_hours': max_gap_hours_val}
                )
    
    def split_data(
        self,
        data,  # Can be Dict[str, np.ndarray] or np.ndarray
        prices: np.ndarray,
        timestamps: Optional[np.ndarray] = None
    ) -> Tuple[Dict[str, np.ndarray], np.ndarray, Dict[str, np.ndarray], np.ndarray]:
        """
        Divide dados em treino e teste.

        Args:
            data: Dados de mercado (dict ou 2D array)
            prices: Preços
            timestamps: Timestamps (opcional)

        Returns:
            (train_data, train_prices, test_data, test_prices)
        """
        n = len(prices)
        split_idx = int(n * self.config.train_split)

        # Handle both dict and array formats
        if isinstance(data, dict):
            # Dict format: {"open": [...], "high": [...], ...}
            train_data = {}
            test_data = {}

            for key, values in data.items():
                train_data[key] = values[:split_idx]
                test_data[key] = values[split_idx:]
        else:
            # Array format: [[open, high, low, close, volume], ...]
            # Convert to dict format
            if data.ndim == 2 and data.shape[1] >= 5:
                train_data = {
                    "open": data[:split_idx, 0],
                    "high": data[:split_idx, 1],
                    "low": data[:split_idx, 2],
                    "close": data[:split_idx, 3],
                    "volume": data[:split_idx, 4],
                }
                test_data = {
                    "open": data[split_idx:, 0],
                    "high": data[split_idx:, 1],
                    "low": data[split_idx:, 2],
                    "close": data[split_idx:, 3],
                    "volume": data[split_idx:, 4],
                }
            else:
                raise ValueError(f"Invalid data format: expected dict or 2D array with shape (n, 5), got shape {data.shape}")

        train_prices = prices[:split_idx]
        test_prices = prices[split_idx:]

        return train_data, train_prices, test_data, test_prices
    
    def _evolve_islands(
        self,
        train_data: Dict[str, np.ndarray],
        train_prices: np.ndarray,
        test_data: Dict[str, np.ndarray],
        test_prices: np.ndarray,
        timestamps: Optional[np.ndarray],
        exit_mode: str,
        min_trades: int,
        n_workers: int
    ) -> EvolutionResult:
        """Evolução com modelo de ilhas: múltiplas populações + migração em anel."""
        n_islands = self.config.n_islands
        pop_per_island = max(10, self.config.population_size // n_islands)
        elite_per_island = min(self.config.elite_size, pop_per_island // 2)
        if elite_per_island < 1:
            elite_per_island = 1
        
        self.logger.info(f"Island model: {n_islands} ilhas, {pop_per_island} ind/ilha, migração a cada {self.config.migration_interval} gens")
        
        # Cria e avalia populações iniciais
        populations = [self.toolbox.population(n=pop_per_island) for _ in range(n_islands)]
        all_ind = [ind for pop in populations for ind in pop]
        
        with ThreadPoolExecutor(max_workers=n_workers) as executor:
            futures = {executor.submit(self.toolbox.evaluate, ind): i for i, ind in enumerate(all_ind)}
            fitnesses = [None] * len(all_ind)
            for future in as_completed(futures):
                idx = futures[future]
                try:
                    fitnesses[idx] = future.result()
                except Exception:
                    fitnesses[idx] = (-100.0,)
        
        idx = 0
        for pop in populations:
            for ind in pop:
                fit = fitnesses[idx]
                if isinstance(fit, (list, np.ndarray)):
                    fit = tuple([float(f) for f in fit]) if len(fit) > 0 else (0.0,)
                elif not isinstance(fit, tuple):
                    fit = (float(fit),)
                ind.fitness.values = fit
                idx += 1
        
        train_fitness_history = []
        test_fitness_history = []
        best_train_fitness = -np.inf
        best_test_fitness = None
        best_individual = None
        generations_without_improvement = 0
        
        for generation in range(self.config.n_generations):
            # Melhor por ilha e global
            max_fitness = -np.inf
            avg_over_islands = 0.0
            found_improvement = False
            for pop in populations:
                record = self.toolbox.stats.compile(pop)
                avg_f = float(record['avg']) if not isinstance(record['avg'], (list, np.ndarray)) else float(np.mean(record['avg']))
                max_f = float(record['max']) if not isinstance(record['max'], (list, np.ndarray)) else float(np.mean(record['max']))
                avg_over_islands += avg_f
                if max_f > max_fitness:
                    max_fitness = max_f
                if max_f > best_train_fitness:
                    best_train_fitness = max_f
                    best_individual = tools.selBest(pop, 1)[0]
                    found_improvement = True
            if found_improvement:
                generations_without_improvement = 0
            else:
                generations_without_improvement += 1
            # Limita média ao intervalo [-10, 1] para o gráfico (evita vales em -130 por indivíduos com erro)
            avg_display = max(-10.0, min(1.0, avg_over_islands / n_islands))
            train_fitness_history.append(avg_display)
            
            # OOS do melhor global
            if self.config.use_out_of_sample and best_individual is not None:
                try:
                    best_strategy = compile_to_numba(best_individual, self.pset)
                    test_fitness_value = fast_evaluate_fitness(
                        best_strategy, test_data, test_prices,
                        exit_mode=exit_mode, min_trades=min_trades, fees=0.0005,
                        fitness_formula=self.config.fitness_formula,
                    )
                    test_fitness_history.append(float(test_fitness_value))
                    if best_test_fitness is None or test_fitness_value > best_test_fitness:
                        best_test_fitness = float(test_fitness_value)
                except Exception:
                    test_fitness_history.append(-np.inf)
            else:
                test_fitness_history.append(None)
            
            test_fit_val = test_fitness_history[-1] if test_fitness_history else None
            self.logger.info(
                f"Geração {generation + 1}/{self.config.n_generations}: "
                f"Train Fitness (max ilhas) = {max_fitness:.4f}, "
                f"Test Fitness = {test_fit_val if test_fit_val is not None else 'N/A'}"
            )
            if self.on_generation:
                try:
                    self.on_generation(generation + 1, train_fitness_history[-1], max_fitness, test_fit_val)
                except Exception:
                    pass
            
            if max_fitness >= self.config.target_fitness or generations_without_improvement >= self.config.max_generations_without_improvement:
                break
            
            # Seleção, crossover e mutação por ilha
            for i, pop in enumerate(populations):
                elite = tools.selBest(pop, elite_per_island)
                offspring = [self.toolbox.clone(ind) for ind in elite]
                while len(offspring) < pop_per_island:
                    if random.random() < self.config.crossover_prob:
                        c1, c2 = [self.toolbox.clone(ind) for ind in self.toolbox.select(pop, 2)]
                        self.toolbox.mate(c1, c2)
                        del c1.fitness.values
                        del c2.fitness.values
                        offspring.extend([c1, c2])
                    else:
                        c = self.toolbox.clone(self.toolbox.select(pop, 1)[0])
                        if random.random() < self.config.mutation_prob:
                            self.toolbox.mutate(c)
                            del c.fitness.values
                        offspring.append(c)
                
                invalid = [ind for ind in offspring if not ind.fitness.valid]
                if invalid:
                    with ThreadPoolExecutor(max_workers=n_workers) as executor:
                        futures = {executor.submit(self.toolbox.evaluate, ind): j for j, ind in enumerate(invalid)}
                        fits = [None] * len(invalid)
                        for future in as_completed(futures):
                            j = futures[future]
                            try:
                                fits[j] = future.result()
                            except Exception:
                                fits[j] = (-100.0,)
                        for ind, f in zip(invalid, fits):
                            if isinstance(f, (list, np.ndarray)) and len(f) > 0:
                                f = tuple([float(x) for x in f])
                            elif not isinstance(f, tuple):
                                f = (float(f),)
                            ind.fitness.values = f
                pop[:] = offspring
            
            # Migração em anel: ilha i -> ilha (i+1) % n
            if (generation + 1) % self.config.migration_interval == 0 and n_islands > 1:
                mig = self.config.migration_size
                migrants = [tools.selBest(populations[i], mig) for i in range(n_islands)]
                for i in range(n_islands):
                    dest = (i + 1) % n_islands
                    worst = tools.selWorst(populations[dest], mig)
                    for j, w in enumerate(worst):
                        idx_w = populations[dest].index(w)
                        populations[dest][idx_w] = self.toolbox.clone(migrants[i][j])
                        populations[dest][idx_w].fitness.values = migrants[i][j].fitness.values
                self.logger.info(f"Migração: troca de {mig} indivíduos entre ilhas")
        
        if best_individual is None:
            all_best = [tools.selBest(pop, 1)[0] for pop in populations]
            best_individual = max(all_best, key=lambda ind: ind.fitness.values[0])
            best_train_fitness = float(best_individual.fitness.values[0])
        
        self.logger.info(f"Evolução (ilhas) concluída. Melhor fitness: {best_train_fitness:.4f}")
        
        result = EvolutionResult(
            best_individual=best_individual,
            best_fitness=best_train_fitness,
            generation=generation + 1,
            train_fitness_history=train_fitness_history,
            test_fitness_history=test_fitness_history,
            best_train_fitness=best_train_fitness,
            best_test_fitness=best_test_fitness
        )
        return result
    
    def evolve(
        self,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: Optional[np.ndarray] = None
    ) -> EvolutionResult:
        """
        Executa evolução genética completa.
        
        Args:
            data: Dados de mercado
            prices: Preços
            timestamps: Timestamps (opcional)
            
        Returns:
            Resultado da evolução
        """
        self.logger.info("Evolução iniciada (dividindo dados...)")
        # Divide dados
        train_data, train_prices, test_data, test_prices = self.split_data(data, prices, timestamps)

        self.logger.info(f"Dados divididos: {len(train_prices)} treino, {len(test_prices)} teste")

        # Regime detector (opcional)
        regime_detector = None
        if self.config.use_regime_filter and _HAS_REGIME and RegimeDetector is not None:
            try:
                train_returns = np.diff(np.log(np.asarray(train_prices, dtype=float) + 1e-12))
                if len(train_returns) >= 50:
                    regime_detector = RegimeDetector(n_regimes=3)
                    regime_detector.fit(train_returns, n_iter=100)
                    self.logger.info("Filtro de regime (HMM) ativado.")
            except Exception as e:
                self.logger.warning(f"Regime detector nao inicializado: {e}")

        train_returns_for_regime = np.diff(np.log(np.asarray(train_prices, dtype=float) + 1e-12)) if regime_detector else None

        # Define função de fitness (usa dados de treino)
        exit_mode = self.config.filter_config.get('exit_mode', 'holding')
        min_trades = self.config.filter_config.get('min_trades', 5)

        def evaluate(individual):
            try:
                strategy_func = compile_to_numba(individual, self.pset)
                fitness = fast_evaluate_fitness(
                    strategy_func=strategy_func,
                    data=train_data,
                    prices=train_prices,
                    exit_mode=exit_mode,
                    min_trades=min_trades,
                    fees=0.0005,
                    fitness_formula=self.config.fitness_formula,
                )
                if regime_detector is not None and train_returns_for_regime is not None and len(train_returns_for_regime) > 0:
                    try:
                        current_regime, confidence = regime_detector.predict_current_regime(train_returns_for_regime)
                        strategy_type = infer_strategy_type(individual) if infer_strategy_type else "trend_following"
                        if not RegimeFilter.should_trade(strategy_type, current_regime, confidence):
                            fitness = fitness * 0.5
                    except Exception:
                        pass
                return (float(fitness),)
            except Exception as e:
                self.logger.warning(f"Erro ao avaliar individuo: {e}")
                return (-100.0,)
        
        self.toolbox.register("evaluate", evaluate)
        self.toolbox.register("select", tools.selTournament, tournsize=self.config.tournament_size)
        
        n_workers = min(2, os.cpu_count() or 4, self.config.population_size)
        
        # Modelo de ilhas: múltiplas populações com migração
        if self.config.n_islands > 1:
            return self._evolve_islands(
                train_data, train_prices, test_data, test_prices,
                timestamps, exit_mode, min_trades, n_workers
            )
        
        # Cria população inicial (modo single-island)
        population = self.toolbox.population(n=self.config.population_size)
        
        # Avalia população inicial em PARALELO
        with ThreadPoolExecutor(max_workers=n_workers) as executor:
            futures = {executor.submit(self.toolbox.evaluate, ind): i for i, ind in enumerate(population)}
            fitnesses = [None] * len(population)
            for future in as_completed(futures):
                idx = futures[future]
                try:
                    fitnesses[idx] = future.result()
                except Exception as e:
                    self.logger.warning(f"Erro ao avaliar individuo {idx}: {e}")
                    fitnesses[idx] = (-100.0,)
        
        for ind, fit in zip(population, fitnesses):
            # Garante que fit é tupla (DEAP requer tupla)
            if isinstance(fit, (list, np.ndarray)):
                fit = tuple([float(f) for f in fit]) if len(fit) > 0 else (0.0,)
            elif not isinstance(fit, tuple):
                fit = (float(fit),)
            ind.fitness.values = fit
        
        # Histórico
        train_fitness_history = []
        test_fitness_history = []
        best_train_fitness = -np.inf
        best_test_fitness = None
        best_individual = None
        generations_without_improvement = 0
        
        # Evolução
        for generation in range(self.config.n_generations):
            # Estatísticas de treino
            record = self.toolbox.stats.compile(population)
            
            # Garante que avg e max são escalares (np.mean/np.max podem retornar arrays)
            avg_fitness = float(record['avg']) if not isinstance(record['avg'], (list, np.ndarray)) else float(np.mean(record['avg']))
            max_fitness = float(record['max']) if not isinstance(record['max'], (list, np.ndarray)) else float(np.mean(record['max']))
            # Limita média ao intervalo [-10, 1] para o gráfico (evita vales em -130 por indivíduos com erro)
            avg_display = max(-10.0, min(1.0, avg_fitness))
            train_fitness_history.append(avg_display)
            
            current_best_fitness = max_fitness
            if current_best_fitness > best_train_fitness:
                best_train_fitness = current_best_fitness
                best_individual = tools.selBest(population, 1)[0]
                generations_without_improvement = 0
            else:
                generations_without_improvement += 1
            
            # Avalia melhor indivíduo em dados de teste (out-of-sample)
            # Usa backtester RÁPIDO aqui também (VectorBT era o gargalo!)
            if self.config.use_out_of_sample and best_individual is not None:
                try:
                    best_strategy = compile_to_numba(best_individual, self.pset)
                    test_fitness_value = fast_evaluate_fitness(
                        strategy_func=best_strategy,
                        data=test_data,
                        prices=test_prices,
                        exit_mode=exit_mode,
                        min_trades=min_trades,
                        fees=0.0005,
                        fitness_formula=self.config.fitness_formula,
                    )
                    test_fitness = (test_fitness_value,)
                    # Garante que test_fitness é escalar (é uma tupla do DEAP)
                    test_fitness_raw = test_fitness[0] if isinstance(test_fitness, (tuple, list)) else test_fitness
                    if isinstance(test_fitness_raw, (list, np.ndarray)):
                        test_fitness_value = float(np.mean(test_fitness_raw)) if len(test_fitness_raw) > 0 else -np.inf
                    else:
                        test_fitness_value = float(test_fitness_raw)
                    
                    test_fitness_history.append(test_fitness_value)
                    
                    if best_test_fitness is None or test_fitness_value > best_test_fitness:
                        best_test_fitness = test_fitness_value
                except Exception:
                    test_fitness_history.append(-np.inf)
            else:
                test_fitness_history.append(None)
            
            test_fitness_value = test_fitness_history[-1] if test_fitness_history and len(test_fitness_history) > 0 else None
            
            self.logger.info(
                f"Geração {generation + 1}/{self.config.n_generations}: "
                f"Train Fitness = {avg_fitness:.4f} (max: {max_fitness:.4f}), "
                f"Test Fitness = {test_fitness_value if test_fitness_value is not None else 'N/A'}"
            )
            
            # Chama callback para atualizar histórico em tempo real
            if self.on_generation:
                try:
                    test_fitness = None
                    if test_fitness_value is not None:
                        if isinstance(test_fitness_value, (list, np.ndarray)):
                            test_fitness = float(np.mean(test_fitness_value)) if len(test_fitness_value) > 0 else None
                        else:
                            test_fitness = float(test_fitness_value)
                    # Passa avg_display (limitado) para o gráfico não mostrar vales em -130
                    self.on_generation(
                        generation + 1,
                        avg_display,
                        max_fitness,
                        test_fitness
                    )
                except Exception as e:
                    self.logger.debug(f"Erro no callback on_generation: {e}")
            
            # Critérios de parada
            if current_best_fitness >= self.config.target_fitness:
                self.logger.info(f"Fitness alvo atingido: {current_best_fitness:.4f}")
                break
            
            if generations_without_improvement >= self.config.max_generations_without_improvement:
                self.logger.info(f"Sem melhoria por {generations_without_improvement} gerações")
                break
            
            # Seleção e reprodução
            # Preserva elite
            elite = tools.selBest(population, self.config.elite_size)
            offspring = [self.toolbox.clone(ind) for ind in elite]
            
            # Gera resto da população
            while len(offspring) < self.config.population_size:
                if random.random() < self.config.crossover_prob:
                    child1, child2 = [self.toolbox.clone(ind) for ind in self.toolbox.select(population, 2)]
                    self.toolbox.mate(child1, child2)
                    del child1.fitness.values
                    del child2.fitness.values
                    offspring.extend([child1, child2])
                else:
                    child = self.toolbox.clone(self.toolbox.select(population, 1)[0])
                    if random.random() < self.config.mutation_prob:
                        self.toolbox.mutate(child)
                        del child.fitness.values
                    offspring.append(child)
            
            # Avalia novos indivíduos em PARALELO
            invalid_ind = [ind for ind in offspring if not ind.fitness.valid]
            if invalid_ind:
                with ThreadPoolExecutor(max_workers=n_workers) as executor:
                    futures = {executor.submit(self.toolbox.evaluate, ind): i for i, ind in enumerate(invalid_ind)}
                    fitnesses = [None] * len(invalid_ind)
                    for future in as_completed(futures):
                        idx = futures[future]
                        try:
                            fitnesses[idx] = future.result()
                        except Exception:
                            fitnesses[idx] = (-100.0,)
                
                for ind, fit in zip(invalid_ind, fitnesses):
                    if isinstance(fit, (list, np.ndarray)):
                        fit = tuple([float(f) for f in fit]) if len(fit) > 0 else (0.0,)
                    elif not isinstance(fit, tuple):
                        fit = (float(fit),)
                    ind.fitness.values = fit
            
            # Substitui população
            population[:] = offspring
        
        # Log após sair do loop
        self.logger.info(f"Loop de gerações concluído (generation={generation+1})")
        
        # Resultado final
        self.logger.info("Evolução completa, montando resultado final...")
        if best_individual is None:
            best_individual = tools.selBest(population, 1)[0]
            # Garante que fitness é escalar
            fitness_val = best_individual.fitness.values[0]
            if isinstance(fitness_val, (list, np.ndarray)):
                best_train_fitness = float(np.mean(fitness_val)) if len(fitness_val) > 0 else float(fitness_val)
            else:
                best_train_fitness = float(fitness_val)
        
        # Garante que best_train_fitness e best_test_fitness são escalares
        if isinstance(best_train_fitness, (list, np.ndarray)):
            best_train_fitness = float(np.mean(best_train_fitness)) if len(best_train_fitness) > 0 else float(best_train_fitness)
        else:
            best_train_fitness = float(best_train_fitness)
        
        if best_test_fitness is not None:
            if isinstance(best_test_fitness, (list, np.ndarray)):
                best_test_fitness = float(np.mean(best_test_fitness)) if len(best_test_fitness) > 0 else None
            else:
                best_test_fitness = float(best_test_fitness)
        
        result = EvolutionResult(
            best_individual=best_individual,
            best_fitness=best_train_fitness,
            generation=generation + 1,
            train_fitness_history=train_fitness_history,
            test_fitness_history=test_fitness_history,
            best_train_fitness=best_train_fitness,
            best_test_fitness=best_test_fitness
        )
        
        # Aplica filtros ao melhor indivíduo
        if self.config.use_filters:
            self.logger.info("Aplicando filtros ao melhor indivíduo...")
            try:
                best_strategy = compile_to_numba(best_individual, self.pset)
                filter_results = self.filter_chain.apply(
                    best_strategy,
                    train_data,
                    train_prices,
                    timestamps[:len(train_prices)] if timestamps is not None else None,
                )
                result.filter_results = filter_results
            except Exception:
                # Loga stack trace completo para identificar exatamente onde ocorre
                # o erro "truth value of an array is ambiguous"
                self.logger.error(
                    "Erro ao aplicar filtros (stack trace completo abaixo):",
                    exc_info=True,
                )
        
        # Validação completa
        if self.config.validate_best:
            self.logger.info("Executando validação CPCV+DSR...")
            try:
                best_strategy = compile_to_numba(best_individual, self.pset)
                validation_results = validate_strategy(
                    strategy_func=best_strategy,
                    data=train_data,
                    prices=train_prices,
                    timestamps=timestamps[:len(train_prices)] if timestamps is not None else None,
                    **self.config.validation_config,
                )
                result.validation_results = validation_results
            except Exception:
                # Mesma estratégia: loga stack trace completo para localizar a origem
                self.logger.error(
                    "Erro na validação (stack trace completo abaixo):",
                    exc_info=True,
                )
        
        # Monte Carlo
        if self.config.use_monte_carlo and self.monte_carlo:
            self.logger.info("Executando Monte Carlo...")
            try:
                best_strategy = compile_to_numba(best_individual, self.pset)
                mc_results = self.monte_carlo.evaluate_robustness(
                    best_strategy, train_data, train_prices
                )
                result.monte_carlo_results = mc_results
            except Exception as e:
                self.logger.warning(f"Erro no Monte Carlo: {e}")
        
        self.logger.info(f"Retornando resultado da evolução (fitness={result.best_fitness:.4f})")
        return result

import React from 'react';
import { useLocation } from 'react-router-dom';
import PortfolioOptimizerInner from '../components/PortfolioOptimizer/PortfolioOptimizer';

export default function PortfolioOptimizer() {
  const location = useLocation();
  const strategyIds = location.state?.strategyIds;
  return (
    <div className="space-y-4">
      <PortfolioOptimizerInner initialStrategyIds={strategyIds} />
    </div>
  );
}


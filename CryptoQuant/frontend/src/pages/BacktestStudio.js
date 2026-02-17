import React from 'react';
import { useLocation } from 'react-router-dom';
import BacktestViewer from '../components/BacktestViewer/BacktestViewer';

export default function BacktestStudio() {
  const location = useLocation();
  const strategyIdsFromEvolution = location.state?.strategyIds;
  return (
    <div className="space-y-4">
      <BacktestViewer initialStrategyIds={strategyIdsFromEvolution} />
    </div>
  );
}

